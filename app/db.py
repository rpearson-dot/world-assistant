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
