"""Hourly energy from a meter that counts up through the day and starts again at its end (a "used today" counter, as the
Sunsynk inverter and MELCloud keep). Pure."""

from __future__ import annotations

import itertools
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

MAX_GAP = timedelta(hours=3)  # a longer silence says nothing about when the energy was used


def floor_hour(t: datetime) -> datetime:
    return t.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def hourly(readings: list[dict[str, Any]], max_gap: timedelta = MAX_GAP) -> list[tuple[datetime, float]]:
    """[(hour start, kWh)] from [{device, at, kwh}]: the counter's readings (any order, one or more devices, blank
    values skipped). Each step between two readings is the energy used in that time, shared across the hours it covers;
    a step that goes down is a restart, so what the counter holds now was used since. Gaps over `max_gap` count nothing."""
    by_dev: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in readings:
        if r.get("kwh") is not None and r.get("at") is not None:
            by_dev[str(r.get("device"))].append(r)
    out: dict[datetime, float] = defaultdict(float)
    for rs in by_dev.values():
        rs.sort(key=lambda r: r["at"])
        for prev, cur in itertools.pairwise(rs):
            a, b = prev["at"], cur["at"]
            if b <= a or b - a > max_gap:
                continue
            step = float(cur["kwh"]) - float(prev["kwh"])
            if step < 0:
                step = float(cur["kwh"])
            if step <= 0:
                continue
            total = (b - a).total_seconds()
            t = a
            while t < b:
                end = min(b, floor_hour(t) + timedelta(hours=1))
                out[floor_hour(t)] += step * (end - t).total_seconds() / total
                t = end
    return sorted((h, round(v, 4)) for h, v in out.items())
