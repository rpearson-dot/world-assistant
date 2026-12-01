"""Newspaper mentions: the Guardian's Open Platform (a free developer key for non-commercial use, kept in the
guardian_api_key secret) and GDELT's DOC API (no key; it asks for about one request every five seconds).

The Guardian's key travels in the query string, so nothing here ever repeats a URL in an error."""

from __future__ import annotations

from typing import Any, Self

import httpx

from app import gdelt as G
from app.modules.enrich.sources.press import normalise as N

GUARDIAN = "https://content.guardianapis.com"
GDELT = "https://api.gdeltproject.org"
GDELT_PAUSE_S = G.PAUSE_S  # still refused after the retries: nothing asks GDELT again for this long


class PressError(Exception):
    pass


class Press:
    def __init__(self, guardian_key: str = "", *, guardian_limiter: Any = None, gdelt_limiter: Any = None, gdelt_cooldown: Any = None,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:  # fmt: skip
        self._key = guardian_key
        self._gl, self._dl, self._cool = guardian_limiter, gdelt_limiter, gdelt_cooldown
        self._c = httpx.AsyncClient(timeout=20.0, transport=transport, headers={"Accept": "application/json"})

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._c.aclose()

    async def _get(self, url: str, params: dict[str, Any], who: str) -> Any:
        try:
            r = await (G.get(self._c, url, params) if who == "GDELT" else self._c.get(url, params=params))
        except httpx.HTTPError as exc:
            raise PressError(f"{who} could not be reached ({type(exc).__name__})") from exc
        if r.status_code in (401, 403):
            raise PressError(f"{who} refused the request (HTTP {r.status_code})")
        if r.status_code == 429:
            if who == "GDELT" and self._cool is not None:
                await self._cool.start(GDELT_PAUSE_S)  # every caller stops asking for a while, not just this one
            if who != "GDELT":
                from app import feeds

                feeds.rate_limited("guardian_api_key", 900, "The Guardian said we ask too often (HTTP 429)")
            raise PressError(f"{who} says too many requests (HTTP 429): GDELT is paused for {GDELT_PAUSE_S // 60} minutes after three tries and will be asked again after that")
        if r.status_code >= 400:
            raise PressError(f"{who} answered HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError as exc:  # GDELT answers with plain text when a query is too short or malformed
            raise PressError(f"{who} sent something that was not JSON") from exc

    async def guardian(self, name: str, town: str | None, subject: str, limit: int = 8) -> list[dict[str, Any]]:
        if not self._key:
            return []
        if self._gl:
            await self._gl.acquire()
        d = await self._get(f"{GUARDIAN}/search", {"q": N.query_for(name, town), "page-size": limit, "order-by": "relevance",
                                                   "api-key": self._key}, "the Guardian")  # fmt: skip
        return N.parse_guardian(d, subject)

    async def gdelt(self, name: str, town: str | None, subject: str, limit: int = 8, timespan: str = "12months") -> list[dict[str, Any]]:
        if self._cool is not None and (why := await self._cool.blocked()):
            raise PressError(f"GDELT is not being asked: {why}")
        if self._dl:
            await self._dl.acquire(max_wait=20.0)
        d = await self._get(f"{GDELT}/api/v2/doc/doc", {"query": N.query_for(name, town) + " sourcecountry:UK", "mode": "ArtList",
                                                         "format": "json", "maxrecords": limit, "timespan": timespan, "sort": "DateDesc"}, "GDELT")  # fmt: skip
        return N.parse_gdelt(d, subject)
