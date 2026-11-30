"""planning.data.gov.uk: no key, Open Government Licence v3.0. Its guidance asks for polite rate-limiting between requests
and has no batch endpoint, so every answer is cached by the caller and a point is asked once."""

from __future__ import annotations

from typing import Any, Self

import httpx

from app.modules.enrich.sources.planning import normalise as N


class PlanningError(Exception):
    pass


class Planning:
    def __init__(self, *, base: str = N.BASE, limiter: Any = None, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._limiter = limiter
        self._c = httpx.AsyncClient(base_url=base, timeout=25.0, transport=transport,
                                    headers={"Accept": "application/json"})  # fmt: skip

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._c.aclose()

    async def _get(self, params: list[tuple[str, Any]]) -> dict[str, Any]:
        if self._limiter:
            await self._limiter.acquire()
        try:
            r = await self._c.get("/entity.json", params=params)
        except httpx.HTTPError as exc:
            raise PlanningError(f"the Planning Data platform could not be reached ({type(exc).__name__})") from exc
        if r.status_code == 422:
            raise PlanningError("the Planning Data platform took too long on that search")
        if r.status_code >= 400:
            raise PlanningError(f"the Planning Data platform answered HTTP {r.status_code}")
        try:
            d = r.json()
        except ValueError as exc:
            raise PlanningError("the Planning Data platform sent something that was not JSON") from exc
        return d if isinstance(d, dict) else {}

    async def constraints(self, lat: float, lon: float) -> list[dict[str, Any]]:
        """What covers this exact point: conservation area, listed building, green belt, flood zone, trees..."""
        params: list[tuple[str, Any]] = [("latitude", f"{lat:.6f}"), ("longitude", f"{lon:.6f}"), ("limit", 100)]
        params += [("dataset", ds) for ds in N.CONSTRAINTS]
        return N.parse_entities(await self._get(params))

    async def applications(self, lat: float, lon: float, km: float = 0.3, limit: int = 20) -> list[dict[str, Any]]:
        """Planning applications within about km of the point."""
        params: list[tuple[str, Any]] = [("geometry", N.square(lat, lon, km)), ("geometry_relation", "intersects"),
                                         ("dataset", "planning-application"), ("limit", limit)]  # fmt: skip
        return N.parse_applications(await self._get(params))
