"""Big events and parking.

    GET  /v1/bigevents/near?lat=&lon=&days=3&km=20   fixtures at big venues around a point, your teams' next games, and
                                                      TfL's special-event road warnings (a Here part)
    GET  /v1/bigevents/parking?lat=&lon=&radius_m=600 car parks around a point: type, fee, size, how to pay (RingGo...)
    GET  /v1/bigevents/venues                          the big venues around home (OpenStreetMap)
    POST /v1/bigevents/venues/refresh                  ask OpenStreetMap again now
    GET  /v1/bigevents/feeds, PUT /v1/bigevents/feeds  the fixture calendars read ({name, url, follow})
    POST /v1/bigevents/refresh                         read the fixture calendars now
    GET  /v1/bigevents/fixtures?days=14                what the calendars hold

The job (bigevents_sync, daily at 05:23) reads each calendar and, weekly, the venues around home.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.auth import require_token
from app.config import get_settings
from app.geoquery import haversine_km
from app.jobs import tracked
from app.modules.bigevents import ics, osm

log = logging.getLogger("wa.bigevents")
router = APIRouter(prefix="/v1/bigevents", tags=["bigevents"], dependencies=[Depends(require_token)])
FEEDS_KEY, VENUES_AT_KEY = "bigevents.feeds", "bigevents.venues_at"
VENUE_KM = 25.0  # how far from home the big venues are looked for
FEED_EVERY = timedelta(hours=20)  # once a day (a little under, so the daily run never skips one)
VENUES_EVERY = timedelta(days=7)
PARKING_KEEP_S = 7 * 86400
BUSY_BEFORE, BUSY_AFTER = timedelta(hours=3), timedelta(hours=2)


def _tz() -> ZoneInfo:
    return ZoneInfo(get_settings().local_tz)


async def _setting(conn: Any, key: str) -> Any:
    row = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": key})).first()
    return row[0] if row else None  # jsonb arrives decoded: text is the text itself, not JSON to read again


async def _put_setting(conn: Any, key: str, value: Any) -> None:
    await conn.execute(text("INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
                            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
                       {"k": key, "v": json.dumps(value)})  # fmt: skip


async def home(conn: Any) -> tuple[float, float] | None:
    r = (await conn.execute(text("SELECT lat, lon FROM place WHERE lat IS NOT NULL AND lon IS NOT NULL "
                                 "ORDER BY (kind = 'home') DESC, (id = 'home') DESC, name LIMIT 1"))).first()  # fmt: skip
    return (float(r[0]), float(r[1])) if r else None


# --- venues ----------------------------------------------------------------------------------------------------------
async def all_venues(conn: Any) -> list[dict[str, Any]]:
    rows = (await conn.execute(text("SELECT id, name, names, kind, sport, capacity, lat, lon FROM big_venue ORDER BY name"))).mappings()
    return [dict(r) for r in rows]


async def refresh_venues(engine: Any, client: httpx.AsyncClient | None = None) -> dict[str, Any]:
    async with engine.connect() as conn:
        at = await home(conn)
    if at is None:
        return {"venues": 0, "note": "no home saved yet (Places)"}
    found = osm.venues(await osm.ask(osm.venues_query(at[0], at[1], VENUE_KM), client))
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM big_venue"))
        for v in found:
            await conn.execute(text("INSERT INTO big_venue (id, name, names, kind, sport, capacity, lat, lon, seen_at) "
                                    "VALUES (:id, :name, :names, :kind, :sport, :capacity, :lat, :lon, now())"), v)  # fmt: skip
        await _put_setting(conn, VENUES_AT_KEY, datetime.now(UTC).isoformat())
        await _match_all(conn)
    return {"venues": len(found)}


def _norm(s: str | None) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", str(s or "").lower().replace("&", " and ")).split())


def match_venue(location: str | None, venues: list[dict[str, Any]]) -> str | None:
    """The venue a fixture's place names (the longest of its names found in the place, so "Twickenham Stoop" beats
    "Twickenham"), or None."""
    loc = f" {_norm(location)} "
    if not loc.strip():
        return None
    best: tuple[int, str] | None = None
    for v in venues:
        for n in [v["name"], *(v.get("names") or [])]:
            nn = _norm(n)
            if len(nn) >= 4 and f" {nn} " in loc and (best is None or len(nn) > best[0]):
                best = (len(nn), v["id"])
    return best[1] if best else None


async def _match_all(conn: Any) -> None:
    vs = await all_venues(conn)
    rows = (await conn.execute(text("SELECT feed_id, uid, location FROM fixture"))).all()
    for r in rows:
        await conn.execute(text("UPDATE fixture SET venue_id = :v WHERE feed_id = :f AND uid = :u"),
                           {"v": match_venue(r.location, vs), "f": r.feed_id, "u": r.uid})  # fmt: skip


# --- fixture calendars -----------------------------------------------------------------------------------------------
class Feed(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    url: str = Field(..., min_length=10, max_length=1000)
    follow: bool = Field(False, description="your team: its games are mentioned wherever they are")


def feed_id(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:16]


async def feeds(conn: Any) -> list[dict[str, Any]]:
    return [{**f, "id": feed_id(f["url"])} for f in (await _setting(conn, FEEDS_KEY) or [])]


async def fetch(url: str, client: httpx.AsyncClient | None = None) -> bytes:
    """A calendar, following at most three redirects, each to a public https address."""
    own = client is None
    client = client or httpx.AsyncClient(timeout=30.0, headers={"User-Agent": osm.UA}, follow_redirects=False)
    try:
        u = ics.feed_url(url)
        for _ in range(4):
            r = await client.get(u)
            if r.is_redirect and r.headers.get("location"):
                u = ics.feed_url(str(r.url.join(r.headers["location"])))
                continue
            r.raise_for_status()
            return r.content[: ics.MAX_BYTES]
        raise ValueError("too many redirects")
    finally:
        if own:
            await client.aclose()


async def read_feeds(engine: Any, force: bool = False, client: httpx.AsyncClient | None = None) -> dict[str, Any]:
    async with engine.connect() as conn:
        fs = await feeds(conn)
        state = await _setting(conn, "bigevents.read") or {}
        vs = await all_venues(conn)
    now, out = datetime.now(UTC), {"read": 0, "fixtures": 0, "failed": {}}
    for f in fs:
        last = state.get(f["id"], {}).get("at")
        if not force and last and now - datetime.fromisoformat(last) < FEED_EVERY:
            continue
        try:
            got = ics.events(await fetch(f["url"], client), _tz())
        except (httpx.HTTPError, ValueError) as exc:
            out["failed"][f["name"]] = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
            state[f["id"]] = {"at": now.isoformat(), "error": out["failed"][f["name"]]}
            continue
        keep = [e for e in got if e["end"] >= now - timedelta(days=1)]
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM fixture WHERE feed_id = :f"), {"f": f["id"]})
            for e in keep:
                await conn.execute(text(
                    "INSERT INTO fixture (feed_id, uid, title, starts, ends, all_day, location, url, venue_id, seen_at) "
                    "VALUES (:f, :uid, :title, :s, :e, :ad, :loc, :url, :v, now()) ON CONFLICT (feed_id, uid) DO NOTHING"),
                    {"f": f["id"], "uid": e["uid"], "title": e.get("title") or "(event)", "s": e["start"], "e": e["end"],
                     "ad": bool(e.get("all_day")), "loc": e.get("location"), "url": e.get("url"),
                     "v": match_venue(e.get("location"), vs)})  # fmt: skip
        state[f["id"]] = {"at": now.isoformat(), "fixtures": len(keep)}
        out["read"] += 1
        out["fixtures"] += len(keep)
    async with engine.begin() as conn:
        await _put_setting(conn, "bigevents.read", state)
        await conn.execute(text("DELETE FROM fixture WHERE ends < now() - interval '1 day' OR NOT (feed_id = ANY(:ids))"),
                           {"ids": [f["id"] for f in fs] or [""]})  # fmt: skip
    return out


async def sync(engine: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    async with engine.connect() as conn:
        at = await _setting(conn, VENUES_AT_KEY)
    if not at or datetime.now(UTC) - datetime.fromisoformat(at) >= VENUES_EVERY:
        try:
            out["venues"] = await refresh_venues(engine)
        except osm.OverpassError as exc:
            out["venues_error"] = str(exc)
    out["feeds"] = await read_feeds(engine)
    return out


async def bigevents_sync(ctx: dict[str, Any]) -> Any:
    """Daily: each fixture calendar, and the venues around home weekly."""
    return await tracked(ctx["engine"], "bigevents_sync", lambda: sync(ctx["engine"]))


# --- what is on near a point -----------------------------------------------------------------------------------------
def _when(dt: datetime, all_day: bool, tz: ZoneInfo) -> str:
    d = dt.astimezone(tz)
    return d.strftime("%a %-d %b") + ("" if all_day else d.strftime(" %H:%M"))


def busy_from(start: datetime, all_day: bool, tz: ZoneInfo) -> str | None:
    return None if all_day else (start - BUSY_BEFORE).astimezone(tz).strftime("%H:%M")


async def near_point(engine: Any, lat: float, lon: float, days: int, km: float, special: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    tz, now = _tz(), datetime.now(UTC)
    async with engine.connect() as conn:
        vs = {v["id"]: v for v in await all_venues(conn)}
        follow = {f["id"]: f for f in await feeds(conn) if f.get("follow")}
        rows = (await conn.execute(text("SELECT feed_id, uid, title, starts, ends, all_day, location, url, venue_id FROM fixture "
                                        "WHERE ends >= :now AND starts <= :last ORDER BY starts"),
                                   {"now": now, "last": now + timedelta(days=days)})).mappings().all()  # fmt: skip
    events, seen = [], set()
    for r in rows:
        v = vs.get(r["venue_id"]) if r["venue_id"] else None
        dist = round(haversine_km((lat, lon), (v["lat"], v["lon"])), 1) if v else None
        if not ((v and dist is not None and dist <= km) or r["feed_id"] in follow):
            continue
        key = (_norm(r["title"]), r["starts"])
        if key in seen:  # the same match in two calendars (both clubs')
            continue
        seen.add(key)
        events.append({"title": r["title"], "starts": r["starts"].isoformat(), "when": _when(r["starts"], r["all_day"], tz),
                       "location": r["location"], "venue": v["name"] if v else None, "capacity": v["capacity"] if v else None,
                       "km": dist, "near": bool(v and dist is not None and dist <= km), "yours": r["feed_id"] in follow,
                       "busy_from": busy_from(r["starts"], r["all_day"], tz) if v and dist is not None and dist <= km else None,
                       "url": r["url"]})  # fmt: skip
    special = special or []
    lines = []
    for e in events[:6]:
        where = e["venue"] or e["location"] or ""
        size = f" ({e['capacity']:,})" if e.get("capacity") else ""
        far = f", {e['km']:g} km" if e.get("km") is not None else ""
        busy = f": expect busy roads and trains from about {e['busy_from']}" if e.get("busy_from") and (e.get("capacity") or osm.BIG) >= osm.BIG else ""
        lines.append(f"{e['when']}: {e['title']}" + (f", {where}{size}{far}" if where else "") + busy + ("" if e["near"] else " (away)"))
    for s in special[:3]:
        lines.append(f"TfL: {s.get('location') or s.get('category')}" + (f" ({s['comment'][:140]})" if s.get("comment") else ""))
    return {"text": "\n".join(lines) if lines else f"No big events within {km:g} km in the next {days} days.",
            "blank": not lines, "events": events, "special": special, "venues": len(vs)}


async def tfl_special(request: Request, lat: float, lon: float, km: float) -> list[dict[str, Any]]:
    """TfL's road warnings for special events (matches, concerts, marathons) around the point, if the TfL roads module
    is on; none otherwise."""
    try:
        from app.modules.tflroads.tflroads import at

        got = await at(request, place=None, lat=lat, lon=lon, radius_m=min(20000.0, km * 1000))
    except Exception:  # noqa: BLE001 - the TfL roads module off, or not synced: no warnings, not a failure
        return []
    return [d for d in got.get("disruptions") or [] if "event" in f"{d.get('category')} {d.get('sub_category')}".lower()]


@router.get("/near")
async def get_near(request: Request, lat: float = Query(..., ge=49.5, le=61.0), lon: float = Query(..., ge=-8.7, le=2.0),
                   days: int = Query(3, ge=1, le=60), km: float = Query(20.0, gt=0, le=50)) -> dict[str, Any]:  # fmt: skip
    """Fixtures at the big venues around a point in the next `days`, your teams' games wherever they are, and TfL's
    special-event road warnings, each with when to expect busy roads and trains."""
    special = await tfl_special(request, lat, lon, km)
    return await near_point(request.app.state.engine, lat, lon, days, km, special)


# --- parking ---------------------------------------------------------------------------------------------------------
def parking_line(c: dict[str, Any]) -> str:
    bits = [c["name"] or {"multi-storey": "Multi-storey car park", "underground": "Underground car park",
                          "street_side": "Street parking", "lane": "Street parking"}.get(c.get("type") or "", "Car park")]  # fmt: skip
    bits.append(f"{int(c['km'] * 1000)} m" if c["km"] < 1 else f"{c['km']:g} km")
    if c.get("capacity"):
        bits.append(f"{c['capacity']} spaces")
    if c.get("fee") == "no":
        bits.append("free")
    elif c.get("charge"):
        bits.append(c["charge"])
    elif c.get("fee") == "yes":
        bits.append("pay")
    if c.get("pay_by"):
        bits.append("pay by " + ", ".join(c["pay_by"][:4]) + (f" (location {c['ringgo_code']})" if c.get("ringgo_code") else ""))
    if c.get("max_stay"):
        bits.append(f"max {c['max_stay']}")
    if c.get("customers_only"):
        bits.append("customers only")
    if c.get("park_and_ride"):
        bits.append("park and ride")
    return ", ".join(bits)


async def parking_near(redis: Any, lat: float, lon: float, radius_m: int, client: httpx.AsyncClient | None = None) -> list[dict[str, Any]]:
    key = osm.cache_key("parking", lat, lon, radius_m)
    with contextlib.suppress(Exception):
        hit = await redis.get(key) if redis is not None else None
        if hit:
            return list(json.loads(hit))
    got = osm.car_parks(await osm.ask(osm.parking_query(lat, lon, radius_m), client), (lat, lon))
    with contextlib.suppress(Exception):
        if redis is not None:
            await redis.set(key, json.dumps(got), ex=PARKING_KEEP_S)
    return got


@router.get("/parking")
async def get_parking(request: Request, lat: float = Query(..., ge=49.5, le=61.0), lon: float = Query(..., ge=-8.7, le=2.0),
                      radius_m: int = Query(600, ge=100, le=3000), limit: int = Query(6, ge=1, le=30)) -> dict[str, Any]:  # fmt: skip
    """Car parks around a point from OpenStreetMap, nearest first: type, spaces, fee, how to pay (RingGo and its
    location code where mapped), longest stay, customers only. Kept a week per spot."""
    try:
        got = await parking_near(getattr(request.app.state, "redis", None), lat, lon, radius_m)
    except osm.OverpassError as exc:
        raise HTTPException(503, str(exc)) from exc
    shown = got[:limit]
    return {"text": "\n".join(parking_line(c) for c in shown) if shown else f"No car parks mapped within {radius_m} m.",
            "blank": not shown, "car_parks": shown, "total": len(got), "attribution": "© OpenStreetMap contributors"}


# --- venues and feeds ------------------------------------------------------------------------------------------------
@router.get("/venues")
async def get_venues(request: Request) -> dict[str, Any]:
    """The big venues around home (OpenStreetMap), nearest first, and when they were last checked."""
    async with request.app.state.engine.connect() as conn:
        vs, at, h = await all_venues(conn), await _setting(conn, VENUES_AT_KEY), await home(conn)
    for v in vs:
        v["km"] = round(haversine_km(h, (v["lat"], v["lon"])), 1) if h else None
    return {"venues": sorted(vs, key=lambda v: (v["km"] is None, v["km"])), "checked_at": at, "within_km": VENUE_KM,
            "attribution": "© OpenStreetMap contributors"}  # fmt: skip


@router.post("/venues/refresh")
async def post_venues_refresh(request: Request) -> dict[str, Any]:
    """Ask OpenStreetMap for the big venues around home now."""
    try:
        return await refresh_venues(request.app.state.engine)
    except osm.OverpassError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.get("/feeds")
async def get_feeds(request: Request) -> dict[str, Any]:
    """The fixture calendars, each with when it was last read and how many fixtures it holds."""
    async with request.app.state.engine.connect() as conn:
        fs, state = await feeds(conn), await _setting(conn, "bigevents.read") or {}
    return {"feeds": [{**f, **{k: v for k, v in state.get(f["id"], {}).items()}} for f in fs]}


@router.put("/feeds")
async def put_feeds(request: Request, body: list[Feed]) -> dict[str, Any]:
    """The fixture calendars to read: a club's or venue's published calendar (its webcal:// or https:// address).
    `follow` marks your own teams."""
    clean = []
    for f in body[:50]:
        try:
            clean.append({"name": f.name.strip(), "url": ics.feed_url(f.url), "follow": f.follow})
        except ValueError as exc:
            raise HTTPException(422, f"{f.name}: {exc}") from exc
    async with request.app.state.engine.begin() as conn:
        await _put_setting(conn, FEEDS_KEY, clean)
    return {"feeds": [{**f, "id": feed_id(f["url"])} for f in clean]}


@router.post("/refresh")
async def post_refresh(request: Request) -> dict[str, Any]:
    """Read every fixture calendar now."""
    return await read_feeds(request.app.state.engine, force=True)


@router.get("/fixtures")
async def get_fixtures(request: Request, days: int = Query(14, ge=1, le=120)) -> dict[str, Any]:
    """What the fixture calendars hold for the next `days`, with the venue each is at."""
    tz, now = _tz(), datetime.now(UTC)
    async with request.app.state.engine.connect() as conn:
        names = {f["id"]: f["name"] for f in await feeds(conn)}
        vs = {v["id"]: v for v in await all_venues(conn)}
        rows = (await conn.execute(text("SELECT * FROM fixture WHERE ends >= :n AND starts <= :l ORDER BY starts"),
                                   {"n": now, "l": now + timedelta(days=days)})).mappings().all()  # fmt: skip
    return {"fixtures": [{"title": r["title"], "when": _when(r["starts"], r["all_day"], tz), "starts": r["starts"].isoformat(),
                          "location": r["location"], "venue": (vs.get(r["venue_id"]) or {}).get("name"),
                          "calendar": names.get(r["feed_id"]), "url": r["url"]} for r in rows]}  # fmt: skip
