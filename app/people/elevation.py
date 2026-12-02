"""Elevated rights: an admin who has confirmed it is them holds admin rights for a short time.

The browser holds a random cookie; the database holds only its hash, the person it belongs to and when it ends. A
cookie never works for another person, and it ends when its time is up or the person presses Done."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime
from typing import Any

from sqlalchemy import text

COOKIE = "wa_elevated"
DEFAULT_MIN, LOWEST_MIN, HIGHEST_MIN = 15, 5, 60


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def minutes(conn: Any) -> int:
    v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = 'people.elevation_minutes'"))).scalar()
    try:
        return max(LOWEST_MIN, min(HIGHEST_MIN, int(v)))
    except (TypeError, ValueError):
        return DEFAULT_MIN


async def set_minutes(conn: Any, n: int) -> int:
    n = max(LOWEST_MIN, min(HIGHEST_MIN, int(n)))
    await conn.execute(text(
        "INSERT INTO app_setting (key, value, updated_at) VALUES ('people.elevation_minutes', CAST(:v AS jsonb), now()) "
        "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"), {"v": str(n)})  # fmt: skip
    return n


async def start(conn: Any, person_id: str, how: str, client: str) -> tuple[str, datetime]:
    """A new stretch of elevated rights. Returns the cookie value (shown once) and when it ends."""
    token = secrets.token_urlsafe(32)
    mins = await minutes(conn)
    ends = (await conn.execute(
        text("INSERT INTO person_elevation (person_id, token_hash, how, client, expires_at) "
             "VALUES (CAST(:p AS uuid), :h, :how, :c, now() + make_interval(mins => :m)) RETURNING expires_at"),
        {"p": person_id, "h": _hash(token), "how": how, "c": client[:80], "m": mins},
    )).scalar_one()  # fmt: skip
    return token, ends


async def current(conn: Any, person_id: str, token: str | None) -> datetime | None:
    """When this person's elevated rights end, or None when they do not hold any (no cookie, someone else's, over)."""
    if not token:
        return None
    return (await conn.execute(
        text("SELECT expires_at FROM person_elevation WHERE token_hash = :h AND person_id = CAST(:p AS uuid) "
             "AND ended_at IS NULL AND expires_at > now()"),
        {"h": _hash(token), "p": person_id},
    )).scalar()  # fmt: skip


async def end(conn: Any, person_id: str, token: str | None) -> None:
    if token:
        await conn.execute(text("UPDATE person_elevation SET ended_at = now() WHERE token_hash = :h AND person_id = CAST(:p AS uuid) AND ended_at IS NULL"), {"h": _hash(token), "p": person_id})
