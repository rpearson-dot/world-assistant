"""The worker job: every 15 minutes, read each watched area on Bluesky and keep the counts.

Areas are watched when someone asks about them (Here, the assistant) and, so the history is there before the first ask,
the council areas of your saved places. One search per area, so a dozen areas is a dozen requests a quarter-hour.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.config import get_settings
from app.modules.buzz import service as V
from app.modules.buzz import store as S

log = logging.getLogger("wa.buzz")


async def _watch_saved_places(engine: Any) -> int:
    try:
        async with engine.connect() as conn:
            places = [dict(r._mapping) for r in await conn.execute(text("SELECT lat, lon FROM place WHERE lat IS NOT NULL LIMIT 8"))]
    except DBAPIError:
        return 0
    n = 0
    for p in places:
        name = await V.find_area(engine, p["lat"], p["lon"])
        if name:
            async with engine.begin() as conn:
                await S.ensure_area(conn, V.key_of(name), name, p["lat"], p["lon"])
            n += 1
    return n


async def refresh(engine: Any, bsky: Any, limit: int = 12, news: Any = None, backfill_pages: int = 6) -> dict[str, Any]:
    n_saved = await _watch_saved_places(engine)
    async with engine.begin() as conn:
        await S.tidy(conn)
    async with engine.connect() as conn:
        areas = await S.watched(conn, limit)
    done, flagged, problems = 0, [], []
    for a in areas:
        r = await V.poll_area(engine, bsky, a, news=news, backfill_pages=backfill_pages)
        if r.get("problem"):
            problems.append(r["problem"])
            if "needs a login" in r["problem"] or "refused the handle" in r["problem"]:
                break  # the same answer for every area
            continue
        done += 1
        if r.get("flagged"):
            flagged.append({"area": r["area"], **r["flagged"]})
    return {"watching": len(areas), "saved_places_areas": n_saved, "read": done, "flagged": flagged, "problems": problems[:5]}


async def buzz_poll(ctx: dict[str, Any]) -> Any:
    """arq job."""
    from app.jobs import tracked
    from app.modules.buzz.buzz import open_bluesky, open_news

    async def run() -> Any:
        s = get_settings()
        if not (s.bluesky_handle and s.bluesky_app_password):
            return {"skipped": "no Bluesky login set"}
        async with open_bluesky(ctx.get("redis"), s) as b, open_news(ctx.get("redis"), s) as n:
            return await refresh(ctx["engine"], b, limit=s.buzz_area_limit, news=n, backfill_pages=s.buzz_backfill_pages)

    return await tracked(ctx["engine"], "buzz_poll", run)
