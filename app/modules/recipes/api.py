"""Recipes from scans (module "recipes"; docs/recipes.md): a scanned document marked "This is a recipe" is read by the
model, its amounts converted to grams and its oven temperatures to °C, and kept as a draft with its book and pages to
check and change; Send to KitchenOwl then makes it a KitchenOwl recipe that scales.

    POST   /v1/recipes/from-message/{id}   read this scanned document as a recipe {handwritten, book_id, pages}
    GET    /v1/recipes                     the drafts, the books and the settings
    GET    /v1/recipes/{id}                one draft, converted, with its scan's pages
    PUT    /v1/recipes/{id}                change a draft: the recipe, its book or its pages (converted again)
    POST   /v1/recipes/{id}/again          read the scan again (handwritten or not)
    POST   /v1/recipes/{id}/by-hand        type it in instead of waiting for the model
    POST   /v1/recipes/{id}/send           make it a KitchenOwl recipe (or update the one made before)
    DELETE /v1/recipes/{id}                forget a draft (the scan and any KitchenOwl recipe stay)
    POST   /v1/recipes/books               a book {title, author, publisher, year, isbn, measures: uk|us|metric}
    PUT    /v1/recipes/books/{id}          change a book (its drafts are converted again)
    PUT    /v1/recipes/settings            {measures (for recipes from no book), fan, pills}
"""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.auth import require_token
from app.modules.recipes import read as R
from app.modules.recipes.page import PAGE
from app.pagestyle import themed

router = APIRouter(prefix="/v1/recipes", tags=["recipes"], dependencies=[Depends(require_token)])
page_router = APIRouter()
Measures = Literal["uk", "us", "metric"]


@page_router.get("/recipes", response_class=HTMLResponse, include_in_schema=False)
async def recipes_page(request: Request) -> str:
    """The Recipes page (Home and life): drafts read from scans, to check and send to KitchenOwl. It calls /v1/recipes."""
    return themed(PAGE, "recipes", request)


class FromScan(BaseModel):
    handwritten: bool = Field(False, description="read each page with the vision model (Tesseract reads handwriting badly)")
    book_id: int | None = None
    pages: str = Field("", max_length=40, description="the book's pages, e.g. 42 or 42-43")


@router.post("/from-message/{mid}")
async def from_message(request: Request, mid: int, body: FromScan) -> dict[str, Any]:
    """This scanned document is a recipe: queued to be read (a page can take minutes on a CPU). Marked twice, it is the
    same draft."""
    engine = request.app.state.engine
    async with engine.begin() as conn:
        if not (await conn.execute(text("SELECT 1 FROM inbox_message WHERE id = :i"), {"i": mid})).scalar():
            raise HTTPException(404, "no such document")
        had = (await conn.execute(text("SELECT id, state FROM recipe_draft WHERE message_id = :m AND state <> 'failed' ORDER BY id LIMIT 1"),
                                  {"m": mid})).mappings().first()  # fmt: skip
        if had:  # marked already: the same draft (Read the scan again on the Recipes page reads it afresh)
            return {"id": had["id"], "state": had["state"]}
    ids = await R.drafts_for(engine, mid, body.handwritten, body.book_id, body.pages.strip())
    await _hand(engine, mid, "recipes")
    return {"id": ids[0] if ids else None, "ids": ids, "state": "queued"}


async def _hand(engine: Any, mid: int | None, to: str | None) -> None:
    """The scan is the Recipes page's now (off the Scans tab, its post suggestions set aside, its pages kept), or the
    Scans tab's again when its last draft is forgotten."""
    from app.modules.inbox import pipeline as P

    if mid is None:
        return
    try:
        await P.hand_on(engine, mid, to)
    except LookupError:
        pass


async def _books(engine: Any) -> list[dict[str, Any]]:
    async with engine.connect() as conn:
        rows = (await conn.execute(text("SELECT id, title, author, publisher, year, isbn, measures FROM recipe_book ORDER BY lower(title)"))).mappings()
        return [dict(r) for r in rows]


@router.get("")
async def overview(request: Request) -> dict[str, Any]:
    engine = request.app.state.engine
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT d.id, d.state, d.handwritten, d.message_id, d.book_id, d.pages, d.error, d.kitchenowl_id, d.created_at, d.tries, "
            "d.sent_at, d.recipe->>'title' AS title, b.title AS book FROM recipe_draft d LEFT JOIN recipe_book b ON b.id = d.book_id "
            "ORDER BY d.id DESC LIMIT 200"))).mappings().all()  # fmt: skip
    return {"kitchenowl": await _ko_recipes(engine), "drafts": [{**dict(r), "created_at": r["created_at"].isoformat(), "sent_at": r["sent_at"].isoformat() if r["sent_at"] else None}
                       for r in rows], "books": await _books(engine), "settings": await R.settings(engine)}  # fmt: skip


async def _ko_recipes(engine: Any) -> str | None:
    """Where KitchenOwl shows a recipe (its id goes on the end), when its address and household are known."""
    from app.config import get_settings
    from app.modules.shopping import menu

    base = get_settings().kitchenowl_public_url.rstrip("/")
    if not base:
        return None
    hh = await menu._household(engine)
    return f"{base}/household/{hh}/recipes/details/" if hh else None


async def _draft(engine: Any, did: int) -> dict[str, Any]:
    async with engine.connect() as conn:
        d = (await conn.execute(text("SELECT d.*, m.parts AS scan_parts FROM recipe_draft d LEFT JOIN inbox_message m ON m.id = d.message_id "
                                     "WHERE d.id = :i"), {"i": did})).mappings().first()  # fmt: skip
    if d is None:
        raise HTTPException(404, "no such recipe")
    out = {k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(d).items() if k not in ("scan_parts", "read")}
    began = d["updated_at"]  # when it was queued, or its reading began
    out["seconds"] = int((datetime.now(UTC) - began).total_seconds()) if d["state"] in ("queued", "reading") and began else None
    out["scan"] = [{"n": n, "name": p.get("name"), "pages": int(p.get("pages") or 1)} for n, p in enumerate(d["scan_parts"] or [])]
    return out


@router.get("/{did:int}")
async def one(request: Request, did: int) -> dict[str, Any]:
    return await _draft(request.app.state.engine, did)


class Ingredient(BaseModel):
    group: str = Field("", max_length=80)
    quantity: str = Field("", max_length=30)
    unit: str = Field("", max_length=30)
    name: str = Field(..., min_length=1, max_length=120)
    note: str = Field("", max_length=200)
    optional: bool = False
    grams_estimate: float | None = Field(None, ge=0, le=100_000)
    amount: str = Field("", max_length=60, description="KitchenOwl's amount as you want it (e.g. '7 g'); empty: converted")


class RecipeIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    intro: str = Field("", max_length=4000)
    servings: int | None = Field(None, ge=0, le=1000)
    servings_text: str = Field("", max_length=80)
    prep: int | None = Field(None, ge=0, le=100_000)
    cook: int | None = Field(None, ge=0, le=100_000)
    total: int | None = Field(None, ge=0, le=100_000)
    ingredients: list[Ingredient] = Field(default_factory=list, max_length=80)
    steps: list[str] = Field(default_factory=list, max_length=60)
    notes: str = Field("", max_length=4000)
    says_fan: bool = False
    tags: list[str] = Field(default_factory=list, max_length=10)


class DraftIn(BaseModel):
    recipe: RecipeIn | None = None
    book_id: int | None = Field(None, description="the book it is from (0: none)")
    pages: str | None = Field(None, max_length=40)


async def _reconvert(engine: Any, did: int, recipe: dict[str, Any] | None = None) -> None:
    """A draft converted again by its book's measures and the fan setting (amounts you set yourself are kept)."""
    async with engine.connect() as conn:
        d = (await conn.execute(text("SELECT recipe, book_id FROM recipe_draft WHERE id = :i"), {"i": did})).mappings().first()
    if d is None:
        raise HTTPException(404, "no such recipe")
    r = recipe if recipe is not None else dict(d["recipe"] or {})
    if recipe is None and not r.get("ingredients") and not r.get("steps"):
        return
    r = R.convert_recipe(r, await R._measures(engine, d["book_id"]), (await R.settings(engine))["fan"])
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE recipe_draft SET recipe = CAST(:r AS jsonb), updated_at = now() WHERE id = :i"),
                           {"r": json.dumps(r), "i": did})  # fmt: skip


@router.put("/{did:int}")
async def change(request: Request, did: int, body: DraftIn) -> dict[str, Any]:
    """Change a draft while it is a draft (or after sending, to send it again): converted again on saving."""
    engine = request.app.state.engine
    d = await _draft(engine, did)
    if d["state"] in ("queued", "reading"):
        raise HTTPException(409, "it is still being read")
    async with engine.begin() as conn:
        if body.book_id is not None:
            if body.book_id and not (await conn.execute(text("SELECT 1 FROM recipe_book WHERE id = :i"), {"i": body.book_id})).scalar():
                raise HTTPException(422, "no such book")
            await conn.execute(text("UPDATE recipe_draft SET book_id = :b WHERE id = :i"), {"b": body.book_id or None, "i": did})
        if body.pages is not None:
            await conn.execute(text("UPDATE recipe_draft SET pages = NULLIF(:p, '') WHERE id = :i"), {"p": body.pages.strip(), "i": did})
    recipe = None
    if body.recipe is not None:
        recipe = {**(d["recipe"] or {}), **body.recipe.model_dump()}
        recipe["ingredients"] = [{**i, "amount_set": bool(i["amount"].strip())} for i in recipe["ingredients"]]
        recipe["steps"] = [s.strip() for s in recipe["steps"] if s.strip()]
        if d["state"] == "failed":
            async with engine.begin() as conn:
                await conn.execute(text("UPDATE recipe_draft SET state = 'draft', error = NULL WHERE id = :i"), {"i": did})
    await _reconvert(engine, did, recipe)
    return await _draft(engine, did)


class AgainIn(BaseModel):
    handwritten: bool | None = None


@router.post("/{did:int}/again")
async def again(request: Request, did: int, body: AgainIn) -> dict[str, Any]:
    """Read the scan again (your changes to the recipe are replaced; the book and pages are kept)."""
    engine = request.app.state.engine
    async with engine.begin() as conn:
        n = (await conn.execute(text("UPDATE recipe_draft SET state = 'queued', error = NULL, handwritten = COALESCE(:h, handwritten), "
                                     "tries = 0, updated_at = now() WHERE id = :i AND (message_id IS NOT NULL OR url IS NOT NULL) "
                                     "AND (state NOT IN ('queued', 'reading') OR (state = 'reading' AND updated_at < now() - make_interval(secs => :s)))"),
                                {"h": body.handwritten, "i": did, "s": R.STALE_S})).rowcount  # fmt: skip
    if not n:
        raise HTTPException(409, "it is being read, or its scan is no longer there")
    return {"id": did, "state": "queued"}


@router.post("/{did:int}/by-hand")
async def by_hand(request: Request, did: int) -> dict[str, Any]:
    """Stop waiting for the model: an empty recipe beside the scan, to type in. A reading that finishes later is dropped."""
    async with request.app.state.engine.begin() as conn:
        n = (await conn.execute(text("UPDATE recipe_draft SET state = 'draft', error = NULL, recipe = COALESCE(recipe, '{}'::jsonb), updated_at = now() "
                                     "WHERE id = :i AND state IN ('queued', 'reading', 'failed')"), {"i": did})).rowcount  # fmt: skip
    if not n:
        raise HTTPException(409, "it has been read already")
    return await _draft(request.app.state.engine, did)


@router.delete("/{did:int}")
async def forget(request: Request, did: int) -> dict[str, Any]:
    """Forget a draft; its scan goes back to the Scans tab unless another draft still has it."""
    engine = request.app.state.engine
    async with engine.begin() as conn:
        mid = (await conn.execute(text("DELETE FROM recipe_draft WHERE id = :i RETURNING message_id"), {"i": did})).first()
        if mid is None:
            raise HTTPException(404, "no such recipe")
        others = (await conn.execute(text("SELECT count(*) FROM recipe_draft WHERE message_id = :m"), {"m": mid[0]})).scalar() if mid[0] else 0
    if mid[0] and not others:
        await _hand(engine, mid[0], None)
    return {"deleted": did}


def to_kitchenowl(r: dict[str, Any], book: dict[str, Any] | None, pages: str | None, pills: bool = True, url: str | None = None) -> dict[str, Any]:
    """A KitchenOwl recipe: ingredients with their gram amounts (which KitchenOwl scales), the method as a numbered list
    with ingredients linked, and where it came from."""
    source = ""
    if book:
        source = book["title"] + (f", {book['author']}" if book.get("author") else "") + (f", p. {pages}" if pages else "")
    elif pages:
        source = f"p. {pages}"
    elif url or r.get("source_url"):  # a recipe page: KitchenOwl links its source
        source = str(r.get("source_url") or url)
    method = r.get("method") if pills else r.get("steps")
    if not pills:
        from app.modules.recipes import convert as K

        method = [K.oven(s, fan=bool(r.get("fan")), says_fan=bool(r.get("says_fan"))) for s in r.get("steps") or []]
    parts = [r.get("intro") or "", "\n".join(f"{n}. {s}" for n, s in enumerate(method or [], 1)), r.get("notes") or ""]
    if re.search(r"[^\d\s-]", r.get("servings_text") or ""):  # "Makes 12 scones" says more than the yield; "2" does not
        parts.insert(0, f"*{r['servings_text']}*")
    items: list[dict[str, Any]] = []
    seen: dict[str, dict[str, Any]] = {}
    for i in r.get("ingredients") or []:
        extra = ", ".join(x for x in (i.get("note") or "", (i.get("group") or "").lower()) if x)
        desc = " ".join(x for x in (i.get("amount") or "", extra) if x).strip()
        key = i["name"].strip().lower()
        if key in seen:  # KitchenOwl holds an ingredient once a recipe: the same one twice (for the dough, for the glaze) is one
            had = seen[key]
            g = [x.get("grams") for x in had["_from"] + [i]]
            if all(isinstance(x, int | float) for x in g) and not any(x.get("amount_set") for x in had["_from"] + [i]):
                from app.modules.recipes import convert as K

                had["description"] = K.show(sum(g))
            else:
                had["description"] = " + ".join(x for x in (had["description"], desc) if x)
            had["optional"] = had["optional"] and bool(i.get("optional"))
            had["_from"].append(i)
            continue
        seen[key] = {"name": i["name"].strip(), "description": desc, "optional": bool(i.get("optional")), "_from": [i]}
        items.append(seen[key])
    for it in items:
        it.pop("_from")
    tags = list({t.strip().lower(): t.strip() for t in r.get("tags") or [] if t.strip()}.values())
    total = r.get("total") or ((r.get("prep") or 0) + (r.get("cook") or 0)) or 0
    body: dict[str, Any] = {"name": r.get("title") or "A recipe", "description": "\n\n".join(p for p in parts if p.strip()),
                            "yields": int(r.get("servings") or 0), "time": int(total), "prep_time": int(r.get("prep") or 0),
                            "cook_time": int(r.get("cook") or 0), "items": items, "tags": tags, "visibility": 0}  # fmt: skip
    if source:
        body["source"] = source[:500]
    return body


@router.post("/{did:int}/send")
async def send(request: Request, did: int) -> dict[str, Any]:
    """Make the draft a KitchenOwl recipe (private to your household), or update the one it made before."""
    from app.modules.shopping import shopping as S

    engine = request.app.state.engine
    d = await _draft(engine, did)
    if d["state"] not in ("draft", "sent"):
        raise HTTPException(409, "only a recipe that has been read can be sent")
    st = await S.load_settings(request)
    if not st.get("household_id"):
        raise HTTPException(409, "choose your KitchenOwl household on the Shopping page first")
    book = next((b for b in await _books(engine) if b["id"] == d["book_id"]), None)
    body = to_kitchenowl(d["recipe"] or {}, book, d["pages"], (await R.settings(engine))["pills"], d.get("url"))
    if not body["items"]:
        raise HTTPException(422, "the recipe has no ingredients yet")
    if d["kitchenowl_id"]:
        got = await S.kitchenowl_post(f"/api/recipe/{int(d['kitchenowl_id'])}", body)
    else:
        try:
            got = await S.kitchenowl_post(f"/api/household/{int(st['household_id'])}/recipe", body)
        except HTTPException:
            # KitchenOwl saves the recipe before its ingredients, so a failure can leave it half made: sending again
            # finishes that one rather than making another
            await _adopt(engine, did, int(st["household_id"]), body["name"])
            raise
    kid = (got or {}).get("id") or d["kitchenowl_id"]
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE recipe_draft SET state = 'sent', kitchenowl_id = :k, sent_at = now(), updated_at = now() "
                                "WHERE id = :i"), {"k": kid, "i": did})  # fmt: skip
    return {"sent": True, "kitchenowl_id": kid, "updated": bool(d["kitchenowl_id"])}


async def _adopt(engine: Any, did: int, hid: int, name: str) -> None:
    from app.modules.shopping import shopping as S

    try:
        mine = [r for r in await S.kitchenowl_get(f"/api/household/{hid}/recipe") or [] if isinstance(r, dict) and r.get("name") == name]
    except HTTPException:
        return
    async with engine.connect() as conn:
        taken = set((await conn.execute(text("SELECT kitchenowl_id FROM recipe_draft WHERE kitchenowl_id IS NOT NULL"))).scalars())
    left = [int(r["id"]) for r in mine if isinstance(r.get("id"), int) and r["id"] not in taken]
    if left:
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE recipe_draft SET kitchenowl_id = :k WHERE id = :i"), {"k": max(left), "i": did})


class BookIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    author: str = Field("", max_length=200)
    publisher: str = Field("", max_length=200)
    year: int | None = Field(None, ge=1500, le=2100)
    isbn: str = Field("", max_length=20, pattern=r"^[0-9Xx -]*$")
    measures: Measures = "uk"


@router.post("/books")
async def add_book(request: Request, body: BookIn) -> dict[str, Any]:
    async with request.app.state.engine.begin() as conn:
        bid = (await conn.execute(text("INSERT INTO recipe_book (title, author, publisher, year, isbn, measures) VALUES "
                                       "(:t, NULLIF(:a, ''), NULLIF(:p, ''), :y, NULLIF(:i, ''), :m) RETURNING id"),
                                  {"t": body.title.strip(), "a": body.author.strip(), "p": body.publisher.strip(), "y": body.year,
                                   "i": body.isbn.strip(), "m": body.measures})).scalar()  # fmt: skip
    return {"id": bid, "books": await _books(request.app.state.engine)}


@router.put("/books/{bid}")
async def change_book(request: Request, bid: int, body: BookIn) -> dict[str, Any]:
    """Change a book; its drafts are converted again (a book's measures change their grams)."""
    engine = request.app.state.engine
    async with engine.begin() as conn:
        n = (await conn.execute(text("UPDATE recipe_book SET title = :t, author = NULLIF(:a, ''), publisher = NULLIF(:p, ''), year = :y, "
                                     "isbn = NULLIF(:i, ''), measures = :m WHERE id = :b"),
                                {"t": body.title.strip(), "a": body.author.strip(), "p": body.publisher.strip(), "y": body.year,
                                 "i": body.isbn.strip(), "m": body.measures, "b": bid})).rowcount  # fmt: skip
        ids = (await conn.execute(text("SELECT id FROM recipe_draft WHERE book_id = :b AND state IN ('draft', 'sent')"), {"b": bid})).scalars().all()
    if not n:
        raise HTTPException(404, "no such book")
    for i in ids:
        await _reconvert(engine, i)
    return {"books": await _books(engine), "converted": len(ids)}


class SettingsIn(BaseModel):
    measures: Measures = Field("uk", description="for a recipe from no book (UK unless you say)")
    fan: bool = Field(False, description="take 20 °C off oven temperatures the recipe does not already give for a fan oven")
    pills: bool = Field(True, description="link ingredients in the method, so KitchenOwl shows their scaled amounts there")


@router.put("/settings")
async def put_settings(request: Request, body: SettingsIn) -> dict[str, Any]:
    engine = request.app.state.engine
    async with engine.begin() as conn:
        await conn.execute(text("INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
                                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
                           {"k": R.SETTINGS_KEY, "v": body.model_dump_json()})  # fmt: skip
        ids = (await conn.execute(text("SELECT id FROM recipe_draft WHERE state IN ('draft', 'sent')"))).scalars().all()
    for i in ids:
        await _reconvert(engine, i)
    return {"settings": await R.settings(engine)}


async def recipes_read(ctx: dict[str, Any]) -> Any:
    """The worker's turn: recipes marked on the Scans page read, one a minute (a page can take minutes on a CPU)."""
    from app.jobs import QUIET, tracked

    return await tracked(ctx["engine"], "recipes_read", lambda: R.read_waiting(ctx["engine"], most=1), record_every=QUIET)


async def home_today(engine: Any, who: str | None, start: date, days: int) -> list[dict[str, Any]]:
    """For Home: scanned recipes read and ready to check, and any that could not be read."""
    async with engine.connect() as conn:
        rows = (await conn.execute(text("SELECT id, state, recipe->>'title' AS title FROM recipe_draft WHERE state IN ('draft', 'failed') ORDER BY id DESC LIMIT 20"))).mappings().all()
    if len(rows) == 1:
        r = rows[0]
        return [{"day": None, "what": f"{r['title'] or 'A scanned recipe'}: " + ("check it" if r["state"] == "draft" else "could not be read"), "link": f"/recipes?id={r['id']}"}]
    return [{"day": None, "what": f"{len(rows)} scanned recipes to check", "link": "/recipes"}] if rows else []
