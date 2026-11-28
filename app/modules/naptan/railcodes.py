"""National Rail stations by name, from the stored list of their three-letter codes (see sources/railcodes)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.nearest import norm, rank


async def find(engine: AsyncEngine, query: str, ref: tuple[float, float] | None = None, limit: int = 8) -> list[dict[str, Any]]:
    """Candidate stations for a name, best first. Reads `rail_station`; empty if it has not been loaded yet."""
    q = norm(query)
    if len(q) < 2:
        return []
    like = "%" + "%".join(q.split()) + "%"
    async with engine.connect() as conn:
        rows = (await conn.execute(
            text("SELECT crs, name, lat, lon FROM rail_station WHERE lower(name) LIKE :q LIMIT 200"), {"q": like}
        )).mappings().all()  # fmt: skip
    return rank([dict(r) for r in rows], query, ref)[:limit]


async def loaded(engine: AsyncEngine) -> bool:
    async with engine.connect() as conn:
        return bool((await conn.execute(text("SELECT count(*) FROM rail_station"))).scalar())
