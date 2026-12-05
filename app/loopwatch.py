"""Notices when a process's event loop is held up, and says what was running.

The API and the worker each run on one event loop: while one piece of code works without pausing (a large JSON answer,
a long calculation, a call that blocks), nothing else in that process moves, including the charger and car connections.
A small task wakes every TICK seconds; if it wakes much later than asked, the loop was blocked for the difference, and
that is logged with the requests (API) or jobs (worker) that were running at the time. A stall is counted too, so the
Status page can show how often it happens.

Nothing here changes behaviour: it only measures.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Any

log = logging.getLogger("wa.loop")

TICK = 0.05  # how often the watcher wakes (seconds)
STALL = 0.1  # a wake-up this much later than asked is logged as a stall
SAY_EVERY = 10.0  # at most one log line per this many seconds (stalls in between are still counted)

running: dict[int, tuple[str, float]] = {}  # what is in progress now: id -> (what, started at time.monotonic())
stats: dict[str, Any] = {"stalls": 0, "worst_ms": 0.0, "worst_what": None, "last_at": None}


def begin(what: str) -> int:
    """Note that `what` has started (a request or a job). Returns a key for end()."""
    key = id(object()) ^ time.monotonic_ns()
    running[key] = (what, time.monotonic())
    return key


def end(key: int) -> None:
    running.pop(key, None)


def _busy() -> str:
    now = time.monotonic()
    items = sorted(running.values(), key=lambda x: x[1])[:5]
    return ", ".join(f"{w} ({now - t:.1f} s)" for w, t in items) or "nothing tracked"


async def watch(tick: float = TICK, stall: float = STALL) -> None:
    said = float("-inf")
    loop = asyncio.get_running_loop()
    while True:
        before = loop.time()
        await asyncio.sleep(tick)
        late = loop.time() - before - tick
        if late < stall:
            continue
        ms = round(late * 1000)
        stats["stalls"] += 1
        stats["last_at"] = time.time()
        if ms > stats["worst_ms"]:
            stats["worst_ms"], stats["worst_what"] = ms, _busy()
        if loop.time() - said >= SAY_EVERY:
            said = loop.time()
            log.warning("the event loop was blocked for %d ms; running: %s", ms, _busy())


def start() -> asyncio.Task[None]:
    return asyncio.create_task(watch(), name="loopwatch")


async def stop(task: asyncio.Task[None] | None) -> None:
    if task is None:
        return
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


class Requests:
    """ASGI middleware: each HTTP request is noted as running while it is handled."""

    def __init__(self, app: Callable[..., Awaitable[None]]) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        key = begin(f"{scope.get('method', '')} {scope.get('path', '')}")
        try:
            await self.app(scope, receive, send)
        finally:
            end(key)
