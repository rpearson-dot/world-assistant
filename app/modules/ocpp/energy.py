"""The car's charging electricity by the hour (`ocpp.energy_hours`), for the energy flow and the planner. Two ways, the
larger taken for each hour: from the charger's sessions (a session records the meter at its start and its last reading, or
stop, and when it ran; the energy is shared across that time evenly, close because a car charges at a steady rate), and
from the meter's own running total in the MeterValues the charger sends, which still works when the charger never
reports real transactions or a session's last reading was never updated. A session with no meter reading says nothing."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text

from app.counters import MAX_GAP, hourly
from app.modules.ocpp.protocol import meter as read_meter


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


def register_hours(messages: list[dict[str, Any]]) -> list[tuple[datetime, float]]:
    """[(hour start, kWh)] from [{at, charger, payload}] of MeterValues messages: the meter's running total in Wh, each step
    between two readings shared across the hours it covers. A step that goes down is taken as a meter restart. Pure."""
    readings = []
    for m in messages:
        p = m.get("payload")
        mv = (p or {}).get("meterValue") if isinstance(p, dict) else None
        wh = read_meter(mv or []).get("energy_wh")
        if wh is not None:
            readings.append({"device": m.get("charger"), "at": m["at"], "kwh": float(wh) / 1000.0})
    return hourly(readings)


async def hours(engine: Any, start: datetime, end: datetime) -> list[tuple[datetime, float]]:
    """`ocpp.energy_hours`: the car's kWh in each hour between start and end, [] when there is none."""
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT started_at, stopped_at, meter_start_wh, coalesce(meter_stop_wh, last_meter_wh) AS meter_end_wh "
            "FROM ocpp_session WHERE started_at < :e AND coalesce(stopped_at, now()) >= :s"),
            {"s": start, "e": end})).mappings().all()  # fmt: skip
        msgs = (await conn.execute(text(
            "SELECT at, charger, payload FROM ocpp_message WHERE action = 'MeterValues' AND kind = 2 AND at >= :s AND at < :e "
            "ORDER BY at"), {"s": start - MAX_GAP, "e": end})).mappings().all()  # fmt: skip
    by_session = {h: v for h, v in spread([dict(r) for r in rows], datetime.now(UTC)) if start <= h < end}
    by_register = {h: v for h, v in register_hours([dict(m) for m in msgs]) if start <= h < end}
    return sorted((h, max(by_session.get(h, 0.0), by_register.get(h, 0.0))) for h in {*by_session, *by_register})
