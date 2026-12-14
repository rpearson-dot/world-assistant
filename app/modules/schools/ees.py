"""Explore Education Statistics (EES), the Department for Education's statistics API: a school's results and pupils,
by its URN (no key, Open Government Licence v3.0).

Each school-level data set is read the same way: its meta (indicators, filters, time periods) once a week, then one
query for the school's rows. Of those, the newest year is kept, and in it the row for all pupils (each filter at its
"Total" option, where it has one). A few headline indicators are picked by their labels; the rest are kept too, so a
page can show more. Suppressed or not-applicable values (z, c, x, low) are left out, never shown as numbers.

The data sets are chosen by phase: key stage 2 for primary schools, key stage 4 for secondary, 16 to 18 for sixth
forms and colleges, and the January census (pupil numbers and characteristics) for every state-funded school.
"""

from __future__ import annotations

import re
from typing import Any, Self

import httpx

from app.version import VERSION

BASE = "https://api.education.gov.uk/statistics"
UA = f"WorldAssistant/{VERSION} (self-hosted home assistant; https://github.com/rpearson-dot/world-assistant)"
ATTRIBUTION = "Explore Education Statistics, Department for Education (Open Government Licence v3.0)"


class EesError(Exception):
    pass


# key, title, data set id, which schools it is for, the headline indicators (each a set of words its label must hold)
DATASETS: list[dict[str, Any]] = [
    {"key": "ks2", "title": "Key stage 2 (end of primary)", "id": "019afee4-e5d0-72f9-9a8f-d7a1a56eac1d", "for": "primary",
     "headline": [("reading", "writing", "maths", "expected"), ("reading", "writing", "maths", "higher"),
                  ("average", "scaled", "reading"), ("average", "scaled", "maths"), ("progress", "reading"), ("progress", "maths")]},
    {"key": "ks4", "title": "Key stage 4 (GCSE)", "id": "19e39901-a96c-be76-b9c2-6af54ae076d2", "for": "secondary",
     "headline": [("attainment 8",), ("progress 8",), ("grade 5", "english", "math"), ("grade 4", "english", "math"),
                  ("ebacc", "average"), ("entering", "ebacc"), ("pupils", "end of key stage 4")]},
    {"key": "1618", "title": "16 to 18 (A level and other)", "id": "019c2960-81e3-70c2-8d65-72c3718ae4fd", "for": "sixth",
     "headline": [("a level", "average", "point"), ("a level", "grade"), ("best 3",), ("applied general", "average"),
                  ("tech level", "average"), ("retention",)]},
    {"key": "census", "title": "Pupils (January census)", "id": "019e7403-4523-7749-b530-159f451dd83c", "for": "all",
     "headline": [("headcount", "pupils"), ("free school meals",), ("first language", "not", "english"),
                  ("first language", "other than english"), ("pupil", "teacher", "ratio")]},
]  # fmt: skip
TOTAL = ("total", "all pupils", "all", "all students", "all schools")
SUPPRESSED = {"z", "c", "x", "low", "u", "ne", "na", "n/a", ":", "~", "supp", ""}


def for_school(s: dict[str, Any]) -> list[dict[str, Any]]:
    """Which data sets apply to a school, from its phase, ages and sixth form."""
    phase = (s.get("phase") or "").lower()
    lo, hi = s.get("low_age") or 0, s.get("high_age") or 0
    sixth = "has a sixth form" in (s.get("sixth_form") or "").lower() or phase == "16 plus" or hi >= 18
    primary = phase in ("primary", "middle deemed primary", "all-through") or (lo <= 7 and hi >= 11)
    secondary = phase in ("secondary", "middle deemed secondary", "all-through") or (lo <= 15 and hi >= 16)
    want = {"all"} | ({"primary"} if primary else set()) | ({"secondary"} if secondary else set()) | ({"sixth"} if sixth else set())
    independent = "independent" in (s.get("type_group") or "").lower()
    return [d for d in DATASETS if d["for"] in want and not (independent and d["key"] == "census")]


def _num(v: Any) -> float | None:
    s = str(v if v is not None else "").strip().lower().replace(",", "")
    if s in SUPPRESSED:
        return None
    try:
        return float(s.rstrip("%"))
    except ValueError:
        return None


def fmt(value: Any, unit: str | None, places: int | None) -> str | None:
    n = _num(value)
    if n is None:
        return None
    p = places if isinstance(places, int) and 0 <= places <= 3 else (0 if n == int(n) else 1)
    s = f"{n:,.{p}f}"
    u = (unit or "").strip()
    return f"£{s}" if u == "£" else f"{s}%" if u == "%" else f"{s} {u}".strip() if u and u not in ("number",) else s


def defaults(meta: dict[str, Any]) -> dict[str, str]:
    """Each filter's "all pupils" option: the one labelled Total (or All ...), when it has one."""
    out = {}
    for f in meta.get("filters") or []:
        opts = f.get("options") or []
        tot = next((o for o in opts if str(o.get("label") or "").strip().lower() in TOTAL), None)
        if tot is None and len(opts) == 1:
            tot = opts[0]
        if tot is not None and f.get("id"):
            out[f["id"]] = tot["id"]
    return out


def pick(results: list[dict[str, Any]], meta: dict[str, Any]) -> tuple[str | None, dict[str, Any]]:
    """The newest year's all-pupils row: (time period label, values by indicator id)."""
    if not results:
        return None, {}
    periods = {str(r.get("timePeriod", {}).get("period")) for r in results}
    newest = max(periods)
    want = defaults(meta)
    best, score = None, -1
    for r in results:
        if str(r.get("timePeriod", {}).get("period")) != newest:
            continue
        fl = r.get("filters") or {}
        sc = sum(1 for k, v in want.items() if fl.get(k) == v) - sum(1 for k, v in fl.items() if k in want and v != want[k]) * 2
        if sc > score:
            best, score = r, sc
    label = next((t.get("label") for t in meta.get("timePeriods") or [] if str(t.get("period")) == newest), newest)
    return label, (best or {}).get("values") or {}


def disadvantaged(results: list[dict[str, Any]], meta: dict[str, Any], period_label: str | None) -> dict[str, Any]:
    """The newest year's row for disadvantaged pupils (those the pupil premium is for): one filter at its "Disadvantaged"
    option and the others at their totals. Empty when the data set has no such breakdown."""
    label = {o["id"]: str(o.get("label") or "").strip().lower() for f in meta.get("filters") or [] for o in f.get("options") or [] if o.get("id")}
    want = defaults(meta)
    period = next((str(t.get("period")) for t in meta.get("timePeriods") or [] if t.get("label") == period_label), None)
    periods = {str(r.get("timePeriod", {}).get("period")) for r in results}
    period = period if period in periods else (max(periods) if periods else None)
    for r in results:
        if str(r.get("timePeriod", {}).get("period")) != period:
            continue
        fl = r.get("filters") or {}
        dis = [k for k, v in fl.items() if label.get(v, "").startswith("disadvantaged")]
        if len(dis) == 1 and all(v == want.get(k, v) for k, v in fl.items() if k not in dis):
            return r.get("values") or {}
    return {}


def headline(ds: dict[str, Any], meta: dict[str, Any], values: dict[str, Any], n: int = 6) -> list[dict[str, Any]]:
    """The indicators worth showing first, as {label, value}; others follow up to n when the headline ones are missing."""
    inds = {i["id"]: i for i in meta.get("indicators") or [] if i.get("id")}
    shown: list[dict[str, Any]] = []
    used: set[str] = set()

    def add(i: dict[str, Any]) -> None:
        v = fmt(values.get(i["id"]), i.get("unit"), i.get("decimalPlaces"))
        if v is not None and i["id"] not in used:
            used.add(i["id"])
            shown.append({"label": i.get("label") or i.get("column") or i["id"], "value": v})

    for words in ds.get("headline") or []:
        for i in inds.values():
            lab = re.sub(r"\s+", " ", str(i.get("label") or "").lower())
            if all(w in lab for w in words):
                add(i)
                break
    for i in inds.values():
        if len(shown) >= n:
            break
        add(i)
    return shown[:n]


def all_values(meta: dict[str, Any], values: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for i in meta.get("indicators") or []:
        v = fmt(values.get(i.get("id")), i.get("unit"), i.get("decimalPlaces"))
        if v is not None:
            out.append({"label": i.get("label") or i.get("column"), "value": v})
    return out


class Ees:
    def __init__(self, *, base: str = BASE, limiter: Any = None, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._limiter = limiter
        self._c = httpx.AsyncClient(base_url=base, timeout=30.0, transport=transport,
                                    headers={"Accept": "application/json", "User-Agent": UA})  # fmt: skip

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._c.aclose()

    async def _send(self, method: str, path: str, **kw: Any) -> Any:
        if self._limiter:
            await self._limiter.acquire(max_wait=20.0)
        try:
            r = await self._c.request(method, path, **kw)
        except httpx.HTTPError as exc:
            raise EesError(f"Explore Education Statistics could not be reached ({type(exc).__name__})") from exc
        if r.status_code == 404:
            return None
        if r.status_code >= 400:
            raise EesError(f"Explore Education Statistics answered HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError as exc:
            raise EesError("Explore Education Statistics sent something that was not JSON") from exc

    async def meta(self, dataset_id: str) -> dict[str, Any]:
        d = await self._send("GET", f"/v1/data-sets/{dataset_id}/meta", params=[("types", "Filters"), ("types", "Indicators"), ("types", "TimePeriods")])
        return d if isinstance(d, dict) else {}

    async def school(self, dataset_id: str, urn: int, indicators: list[str]) -> list[dict[str, Any]]:
        """Every row for one school (all years, all breakdowns)."""
        body = {"criteria": {"locations": {"eq": {"level": "SCH", "urn": str(urn)}}}, "indicators": indicators, "pageSize": 1000}
        d = await self._send("POST", f"/v1/data-sets/{dataset_id}/query", json=body)
        return list((d or {}).get("results") or [])
