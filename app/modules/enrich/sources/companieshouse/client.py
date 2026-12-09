"""Companies House's public data API: free, with a key from developer.company-information.service.gov.uk (kept in the
companies_house_api_key secret). The key is the user name of HTTP Basic auth with an empty password, so it never
appears in a URL, and an error here never carries it.

The API allows 600 requests in 5 minutes per key; the shared limiter keeps this module to a share of that.
"""

from __future__ import annotations

import re
from typing import Any, Protocol, Self

import httpx

from app.modules.enrich.sources.companieshouse import normalise as N

BASE = "https://api.company-information.service.gov.uk"
LIMIT = 500  # of the 600 allowed in 5 minutes
WINDOW_S = 300.0


class CompaniesHouseError(Exception):
    pass


class Limiter(Protocol):
    async def acquire(self, max_wait: float = 30.0) -> None: ...


class CompaniesHouse:
    def __init__(self, key: str, *, base: str = BASE, limiter: Limiter | None = None,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:  # fmt: skip
        self._key = key
        self._limiter = limiter
        self._c = httpx.AsyncClient(base_url=base, timeout=20.0, transport=transport,
                                    auth=httpx.BasicAuth(key, ""), headers={"Accept": "application/json"})  # fmt: skip

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._c.aclose()

    async def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self._key:
            raise CompaniesHouseError("Companies House is not set up: add companies_house_api_key")
        if self._limiter:
            await self._limiter.acquire()
        try:
            r = await self._c.get(path, params=params)
        except httpx.HTTPError as exc:
            raise CompaniesHouseError(f"Companies House could not be reached ({type(exc).__name__})") from exc
        if r.status_code == 404:
            return {}
        if r.status_code in (401, 403):
            raise CompaniesHouseError(f"Companies House refused the key (HTTP {r.status_code}): check companies_house_api_key")
        if r.status_code == 429:
            from app import feeds

            feeds.rate_limited("companies_house_api_key", 300, "Companies House said we ask too often (HTTP 429)")
            raise CompaniesHouseError("Companies House says too many requests (HTTP 429): paused for 5 minutes, then asked again")
        if r.status_code >= 400:
            raise CompaniesHouseError(f"Companies House answered HTTP {r.status_code}")
        try:
            d = r.json()
        except ValueError as exc:
            raise CompaniesHouseError("Companies House sent something that was not JSON") from exc
        return d if isinstance(d, dict) else {}

    async def search(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        return N.parse_search(await self.get("/search/companies", {"q": query[:120], "items_per_page": limit}))

    async def profile(self, number: str) -> dict[str, Any]:
        return N.parse_profile(await self.get(f"/company/{number}"))

    async def officers(self, number: str) -> list[dict[str, Any]]:
        return N.parse_officers(await self.get(f"/company/{number}/officers", {"items_per_page": 50}))

    async def appointments(self, officer: str, limit: int = 50) -> dict[str, Any]:
        """Every company this officer (the register's id for them) serves or served."""
        if not re.fullmatch(r"[A-Za-z0-9_-]{10,60}", officer):
            return {"name": "", "total": 0, "items": []}
        return N.parse_appointments(await self.get(f"/officers/{officer}/appointments", {"items_per_page": limit}))

    async def pscs(self, number: str) -> list[dict[str, Any]]:
        return N.parse_pscs(await self.get(f"/company/{number}/persons-with-significant-control", {"items_per_page": 50}))

    async def filings(self, number: str, limit: int = 40) -> list[dict[str, Any]]:
        return N.parse_filings(await self.get(f"/company/{number}/filing-history", {"items_per_page": limit}))

    async def charges(self, number: str) -> list[dict[str, Any]]:
        return N.parse_charges(await self.get(f"/company/{number}/charges"))
