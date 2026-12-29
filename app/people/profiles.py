"""Each person's profile (core): only what helps plan for them. Adult or child is the one thing asked of everyone;
the rest (born, school, lunches, diet, allergies, notes) is optional. Modules may read it through app.people."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import text

KINDS = ("adult", "child")
LUNCHES = ("school", "packed", "home")  # school dinners, a packed lunch, lunch at home
FIELDS = ("kind", "born", "school_id", "lunch", "diet", "allergies", "notes")


def _row(r: Any) -> dict[str, Any]:
    return {"person_id": str(r.person_id), "kind": r.kind, "born": r.born.isoformat() if r.born else None, "school_id": r.school_id,
            "lunch": r.lunch, "diet": r.diet, "allergies": r.allergies, "notes": r.notes}  # fmt: skip


def empty(pid: str) -> dict[str, Any]:
    return {"person_id": pid, **{f: None for f in FIELDS}}


async def all_profiles(conn: Any) -> dict[str, dict[str, Any]]:
    rows = await conn.execute(text("SELECT person_id, kind, born, school_id, lunch, diet, allergies, notes FROM person_profile"))
    return {str(r.person_id): _row(r) for r in rows}


async def save(conn: Any, pid: str, p: dict[str, Any]) -> None:
    born = date.fromisoformat(p["born"]) if p.get("born") else None
    await conn.execute(text(
        "INSERT INTO person_profile (person_id, kind, born, school_id, lunch, diet, allergies, notes, updated_at) "
        "VALUES (CAST(:p AS uuid), :k, :b, :s, :l, :d, :a, :n, now()) ON CONFLICT (person_id) DO UPDATE SET kind = EXCLUDED.kind, "
        "born = EXCLUDED.born, school_id = EXCLUDED.school_id, lunch = EXCLUDED.lunch, diet = EXCLUDED.diet, "
        "allergies = EXCLUDED.allergies, notes = EXCLUDED.notes, updated_at = now()"),
        {"p": pid, "k": p.get("kind"), "b": born, "s": p.get("school_id"), "l": p.get("lunch"), "d": p.get("diet") or None,
         "a": p.get("allergies") or None, "n": p.get("notes") or None})  # fmt: skip


def age(born: str | None, on: date) -> int | None:
    if not born:
        return None
    b = date.fromisoformat(born)
    return on.year - b.year - ((on.month, on.day) < (b.month, b.day))
