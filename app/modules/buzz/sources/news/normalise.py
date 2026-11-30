"""News coverage of an area, reduced to when it was published and whether the headline is about an incident. Headlines are
read to be counted and are not kept."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from app.modules.buzz import tone as T

_GDELT = re.compile(r"^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})Z$")
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})")


def _dt(m: re.Match[str] | None) -> datetime | None:
    if not m:
        return None
    try:
        return datetime(*(int(x) for x in m.groups()), tzinfo=UTC)  # type: ignore[arg-type]
    except ValueError:
        return None


def parse_gdelt(d: Any) -> list[dict[str, Any]]:
    out = []
    for a in (d or {}).get("articles") or []:
        at = _dt(_GDELT.match(str(a.get("seendate") or "")))
        if at:
            out.append({"at": at, "kinds": T.incident_terms(str(a.get("title") or ""))})
    return out


def parse_guardian(d: Any) -> list[dict[str, Any]]:
    out = []
    for r in ((d or {}).get("response") or {}).get("results") or []:
        at = _dt(_ISO.match(str(r.get("webPublicationDate") or "")))
        if at:
            out.append({"at": at, "kinds": T.incident_terms(str(r.get("webTitle") or ""))})
    return out


def summary(items: list[dict[str, Any]], since: datetime) -> dict[str, int]:
    """How many pieces since a time, and how many of those are about an incident."""
    mine = [i for i in items if i["at"] >= since]
    return {"n": len(mine), "incident": sum(1 for i in mine if i["kinds"])}
