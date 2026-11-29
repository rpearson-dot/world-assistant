"""The heat pump's electricity by the hour, from the Ecodan's own consumption counters (read through MELCloud every ten
minutes), for the energy flow and the planner (`ecodan.energy_hours`). MELCloud's counters run up through the day and
start again at the day's end, so each step between two readings is the energy used then; a step that goes down is a
restart. A step is shared across the hours it covers. Gaps too long to say anything about are left out."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import text

from app.counters import MAX_GAP, hourly

__all__ = ["hourly", "hours"]


async def hours(engine: Any, start: datetime, end: datetime) -> list[tuple[datetime, float]]:
    """`ecodan.energy_hours`: the heat pump's kWh in each hour between start and end, [] when it has none."""
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT device, at, COALESCE(heating_in_kwh, 0) + COALESCE(water_in_kwh, 0) AS kwh FROM ecodan_reading "
            "WHERE at >= :s AND at < :e AND (heating_in_kwh IS NOT NULL OR water_in_kwh IS NOT NULL) ORDER BY at"),
            {"s": start - MAX_GAP, "e": end})).mappings().all()  # fmt: skip
    return [(h, v) for h, v in hourly([dict(r) for r in rows]) if start <= h < end]
