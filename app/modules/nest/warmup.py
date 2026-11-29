"""How long the house takes to warm: learned from the Nest's own history (every reading says whether it was heating),
not from a figure Google gives (it doesn't). Pure.

A "run" is an unbroken stretch of HEATING readings. Its rate is the room's rise over the run, in °C per hour. The usual
rate is the median over many runs, so one odd run (a door left open) doesn't move it."""

from __future__ import annotations

from datetime import datetime, timedelta
from statistics import median
from typing import Any

MIN_RUN_MIN = 20.0  # shorter runs say little: the first minutes are the boiler starting
MIN_RUNS = 3  # fewer than this and no estimate is given
MAX_GAP_MIN = 20.0  # a gap in readings longer than this ends a run


def _t(v: Any) -> datetime:
    return v if isinstance(v, datetime) else datetime.fromisoformat(str(v))


def runs(points: list[dict[str, Any]]) -> list[dict[str, float]]:
    """Each heating run: {minutes, rise_c, rate_c_per_h}. `points` are readings in time order (at, ambient_c, hvac)."""
    out: list[dict[str, float]] = []
    cur: list[dict[str, Any]] = []

    def close() -> None:
        if len(cur) >= 2:
            mins = (_t(cur[-1]["at"]) - _t(cur[0]["at"])).total_seconds() / 60
            rise = float(cur[-1]["ambient_c"]) - float(cur[0]["ambient_c"])
            if mins >= MIN_RUN_MIN and rise > 0:
                out.append({"minutes": round(mins, 1), "rise_c": round(rise, 2),
                            "rate_c_per_h": round(rise / (mins / 60), 3)})  # fmt: skip
        cur.clear()

    prev: dict[str, Any] | None = None
    for p in points:
        if p.get("ambient_c") is None:
            continue
        gap = prev is not None and (_t(p["at"]) - _t(prev["at"])) > timedelta(minutes=MAX_GAP_MIN)
        if p.get("hvac") == "HEATING" and not gap:
            cur.append(p)
        else:
            close()
            if p.get("hvac") == "HEATING":
                cur.append(p)
        prev = p
    close()
    return out


def usual_rate(points: list[dict[str, Any]]) -> dict[str, Any]:
    """{rate_c_per_h, runs}: the median rise while heating, or rate None when there are too few runs."""
    rs = runs(points)
    if len(rs) < MIN_RUNS:
        return {"rate_c_per_h": None, "runs": len(rs)}
    return {"rate_c_per_h": round(median(r["rate_c_per_h"] for r in rs), 2), "runs": len(rs)}


def minutes_to(ambient_c: float | None, target_c: float, rate_c_per_h: float | None) -> int | None:
    """Minutes of heating to take the room from ambient_c to target_c. 0 when it is there already; None without a rate."""
    if ambient_c is None or not rate_c_per_h or rate_c_per_h <= 0:
        return None
    return max(0, round((target_c - ambient_c) / rate_c_per_h * 60))


def start_by(
    by: datetime, ambient_c: float | None, target_c: float, rate_c_per_h: float | None
) -> datetime | None:
    """When heating must start to be at target_c by `by`, from the room as it is now. None without a rate."""
    m = minutes_to(ambient_c, target_c, rate_c_per_h)
    return None if m is None else by - timedelta(minutes=m)
