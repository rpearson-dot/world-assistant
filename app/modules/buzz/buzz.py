"""Buzz: what Bluesky is saying about an area, as a rough count. Read-only: it reads public posts and keeps counts.

    GET  /v1/buzz/here?lat=&lon=     (or area=NAME) the area's chatter now: unusual or not, and how the posts read
    GET  /v1/buzz/check?q=NAME       the same for a place you name (London Bridge, a station, a venue): is something going on there
    POST /v1/buzz/trip               watch a place until you arrive; an alert is sent if it turns unusual (see /trips, DELETE /trip/KEY)
    GET  /v1/buzz/flags?days=7       the times an area's incident chatter was unusual, with a few links to check by eye
    GET  /v1/buzz/alerts?days=14     every alert it would send, and whether it was sent (the log to judge them by)
    PUT  /v1/buzz/area/KEY           switch alerts on or off for an area (off until you switch them on)
    GET  /v1/buzz/status             whether Bluesky is set up, and which areas are watched
    POST /v1/buzz/refresh            read the watched areas now (the worker does it every 15 minutes)

Shadow-first: nothing acts on a flag. It is shown on Here, offered to the assistant, and kept so its hits and misses can be
judged. No post text and no author is kept; see docs/buzz.md.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.auth import require_token
from app.config import get_settings
from app.feeds import Pause
from app.modules.buzz import service as V
from app.modules.buzz import store as S
from app.modules.buzz import trust
from app.ratelimit import SlidingWindowLimiter

log = logging.getLogger("wa.buzz")
router = APIRouter(prefix="/v1/buzz", tags=["buzz"], dependencies=[Depends(require_token)])
FRESH_MIN = 10  # an area read less than this long ago is not read again for a request


@asynccontextmanager
async def open_bluesky(redis: Any, settings: Any = None) -> Any:
    from app.modules.buzz.sources.bluesky.client import LIMIT, WINDOW_S, Bluesky

    s = settings or get_settings()
    lim = SlidingWindowLimiter(redis, "buzz-bluesky", LIMIT, WINDOW_S) if redis is not None else None
    async with Bluesky(s.bluesky_handle, s.bluesky_app_password, redis=redis, limiter=lim) as b:
        yield b


async def area_for(request: Request, lat: float | None, lon: float | None, area: str | None) -> dict[str, Any]:
    """The area to read: the one named, else the council area the point is in. 422 when neither can be found."""
    engine = request.app.state.engine
    name = V.clean_name(area) if (area or "").strip() else None
    if name is None and lat is not None and lon is not None:
        name = await V.find_area(engine, lat, lon)
    if not name:
        raise HTTPException(422, "Could not tell which area that is: give area=NAME, or load Boundary-Line (the boundary module).")
    la, lo = (lat, lon) if lat is not None and lon is not None else (0.0, 0.0)
    return {"key": V.key_of(name), "name": name, "lat": la, "lon": lo}


@asynccontextmanager
async def open_news(redis: Any, settings: Any = None) -> Any:
    from app.modules.buzz.sources.news.client import News

    s = settings or get_settings()
    gl = SlidingWindowLimiter(redis, "gdelt", 1, 8.0) if redis is not None else None  # one budget with the enrich module's press check
    cool = Pause("gdelt", "GDELT said we ask too often (HTTP 429)")
    ul = SlidingWindowLimiter(redis, "buzz-guardian", 40, 60.0) if redis is not None else None
    async with News(s.guardian_api_key, gdelt_limiter=gl, guardian_limiter=ul, gdelt_cooldown=cool) as n:
        yield n


OFFICIAL = {"bus_disruptions", "roads", "floods", "power"}  # Here's parts that report something happening now


async def official_signals(request: Request, lat: float, lon: float) -> list[dict[str, str]]:
    """What the transport, roads, flood and power sources already on Here say about the point: only the parts with something to report."""
    try:
        from app.modules.here import here as H
    except ImportError:  # Here is switched off or not installed: no official view
        return []
    try:
        out = await H.gather(request, lat, lon, want=OFFICIAL, deadline=8.0)
    except Exception:
        log.info("official signals unavailable", exc_info=True)
        return []
    return [{"part": p["part"], "title": p["title"], "text": p["text"]} for p in out.get("parts", []) if p.get("ok") and not p.get("blank")]


async def here_answer(request: Request, lat: float | None, lon: float | None, area: str | None, poll: bool = True) -> dict[str, Any]:
    """The answer for a point or an area, reading Bluesky first if the area has not been read in the last few minutes."""
    engine = request.app.state.engine
    a = await area_for(request, lat, lon, area)
    async with engine.begin() as conn:
        await S.ensure_area(conn, a["key"], a["name"], a["lat"], a["lon"])
        kept = await S.area(conn, a["key"])
    stale = not kept or not kept["polled_at"] or kept["polled_at"] < datetime.now(UTC) - timedelta(minutes=FRESH_MIN)
    if poll and stale:
        async with open_bluesky(request.app.state.redis) as b, open_news(request.app.state.redis) as n:
            await V.poll_area(engine, b, kept or a, news=n, backfill_pages=get_settings().buzz_backfill_pages)
    d = await V.read(engine, a["key"])
    d["official"] = []
    if d["verdict"]["level"] == "unusual":
        f = d["flag"] or {}
        sig = f.get("signals") or {}
        if lat is not None and lon is not None:
            d["official"] = await official_signals(request, lat, lon)
        d["confidence"] = trust.flag_confidence(
            accounts=int(sig.get("accounts") or d["verdict"]["recent"]), history_hours=float(d["verdict"]["hours_of_history"]), learning=bool(d["verdict"]["learning"]),
            name=a["name"], repeated_share=float(sig.get("repeated_share") or 0), label=(sig.get("label") or {}).get("level"), news=sig.get("news"),
            official=len(d["official"]))  # fmt: skip
    quiet = d["verdict"]["level"] != "unusual" and not d["posts_24h"]
    return {"area": a["name"], "key": a["key"], "text": V.words(a["name"], d), "blank": quiet, "sections": V.sections(a["name"], d),
            "unusual": d["verdict"]["level"] == "unusual", "confidence": d.get("confidence") or (d["flag"] or {}).get("confidence"),
            "verdict": d["verdict"], "mood": d["mood"], "posts_24h": d["posts_24h"], "official": d["official"],
            "signals": (d["flag"] or {}).get("signals"), "alerts_on": bool((d["area"] or {}).get("notify")),
            "history": "ready" if (d["area"] or {}).get("backfilled_at") else "reading",
            "problem": (d["area"] or {}).get("problem"), "honest": V.HONEST}  # fmt: skip


async def resolve(request: Request, q: str) -> dict[str, Any]:
    """A place named in words (London Bridge, a station, a venue) as a point and the council area it is in."""
    from app.geo import search_places

    hits = await search_places(q.strip(), limit=3)
    if not hits:
        raise HTTPException(404, f"Could not find a place called {q!r}")
    h = hits[0]
    return {"label": h.label, "lat": h.lat, "lon": h.lon}


@router.get("/here")
async def get_here(request: Request, lat: float | None = Query(None, ge=-90, le=90), lon: float | None = Query(None, ge=-180, le=180),
                   area: str | None = Query(None, max_length=80)) -> dict[str, Any]:  # fmt: skip
    return await here_answer(request, lat, lon, area)


@router.get("/check")
async def get_check(request: Request, q: str = Query(..., min_length=2, max_length=120)) -> dict[str, Any]:
    """Is something going on at a place you name? Reads the place's council area now, so the answer is current."""
    where = await resolve(request, q)
    return {**await here_answer(request, where["lat"], where["lon"], None), "place": where["label"]}


class TripIn(BaseModel):
    q: str | None = Field(None, max_length=120, description="where you are going, in words")
    area: str | None = Field(None, max_length=80)
    lat: float | None = Field(None, ge=-90, le=90)
    lon: float | None = Field(None, ge=-180, le=180)
    minutes: int | None = Field(None, ge=1, le=24 * 60, description="how long until you get there")
    arrive_at: datetime | None = None


@router.post("/trip")
async def post_trip(request: Request, body: TripIn) -> dict[str, Any]:
    """Watch a place until you arrive: if it turns unusual before then, an alert is sent (at medium confidence or better), whether or
    not alerts are on for that area. Answers with the place's picture now."""
    lat, lon, label = body.lat, body.lon, None
    if body.q and lat is None:
        where = await resolve(request, body.q)
        lat, lon, label = where["lat"], where["lon"], where["label"]
    arrive = body.arrive_at or (datetime.now(UTC) + timedelta(minutes=body.minutes or 120))
    if arrive <= datetime.now(UTC):
        raise HTTPException(422, "The arrival time is in the past")
    out = await here_answer(request, lat, lon, body.area)
    async with request.app.state.engine.begin() as conn:
        await S.set_trip(conn, out["key"], arrive)
    return {**out, "place": label, "watching_until": arrive.isoformat(timespec="seconds")}


@router.get("/trips")
async def get_trips(request: Request) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        rows = await S.trips(conn)
    return {"trips": [{"key": r["key"], "area": r["name"], "arrive_by": r["arrive_by"].isoformat(timespec="seconds")} for r in rows]}


@router.delete("/trip/{key}")
async def delete_trip(request: Request, key: str) -> dict[str, Any]:
    async with request.app.state.engine.begin() as conn:
        await S.set_trip(conn, key, None)
    return {"key": key, "watching": False}


class AreaIn(BaseModel):
    notify: bool


@router.put("/area/{key}")
async def put_area(request: Request, key: str, body: AreaIn) -> dict[str, Any]:
    async with request.app.state.engine.begin() as conn:
        if not await S.set_notify(conn, key, body.notify):
            raise HTTPException(404, "That area is not watched")
    return {"key": key, "notify": body.notify}


@router.get("/alerts")
async def get_alerts(request: Request, days: int = Query(14, ge=1, le=30)) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        rows = await S.alerts(conn, days)
    return {"days": days, "alerts": rows, "honest": V.HONEST}


@router.get("/flags")
async def get_flags(request: Request, days: int = Query(7, ge=1, le=14)) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        rows = await S.flags(conn, days)
    return {"days": days, "flags": [{**r, "seen_at": r["seen_at"].isoformat(timespec="seconds")} for r in rows], "honest": V.HONEST}


@router.get("/status")
async def get_status(request: Request) -> dict[str, Any]:
    s = get_settings()
    async with request.app.state.engine.connect() as conn:
        areas = await S.watched(conn, 100)
    return {"signed_in": bool(s.bluesky_handle and s.bluesky_app_password),
            "areas": [{"key": a["key"], "name": a["name"], "polled_at": a["polled_at"].isoformat(timespec="seconds") if a["polled_at"] else None,
                       "history": "ready" if a["backfilled_at"] else "reading", "alerts_on": a["notify"]} for a in areas]}  # fmt: skip


@router.post("/refresh")
async def post_refresh(request: Request) -> dict[str, Any]:
    from app.modules.buzz.jobs import refresh

    async with open_bluesky(request.app.state.redis) as b, open_news(request.app.state.redis) as n:
        return await refresh(request.app.state.engine, b, limit=get_settings().buzz_area_limit, news=n, backfill_pages=get_settings().buzz_backfill_pages)
