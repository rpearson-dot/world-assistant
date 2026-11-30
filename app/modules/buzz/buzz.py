"""Buzz: what Bluesky is saying about an area, as a rough count. Read-only: it reads public posts and keeps counts.

    GET  /v1/buzz/here?lat=&lon=     (or area=NAME) the area's chatter now: unusual or not, and how the posts read
    GET  /v1/buzz/flags?days=7       the times an area's incident chatter was unusual, with a few links to check by eye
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

from app.auth import require_token
from app.config import get_settings
from app.modules.buzz import service as V
from app.modules.buzz import store as S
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


async def here_answer(request: Request, lat: float | None, lon: float | None, area: str | None, poll: bool = True) -> dict[str, Any]:
    """The answer for a point or an area, reading Bluesky first if the area has not been read in the last few minutes."""
    engine = request.app.state.engine
    a = await area_for(request, lat, lon, area)
    async with engine.begin() as conn:
        await S.ensure_area(conn, a["key"], a["name"], a["lat"], a["lon"])
        kept = await S.area(conn, a["key"])
    stale = not kept or not kept["polled_at"] or kept["polled_at"] < datetime.now(UTC) - timedelta(minutes=FRESH_MIN)
    if poll and stale:
        async with open_bluesky(request.app.state.redis) as b:
            await V.poll_area(engine, b, a)
    d = await V.read(engine, a["key"])
    quiet = d["verdict"]["level"] != "unusual" and not d["posts_24h"]
    return {"area": a["name"], "text": V.words(a["name"], d), "blank": quiet, "sections": V.sections(a["name"], d),
            "unusual": d["verdict"]["level"] == "unusual", "verdict": d["verdict"], "mood": d["mood"], "posts_24h": d["posts_24h"],
            "problem": (d["area"] or {}).get("problem"), "honest": V.HONEST}  # fmt: skip


@router.get("/here")
async def get_here(request: Request, lat: float | None = Query(None, ge=-90, le=90), lon: float | None = Query(None, ge=-180, le=180),
                   area: str | None = Query(None, max_length=80)) -> dict[str, Any]:  # fmt: skip
    return await here_answer(request, lat, lon, area)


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
            "areas": [{"name": a["name"], "polled_at": a["polled_at"].isoformat(timespec="seconds") if a["polled_at"] else None} for a in areas]}  # fmt: skip


@router.post("/refresh")
async def post_refresh(request: Request) -> dict[str, Any]:
    from app.modules.buzz.jobs import refresh

    async with open_bluesky(request.app.state.redis) as b:
        return await refresh(request.app.state.engine, b, limit=get_settings().buzz_area_limit)
