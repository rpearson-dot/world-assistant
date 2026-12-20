"""The wishlist: a KitchenOwl list of things to look out for in Aldi's Specialbuys and the Middle of Lidl, and the
prices of things at other shops (a link to the product's page in a wish's description).

The wishes live in KitchenOwl (a list called "Wishlist" in the shopping household, or the one chosen here), so anyone
in the family adds one in the KitchenOwl app and ticks it off when it is bought. World Assistant searches Aldi and
Lidl for each and keeps every time something matched, so it can say when an item was last seen.

An item's description can narrow it: "under £300" (or "max £300", "£300") is a top price, and "must: kamado"
lists words a product's name has to have (otherwise every word of the item's name). A link to a product page (John
Lewis, PriceSpy, EE, Cartridge Save, Epson UK or another shop that publishes its price) is read for its price every
day. A price at or under the top price, or the lowest yet, is a notification. Anything else
is left alone.

    GET  /v1/wishlist                   every wish, what is coming or on sale now, and when it was last seen
    GET  /v1/wishlist/{key}/seen        every time one was seen, newest first (key: "ko:<item id>")
    POST /v1/wishlist/check             search both now ({"item": key} for one); also the worker, Wednesday and
                                        Saturday evening, before Aldi's Thursday and Sunday Specialbuys
    GET|PUT /v1/wishlist/settings       which KitchenOwl list is the wishlist
    POST /v1/wishlist/items             add a wish to that list; DELETE /v1/wishlist/items/{key} ticks one off

"Seen" is a product turning up in the retailer's own search with every word asked for. A past Specialbuy the retailer
still lists (sold out, with its old on-sale date) counts too, so "last seen" can go back before the wishlist did.
Nothing is ever bought or put in a basket.

    docker compose exec api python -m app.modules.wishlist.wishlist kamado bbq       what each retailer sends, to check it works
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import sys
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.auth import require_token
from app.modules.shopping import shopping as S
from app.modules.wishlist.sources.wishlist import clients as C
from app.modules.wishlist.sources.wishlist import pages as PG
from app.modules.wishlist.sources.wishlist import shop_index as SX

log = logging.getLogger(__name__)
router = APIRouter(prefix="/v1/wishlist", tags=["wishlist"], dependencies=[Depends(require_token)])
RETAILERS = ("aldi", "lidl")
LAST_KEY = "wishlist_last_check"
SETTINGS_KEY = "wishlist_settings"
DEFAULT_LIST = "Wishlist"
TIMEOUT = httpx.Timeout(20.0, connect=10.0)
LIVE = ("coming", "on sale")
PRICE = re.compile(
    r"(?:under|max(?:imum)?|up to|below|<)?\s*£\s*(\d+(?:\.\d{1,2})?)", re.IGNORECASE
)
MUST = re.compile(r"must(?: have)?\s*:\s*([^;\n]+)", re.IGNORECASE)


class SettingsIn(BaseModel):
    list_id: int | None = Field(
        None, description="the KitchenOwl list to use; none: the one called Wishlist"
    )


class CheckIn(BaseModel):
    item: str | None = Field(None, description='one wish ("ko:<id>"); default all')


class WishIn(BaseModel):
    name: str = Field(min_length=1, max_length=120, description="what you want, e.g. Kamado BBQ")
    description: str = Field(
        default="", max_length=600, description='e.g. "under £300", "must: kamado", or a link to the product'
    )
    links: list[str] = Field(default_factory=list, max_length=5,
                             description="links to the product's page at shops, read for its price every day")  # fmt: skip


class ShareIn(BaseModel):
    url: str = Field(min_length=10, max_length=600, description="the product's page at a shop")
    name: str = Field(default="", max_length=120, description="the wish to add it to or make; else from the page")


def _with_links(description: str, links: list[str]) -> str:
    """A description with these links added (once each), the rest of it kept."""
    have = PG.links_in(description)
    new = [u for u in links if u not in have]
    return " ".join(x for x in [description.strip(), *new] if x).strip()


async def readable(links: list[str], reader: Any = None) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Each link read once: the products World Assistant can price, and why the others cannot be."""
    ok, bad = [], {}
    own = reader is None
    r = reader or PG.Reader()
    try:
        for u in links:
            try:
                ok.append(await r.product(u))
            except PG.PageError as exc:
                bad[u] = str(exc)
    finally:
        if own:
            await r.__aexit__(None, None, None)
    return ok, bad


def short_name(name: str) -> str:
    """A wish's name from a long product title: before 'with', a comma or a dash, at most eight words."""
    n = re.split(r"\s+(?:with|\||-|–)\s+|,", name, maxsplit=1)[0]
    return " ".join(n.split()[:8])[:120] or name[:120]


def rules(description: str) -> tuple[list[str], float | None]:
    """The words a product must have and the top price, from an item's description."""
    d = PG.URLS.sub(" ", description or "")  # a link's digits are not a price, nor its words musts
    m = MUST.search(d)
    must = [w for w in re.split(r"[,\s]+", m.group(1)) if w.strip()] if m else []
    p = PRICE.search(MUST.sub("", d))
    return must, float(p.group(1)) if p else None


async def _setting(engine: AsyncEngine, key: str) -> Any:
    async with engine.connect() as conn:
        v = (
            await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": key})
        ).scalar()
    return json.loads(v) if isinstance(v, str) else v


async def _put(engine: AsyncEngine, key: str, value: Any) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
                                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
                           {"k": key, "v": json.dumps(value)})  # fmt: skip


async def find_list(
    request: Request, settings_key: str, default: str, page: str
) -> tuple[int, int, str]:
    """(household id, list id, list name) of a KitchenOwl list World Assistant watches: the one chosen (saved under
    settings_key), or the shopping household's list called `default`."""
    st = await S.load_settings(request)
    if not st["household_id"]:
        raise HTTPException(
            409,
            f"Set up the Shopping page first: the {default} list is in the same KitchenOwl household",
        )
    lists = await S.kitchenowl_get(f"/api/household/{st['household_id']}/shoppinglist")
    chosen = (await _setting(request.app.state.engine, settings_key) or {}).get("list_id")
    hit = next((x for x in lists if x.get("id") == chosen), None) if chosen else None
    hit = hit or next(
        (x for x in lists if str(x.get("name", "")).strip().lower() == default.lower()), None
    )
    if hit is None:
        raise HTTPException(409, f'No KitchenOwl list called "{default}" yet: add one in the KitchenOwl app, '
                                 f"or choose another list on the {page} page")  # fmt: skip
    return int(st["household_id"]), int(hit["id"]), str(hit.get("name") or default)


async def the_list(request: Request) -> tuple[int, int, str]:
    """(household id, list id, list name) of the wishlist: the chosen list, or the household's list called Wishlist."""
    return await find_list(request, SETTINGS_KEY, DEFAULT_LIST, "Wishlist")


async def items(request: Request) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The wishlist's list and its items, each with the words and top price it asks for."""
    hh, lid, lname = await the_list(request)
    lists = await S.kitchenowl_get(f"/api/household/{hh}/shoppinglist")
    out = []
    for it in S.list_items(lists, lid):
        must, top = rules(it["description"])
        out.append({**it, "query": it["name"], "must": must, "max_price": top, "links": PG.links_in(it["description"])[:5]})
    return {"household_id": hh, "list_id": lid, "name": lname}, out


def _row(r: Any) -> dict[str, Any]:
    d = dict(r._mapping)
    for k in ("price", "high"):
        if d.get(k) is not None:
            d[k] = float(d[k])
    for k in ("first_seen", "last_seen", "on_sale"):
        if d.get(k) is not None:
            d[k] = d[k].isoformat()
    return d


async def sightings(engine: AsyncEngine, wish: dict[str, Any]) -> list[dict[str, Any]]:
    """Everything that matched this wish, newest first: by its KitchenOwl item, or its name if the item was made anew."""
    async with engine.connect() as conn:
        rows = [_row(r) for r in await conn.execute(text(
            "SELECT item_key, item_name, retailer, product_id, name, brand, price, high, offers, url, on_sale, status, availability, "
            "first_seen, last_seen FROM wishlist_seen WHERE item_key = :k OR lower(item_name) = lower(:n) "
            "ORDER BY last_seen DESC, on_sale DESC NULLS LAST"), {"k": wish["key"], "n": wish["name"]})]  # fmt: skip
    today = C.uk_today()
    for s in rows:  # a coming date that has passed is on sale now (until a check says otherwise)
        if s["status"] == "coming" and s["on_sale"] and date.fromisoformat(s["on_sale"]) <= today:
            s["status"] = "on sale"
    return rows


def summary(wish: dict[str, Any], seen: list[dict[str, Any]]) -> dict[str, Any]:
    dated = [s for s in seen if s["on_sale"]]
    now = [s for s in seen if s["status"] in LIVE]
    priced = [s for s in now if s["price"] is not None and s["retailer"] not in RETAILERS]
    return {**wish, "now": now, "last_seen": seen[0] if seen else None,
            "last_on_sale": max(dated, key=lambda s: s["on_sale"]) if dated else None, "times_seen": len(seen),
            "best": min(priced, key=lambda s: s["price"]) if priced else None}  # fmt: skip


async def wishes(request: Request) -> dict[str, Any]:
    """Every wish with what is coming or on sale now and the last time anything matched."""
    lst, its = await items(request)
    engine = request.app.state.engine
    idx = await SX.state(engine)
    out = []
    for w in its:
        s = summary(w, await sightings(engine, w))
        # products the wish may be at the shops whose lists are read, except shops it already has a link to
        linked = {PG.shop_of(u)[0] for u in w.get("links") or []}
        s["suggest"] = (await SX.suggest(engine, w["query"], w["must"], skip_shops=linked)
                        if any(v.get("products") for v in idx.values()) else [])  # fmt: skip
        out.append(s)
    return {"list": lst, "items": out, "last_check": await _setting(engine, LAST_KEY), "shop_lists": idx}


async def check(engine: AsyncEngine, client: httpx.AsyncClient, wishes_: list[dict[str, Any]],
                today: date | None = None, record_last: bool = True, supermarkets: bool = True,
                prices: bool = True, reader: Any = None) -> dict[str, Any]:  # fmt: skip
    """Search Aldi and Lidl for each wish, and read the price at each wish's links; record what
    matched and tell of a price at or under a wish's top price, or the lowest yet. One shop failing does not stop the
    others."""
    today = today or C.uk_today()
    errors: dict[str, str] = {}
    found: dict[str, list[dict[str, Any]]] = {}
    for w in wishes_ if supermarkets else []:
        for r in RETAILERS:
            if r in errors:
                continue
            try:
                got = await C.search(client, r, w["query"], today)
            except C.ShopError as exc:
                errors[r] = str(exc)
                continue
            for p in got:
                if C.matches(p["name"], w["query"], w["must"]) and (
                        not w["max_price"] or p["price"] is None or p["price"] <= w["max_price"]):  # fmt: skip
                    found.setdefault(w["key"], []).append(p)
            await asyncio.sleep(1)  # gently
    if prices and wishes_:
        await _prices(wishes_, found, errors, reader)
    names = {w["key"]: w["name"] for w in wishes_}
    async with engine.begin() as conn:
        for key, ps in found.items():
            for p in ps:
                await conn.execute(text(
                    "INSERT INTO wishlist_seen (item_key, item_name, retailer, product_id, name, brand, price, high, offers, url, "
                    "on_sale, status, availability) VALUES (:k, :iname, :r, :pid, :n, :b, :pr, :hi, :of, :u, :d, :s, :a) "
                    "ON CONFLICT (item_key, retailer, product_id) DO UPDATE SET item_name = EXCLUDED.item_name, "
                    "name = EXCLUDED.name, brand = EXCLUDED.brand, price = COALESCE(EXCLUDED.price, wishlist_seen.price), "
                    "high = EXCLUDED.high, offers = EXCLUDED.offers, "
                    "url = COALESCE(EXCLUDED.url, wishlist_seen.url), on_sale = COALESCE(EXCLUDED.on_sale, wishlist_seen.on_sale), "
                    "status = EXCLUDED.status, availability = EXCLUDED.availability, last_seen = now()"),
                    {"k": key, "iname": names[key], "r": p["retailer"], "pid": p["id"], "n": p["name"], "b": p["brand"],
                     "pr": p["price"], "hi": p.get("high"), "of": p.get("offers"), "u": p["url"],
                     "d": date.fromisoformat(p["on_sale"]) if p["on_sale"] else None,
                     "s": p["status"], "a": p["availability"]})  # fmt: skip
                if p["retailer"] not in RETAILERS and p["price"] is not None:
                    await conn.execute(text(
                        "INSERT INTO wishlist_price (item_key, retailer, product_id, day, price) VALUES (:k, :r, :pid, :d, :pr) "
                        "ON CONFLICT (item_key, retailer, product_id, day) DO UPDATE SET price = EXCLUDED.price"),
                        {"k": key, "r": p["retailer"], "pid": p["id"], "d": today, "pr": p["price"]})  # fmt: skip
    told = await _tell(engine, wishes_, found, today)
    last = {"at": datetime.now(UTC).isoformat(), "wishes": len(wishes_), "matched": sum(len(v) for v in found.values()),
            "errors": errors or None, "told": told or None}  # fmt: skip
    if record_last:
        await _put(engine, LAST_KEY, last)
    return {**last, "found": found}


async def _prices(wishes_: list[dict[str, Any]], found: dict[str, list[dict[str, Any]]], errors: dict[str, str],
                  reader: Any = None) -> None:  # fmt: skip
    """Each wish's links read for their price, a second apart. (Shops' own searches are not read: John Lewis's
    robots.txt asks robots not to, and the others' cannot be read.)"""
    own = reader is None
    r = reader or PG.Reader()
    try:
        for w in wishes_:
            for link in w.get("links") or []:
                try:
                    found.setdefault(w["key"], []).append(await r.product(link))
                except PG.PageError as exc:
                    errors[PG.shop_of(link)[1]] = str(exc)
                await asyncio.sleep(1)
    finally:
        if own:
            await r.__aexit__(None, None, None)


async def _tell(engine: AsyncEngine, wishes_: list[dict[str, Any]], found: dict[str, list[dict[str, Any]]],
                today: date) -> list[str]:  # fmt: skip
    """A notification for a wish whose best price from a shop is at or under its top price, or the lowest seen yet (each
    price told once)."""
    from app import notify

    told = []
    for w in wishes_:
        ps = [p for p in found.get(w["key"], []) if p["retailer"] not in RETAILERS and p["price"] is not None and p["status"] in LIVE]
        if not ps:
            continue
        best = min(ps, key=lambda p: p["price"])
        async with engine.connect() as conn:
            before = (await conn.execute(text("SELECT min(price) FROM wishlist_price WHERE item_key = :k AND day < :d"),
                                         {"k": w["key"], "d": today})).scalar()  # fmt: skip
        at = f"£{best['price']:.2f} at {best.get('shop') or best['retailer']}"
        many = f" (the lowest of {best['offers']} shops)" if best.get("offers") else ""
        if w["max_price"] and best["price"] <= w["max_price"]:
            why, key = f"at or under your £{w['max_price']:.0f}", f"wishlist:under:{w['key']}:{best['price']:.2f}"
        elif before is not None and best["price"] < float(before):
            why, key = f"its lowest yet (was £{float(before):.2f})", f"wishlist:low:{w['key']}:{best['price']:.2f}"
        else:
            continue
        got = await notify.send(engine, "wishlist", key, f"{w['name']}: {at}", f"{best['name']}: {at}{many}, {why}.",
                                click=best["url"], tags=["shopping_cart"])  # fmt: skip
        if got.get("sent"):
            told.append(w["name"])
    return told


@router.get("")
async def list_wishes(request: Request) -> dict[str, Any]:
    """Every wish on the KitchenOwl wishlist: `now` is what is coming or on sale, `last_seen` the latest match,
    `last_on_sale` the latest on-sale date any match had."""
    return await wishes(request)


async def price_table(engine: AsyncEngine, wishes_: list[dict[str, Any]], today: date | None = None,
                      days: int = 30) -> list[dict[str, Any]]:  # fmt: skip
    """One row a wish and shop product: its price now and stock, the change since a week ago, the lowest seen and when,
    and the last `days` of prices (one a day), for the Wishlist page's table."""
    today = today or C.uk_today()
    keys = [w["key"] for w in wishes_]
    if not keys:
        return []
    names = {w["key"]: w["name"] for w in wishes_}
    async with engine.connect() as conn:
        seen = (await conn.execute(text(
            "SELECT item_key, retailer, product_id, name, price, high, offers, url, status, last_seen FROM wishlist_seen "
            "WHERE item_key = ANY(:k) AND retailer <> ALL(:sm) ORDER BY item_key, price NULLS LAST"),
            {"k": keys, "sm": list(RETAILERS)})).mappings().all()  # fmt: skip
        hist = (await conn.execute(text(
            "SELECT item_key, retailer, product_id, day, price FROM wishlist_price WHERE item_key = ANY(:k) ORDER BY day"),
            {"k": keys})).mappings().all()  # fmt: skip
    by: dict[tuple[str, str, str], list[tuple[date, float]]] = {}
    for h in hist:
        by.setdefault((h["item_key"], h["retailer"], h["product_id"]), []).append((h["day"], float(h["price"])))
    rows = []
    for s in seen:
        h = by.get((s["item_key"], s["retailer"], s["product_id"]), [])
        now = float(s["price"]) if s["price"] is not None else None
        week = [p for d, p in h if d <= today - timedelta(days=7)]
        low = min(h, key=lambda x: (x[1], x[0])) if h else None
        rows.append({"key": s["item_key"], "wish": names.get(s["item_key"], ""), "retailer": s["retailer"],
                     "shop": PG.SHOPS_BY_KEY.get(s["retailer"], s["retailer"]), "name": s["name"], "url": s["url"],
                     "price": now, "high": float(s["high"]) if s["high"] is not None else None, "offers": s["offers"],
                     "in_stock": s["status"] in LIVE, "checked": s["last_seen"].isoformat(),
                     "week_ago": week[-1] if week else None,
                     "change": round(now - week[-1], 2) if now is not None and week else None,
                     "lowest": low[1] if low else None, "lowest_on": low[0].isoformat() if low else None,
                     "history": [[d.isoformat(), p] for d, p in h if d > today - timedelta(days=days)]})  # fmt: skip
    return rows


@router.get("/prices")
async def prices(request: Request) -> dict[str, Any]:
    """The table of prices at the shops: each wish's products, now, the change over a week, the lowest, 30 days."""
    _, its = await items(request)
    return {"rows": await price_table(request.app.state.engine, its)}


@router.get("/settings")
async def get_wishlist_settings(request: Request) -> dict[str, Any]:
    """Which KitchenOwl list is the wishlist, and the household's lists to choose from."""
    st = await S.load_settings(request)
    chosen = (await _setting(request.app.state.engine, SETTINGS_KEY) or {}).get("list_id")
    out: dict[str, Any] = {"list_id": chosen, "default_name": DEFAULT_LIST, "lists": []}
    if st["household_id"]:
        lists = await S.kitchenowl_get(f"/api/household/{st['household_id']}/shoppinglist")
        out["lists"] = [
            {"id": x["id"], "name": x.get("name", ""), "items": len(x.get("items") or [])}
            for x in lists
        ]
    try:
        out["using"] = dict(
            zip(("household_id", "list_id", "name"), await the_list(request), strict=True)
        )
    except HTTPException as exc:
        out["problem"] = exc.detail
    return out


@router.put("/settings")
async def put_wishlist_settings(request: Request, body: SettingsIn) -> dict[str, Any]:
    """Choose the KitchenOwl list to use as the wishlist (none: the one called Wishlist). Not the shopping list."""
    st = await S.load_settings(request)
    if body.list_id is not None and body.list_id == st["list_id"]:
        raise HTTPException(422, "that is the shopping list: make a separate list for the wishlist")
    await _put(request.app.state.engine, SETTINGS_KEY, {"list_id": body.list_id})
    return await get_wishlist_settings(request)


@router.post("/items", status_code=201)
async def add_wish(request: Request, body: WishIn) -> dict[str, Any]:
    """Put a wish on the KitchenOwl wishlist, as adding it in the app does, and check it straight away. Links to the
    product at shops are read first: those World Assistant can price go into its description (an existing wish gets
    them added), the others are said why."""
    _, lid, _ = await the_list(request)
    ok, bad = await readable([u.strip() for u in body.links if u.strip()])
    links = [p["url"] for p in ok]
    got = await S.add_item(request, body.name, _with_links(body.description, links), list_id=lid, longest=1000)
    if got.get("already") and links:
        _, its = await items(request)
        have = next((i for i in its if i["key"] == got["item"]["key"]), None)
        if have is not None:
            await S.set_description(request, have["key"], _with_links(have["description"], links), list_id=lid)
    out = {**got, **await check_now(request, CheckIn(item=got["item"]["key"]))}
    return {**out, "links": links, "unreadable": bad or None}


@router.post("/share")
async def share(request: Request, body: ShareIn) -> dict[str, Any]:
    """A product's page shared from a phone (an iOS Shortcut or the share sheet): added as a link to the wish whose
    name it matches, or to the wish named, or as a new wish named from the page; then checked."""
    ok, bad = await readable([body.url.strip()])
    if not ok:
        raise HTTPException(422, f"World Assistant can't read a price from that page: {bad[body.url.strip()]}")
    p = ok[0]
    _, its = await items(request)
    want = body.name.strip()
    hit = ([i for i in its if i["name"].lower() == want.lower()] if want
           else [i for i in its if C.matches(p["name"], i["query"], i["must"])])  # fmt: skip
    if len(hit) == 1:
        _, lid, _ = await the_list(request)
        await S.set_description(request, hit[0]["key"], _with_links(hit[0]["description"], [p["url"]]), list_id=lid)
        out = await check_now(request, CheckIn(item=hit[0]["key"]))
        return {**out, "wish": hit[0]["name"], "added": False, "price": p["price"], "shop": p["shop"],
                "text": f"Now tracking {hit[0]['name']} at {p['shop']}: £{p['price']:.2f}."}  # fmt: skip
    out = await add_wish(request, WishIn(name=want or short_name(p["name"]), links=[p["url"]]))
    return {**out, "wish": out["item"]["name"], "added": True, "price": p["price"], "shop": p["shop"],
            "text": f"Added {out['item']['name']} to the wishlist: £{p['price']:.2f} at {p['shop']}."}  # fmt: skip


@router.delete("/items/{key}", status_code=204)
async def remove_wish(request: Request, key: str) -> None:
    """Tick a wish off the KitchenOwl wishlist (its history stays, for if it comes back)."""
    _, lid, _ = await the_list(request)
    if not await S.remove_items(request, [key], list_id=lid):
        raise HTTPException(422, 'say which item, as "ko:<id>"')


@router.get("/{key}/seen")
async def seen(request: Request, key: str) -> dict[str, Any]:
    """Every product that matched this wish, the latest first."""
    _, its = await items(request)
    w = next((i for i in its if i["key"] == key), None)
    if w is None:
        raise HTTPException(404, f"no wish {key} on the wishlist")
    return {"item": w, "seen": await sightings(request.app.state.engine, w)}


@router.post("/check")
async def check_now(request: Request, body: CheckIn | None = None) -> dict[str, Any]:
    """Search Aldi and Lidl and read the shops' prices now, for every wish or one. Takes a few seconds per wish."""
    _, its = await items(request)
    one = body.item if body else None
    todo = [i for i in its if one is None or i["key"] == one]
    if one is not None and not todo:
        raise HTTPException(404, f"no wish {one} on the wishlist")
    async with httpx.AsyncClient(timeout=TIMEOUT) as c:
        out = await check(request.app.state.engine, c, todo, record_last=one is None)
    return {k: v for k, v in out.items() if k != "found"} | await wishes(request)


class _Req:
    """Just enough of a request for the worker to read the settings and KitchenOwl as the API does."""

    def __init__(self, engine: AsyncEngine) -> None:
        self.app = type("A", (), {"state": type("S", (), {"engine": engine})()})()


async def wishlist_check(ctx: dict[str, Any]) -> Any:
    """The worker's check, Wednesday and Saturday evening."""
    from app.jobs import tracked

    async def run() -> Any:
        req: Any = _Req(ctx["engine"])
        try:
            _, its = await items(req)
        except HTTPException as exc:
            return f"skipped: {exc.detail}"
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            out = await check(ctx["engine"], c, its, prices=False)
        log.info(
            "wishlist: %s wishes, %s matches, errors %s",
            out["wishes"],
            out["matched"],
            out["errors"],
        )
        return {k: v for k, v in out.items() if k != "found"}

    return await tracked(ctx["engine"], "wishlist_check", run)


async def wishlist_prices(ctx: dict[str, Any]) -> Any:
    """The worker's daily read of the shops' prices at each wish's links: Aldi and Lidl stay twice a week."""
    from app.jobs import tracked

    async def run() -> Any:
        req: Any = _Req(ctx["engine"])
        try:
            _, its = await items(req)
        except HTTPException as exc:
            return f"skipped: {exc.detail}"
        have = await SX.state(ctx["engine"])
        new = tuple(s for s in SX.SHOPS if not (have.get(s.key) or {}).get("ok_at"))
        if new:
            await SX.refresh(ctx["engine"], shops=new)  # a shop's first list: suggestions from today, not next Sunday
        async with httpx.AsyncClient(timeout=TIMEOUT) as c:
            out = await check(ctx["engine"], c, its, supermarkets=False, record_last=False)
        log.info("wishlist prices: %s wishes, %s found, errors %s", out["wishes"], out["matched"], out["errors"])
        return {k: v for k, v in out.items() if k != "found"}

    return await tracked(ctx["engine"], "wishlist_prices", run)


async def shop_lists(ctx: dict[str, Any]) -> Any:
    """The worker's weekly read of the shops' product sitemaps, for suggestions; a list over a week old is told."""
    from app import notify
    from app.jobs import tracked

    async def run() -> Any:
        out = await SX.refresh(ctx["engine"])
        for k, s in out.items():
            if s.get("error") and (s.get("stale") or not s.get("ok_at")):
                await notify.send(ctx["engine"], "health", f"wishlist:shop_list:{k}:{str(s.get('ok_at'))[:10]}",
                                  f"Wishlist: {s['name']} suggestions are out of date",
                                  f"{s['name']}'s product list could not be refreshed: {s['error']}. "
                                  + (f"Suggestions still use the one from {s['ok_at'][:10]}." if s.get("ok_at")
                                     else "There are no suggestions from it yet."))  # fmt: skip
        log.info("wishlist: shop lists %s", {k: (s.get("products"), s.get("error")) for k, s in out.items()})
        return out

    return await tracked(ctx["engine"], "wishlist_shop_lists", run)


async def probe(query: str) -> None:
    """Print what each retailer sends for a search, raw and as read here."""
    async with httpx.AsyncClient(timeout=TIMEOUT) as c:
        for r in RETAILERS:
            print(f"\n== {C.NAMES[r]}: {query!r}")
            try:
                got = await C.search(c, r, query)
                print(
                    f"{len(got)} products read; {sum(C.matches(p['name'], query) for p in got)} have every word"
                )
                print(json.dumps(got[:6], indent=2, default=str))
                raw = await C.search(c, r, query, raw=True)
                print(f"-- asked for {C.search_words(query)!r}; the first product exactly as sent:")
                first = C.products_in(raw)
                print(json.dumps(first[0] if first else raw, indent=1, default=str)[:3000])
            except C.ShopError as exc:
                print(f"FAILED: {exc}")


def main() -> int:
    asyncio.run(probe(" ".join(sys.argv[1:]) or "kamado bbq"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
