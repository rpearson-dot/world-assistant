"""OpenStreetMap through the Overpass API (https://overpass-api.de; data © OpenStreetMap contributors, ODbL): the big
venues around home (stadiums, arenas, racecourses: weekly) and the car parks around a point (kept a week per spot).

Overpass is free and shared: an identifiable User-Agent, one query at a time, and answers kept, as its usage policy asks.
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from app.geoquery import haversine_km
from app.version import VERSION

OVERPASS = "https://overpass-api.de/api/interpreter"
UA = f"WorldAssistant/{VERSION} (self-hosted home assistant; https://github.com/rpearson-dot/world-assistant)"
BIG = 5000  # people: a venue this size changes the roads and trains around it on event days
NAME_KEYS = ("name", "alt_name", "old_name", "official_name", "short_name", "loc_name")


class OverpassError(Exception):
    pass


async def ask(query: str, client: httpx.AsyncClient | None = None) -> list[dict[str, Any]]:
    own = client is None
    client = client or httpx.AsyncClient(timeout=90.0, headers={"User-Agent": UA})
    try:
        r = await client.post(OVERPASS, data={"data": query})
        if r.status_code == 429:
            raise OverpassError("Overpass is busy (429): asked again later")
        r.raise_for_status()
        return list(r.json().get("elements") or [])
    except (httpx.HTTPError, ValueError) as exc:
        raise OverpassError(f"Overpass could not be read ({type(exc).__name__})") from exc
    finally:
        if own:
            await client.aclose()


def venues_query(lat: float, lon: float, km: float) -> str:
    a = f"(around:{int(km * 1000)},{lat:.5f},{lon:.5f})"
    return ("[out:json][timeout:60];("
            f'nwr["leisure"="stadium"]["name"]{a};'
            f'nwr["building"="stadium"]["name"]{a};'
            f'nwr["leisure"="track"]["sport"="horse_racing"]["name"]{a};'
            f'nwr["amenity"~"^(events_venue|exhibition_centre|conference_centre|arts_centre|theatre|nightclub)$"]["capacity"]["name"]{a};'
            f'nwr["leisure"~"^(sports_centre|sports_hall)$"]["capacity"]["name"]{a};'
            ");out center tags;")  # fmt: skip


def parking_query(lat: float, lon: float, metres: int) -> str:
    return f'[out:json][timeout:30];nwr["amenity"="parking"](around:{metres},{lat:.5f},{lon:.5f});out center tags;'


def _point(el: dict[str, Any]) -> tuple[float, float] | None:
    if "lat" in el and "lon" in el:
        return float(el["lat"]), float(el["lon"])
    c = el.get("center") or {}
    return (float(c["lat"]), float(c["lon"])) if "lat" in c and "lon" in c else None


def capacity(v: Any) -> int | None:
    m = re.search(r"\d[\d,. ]*", str(v or ""))
    if not m:
        return None
    digits = re.sub(r"\D", "", m.group(0))
    return int(digits) if digits and len(digits) < 7 else None


def kind_of(t: dict[str, str]) -> str:
    if t.get("sport") == "horse_racing" or t.get("leisure") == "track":
        return "racecourse"
    if t.get("leisure") == "stadium" or t.get("building") == "stadium":
        return "stadium"
    if t.get("leisure") in ("sports_centre", "sports_hall"):
        return "arena"
    return {"events_venue": "events venue", "exhibition_centre": "exhibition centre", "conference_centre": "conference centre",
            "theatre": "theatre", "arts_centre": "arts centre", "nightclub": "club"}.get(t.get("amenity", ""), "venue")  # fmt: skip


def venues(elements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The big ones: at least BIG people, or a stadium or racecourse whose size is not given. One per place (a stadium
    drawn twice, as grounds and as building, is one)."""
    out: list[dict[str, Any]] = []
    for el in elements:
        t, pt = el.get("tags") or {}, _point(el)
        if not pt or not t.get("name"):
            continue
        cap, kind = capacity(t.get("capacity")), kind_of(t)
        if not ((cap or 0) >= BIG or (cap is None and kind in ("stadium", "racecourse"))):
            continue
        names = sorted({t[k].strip() for k in NAME_KEYS if t.get(k)} | {x.strip() for k in NAME_KEYS for x in str(t.get(k) or "").split(";") if x.strip()})
        v = {"id": f"{el.get('type')}/{el.get('id')}", "name": t["name"].strip(), "names": names, "kind": kind,
             "sport": t.get("sport"), "capacity": cap, "lat": pt[0], "lon": pt[1]}  # fmt: skip
        same = next((o for o in out if haversine_km((o["lat"], o["lon"]), pt) < 0.4 and (o["name"].lower() == v["name"].lower()
                     or set(map(str.lower, o["names"])) & set(map(str.lower, names)))), None)  # fmt: skip
        if same:
            same["capacity"] = same["capacity"] or cap
            same["names"] = sorted(set(same["names"]) | set(names))
            continue
        out.append(v)
    return out


def _payment(t: dict[str, str]) -> tuple[list[str], str | None]:
    """How you pay (from payment:* tags), and a RingGo location code if one is tagged."""
    ways = sorted({k.split(":", 1)[1].replace("_", " ") for k, v in t.items() if k.startswith("payment:") and v == "yes"
                   and "ringgo" not in k.lower()})
    ringgo = None
    for k, v in t.items():
        if "ringgo" in k.lower() or "ringgo" in v.lower():
            if "ringgo" not in [w.lower() for w in ways]:
                ways.append("RingGo")
            code = re.search(r"\b\d{3,6}\b", v) if "ringgo" in k.lower() else None
            ringgo = ringgo or (code.group(0) if code else None)
    return ways, ringgo


def car_parks(elements: list[dict[str, Any]], at: tuple[float, float]) -> list[dict[str, Any]]:
    """The car parks the public may use, nearest first (private ones left out; customers-only ones say so)."""
    out = []
    for el in elements:
        t, pt = el.get("tags") or {}, _point(el)
        if not pt or t.get("access") in ("private", "no", "permit", "residents") or t.get("parking") in ("garage_boxes", "carports"):
            continue
        ways, ringgo = _payment(t)
        out.append({"id": f"{el.get('type')}/{el.get('id')}", "name": t.get("name") or None, "lat": pt[0], "lon": pt[1],
                    "km": round(haversine_km(at, pt), 2), "type": t.get("parking") or None, "fee": t.get("fee") or None,
                    "charge": t.get("charge") or None, "capacity": capacity(t.get("capacity")),
                    "disabled": capacity(t.get("capacity:disabled")), "max_stay": t.get("maxstay") or None,
                    "hours": t.get("opening_hours") or None, "operator": t.get("operator") or None,
                    "customers_only": t.get("access") == "customers", "park_and_ride": t.get("park_ride") not in (None, "no"),
                    "pay_by": ways, "ringgo_code": ringgo})  # fmt: skip
    return sorted(out, key=lambda c: c["km"])


def cache_key(prefix: str, lat: float, lon: float, extra: Any) -> str:
    return f"wa:bigevents:{prefix}:{lat:.3f}:{lon:.3f}:{json.dumps(extra)}"
