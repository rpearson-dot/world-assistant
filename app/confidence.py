"""How far to trust a finding: low, medium or high, with the reasons, so a reader can see why and disagree.

Not a percentage: the evidence is too uneven for one to mean anything. Each module adds up points for and against from what it
knows (how many different accounts, whether an official register agrees, how good a name match was) and this turns the total into
a level. The same shape is used by every module that reports one, so a page can show any of them the same way.
"""

from __future__ import annotations

from typing import Any

HIGH_AT = 4
MEDIUM_AT = 1
ORDER = {"low": 0, "medium": 1, "high": 2}


def rate(reasons: list[tuple[int, str]], cap: str | None = None) -> dict[str, Any]:
    """{level, score, reasons}: `reasons` are (points, words), the points negative when they count against. `cap` stops a level
    going above it (a lead that has not been confirmed is never "high")."""
    score = sum(p for p, _ in reasons)
    level = "high" if score >= HIGH_AT else "medium" if score >= MEDIUM_AT else "low"
    if cap and ORDER[level] > ORDER.get(cap, 2):
        level = cap
    return {"level": level, "score": score, "reasons": [t for _, t in sorted(reasons, key=lambda r: -abs(r[0]))]}


def at_least(c: dict[str, Any] | None, level: str) -> bool:
    return bool(c) and ORDER.get(str(c["level"]), 0) >= ORDER[level]


def from_match(kind: str) -> dict[str, Any]:
    """A name match as the registers report it ('exact', 'likely', 'possible') in the same shape."""
    pts = {"exact": 4, "likely": 2, "possible": 0}.get(kind, 0)
    return rate([(pts, f"name and postcode match: {kind}")])
