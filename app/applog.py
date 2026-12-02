"""The World Assistant log: warnings and errors from every module and the API, kept in the database.

A logging handler collects every WARNING or worse (and the process events written by `event`) from the api and the
worker; a small task writes them to `app_log` every couple of seconds. So a problem is on the Logs page and against its
module on the Modules page, and survives the container being restarted, instead of living only in `docker logs`.

Nothing here can break the process it watches: a failure to write is dropped, and the handler never logs.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque
from typing import Any

from sqlalchemy import text

KEEP_DAYS = 30
FLUSH_SECONDS = 2.0
REPEAT_WINDOW = 1800.0  # the same message inside this long is counted (and its time moved on), not written again
MAX_QUEUE = 1000
_SKIP = ("wa.applog", "sqlalchemy", "httpx", "httpcore", "uvicorn.access", "asyncio")
_PENDING: deque[dict[str, Any]] = deque(maxlen=MAX_QUEUE)
_process = "api"


def module_of(logger: str) -> str:
    """`wa.nh.capture` -> `nh`, `wa.enrich` -> `enrich`; anything else (arq, uvicorn, a library) is `core`."""
    parts = logger.split(".")
    return parts[1] if parts[0] == "wa" and len(parts) > 1 else "core"


class DbHandler(logging.Handler):
    def __init__(self, level: int = logging.WARNING) -> None:
        super().__init__(level)

    def emit(self, record: logging.LogRecord) -> None:
        try:
            if record.name.startswith(_SKIP):
                return
            exc = (
                self.formatter.formatException(record.exc_info)
                if record.exc_info and self.formatter
                else None
            )
            if record.exc_info and exc is None:
                exc = logging.Formatter().formatException(record.exc_info)
            _PENDING.append({"level": record.levelname, "logger": record.name, "module": module_of(record.name),
                             "message": record.getMessage()[:2000], "exc": (exc or "")[-4000:] or None})  # fmt: skip
        except Exception:  # noqa: BLE001, S110 - the log must never break what it is logging
            pass


def install(process: str) -> None:
    """Start collecting (idempotent). `process` is `api` or `worker`."""
    global _process
    _process = process
    root = logging.getLogger()
    if not any(isinstance(h, DbHandler) for h in root.handlers):
        root.addHandler(DbHandler())


def event(
    message: str, *, level: str = "INFO", module: str = "core", logger: str = "wa.process"
) -> None:
    """A process event (started, stopping) for the log, whatever the logging level is."""
    _PENDING.append(
        {"level": level, "logger": logger, "module": module, "message": message[:2000], "exc": None}
    )


async def flush(engine: Any) -> int:
    """Write what has been collected. Identical messages within half an hour add to `repeats` (and move the time on) instead
    of a new row, so a fault that repeats every few minutes is one line saying how often."""
    items: list[dict[str, Any]] = []
    while _PENDING:
        items.append(_PENDING.popleft())
    if not items:
        return 0
    try:
        async with engine.begin() as conn:
            for it in items:
                key = (it["logger"], it["message"])
                last = _RECENT.get(key)
                now = time.monotonic()
                if last and now - last[0] < REPEAT_WINDOW:
                    await conn.execute(
                        text("UPDATE app_log SET repeats = repeats + 1 WHERE id = :i"),
                        {"i": last[1]},
                    )
                    continue
                rid = (await conn.execute(
                    text("INSERT INTO app_log (level, process, module, logger, message, exc) "
                         "VALUES (:level, :p, :module, :logger, :message, :exc) RETURNING id"),
                    {**it, "p": _process})).scalar_one()  # fmt: skip
                _RECENT[key] = (now, rid)
        _forget_old()
    except Exception:  # noqa: BLE001
        return 0
    return len(items)


_RECENT: dict[tuple[str, str], tuple[float, int]] = {}


def _forget_old() -> None:
    cut = time.monotonic() - REPEAT_WINDOW
    for k in [k for k, v in _RECENT.items() if v[0] < cut]:
        del _RECENT[k]


async def run(engine: Any) -> None:
    """The writer: runs for the life of the process, and writes what is left when it is stopped."""
    try:
        while True:
            await asyncio.sleep(FLUSH_SECONDS)
            await flush(engine)
    except asyncio.CancelledError:
        await flush(engine)
        raise


async def prune(engine: Any) -> int:
    async with engine.begin() as conn:
        return (await conn.execute(text("DELETE FROM app_log WHERE at < now() - make_interval(days => :d)"),
                                   {"d": KEEP_DAYS})).rowcount or 0  # fmt: skip


async def latest_problems(engine: Any, days: int = 7) -> dict[str, dict[str, Any]]:
    """The newest warning or error of each module in the last few days (for the Modules page)."""
    try:
        async with engine.connect() as conn:
            rows = (await conn.execute(
                text("SELECT DISTINCT ON (module) module, at, level, message FROM app_log "
                     "WHERE level IN ('WARNING', 'ERROR', 'CRITICAL') AND at > now() - make_interval(days => :d) "
                     "ORDER BY module, at DESC, id DESC"), {"d": days})).mappings().all()  # fmt: skip
        return {
            r["module"]: {
                "at": r["at"].isoformat(),
                "level": r["level"],
                "message": r["message"][:300],
            }
            for r in rows
        }
    except Exception:  # noqa: BLE001
        return {}
