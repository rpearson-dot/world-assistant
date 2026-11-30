"""The Charity Commission's Register of Charities API (England and Wales): free, with a subscription key from
api-portal.charitycommission.gov.uk, kept in the charity_commission_api_key secret and sent in a header (never in a
URL, so an error cannot carry it)."""

from __future__ import annotations

from typing import Any, Self
from urllib.parse import quote

import httpx

from app.modules.enrich.sources.charity import normalise as N

BASE = "https://api.charitycommission.gov.uk/register/api"


class CharityError(Exception):
    pass


class CharityCommission:
    def __init__(self, key: str, *, base: str = BASE, limiter: Any = None,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:  # fmt: skip
        self._key = key
        self._limiter = limiter
        self._c = httpx.AsyncClient(base_url=base, timeout=20.0, transport=transport,
                                    headers={"Ocp-Apim-Subscription-Key": key, "Accept": "application/json"})  # fmt: skip

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._c.aclose()

    async def _get(self, path: str) -> Any:
        if not self._key:
            raise CharityError("the Charity Commission is not set up: add charity_commission_api_key")
        if self._limiter:
            await self._limiter.acquire()
        try:
            r = await self._c.get(path)
        except httpx.HTTPError as exc:
            raise CharityError(f"the Charity Commission could not be reached ({type(exc).__name__})") from exc
        if r.status_code == 404:
            return None
        if r.status_code in (401, 403):
            raise CharityError(f"the Charity Commission refused the key (HTTP {r.status_code})")
        if r.status_code >= 400:
            raise CharityError(f"the Charity Commission answered HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError as exc:
            raise CharityError("the Charity Commission sent something that was not JSON") from exc

    async def search(self, name: str) -> list[dict[str, Any]]:
        return N.parse_search(await self._get(f"/searchCharityName/{quote(name[:100], safe='')}"))

    async def details(self, number: str, suffix: int = 0) -> dict[str, Any]:
        return N.parse_details(await self._get(f"/charitydetails/{int(number)}/{int(suffix)}"))

    async def trustees(self, number: str, suffix: int = 0) -> list[dict[str, Any]]:
        return N.parse_trustees(await self._get(f"/charitytrusteenamesV2/{int(number)}/{int(suffix)}"))
