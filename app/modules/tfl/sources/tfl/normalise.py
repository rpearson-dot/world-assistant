"""Turn TfL ArrivalDepartures records into departures. Parsing is deliberately tolerant:
the field names below are the documented ones, and anything missing becomes None."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from app.modules.nr.sources.rail.model import Departure


def parse_time(value: Any, naive_tz: str = "Europe/London") -> datetime | None:
    """ISO time to an aware datetime. A time with no zone is read as naive_tz local time."""
    if not isinstance(value, str) or not value or value.startswith("0001-"):
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    return dt.replace(tzinfo=ZoneInfo(naive_tz)) if dt.tzinfo is None else dt.astimezone(UTC)


def _s(rec: dict[str, Any], *keys: str) -> str | None:
    for k in keys:
        v = rec.get(k)
        if isinstance(v, str) and v:
            return v
    return None


def parse_departures(
    records: Sequence[dict[str, Any]], naive_tz: str = "Europe/London"
) -> list[Departure]:
    out = []
    for r in records:
        out.append(
            Departure(
                station=_s(r, "stationName"),
                line=_s(r, "lineName", "lineId"),
                destination=_s(r, "destinationName"),
                platform=_s(r, "platformName"),
                scheduled=parse_time(r.get("scheduledTimeOfDeparture"), naive_tz),
                expected=parse_time(r.get("estimatedTimeOfDeparture"), naive_tz),
                status=_s(r, "departureStatus"),
                cause=_s(r, "cause"),
            )
        )
    return out


def parse_arrivals(
    records: Sequence[dict[str, Any]], naive_tz: str = "Europe/London"
) -> list[Departure]:
    """Live arrival predictions (Tube/DLR/Overground/Elizabeth line) as departures. Each prediction carries an
    `expectedArrival`; there is no scheduled time or departure status, so those stay None."""
    out = []
    for r in records:
        out.append(
            Departure(
                station=_s(r, "stationName"),
                line=_s(r, "lineName", "lineId"),
                destination=_s(r, "destinationName", "towards"),
                platform=_s(r, "platformName"),
                scheduled=None,
                expected=parse_time(r.get("expectedArrival"), naive_tz),
                status=None,
                cause=None,
                service=_s(r, "vehicleId"),
            )
        )
    return out


def parse_vehicle_stops(
    records: Sequence[dict[str, Any]], station: str | None = None, naive_tz: str = "Europe/London"
) -> list[dict[str, Any]]:
    """One vehicle's predicted arrivals, soonest first, as the stops it has still to make. When `station` (a stop id)
    is among them, stops before it are dropped, so the list starts where the person gets on."""
    rows = []
    for r in records:
        when = parse_time(r.get("expectedArrival"), naive_tz)
        name = _s(r, "stationName")
        if when is None or name is None:
            continue
        rows.append({"id": _s(r, "naptanId"), "name": name, "platform": _s(r, "platformName"), "expected": when})
    rows.sort(key=lambda x: x["expected"])
    if station:
        i = next((i for i, x in enumerate(rows) if x["id"] == station), None)
        if i is not None:
            rows = rows[i:]
    return [{**x, "expected": x["expected"].isoformat()} for x in rows]


def select(
    deps: Sequence[Departure], *, include: Sequence[str], exclude: Sequence[str], now: datetime,
    limit: int,
) -> list[Departure]:  # fmt: skip
    """Keep upcoming departures matching the filter, soonest first. `include` and `exclude` both match the destination
    or, where the service lists its later stops, any stop it calls at (by name or three-letter code): "Worcester Park"
    finds the trains that call there on the way to somewhere else, and excluding it drops them."""
    inc = [s.lower() for s in include if s]
    exc = [s.lower() for s in exclude if s]

    def hits(d: Departure, terms: list[str]) -> bool:
        dest = (d.destination or "").lower()
        return any(s in dest for s in terms) or any(
            s in str(c.get("name") or "").lower() or s == str(c.get("crs") or "").lower() for c in d.calling for s in terms
        )

    kept = []
    for d in deps:
        if inc and not hits(d, inc):
            continue
        if exc and hits(d, exc):
            continue
        when = d.when
        if when is None or (when - now).total_seconds() < -60:  # already gone
            continue
        kept.append(d)
    kept.sort(key=lambda d: d.when or now)
    return kept[: max(limit, 0)]


def summarise_status(lines: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for ln in lines:
        statuses = ln.get("lineStatuses") or []
        first = statuses[0] if statuses and isinstance(statuses[0], dict) else {}
        out.append({"id": ln.get("id"), "name": ln.get("name"), "mode": ln.get("modeName"),
                    "status": first.get("statusSeverityDescription"),
                    "severity": first.get("statusSeverity"), "reason": first.get("reason")})  # fmt: skip
    return out
