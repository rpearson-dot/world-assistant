"""What is kept of The Gazette: company and place notices, and when each search was last asked (so a question asked
again within a week is answered from here, not The Gazette)."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text

KEEP_DAYS = 400  # a notice is history after this
FRESH = timedelta(days=7)  # a search answered within this is not asked again


async def keep(conn: Any, notices: list[dict[str, Any]], org: str | None = None) -> int:
    for n in notices:
        await conn.execute(text(
            "INSERT INTO gazette_notice (id, code, category, title, published, excerpt, url, kind, lat, lon, org) "
            "VALUES (:id, :code, :category, :title, CAST(:published AS timestamp), :excerpt, :url, :kind, :lat, :lon, :org) "
            "ON CONFLICT (id) DO UPDATE SET org = COALESCE(EXCLUDED.org, gazette_notice.org), kept_at = now()"),
            {**{k: n.get(k) for k in ("id", "code", "category", "title", "published", "excerpt", "url", "kind", "lat", "lon")},
             "org": org})  # fmt: skip
    return len(notices)


async def asked(conn: Any, key: str) -> datetime | None:
    return (await conn.execute(text("SELECT asked_at FROM gazette_search WHERE key = :k"), {"k": key})).scalar()


async def mark(conn: Any, key: str, found: int) -> None:
    await conn.execute(text(
        "INSERT INTO gazette_search (key, asked_at, found) VALUES (:k, now(), :n) "
        "ON CONFLICT (key) DO UPDATE SET asked_at = now(), found = EXCLUDED.found"), {"k": key, "n": found})  # fmt: skip


def fresh(at: datetime | None, now: datetime | None = None) -> bool:
    return at is not None and (now or datetime.now(UTC)) - at < FRESH


async def near(conn: Any, lat: float, lon: float, km: float = 1.6, days: int = 90, limit: int = 20) -> list[dict[str, Any]]:
    """Notices placed within km of a point in the last days, newest first (a box, then the distance)."""
    dlat = km / 111.32
    dlon = km / (111.32 * max(0.1, math.cos(math.radians(lat))))
    rows = (await conn.execute(text(
        "SELECT id, code, category, title, published, excerpt, url, kind, lat, lon FROM gazette_notice "
        "WHERE lat BETWEEN :a AND :b AND lon BETWEEN :c AND :d AND published >= now() - make_interval(days => :days) "
        "ORDER BY published DESC LIMIT :n"),
        {"a": lat - dlat, "b": lat + dlat, "c": lon - dlon, "d": lon + dlon, "days": days, "n": limit * 3})).mappings().all()  # fmt: skip
    out = []
    for r in rows:
        km_away = math.hypot((r["lat"] - lat) * 111.32, (r["lon"] - lon) * 111.32 * math.cos(math.radians(lat)))
        if km_away <= km:
            out.append({**dict(r), "km": round(km_away, 2)})
    return out[:limit]


async def about_org(conn: Any, org: str, days: int = 730, limit: int = 20) -> list[dict[str, Any]]:
    rows = (await conn.execute(text(
        "SELECT id, code, category, title, published, excerpt, url, kind FROM gazette_notice WHERE org = :o "
        "AND published >= now() - make_interval(days => :days) ORDER BY published DESC LIMIT :n"),
        {"o": org, "days": days, "n": limit})).mappings().all()  # fmt: skip
    return [dict(r) for r in rows]


async def trim(conn: Any) -> int:
    r = await conn.execute(text("DELETE FROM gazette_notice WHERE published < now() - make_interval(days => :d)"), {"d": KEEP_DAYS})
    await conn.execute(text("DELETE FROM gazette_search WHERE asked_at < now() - interval '60 days'"))
    return int(r.rowcount or 0)
