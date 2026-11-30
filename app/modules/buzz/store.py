"""The SQL for the buzz module: counts per area and 15-minute slot, and the flags. Everything takes an open connection."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import text

from app.modules.buzz.spike import KEEP_DAYS


async def ensure_area(conn: Any, key: str, name: str, lat: float, lon: float) -> None:
    """Start watching an area, or keep watching it for another week."""
    await conn.execute(
        text("INSERT INTO buzz_area (key, name, lat, lon) VALUES (:k, :n, :la, :lo) "
             "ON CONFLICT (key) DO UPDATE SET name = EXCLUDED.name, watched_until = now() + interval '7 days'"),
        {"k": key, "n": name, "la": lat, "lo": lon})  # fmt: skip


async def watched(conn: Any, limit: int) -> list[dict[str, Any]]:
    rows = await conn.execute(text("SELECT key, name, lat, lon, polled_at, backfill_goal, backfill_until, backfilled_at, ready_sent, notify, arrive_by FROM buzz_area "
                                   "WHERE watched_until > now() OR arrive_by > now() ORDER BY polled_at NULLS FIRST LIMIT :n"), {"n": limit})  # fmt: skip
    return [dict(r._mapping) for r in rows]


async def area(conn: Any, key: str) -> dict[str, Any] | None:
    r = (await conn.execute(text("SELECT key, name, lat, lon, polled_at, problem, backfill_goal, backfill_until, backfilled_at, ready_sent, notify, arrive_by FROM buzz_area WHERE key = :k"), {"k": key})).first()
    return dict(r._mapping) if r else None


async def mark_polled(conn: Any, key: str, problem: str | None) -> None:
    await conn.execute(text("UPDATE buzz_area SET polled_at = now(), problem = :p WHERE key = :k"), {"k": key, "p": problem})


async def save_slots(conn: Any, key: str, slots: dict[datetime, dict[str, int]]) -> None:
    """GREATEST, not a sum: the same window is read again at the next poll, and a count only ever grows as posts arrive."""
    for slot, c in slots.items():
        await conn.execute(
            text("INSERT INTO buzz_slot (area_key, slot, n, incident, positive, negative, accounts, incident_accounts, repeated) "
                 "VALUES (:k, :s, :n, :i, :p, :g, :a, :ia, :r) "
                 "ON CONFLICT (area_key, slot) DO UPDATE SET n = GREATEST(buzz_slot.n, EXCLUDED.n), "
                 "incident = GREATEST(buzz_slot.incident, EXCLUDED.incident), positive = GREATEST(buzz_slot.positive, EXCLUDED.positive), "
                 "negative = GREATEST(buzz_slot.negative, EXCLUDED.negative), accounts = GREATEST(buzz_slot.accounts, EXCLUDED.accounts), "
                 "incident_accounts = GREATEST(buzz_slot.incident_accounts, EXCLUDED.incident_accounts), repeated = GREATEST(buzz_slot.repeated, EXCLUDED.repeated)"),
            {"k": key, "s": slot, "n": c["n"], "i": c["incident"], "p": c["positive"], "g": c["negative"], "a": c.get("accounts", 0),
             "ia": c.get("incident_accounts", 0), "r": c.get("repeated", 0)})  # fmt: skip


async def slots(conn: Any, key: str, now: datetime, days: int = KEEP_DAYS) -> dict[datetime, dict[str, int]]:
    rows = await conn.execute(
        text("SELECT slot, n, incident, positive, negative, accounts, incident_accounts, repeated FROM buzz_slot WHERE area_key = :k AND slot > :t ORDER BY slot"),
        {"k": key, "t": now - timedelta(days=days)})  # fmt: skip
    return {r.slot: {"n": r.n, "incident": r.incident, "positive": r.positive, "negative": r.negative, "accounts": r.accounts,
                     "incident_accounts": r.incident_accounts, "repeated": r.repeated} for r in rows}  # fmt: skip


async def recent_flag(conn: Any, key: str, hours: float, now: datetime | None = None) -> dict[str, Any] | None:
    r = (await conn.execute(text("SELECT id, seen_at, recent, usual, terms, links, confidence, signals FROM buzz_flag WHERE area_key = :k "
                                 "AND seen_at > COALESCE(:now, now()) - make_interval(hours => :h) ORDER BY seen_at DESC LIMIT 1"),
                            {"k": key, "h": hours, "now": now})).first()  # fmt: skip
    return _flag(r) if r else None


async def add_flag(conn: Any, fid: str, key: str, recent: int, usual: float, terms: list[str], links: list[str],
                   confidence: dict[str, Any] | None = None, signals: dict[str, Any] | None = None, seen_at: datetime | None = None) -> None:  # fmt: skip
    await conn.execute(
        text("INSERT INTO buzz_flag (id, area_key, seen_at, recent, usual, terms, links, confidence, signals) VALUES (:i, :k, COALESCE(:at, now()), :r, :u, CAST(:t AS jsonb), CAST(:l AS jsonb), CAST(:c AS jsonb), CAST(:g AS jsonb)) "
             "ON CONFLICT (id) DO NOTHING"),
        {"i": fid, "k": key, "r": recent, "u": usual, "t": json.dumps(terms), "l": json.dumps(links),
             "at": seen_at, "c": json.dumps(confidence) if confidence else None, "g": json.dumps(signals or {}, default=str)})  # fmt: skip


async def flags(conn: Any, days: int, limit: int = 100) -> list[dict[str, Any]]:
    rows = await conn.execute(
        text("SELECT f.id, f.seen_at, f.recent, f.usual, f.terms, f.links, f.confidence, f.signals, a.name AS area FROM buzz_flag f JOIN buzz_area a ON a.key = f.area_key "
             "WHERE f.seen_at > now() - make_interval(days => :d) ORDER BY f.seen_at DESC LIMIT :n"), {"d": days, "n": limit})  # fmt: skip
    return [{**_flag(r), "area": r.area} for r in rows]


async def tidy(conn: Any) -> None:
    """Old slots, old flags (their links go with them) and areas nobody has asked about for a week."""
    await conn.execute(text("DELETE FROM buzz_slot WHERE slot < now() - make_interval(days => :d)"), {"d": KEEP_DAYS + 1})
    await conn.execute(text("DELETE FROM buzz_flag WHERE seen_at < now() - interval '14 days'"))
    await conn.execute(text("DELETE FROM buzz_area WHERE watched_until < now() - interval '7 days'"))


def _flag(r: Any) -> dict[str, Any]:
    j = lambda v: json.loads(v) if isinstance(v, str) else (v or [])
    conf = r.confidence if not isinstance(r.confidence, str) else json.loads(r.confidence)
    sig = r.signals if not isinstance(r.signals, str) else json.loads(r.signals)
    return {"id": r.id, "seen_at": r.seen_at, "recent": r.recent, "usual": float(r.usual), "terms": j(r.terms), "links": j(r.links),
            "confidence": conf, "signals": sig or {}}  # fmt: skip


async def set_backfill(conn: Any, key: str, goal: datetime, until: datetime, done: bool) -> None:
    await conn.execute(text("UPDATE buzz_area SET backfill_goal = :g, backfill_until = :u, backfilled_at = CASE WHEN :d THEN now() ELSE backfilled_at END WHERE key = :k"),
                       {"k": key, "g": goal, "u": until, "d": done})  # fmt: skip


async def set_ready_sent(conn: Any, key: str) -> None:
    await conn.execute(text("UPDATE buzz_area SET ready_sent = true WHERE key = :k"), {"k": key})


async def set_notify(conn: Any, key: str, on: bool) -> bool:
    r = await conn.execute(text("UPDATE buzz_area SET notify = :n WHERE key = :k"), {"k": key, "n": on})
    return bool(r.rowcount)


async def set_trip(conn: Any, key: str, arrive_by: datetime | None) -> None:
    await conn.execute(text("UPDATE buzz_area SET arrive_by = :t, watched_until = GREATEST(watched_until, COALESCE(:t, watched_until)) WHERE key = :k"), {"k": key, "t": arrive_by})


async def trips(conn: Any) -> list[dict[str, Any]]:
    rows = await conn.execute(text("SELECT key, name, arrive_by FROM buzz_area WHERE arrive_by > now() ORDER BY arrive_by"))
    return [dict(r._mapping) for r in rows]


async def sent_today(conn: Any, key: str, now: datetime | None = None) -> int:
    return int((await conn.execute(text("SELECT count(*) FROM buzz_alert WHERE area_key = :k AND sent AND at > COALESCE(:now, now()) - interval '24 hours'"), {"k": key, "now": now})).scalar() or 0)


async def add_alert(conn: Any, aid: str, key: str, recent: int, usual: float, level: str, reasons: list[str], terms: list[str], would: bool,
                    sent: bool, why: str, at: datetime | None = None) -> None:  # fmt: skip
    await conn.execute(
        text("INSERT INTO buzz_alert (id, area_key, at, recent, usual, level, reasons, terms, would, sent, why) "
             "VALUES (:i, :k, COALESCE(:at, now()), :r, :u, :l, CAST(:rs AS jsonb), CAST(:t AS jsonb), :w, :s, :y) ON CONFLICT (id) DO NOTHING"),
        {"i": aid, "k": key, "r": recent, "u": usual, "l": level, "rs": json.dumps(reasons), "t": json.dumps(terms), "w": would, "s": sent, "y": why, "at": at})  # fmt: skip


async def alerts(conn: Any, days: int, limit: int = 100) -> list[dict[str, Any]]:
    rows = await conn.execute(
        text("SELECT al.id, al.at, al.recent, al.usual, al.level, al.reasons, al.terms, al.would, al.sent, al.why, a.name AS area FROM buzz_alert al "
             "JOIN buzz_area a ON a.key = al.area_key WHERE al.at > now() - make_interval(days => :d) ORDER BY al.at DESC LIMIT :n"), {"d": days, "n": limit})  # fmt: skip
    return [{"id": r.id, "at": r.at.isoformat(timespec="seconds"), "area": r.area, "recent": r.recent, "usual": float(r.usual), "level": r.level,
             "reasons": r.reasons if not isinstance(r.reasons, str) else json.loads(r.reasons), "terms": r.terms if not isinstance(r.terms, str) else json.loads(r.terms),
             "would_notify": r.would, "sent": r.sent, "why": r.why} for r in rows]  # fmt: skip
