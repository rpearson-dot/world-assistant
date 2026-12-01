"""News coverage counts for an area: GDELT (no key, about one request every 5 seconds) and, when a key is set, the Guardian.
Errors never carry a key or a URL with one."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Self

import httpx

from app.modules.buzz.sources.news.normalise import parse_gdelt, parse_guardian

GDELT = "https://api.gdeltproject.org/api/v2/doc/doc"
GDELT_PAUSE_S = 900  # after a 429, nothing asks GDELT again for this long
GUARDIAN = "https://content.guardianapis.com/search"


class NewsError(Exception):
    pass


class News:
    def __init__(self, guardian_key: str = "", *, gdelt_limiter: Any = None, guardian_limiter: Any = None, gdelt_cooldown: Any = None,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:  # fmt: skip
        self._key, self._gl, self._ul, self._cool = guardian_key.strip(), gdelt_limiter, guardian_limiter, gdelt_cooldown
        self._c = httpx.AsyncClient(timeout=25.0, transport=transport, headers={"User-Agent": "world-assistant"})

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._c.aclose()

    async def gdelt(self, name: str, hours: int = 6) -> list[dict[str, Any]]:
        if self._cool is not None and (wait := await self._cool.remaining()) > 0:
            raise NewsError(f"GDELT asked for a pause: it will be asked again in {int(wait // 60) + 1} minutes")
        if self._gl:
            await self._gl.acquire()
        params = {"query": f'"{name}" sourcecountry:UK', "mode": "artlist", "maxrecords": 75, "timespan": f"{hours}h", "format": "json", "sort": "datedesc"}
        try:
            r = await self._c.get(GDELT, params=params)
        except httpx.HTTPError as exc:
            raise NewsError(f"GDELT could not be reached ({type(exc).__name__})") from exc
        if r.status_code == 429 and self._cool is not None:
            await self._cool.start(GDELT_PAUSE_S)  # every caller stops asking for a while, not just this one
        if r.status_code >= 400:
            raise NewsError(f"GDELT answered HTTP {r.status_code}")
        try:
            return parse_gdelt(r.json())
        except ValueError:  # GDELT answers with plain text when a query is refused
            return []

    async def guardian(self, name: str, since: datetime) -> list[dict[str, Any]]:
        if not self._key:
            return []
        if self._ul:
            await self._ul.acquire()
        params = {"q": f'"{name}"', "from-date": since.strftime("%Y-%m-%d"), "order-by": "newest", "page-size": 20, "api-key": self._key}
        try:
            r = await self._c.get(GUARDIAN, params=params)
        except httpx.HTTPError as exc:
            raise NewsError(f"The Guardian could not be reached ({type(exc).__name__})") from exc
        if r.status_code >= 400:
            raise NewsError(f"The Guardian answered HTTP {r.status_code}")
        try:
            return parse_guardian(r.json())
        except ValueError as exc:
            raise NewsError("The Guardian sent something that was not JSON") from exc
