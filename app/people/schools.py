"""Schools and their calendars (core): terms, holidays, INSET days and notes, entered on the People page. A child's
profile names their school. The bus route log and Home and life's menu ask here whether a day is a school day.

A calendar: {terms: [{name, from, to}], breaks: [{name, from, to}], inset: [dates], notes: [{date, note}]}.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from sqlalchemy import text


def _d(v: str) -> date:
    return date.fromisoformat(v)


def check_calendar(cal: dict[str, Any]) -> dict[str, Any]:
    """A calendar as saved: dates checked, ranges the right way round. Raises ValueError with the first problem."""
    out: dict[str, Any] = {"terms": [], "breaks": [], "inset": [], "notes": []}
    for kind in ("terms", "breaks"):
        for r in cal.get(kind) or []:
            a, b = _d(str(r["from"])), _d(str(r["to"]))
            if b < a:
                raise ValueError(f"{r.get('name') or kind}: ends before it starts")
            out[kind].append({"name": str(r.get("name") or "")[:60], "from": a.isoformat(), "to": b.isoformat()})
    out["inset"] = sorted({_d(str(x)).isoformat() for x in cal.get("inset") or []})
    out["notes"] = [{"date": _d(str(n["date"])).isoformat(), "note": str(n.get("note") or "")[:120]} for n in cal.get("notes") or []]
    return out


def drop_past(cal: dict[str, Any], today: date) -> dict[str, Any]:
    """The calendar without what is over (only today and later are ever asked about, so nothing is lost)."""
    out = dict(cal)
    for kind in ("terms", "breaks"):
        out[kind] = [r for r in cal.get(kind) or [] if _d(str(r["to"])) >= today]
    out["inset"] = [x for x in cal.get("inset") or [] if _d(str(x)) >= today]
    out["notes"] = [n for n in cal.get("notes") or [] if _d(str(n["date"])) >= today]
    return out


def school_day(day: date, cal: dict[str, Any] | None, bank_holiday: bool = False) -> tuple[bool, str]:
    """Is it a school day, and why (or why not). With no calendar (no terms entered), every weekday that is not a bank
    holiday counts, and says so."""
    if day.weekday() >= 5:
        return False, "weekend"
    if bank_holiday:
        return False, "bank holiday"
    cal = cal or {}
    if not cal.get("terms"):
        return True, "weekday (no term dates entered)"
    if day.isoformat() in set(cal.get("inset") or []):
        return False, "INSET day"
    for b in cal.get("breaks") or []:
        if _d(b["from"]) <= day <= _d(b["to"]):
            return False, b.get("name") or "school holiday"
    for t in cal.get("terms") or []:
        if _d(t["from"]) <= day <= _d(t["to"]):
            note = next((n["note"] for n in cal.get("notes") or [] if n.get("date") == day.isoformat()), None)
            return True, (t.get("name") or "term") + (f" ({note})" if note else "")
    return False, "outside term"


def _row(r: Any) -> dict[str, Any]:
    cal = r.calendar if isinstance(r.calendar, dict) else json.loads(r.calendar or "{}")
    return {"id": r.id, "name": r.name, "calendar": cal}


async def all_schools(conn: Any) -> list[dict[str, Any]]:
    return [_row(r) for r in await conn.execute(text("SELECT id, name, calendar FROM household_school ORDER BY name, id"))]


async def get(conn: Any, sid: int | None) -> dict[str, Any] | None:
    """A school, or with no id the first one (by name), or None when there is none."""
    if sid is None:
        r = (await conn.execute(text("SELECT id, name, calendar FROM household_school ORDER BY name, id LIMIT 1"))).first()
    else:
        r = (await conn.execute(text("SELECT id, name, calendar FROM household_school WHERE id = :i"), {"i": sid})).first()
    return _row(r) if r else None


async def save(conn: Any, sid: int | None, name: str, cal: dict[str, Any]) -> int:
    v = json.dumps(cal)
    if sid is None:
        return int((await conn.execute(text("INSERT INTO household_school (name, calendar) VALUES (:n, CAST(:c AS jsonb)) RETURNING id"),
                                       {"n": name, "c": v})).scalar_one())  # fmt: skip
    r = await conn.execute(text("UPDATE household_school SET name = :n, calendar = CAST(:c AS jsonb), updated_at = now() WHERE id = :i"),
                           {"n": name, "c": v, "i": sid})  # fmt: skip
    if not r.rowcount:
        raise LookupError("no such school")
    return sid


async def remove(conn: Any, sid: int) -> bool:
    return bool((await conn.execute(text("DELETE FROM household_school WHERE id = :i"), {"i": sid})).rowcount)


async def prune(conn: Any, today: date) -> int:
    """Take what is over out of every school's calendar (nightly). How many entries went."""
    gone = 0
    for s in await all_schools(conn):
        kept = drop_past(s["calendar"], today)
        n = sum(len(s["calendar"].get(k) or []) - len(kept.get(k) or []) for k in ("terms", "breaks", "inset", "notes"))
        if n:
            await save(conn, s["id"], s["name"], kept)
            gone += n
    return gone
