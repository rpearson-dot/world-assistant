"""The heat pump's electricity by the hour, from the Ecodan's own consumption counters (read through MELCloud every ten
minutes), for the energy flow and the planner (`ecodan.energy_hours`). MELCloud's counters run up through the day and
start again at the day's end, so each step between two readings is the energy used then; a step that goes down is a
restart. A step is shared across the hours it covers. Gaps too long to say anything about are left out."""

from __future__ import annotations

import itertools
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text

MAX_GAP = timedelta(hours=3)  # a longer silence says nothing about when the energy was used


def _floor(t: datetime) -> datetime:
    return t.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def hourly(readings: list[dict[str, Any]]) -> list[tuple[datetime, float]]:
    """[(hour start, kWh)] from [{device, at, kwh}]: the counter's readings (heating plus hot water consumed so far
    today), any order, one or more heat pumps. Pure."""
    by_dev: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in readings:
        if r.get("kwh") is not None and r.get("at") is not None:
            by_dev[str(r.get("device"))].append(r)
    out: dict[datetime, float] = defaultdict(float)
    for rs in by_dev.values():
        rs.sort(key=lambda r: r["at"])
        for prev, cur in itertools.pairwise(rs):
            a, b = prev["at"], cur["at"]
            if b <= a or b - a > MAX_GAP:
                continue
            step = float(cur["kwh"]) - float(prev["kwh"])
            if step < 0:  # the counter restarted: what it holds now was used since
                step = float(cur["kwh"])
            if step <= 0:
                continue
            total = (b - a).total_seconds()
            t = a
            while t < b:  # share the step across the hours it covers, by time
                end = min(b, _floor(t) + timedelta(hours=1))
                out[_floor(t)] += step * (end - t).total_seconds() / total
                t = end
    return sorted((h, round(v, 4)) for h, v in out.items())


async def hours(engine: Any, start: datetime, end: datetime) -> list[tuple[datetime, float]]:
    """`ecodan.energy_hours`: the heat pump's kWh in each hour between start and end, [] when it has none."""
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT device, at, COALESCE(heating_in_kwh, 0) + COALESCE(water_in_kwh, 0) AS kwh FROM ecodan_reading "
            "WHERE at >= :s AND at < :e AND (heating_in_kwh IS NOT NULL OR water_in_kwh IS NOT NULL) ORDER BY at"),
            {"s": start - MAX_GAP, "e": end})).mappings().all()  # fmt: skip
    return [(h, v) for h, v in hourly([dict(r) for r in rows]) if start <= h < end]
