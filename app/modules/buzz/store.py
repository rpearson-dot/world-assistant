"""The SQL for the buzz module: counts per area and 15-minute slot, and the flags. Everything takes an open connection."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import text

from app.modules.buzz.spike import HISTORY_DAYS


async def ensure_area(conn: Any, key: str, name: str, lat: float, lon: float) -> None:
    """Start watching an area, or keep watching it for another week."""
    await conn.execute(
        text("INSERT INTO buzz_area (key, name, lat, lon) VALUES (:k, :n, :la, :lo) "
             "ON CONFLICT (key) DO UPDATE SET name = EXCLUDED.name, watched_until = now() + interval '7 days'"),
        {"k": key, "n": name, "la": lat, "lo": lon})  # fmt: skip


async def watched(conn: Any, limit: int) -> list[dict[str, Any]]:
    rows = await conn.execute(text("SELECT key, name, lat, lon, polled_at FROM buzz_area WHERE watched_until > now() "
                                   "ORDER BY polled_at NULLS FIRST LIMIT :n"), {"n": limit})  # fmt: skip
    return [dict(r._mapping) for r in rows]


async def area(conn: Any, key: str) -> dict[str, Any] | None:
    r = (await conn.execute(text("SELECT key, name, lat, lon, polled_at, problem FROM buzz_area WHERE key = :k"), {"k": key})).first()
    return dict(r._mapping) if r else None


async def mark_polled(conn: Any, key: str, problem: str | None) -> None:
    await conn.execute(text("UPDATE buzz_area SET polled_at = now(), problem = :p WHERE key = :k"), {"k": key, "p": problem})


async def save_slots(conn: Any, key: str, slots: dict[datetime, dict[str, int]]) -> None:
    """GREATEST, not a sum: the same window is read again at the next poll, and a count only ever grows as posts arrive."""
    for slot, c in slots.items():
        await conn.execute(
            text("INSERT INTO buzz_slot (area_key, slot, n, incident, positive, negative) VALUES (:k, :s, :n, :i, :p, :g) "
                 "ON CONFLICT (area_key, slot) DO UPDATE SET n = GREATEST(buzz_slot.n, EXCLUDED.n), "
                 "incident = GREATEST(buzz_slot.incident, EXCLUDED.incident), positive = GREATEST(buzz_slot.positive, EXCLUDED.positive), "
                 "negative = GREATEST(buzz_slot.negative, EXCLUDED.negative)"),
            {"k": key, "s": slot, "n": c["n"], "i": c["incident"], "p": c["positive"], "g": c["negative"]})  # fmt: skip


async def slots(conn: Any, key: str, now: datetime, days: int = HISTORY_DAYS) -> dict[datetime, dict[str, int]]:
    rows = await conn.execute(
        text("SELECT slot, n, incident, positive, negative FROM buzz_slot WHERE area_key = :k AND slot > :t ORDER BY slot"),
        {"k": key, "t": now - timedelta(days=days)})  # fmt: skip
    return {r.slot: {"n": r.n, "incident": r.incident, "positive": r.positive, "negative": r.negative} for r in rows}


async def recent_flag(conn: Any, key: str, hours: float) -> dict[str, Any] | None:
    r = (await conn.execute(text("SELECT id, seen_at, recent, usual, terms, links FROM buzz_flag WHERE area_key = :k "
                                 "AND seen_at > now() - make_interval(hours => :h) ORDER BY seen_at DESC LIMIT 1"),
                            {"k": key, "h": hours})).first()  # fmt: skip
    return _flag(r) if r else None


async def add_flag(conn: Any, fid: str, key: str, recent: int, usual: float, terms: list[str], links: list[str]) -> None:
    await conn.execute(
        text("INSERT INTO buzz_flag (id, area_key, recent, usual, terms, links) VALUES (:i, :k, :r, :u, CAST(:t AS jsonb), CAST(:l AS jsonb)) "
             "ON CONFLICT (id) DO NOTHING"),
        {"i": fid, "k": key, "r": recent, "u": usual, "t": json.dumps(terms), "l": json.dumps(links)})  # fmt: skip


async def flags(conn: Any, days: int, limit: int = 100) -> list[dict[str, Any]]:
    rows = await conn.execute(
        text("SELECT f.id, f.seen_at, f.recent, f.usual, f.terms, f.links, a.name AS area FROM buzz_flag f JOIN buzz_area a ON a.key = f.area_key "
             "WHERE f.seen_at > now() - make_interval(days => :d) ORDER BY f.seen_at DESC LIMIT :n"), {"d": days, "n": limit})  # fmt: skip
    return [{**_flag(r), "area": r.area} for r in rows]


async def tidy(conn: Any) -> None:
    """Old slots, old flags (their links go with them) and areas nobody has asked about for a week."""
    await conn.execute(text("DELETE FROM buzz_slot WHERE slot < now() - make_interval(days => :d)"), {"d": HISTORY_DAYS + 1})
    await conn.execute(text("DELETE FROM buzz_flag WHERE seen_at < now() - interval '14 days'"))
    await conn.execute(text("DELETE FROM buzz_area WHERE watched_until < now() - interval '7 days'"))


def _flag(r: Any) -> dict[str, Any]:
    j = lambda v: json.loads(v) if isinstance(v, str) else (v or [])
    return {"id": r.id, "seen_at": r.seen_at, "recent": r.recent, "usual": float(r.usual), "terms": j(r.terms), "links": j(r.links)}
