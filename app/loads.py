"""Flexible loads: things that must happen but can be shifted in time (the car, the house battery, hot water, the air
conditioners, appliances), and how the planner shares the power it has between them. Pure; docs in
claude/flexible-loads-design.md.

Order of the sharing: loads in their quiet hours keep whatever they are doing (they may not start, stop or change);
each other load first gets its floor (what it must have to meet its deadline or safety level); what is left to spend
is shared by weight, with a load's unused share passing to the others, and each load held to what it can use. A load
that cannot run at part power (it has a `min_kw`) gets a duty cycle instead of a smaller number.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time
from typing import Any

SPLITTABLE, BLOCK = "splittable", "block"


@dataclass
class Load:
    id: str
    name: str
    wants_kw: float = 0.0  # the most it can use now (0: nothing needed)
    floor_kw: float = 0.0  # what it must have whatever the price (deadline, comfort or safety)
    weight: float = 1.0
    min_kw: float = 0.0  # below this it cannot run at all (an on/off load: its full draw); 0 for a load that modulates
    running_kw: float = 0.0  # what it draws now
    quiet: bool = False  # in its quiet hours: may not start, stop or change
    shape: str = SPLITTABLE
    enabled: bool = True  # shadow or act is per load, in its own settings; a disabled load is shown but not given anything
    why: str = ""  # its own reason, e.g. "tank at 41 C, target 54 C"
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class Share:
    id: str
    kw: float
    duty: float  # share of the time it should be on when it cannot part-run (1.0 when it modulates or is fully on)
    reason: str


def _to_min(t: str) -> int:
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def quiet_now(spec: list[dict[str, Any]] | None, at: datetime) -> bool:
    """Whether `at` (local time) is inside any of the quiet windows: [{days: [0..6] (Mon=0; empty = every day), start:
    "22:30", end: "07:00"}]. A window that ends before it starts runs over midnight and belongs to the day it starts."""
    now = at.hour * 60 + at.minute
    for w in spec or []:
        try:
            s, e = _to_min(w["start"]), _to_min(w["end"])
        except (KeyError, ValueError):
            continue
        days = w.get("days") or list(range(7))
        if s < e and at.weekday() in days and s <= now < e:
            return True
        if s > e and (
            (at.weekday() in days and now >= s) or (((at.weekday() - 1) % 7) in days and now < e)
        ):  # over midnight
            return True
    return False


def allocate(loads: list[Load], extra_kw: float, cap_kw: float) -> dict[str, Share]:
    """`extra_kw`: what may be spent beyond floors now (cheap or free power, spare solar; 0 at the standard rate).
    `cap_kw`: the most the house may draw for these loads in all (the mains margin less everything else)."""
    out: dict[str, Share] = {}
    used = 0.0
    live = []
    for ld in loads:
        if ld.quiet:
            out[ld.id] = Share(
                ld.id, ld.running_kw, 1.0 if ld.running_kw else 0.0, "held: quiet hours"
            )
            used += ld.running_kw
        elif not ld.enabled:
            out[ld.id] = Share(
                ld.id, ld.running_kw, 1.0 if ld.running_kw else 0.0, "not enabled: shown only"
            )
        else:
            live.append(ld)
    given = {ld.id: 0.0 for ld in live}
    for ld in sorted(live, key=lambda x: -x.weight):  # floors first
        g = max(0.0, min(ld.floor_kw, ld.wants_kw or ld.floor_kw, cap_kw - used))
        given[ld.id] = g
        used += g
    spend = max(0.0, min(extra_kw, cap_kw - used))
    pool = [ld for ld in live if given[ld.id] < ld.wants_kw - 1e-9]
    while spend > 1e-9 and pool:  # weighted shares, a capped load's leftover passing on
        total_w = sum(ld.weight for ld in pool) or 1.0
        left = spend
        nxt = []
        for ld in pool:
            take = min(left * ld.weight / total_w, ld.wants_kw - given[ld.id])
            given[ld.id] += take
            spend -= take
            if given[ld.id] < ld.wants_kw - 1e-9:
                nxt.append(ld)
        if len(nxt) == len(pool) and spend < 1e-6:
            break
        if len(nxt) == len(pool):  # nobody was capped: the whole pool took its share
            break
        pool = nxt
    for ld in live:
        g = given[ld.id]
        if ld.wants_kw <= 0 and ld.floor_kw <= 0:
            out[ld.id] = Share(ld.id, 0.0, 0.0, ld.why or "nothing needed")
        elif ld.min_kw > 0 and g < ld.min_kw:
            duty = min(1.0, g / ld.min_kw)
            out[ld.id] = Share(
                ld.id,
                ld.min_kw if duty >= 0.5 else 0.0,
                round(duty, 2),
                f"on about {duty * 100:.0f}% of the time"
                if duty > 0.05
                else "waiting for cheap or spare power",
            )
        elif g <= 1e-9:
            out[ld.id] = Share(ld.id, 0.0, 0.0, "waiting for cheap or spare power")
        else:
            floor_only = g <= ld.floor_kw + 1e-9
            out[ld.id] = Share(
                ld.id,
                round(g, 2),
                1.0,
                "needed now (floor)" if floor_only and ld.floor_kw > 0 else "its share",
            )
    return out


def car_weight(
    base: float,
    temp_c: float | None,
    soc: float | None,
    cold_below: float = 10.0,
    taper_from: float = 70.0,
    target: float = 80.0,
    warm_factor: float = 0.4,
    taper_floor: float = 0.3,
) -> float:
    """The car's weight: full in the cold, a fraction of it in the warm, and falling from `taper_from` % up to the target
    so the last charge does not take the window from other loads. Unknown temperature counts as cold (the safe side)."""
    w = base if temp_c is None or temp_c < cold_below else base * warm_factor
    if soc is not None and target > taper_from and soc > taper_from:
        k = min(1.0, (soc - taper_from) / (target - taper_from))
        w *= 1.0 - (1.0 - taper_floor) * k
    return round(w, 2)


def window_kw(
    cheap: bool, free: bool, solar_spare_kw: float, grid_room_kw: float
) -> tuple[float, str]:
    """What may be spent beyond floors now, and why: free or cheap power may use all the grid room; otherwise only spare
    solar; at the standard rate nothing."""
    if free:
        return grid_room_kw, "a free hour"
    if cheap:
        return grid_room_kw, "the cheap rate"
    if solar_spare_kw > 0:
        return min(solar_spare_kw, grid_room_kw), "spare solar"
    return 0.0, "the standard rate"


def mains_cap_kw(fuse_a: float, margin_pct: float, volts: float = 230.0, phases: int = 1) -> float:
    """The most the house is planned to draw from the grid: the fuse times the margin. Three-phase: per phase times three
    only when the loads are spread; the planner plans against one phase, so this stays per phase."""
    del phases  # the limit is per phase; loads on a phase are each other's neighbours
    return round(fuse_a * volts * margin_pct / 100 / 1000, 2)


def summary(loads: list[Load], shares: dict[str, Share]) -> list[dict[str, Any]]:
    return [{"id": ld.id, "name": ld.name, "wants_kw": ld.wants_kw, "kw": shares[ld.id].kw, "duty": shares[ld.id].duty,
             "reason": shares[ld.id].reason, "why": ld.why, "weight": ld.weight, "quiet": ld.quiet, "enabled": ld.enabled}
            for ld in loads if ld.id in shares]  # fmt: skip


def at_time(hhmm: str) -> time:
    h, m = hhmm.split(":")
    return time(int(h), int(m))
