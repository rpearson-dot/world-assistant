"""Bringing a room to a temperature by a time with its air conditioners, warming it in winter and cooling it in summer: how
fast a room changes, how long it needs to reach a target, and when to start so it is there on time. Pure; the worker step
(preheat.py beside this file) does the reading and logging."""

from __future__ import annotations

import statistics
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

ASSUMED_RATE = 1.0  # °C per hour, used until a room has runs of its own to learn from
MARGIN_MIN = 10  # started this much early: the air takes a while to reach the walls and the sensor
MAX_LEAD_MIN = 240  # never start more than four hours ahead
MIN_RUN_MIN = 30  # a heating run shorter than this says little about the rate
MAX_GAP_MIN = 15  # readings further apart than this are not one run
MIN_RUNS = 3


def warmup_rate(readings: list[dict[str, Any]], cooling: bool = False) -> float | None:
    """°C per hour a room changes while its air conditioner heats (or, with `cooling`, cools it), as the median over runs, or
    None with fewer than three usable runs. `readings`: [{at, power, mode, indoor_c}] of one unit, in any order. A run is
    consecutive readings with the unit on in that mode; one under 30 minutes, or that moved the wrong way, is ignored (a
    door open, the sun). The rate is always positive. Pure."""
    modes = ("cool", "auto") if cooling else ("heat", "auto")
    runs: list[list[dict[str, Any]]] = []
    cur: list[dict[str, Any]] = []
    prev = None
    for r in sorted(readings, key=lambda r: r["at"]):
        on = bool(r.get("power")) and (r.get("mode") or "").lower() in modes and r.get("indoor_c") is not None
        if on and (prev is None or (r["at"] - prev).total_seconds() <= MAX_GAP_MIN * 60):
            cur.append(r)
        else:
            if cur:
                runs.append(cur)
            cur = [r] if on else []
        prev = r["at"] if on else None
    if cur:
        runs.append(cur)
    rates = []
    for run in runs:
        mins = (run[-1]["at"] - run[0]["at"]).total_seconds() / 60
        gain = float(run[-1]["indoor_c"]) - float(run[0]["indoor_c"])
        gain = -gain if cooling else gain
        if mins >= MIN_RUN_MIN and gain > 0:
            rates.append(gain / (mins / 60))
    return round(statistics.median(rates), 2) if len(rates) >= MIN_RUNS else None


def lead_minutes(room_c: float, target_c: float, warm: float | None, cool: float | None = None) -> tuple[int, bool, str]:
    """(minutes to start before the target time, whether the rate was assumed, "heat" or "cool"). Zero minutes when the room
    is within half a degree of the target. Warms a colder room at the warming rate, cools a hotter one at the cooling rate. Pure."""
    diff = target_c - room_c
    mode = "heat" if diff > 0 else "cool"
    rate = warm if mode == "heat" else cool
    if abs(diff) <= 0.5:
        return 0, rate is None, mode
    r = rate if rate and rate > 0 else ASSUMED_RATE
    return min(MAX_LEAD_MIN, round(abs(diff) / r * 60) + MARGIN_MIN), rate is None, mode


def next_by(now: datetime, hhmm: str, tz: str) -> datetime:
    """The next time the local clock reads `hhmm` (today's if it is still ahead, else tomorrow's), in UTC. Pure."""
    z = ZoneInfo(tz)
    local = now.astimezone(z)
    h, _, m = hhmm.partition(":")
    at = local.replace(hour=int(h), minute=int(m), second=0, microsecond=0)
    if at <= local:
        at += timedelta(days=1)
    return at.astimezone(UTC)


def valid_time(t: str | None) -> bool:
    h, _, m = (t or "").partition(":")
    return h.isdigit() and m.isdigit() and len(m) == 2 and 0 <= int(h) < 24 and 0 <= int(m) < 60
