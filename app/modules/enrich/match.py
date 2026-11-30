"""Matching a business to a register entry, and nothing else: pure functions, no network, no database.

A food-hygiene record knows a trading name ("The Crown") and a postcode. Companies House knows a legal name
("Crown Inns of Epsom Ltd") and a registered office, which is often an accountant's. So a match is never certain, and
this says how sure it is: `exact`, `likely` or `possible`. The page shows a match as a match, never as a fact.
"""

from __future__ import annotations

import re
from typing import Any

_PC = re.compile(r"[A-Z]{1,2}\d[A-Z\d]?\d[A-Z]{2}")
_SUFFIX = {"ltd", "limited", "plc", "llp", "lp", "llc", "inc", "co", "company", "uk", "cic", "cio"}
_STOP = {"the", "and", "of", "a", "an", "at", "in", "on", "restaurant", "restaurants", "cafe", "bar", "pub", "shop",
         "takeaway", "kitchen", "group", "holdings", "services", "trading", "t", "as"}  # fmt: skip


def compact_pc(v: Any) -> str | None:
    """A postcode without its space, upper case; None when it is not one."""
    pc = re.sub(r"\s+", "", str(v or "")).upper()
    return pc if _PC.fullmatch(pc) else None


def pretty_pc(v: Any) -> str | None:
    pc = compact_pc(v)
    return f"{pc[:-3]} {pc[-3:]}" if pc else None


def outward(v: Any) -> str | None:
    pc = compact_pc(v)
    return pc[:-3] if pc else None


def tokens(name: Any, *, drop_stop: bool = True) -> list[str]:
    """The words of a name that tell it apart: lower case, no punctuation, no 'Ltd', 'the' or '&'."""
    s = str(name or "").lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    out = [w for w in s.split() if w not in _SUFFIX]
    return [w for w in out if w not in _STOP] if drop_stop else out


def name_score(a: Any, b: Any) -> float:
    """How alike two names are, 0 to 1: the shared words over the shorter name's words (so 'Crown' is in 'Crown Inns
    of Epsom'), tempered by how many words the longer one has that the shorter does not."""
    ta, tb = set(tokens(a)), set(tokens(b))
    if not ta or not tb:
        return 0.0
    shared = len(ta & tb)
    if not shared:
        return 0.0
    contain = shared / min(len(ta), len(tb))
    jaccard = shared / len(ta | tb)
    return round(0.7 * contain + 0.3 * jaccard, 3)


def confidence(score: float, same_postcode: bool, same_outward: bool = False) -> str | None:
    """How sure a match is. A postcode in common matters most; a name alone is only ever 'possible'."""
    if same_postcode:
        if score >= 0.9:
            return "exact"
        if score >= 0.5:
            return "likely"
        return None
    if same_outward and score >= 0.9:
        return "likely"
    if score >= 0.9:
        return "possible"
    return None


RANK = {"exact": 3, "likely": 2, "possible": 1}


def best(name: str, postcode: str | None, candidates: list[dict[str, Any]],
         *, name_key: str = "name", pc_key: str = "postcode", limit: int = 3) -> list[dict[str, Any]]:  # fmt: skip
    """The candidates that match, best first, each with its score and confidence."""
    want = compact_pc(postcode)
    out = []
    for c in candidates:
        have = compact_pc(c.get(pc_key))
        s = name_score(name, c.get(name_key))
        conf = confidence(s, bool(want and have == want), bool(want and have and outward(want) == outward(have)))
        if conf:
            out.append({**c, "score": s, "confidence": conf})
    out.sort(key=lambda c: (-RANK[c["confidence"]], -c["score"]))
    return out[:limit]


def subject_key(name: Any, town_or_postcode: Any = None) -> str:
    """A stable key for a place that gets press mentions: its name words and where it is."""
    words = "-".join(tokens(name, drop_stop=False)) or "unnamed"
    where = outward(town_or_postcode) or "-".join(tokens(town_or_postcode, drop_stop=False))
    return f"{words}@{where}".lower()[:120]
