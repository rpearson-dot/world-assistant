"""planning.data.gov.uk (the Planning Data platform, Open Government Licence v3.0) as plain dicts. Pure.

An empty answer never means "no constraints": the platform says its coverage varies by area, so a page says
"none found in the data", not "none".
"""

from __future__ import annotations

import math
from typing import Any

BASE = "https://www.planning.data.gov.uk"
ATTRIBUTION = "Planning Data, licensed under the Open Government Licence v3.0 (Crown copyright)"

# dataset id -> (words for a page, how much it matters: 1 = worth saying first)
CONSTRAINTS: dict[str, tuple[str, int]] = {
    "conservation-area": ("Conservation area", 1),
    "listed-building-outline": ("Listed building", 1),
    "listed-building": ("Listed building", 1),
    "locally-listed-building": ("Locally listed building", 2),
    "scheduled-monument": ("Scheduled monument", 1),
    "article-4-direction-area": ("Article 4 direction (some permitted development rights removed)", 2),
    "tree-preservation-zone": ("Tree preservation order", 2),
    "flood-risk-zone": ("Flood risk zone", 1),
    "green-belt": ("Green belt", 1),
    "world-heritage-site": ("World heritage site", 1),
    "site-of-special-scientific-interest": ("Site of special scientific interest", 2),
}


def _s(v: Any, n: int = 200) -> str | None:
    s = str(v).strip() if v is not None else ""
    return s[:n] or None


def parse_entities(d: Any) -> list[dict[str, Any]]:
    """/entity.json: each entity's dataset, name, reference, start date and its own page."""
    out, seen = [], set()
    for e in (d or {}).get("entities") or []:
        ds = _s(e.get("dataset"), 60)
        label, rank = CONSTRAINTS.get(ds or "", (None, 3))
        if not ds or label is None:
            continue
        key = (label, e.get("name") or e.get("reference"))
        if key in seen:
            continue
        seen.add(key)
        grade = _s(e.get("listed-building-grade"), 20)
        out.append({"dataset": ds, "kind": label, "name": _s(e.get("name")), "reference": _s(e.get("reference"), 60),
                    "since": _s(e.get("start-date"), 10), "grade": grade, "rank": rank,
                    "url": f"{BASE}/entity/{e['entity']}" if e.get("entity") else None})  # fmt: skip
    out.sort(key=lambda x: (x["rank"], x["kind"]))
    return out


def parse_applications(d: Any) -> list[dict[str, Any]]:
    """Planning applications near a point. The platform's fields are optional, so every one is."""
    out = []
    for e in (d or {}).get("entities") or []:
        out.append({"reference": _s(e.get("reference"), 60), "name": _s(e.get("name") or e.get("description"), 160),
                    "decision": _s(e.get("decision"), 60), "received": _s(e.get("start-date"), 10),
                    "decided": _s(e.get("decision-date"), 10), "address": _s(e.get("address-text"), 160),
                    "url": _s(e.get("documentation-url"), 300) or (f"{BASE}/entity/{e['entity']}" if e.get("entity") else None)})  # fmt: skip
    return out


def square(lat: float, lon: float, km: float) -> str:
    """A square of half-width km around a point, as WKT (longitude then latitude, closed)."""
    dlat = km / 111.2
    dlon = km / (111.2 * max(0.1, math.cos(math.radians(lat))))
    pts = [(lon - dlon, lat - dlat), (lon + dlon, lat - dlat), (lon + dlon, lat + dlat), (lon - dlon, lat + dlat),
           (lon - dlon, lat - dlat)]  # fmt: skip
    return "POLYGON((" + ",".join(f"{x:.6f} {y:.6f}" for x, y in pts) + "))"


def constraint_words(items: list[dict[str, Any]]) -> str:
    if not items:
        return "No constraints found in the Planning Data platform here (its coverage varies by area)."
    parts = []
    for i in items[:6]:
        extra = f" (grade {i['grade']})" if i.get("grade") else ""
        parts.append(f"{i['kind']}: {i['name']}{extra}" if i.get("name") else f"{i['kind']}{extra}")
    return "; ".join(parts) + "."
