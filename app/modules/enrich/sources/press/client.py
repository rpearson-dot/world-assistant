"""Newspaper mentions: the Guardian's Open Platform (a free developer key for non-commercial use, kept in the
guardian_api_key secret) and GDELT's DOC API (no key; it asks for about one request every five seconds).

The Guardian's key travels in the query string, so nothing here ever repeats a URL in an error."""

from __future__ import annotations

from typing import Any, Self

import httpx

from app.modules.enrich.sources.press import normalise as N

GUARDIAN = "https://content.guardianapis.com"
GDELT = "https://api.gdeltproject.org"


class PressError(Exception):
    pass


class Press:
    def __init__(self, guardian_key: str = "", *, guardian_limiter: Any = None, gdelt_limiter: Any = None,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:  # fmt: skip
        self._key = guardian_key
        self._gl, self._dl = guardian_limiter, gdelt_limiter
        self._c = httpx.AsyncClient(timeout=20.0, transport=transport, headers={"Accept": "application/json"})

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._c.aclose()

    async def _get(self, url: str, params: dict[str, Any], who: str) -> Any:
        try:
            r = await self._c.get(url, params=params)
        except httpx.HTTPError as exc:
            raise PressError(f"{who} could not be reached ({type(exc).__name__})") from exc
        if r.status_code in (401, 403):
            raise PressError(f"{who} refused the request (HTTP {r.status_code})")
        if r.status_code == 429:
            raise PressError(f"{who} says too many requests (HTTP 429)")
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
        if self._dl:
            await self._dl.acquire(max_wait=20.0)
        d = await self._get(f"{GDELT}/api/v2/doc/doc", {"query": N.query_for(name, town) + " sourcecountry:UK", "mode": "ArtList",
                                                         "format": "json", "maxrecords": limit, "timespan": timespan, "sort": "DateDesc"}, "GDELT")  # fmt: skip
        return N.parse_gdelt(d, subject)
