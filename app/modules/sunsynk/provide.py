"""What the inverter module offers other modules (the extension points inverter.now and inverter.daily).

Both read what was kept by the five-minute sync, so asking costs nothing at the cloud.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text

STALE_MIN = 20  # a reading older than this is not "now"


async def now(engine: Any) -> dict[str, Any] | None:
    """The newest reading of the first inverter, or None when there is none or it is too old to call current.
    Signs: grid_w is positive for import (negative is export), battery_w positive for discharge."""
    async with engine.connect() as conn:
        r = (await conn.execute(text(
            "SELECT inverter, at, pv_w, grid_w, battery_w, load_w, soc, EXTRACT(EPOCH FROM (now() - at)) / 60 AS age "
            "FROM sunsynk_reading ORDER BY at DESC LIMIT 1"))).mappings().first()  # fmt: skip
    if not r or r["age"] is None or float(r["age"]) > STALE_MIN:
        return None
    out = {
        k: (None if r[k] is None else float(r[k]))
        for k in ("pv_w", "grid_w", "battery_w", "load_w", "soc")
    }
    return {**out, "inverter": r["inverter"], "at": r["at"], "age_min": round(float(r["age"]), 1)}


def by_day(rows: list[tuple[datetime, float | None]], tz: ZoneInfo) -> dict[str, float]:
    """The most the 'made today' counter reached on each local day (it starts again at midnight)."""
    out: dict[str, float] = {}
    for at, kwh in rows:
        if kwh is None:
            continue
        d = at.astimezone(tz).date().isoformat()
        out[d] = max(out.get(d, 0.0), float(kwh))
    return out


async def daily(engine: Any, start: date, end: date, tz: ZoneInfo) -> dict[str, float]:
    """kWh the panels made on each local day from `start` up to but not including `end`, from the inverter's own
    'made today' counter. A day with no reading is left out."""
    lo = datetime.combine(start, datetime.min.time(), tz)
    hi = datetime.combine(end, datetime.min.time(), tz)
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT at, pv_today_kwh FROM sunsynk_reading WHERE at >= :a AND at < :b"), {"a": lo, "b": hi})).all()  # fmt: skip
    return by_day([(r[0], r[1]) for r in rows], tz)
