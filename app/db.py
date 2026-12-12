"""One place that makes database engines, so every process has a known, small number of connections.

Every sync job and probe used to build its own engine with SQLAlchemy's defaults (5 connections, 10 more on demand).
They are short-lived and mostly run one query at a time, so the defaults only let a busy hour pile up connections on
a Postgres that allows 100. Short-lived engines now hold at most a few; the API and the worker, which serve many things
at once, get more.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine


def make_engine(url: URL | str, *, long_lived: bool = False, **extra: Any) -> AsyncEngine:
    """An async engine with capped pools. `long_lived` is for the API and the worker."""
    size, overflow = (10, 10) if long_lived else (2, 3)
    options: dict[str, Any] = {
        "pool_pre_ping": True,
        "pool_size": size,
        "max_overflow": overflow,
        "pool_recycle": 1800,  # a connection older than half an hour is replaced, never kept for weeks
    }
    options.update(extra)
    return create_async_engine(url, **options)


SIZE_EVERY = 3600.0  # the database's size is measured at most this often
_size: dict[str, float] = {"at": float("-inf"), "bytes": 0.0}


async def database_size(conn: Any) -> int:
    """The database's size in bytes, measured at most once an hour. pg_database_size looks at every file of the database
    (about a quarter of a second at 21 GB), and the watchdog asked for it every few minutes."""
    import time

    from sqlalchemy import text

    if time.monotonic() - _size["at"] >= SIZE_EVERY:
        _size["bytes"] = float(
            (await conn.execute(text("SELECT pg_database_size(current_database())"))).scalar() or 0
        )
        _size["at"] = time.monotonic()
    return int(_size["bytes"])


async def rows_if_present(conn: Any, sql: str, params: dict[str, Any] | None = None) -> list[Any]:
    """One query, in a savepoint. A table that does not exist (its module is not installed) gives no rows instead of an
    error; any other error is raised. For readers that gather from several modules' tables (the knowledge graph)."""
    from sqlalchemy import text
    from sqlalchemy.exc import ProgrammingError

    try:
        async with conn.begin_nested():
            return list(await conn.execute(text(sql), params or {}))
    except ProgrammingError as exc:
        if "does not exist" not in str(getattr(exc, "orig", None) or exc):
            raise
        return []


async def union_if_present(conn: Any, sql: str, params: dict[str, Any] | None = None) -> list[Any]:
    """A UNION ALL of parts, each run on its own (rows_if_present), so a missing table drops only its part."""
    out: list[Any] = []
    for part in sql.split("\nUNION ALL\n"):
        out += await rows_if_present(conn, part, params)
    return out
