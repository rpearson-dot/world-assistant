"""The car's charging electricity by the hour, from the charger's own sessions (`ocpp.energy_hours`), for the energy flow
and the planner. A session records the charger's meter at its start and at its last reading (or stop), and when it ran;
the energy is shared across that time evenly, which is close because a car charges at a steady rate. A session with no
meter reading says nothing and is left out."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text


def _floor(t: datetime) -> datetime:
    return t.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


def spread(sessions: list[dict[str, Any]], now: datetime) -> list[tuple[datetime, float]]:
    """[(hour start, kWh)] from [{started_at, stopped_at, meter_start_wh, meter_end_wh}]: each session's energy shared
    across the hours it ran, by time. An open session runs to `now`. Pure."""
    out: dict[datetime, float] = defaultdict(float)
    for s in sessions:
        a, b = s.get("started_at"), s.get("stopped_at") or now
        e0, e1 = s.get("meter_start_wh"), s.get("meter_end_wh")
        if a is None or e0 is None or e1 is None or b <= a:
            continue
        kwh = (float(e1) - float(e0)) / 1000.0
        if kwh <= 0:
            continue
        total = (b - a).total_seconds()
        t = a
        while t < b:
            end = min(b, _floor(t) + timedelta(hours=1))
            out[_floor(t)] += kwh * (end - t).total_seconds() / total
            t = end
    return sorted((h, round(v, 4)) for h, v in out.items())


async def hours(engine: Any, start: datetime, end: datetime) -> list[tuple[datetime, float]]:
    """`ocpp.energy_hours`: the car's kWh in each hour between start and end, [] when there are no sessions."""
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT started_at, stopped_at, meter_start_wh, coalesce(meter_stop_wh, last_meter_wh) AS meter_end_wh "
            "FROM ocpp_session WHERE started_at < :e AND coalesce(stopped_at, now()) >= :s"),
            {"s": start, "e": end})).mappings().all()  # fmt: skip
    return [(h, v) for h, v in spread([dict(r) for r in rows], datetime.now(UTC)) if start <= h < end]
