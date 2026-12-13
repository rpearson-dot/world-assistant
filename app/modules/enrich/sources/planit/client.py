"""PlanIt (planit.org.uk): planning applications from local councils' own planning portals, gathered in one place.

planning.data.gov.uk's planning-application dataset is still incomplete (a handful of councils), so applications come
from PlanIt, a long-running, free, volunteer-run aggregator that reads about 420 UK councils' planning portals and links
each application back to the council's own page. It asks to be used gently: no key, an identifiable User-Agent, and it
rate-limits (HTTP 429). So a point is asked at most once a week (the caller caches), at most one request every five
seconds, and an answer of 429 means stop and say so.
"""

from __future__ import annotations

import math
from typing import Any, Self

import httpx

from app.version import VERSION

BASE = "https://www.planit.org.uk"
UA = f"WorldAssistant/{VERSION} (self-hosted home assistant; https://github.com/rpearson-dot/world-assistant)"
PAUSE_S = 3600  # after "too many requests", nobody asks for an hour
ATTRIBUTION = "Planning applications gathered from councils' planning portals by PlanIt (planit.org.uk)"


class PlanItError(Exception):
    pass


def _s(v: Any, n: int = 200) -> str | None:
    s = " ".join(str(v).split()) if v is not None else ""
    return s[:n] or None


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def _https(url: Any) -> str | None:
    u = _s(url, 400)
    return u if u and u.startswith(("https://", "http://")) else None


def parse(d: Any, lat: float, lon: float) -> list[dict[str, Any]]:
    """PlanIt's /api/applics/json answer as plain dicts, nearest first. Every field is optional."""
    rows = (d or {}).get("records") if isinstance(d, dict) else None
    out = []
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        rlat, rlon = _f(r.get("location_y") or r.get("lat")), _f(r.get("location_x") or r.get("lng"))
        km = (round(math.hypot((rlat - lat) * 111.32, (rlon - lon) * 111.32 * math.cos(math.radians(lat))), 2)
              if rlat is not None and rlon is not None else None)  # fmt: skip
        name = _s(r.get("name"), 120)
        out.append({
            "reference": _s(r.get("uid"), 60), "authority": _s(r.get("area_name"), 80),
            "description": _s(r.get("description"), 300), "address": _s(r.get("address"), 200),
            "postcode": _s(r.get("postcode"), 10), "type": _s(r.get("app_type"), 40), "size": _s(r.get("app_size"), 20),
            "state": _s(r.get("app_state"), 40), "decision": _s(r.get("decision"), 80),
            "received": _s(r.get("start_date"), 10), "decided": _s(r.get("decided_date"), 10),
            "km": km, "council_url": _https(r.get("link")),
            "url": _https(r.get("url")) or (f"{BASE}/planapplic/{name}/" if name else None),
        })  # fmt: skip
    out.sort(key=lambda a: (a["km"] is None, a["km"] or 0, a["received"] or ""))
    return out


def words(apps: list[dict[str, Any]], km: float, days: int) -> str:
    if not apps:
        return f"No planning applications within {km:g} km in the last {days // 30} months (from PlanIt)."
    open_n = sum(1 for a in apps if (a.get("state") or "").lower() in ("undecided", "pending", "current"))
    councils = sorted({a["authority"] for a in apps if a.get("authority")})
    return (f"{len(apps)} planning application(s) within {km:g} km in the last {days // 30} months"
            + (f", {open_n} not yet decided" if open_n else "")
            + (f" ({', '.join(councils)})" if councils else "") + ".")  # fmt: skip


def item(a: dict[str, Any]) -> dict[str, Any]:
    """One application as a section item: what, where, its state, and the council's own page."""
    bits = [x for x in (a.get("reference"), a.get("decision") or a.get("state"), a.get("received") and f"received {a['received']}",
                        a.get("km") is not None and f"{a['km']} km") if x]  # fmt: skip
    return {"label": (a.get("description") or a.get("address") or a.get("reference") or "Planning application")[:140],
            "text": ", ".join(bits) + (f". {a['address']}" if a.get("address") else ""),
            "url": a.get("council_url") or a.get("url")}  # fmt: skip


class PlanIt:
    def __init__(self, *, base: str = BASE, limiter: Any = None, cooldown: Any = None,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:  # fmt: skip
        self._limiter, self._cool = limiter, cooldown
        self._c = httpx.AsyncClient(base_url=base, timeout=45.0, transport=transport,
                                    headers={"Accept": "application/json", "User-Agent": UA})  # fmt: skip

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._c.aclose()

    async def near(self, lat: float, lon: float, km: float = 0.5, days: int = 365, limit: int = 30) -> list[dict[str, Any]]:
        """Applications received in the last `days` within `km` of a point, nearest first. The point is rounded to about
        100 m, so nearby questions share one answer."""
        if self._cool is not None and (why := await self._cool.blocked()):
            raise PlanItError(f"PlanIt is not being asked: {why}")
        if self._limiter:
            await self._limiter.acquire(max_wait=20.0)
        params = {"lat": f"{lat:.3f}", "lng": f"{lon:.3f}", "krad": f"{km:g}", "recent": days, "pg_sz": limit,
                  "sort": "-start_date"}  # fmt: skip
        try:
            r = await self._c.get("/api/applics/json", params=params)
        except httpx.HTTPError as exc:
            raise PlanItError(f"PlanIt could not be reached ({type(exc).__name__})") from exc
        if r.status_code == 429:
            if self._cool is not None:
                await self._cool.start(PAUSE_S)  # every caller stops asking for a while
            raise PlanItError("PlanIt says it has been asked too often; it will be asked again later")
        if r.status_code >= 400:
            raise PlanItError(f"PlanIt answered HTTP {r.status_code}")
        try:
            return parse(r.json(), lat, lon)
        except ValueError as exc:
            raise PlanItError("PlanIt sent something that was not JSON") from exc
