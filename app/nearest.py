"""Choosing between places that share a name: match quality first, then the nearest, asking when it is not clear."""

from __future__ import annotations

import re
from typing import Any

from app.geoquery import haversine_km

_DROP = re.compile(r"[^a-z0-9 ]+")
NEAR_KM = 25.0  # a named station this close, and well clear of the others, is taken without asking
CLEAR_FACTOR = 3.0  # "well clear": the next one is at least this many times further away


def norm(name: str) -> str:
    """Lower case, no punctuation, no "rail station"/"station" ending: "St. Pancras Station" is "st pancras"."""
    s = " ".join(_DROP.sub(" ", name.lower().replace("&", " and ")).split())
    for tail in (" rail station", " railway station", " station"):
        s = s.removesuffix(tail)
    return s


def rank(
    rows: list[dict[str, Any]], query: str, ref: tuple[float, float] | None
) -> list[dict[str, Any]]:
    """Stations matching the words asked for, best first: exact name, then names starting with them, then names
    containing every word; within each, the nearer to `ref` first. Each row gets `km` when `ref` is given."""
    q = norm(query)
    if not q:
        return []
    words = q.split()
    out: list[dict[str, Any]] = []
    for r in rows:
        n = norm(r["name"])
        tier = (
            0
            if n == q
            else 1
            if n.startswith(q)
            else 2
            if all(w in n.split() for w in words)
            else None
        )
        if tier is None:
            continue
        km = round(haversine_km(ref, (r["lat"], r["lon"])), 1) if ref else None
        out.append({**r, "tier": tier, "km": km})
    out.sort(key=lambda r: (r["tier"], r["km"] if r["km"] is not None else 0.0, r["name"]))
    return out


def best_group(ranked: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The stations in the best tier: a station named exactly beats ones that merely contain the words. Except that when
    the exact ones are all far away (further than NEAR_KM) and a partial match is near, the near ones join the group, so
    "Waterloo" from Surrey is London Waterloo, not a Waterloo in Merseyside."""
    if not ranked:
        return []
    top = ranked[0].get("tier", 0)
    best = [r for r in ranked if r.get("tier", 0) == top]
    if best[0].get("km") is not None and best[0]["km"] > NEAR_KM:
        near = [
            r
            for r in ranked
            if r.get("tier", 0) > top and r.get("km") is not None and r["km"] <= NEAR_KM
        ]
        if near:
            return sorted(near + best, key=lambda r: (r["km"], r["name"]))
    return best


def clear_winner(group: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The one to take without asking, or None when the person should be asked which."""
    if len(group) == 1:
        return group[0]
    if len(group) > 1 and group[0].get("km") is not None:
        first, second = group[0]["km"], group[1]["km"]
        if first <= NEAR_KM and second >= CLEAR_FACTOR * max(first, 0.5):
            return group[0]
    return None


def describe_where(
    name: str, locality: str | None, district: str | None, county: str | None
) -> str:
    """Where a station is, in words that tell two of one name apart: "Epsom and Ewell, Surrey". The locality is left out
    when it only repeats the station's own name; a part that repeats an earlier one is dropped."""
    seen = {norm(name)}
    parts: list[str] = []
    for part in (locality, district, county):
        if part and norm(part) not in seen:
            seen.add(norm(part))
            parts.append(part.strip())
    return ", ".join(parts)
