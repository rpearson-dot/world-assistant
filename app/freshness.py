"""How old the outside data in an answer is, and asking for it fresh.

Modules that keep outside answers for a while call `note(at)` with the time each answer they use was fetched
(`time.time()`), and skip their cache when `wanted_fresh()` is true. The middleware below starts a record for each
request, honours `?fresh=1` or `Cache-Control: no-cache`, and puts the oldest time noted in the `X-Data-As-Of`
response header (ISO 8601, UTC). Pages show it as "as of 14:05" with a button that asks again with fresh=1.
"""

from __future__ import annotations

import contextvars
from datetime import UTC, datetime
from typing import Any

_record: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "wa_freshness", default=None
)
HEADER = "X-Data-As-Of"


def note(at: float) -> None:
    """An answer fetched at `at` (epoch seconds) went into this request's reply."""
    rec = _record.get()
    if rec is not None and (rec["oldest"] is None or at < rec["oldest"]):
        rec["oldest"] = at


def wanted_fresh() -> bool:
    """True when this request asked for fresh data: caches are skipped (and refilled)."""
    rec = _record.get()
    return bool(rec and rec["fresh"])


def as_of() -> str | None:
    rec = _record.get()
    if rec is None or rec["oldest"] is None:
        return None
    return datetime.fromtimestamp(rec["oldest"], UTC).isoformat(timespec="seconds")


def _asks_fresh(scope: dict[str, Any]) -> bool:
    qs = scope.get("query_string", b"").decode("latin-1")
    if any(p in ("fresh=1", "fresh=true") for p in qs.split("&")):
        return True
    for k, v in scope.get("headers") or []:
        if k == b"cache-control" and b"no-cache" in v.lower():
            return True
    return False


class Freshness:
    """ASGI middleware: one record per HTTP request, reported in the X-Data-As-Of header."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        token = _record.set({"oldest": None, "fresh": _asks_fresh(scope)})
        rec = _record.get()

        async def send_with(message: dict[str, Any]) -> None:
            if message.get("type") == "http.response.start" and rec and rec["oldest"] is not None:
                at = datetime.fromtimestamp(rec["oldest"], UTC).isoformat(timespec="seconds")
                message = {
                    **message,
                    "headers": [
                        *message.get("headers", []),
                        (HEADER.lower().encode(), at.encode()),
                    ],
                }
            await send(message)

        try:
            await self.app(scope, receive, send_with)
        finally:
            _record.reset(token)
