"""The planner's outlook for today and tomorrow: what needs power, when it would be cheapest to give it, how much that
saves against just doing it now, and, when nothing is worth moving, one plain reason why. Pure; the endpoint gathers.

A *need* is a load that wants some energy: the car (kWh to its target), hot water (kWh to its target), each with the power
it draws and any quiet hours. The half-hour slots ahead carry a price (a free session is 0). A load is planned into its
cheapest allowed slots; the same energy charged straight away is the baseline, so the saving is what shifting buys. The
saving for a day is only claimed when it reaches the minimum you set (`min_saving_p`).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

HOUR = 3600.0


@dataclass(frozen=True)
class Slot:
    start: datetime
    end: datetime
    pence: float

    @property
    def hours(self) -> float:
        return (self.end - self.start).total_seconds() / HOUR


@dataclass
class Need:
    id: str
    name: str
    kwh: float
    kw: float
    why: str = ""
    quiet: Callable[[datetime], bool] | None = (
        None  # True when the load may not start or stop at this time
    )
    extra: dict[str, Any] = field(default_factory=dict)


def _fill(need: Need, slots: list[Slot], order: list[Slot]) -> list[tuple[Slot, float]]:
    """Give the load its energy slot by slot in the order given, never above its power or in a quiet slot."""
    left, out = need.kwh, []
    for s in order:
        if left <= 1e-6:
            break
        if need.quiet and need.quiet(s.start):
            continue
        take = min(left, need.kw * s.hours)
        if take > 1e-6:
            out.append((s, take))
            left -= take
    return out


def plan_load(need: Need, slots: list[Slot]) -> dict[str, Any]:
    """The cheapest allowed slots for this load against charging it straight away. Returns the slots used, the cost of each
    way (pence) and the saving."""
    if need.kwh <= 0 or need.kw <= 0 or not slots:
        return {"picks": [], "planned_p": 0.0, "now_p": 0.0, "saving_p": 0.0, "kwh": 0.0}
    cheapest = _fill(need, slots, sorted(slots, key=lambda s: (s.pence, s.start)))
    at_once = _fill(need, slots, sorted(slots, key=lambda s: s.start))
    planned_p = sum(k * s.pence for s, k in cheapest)
    now_p = sum(k * s.pence for s, k in at_once)
    return {"picks": sorted(cheapest, key=lambda r: r[0].start), "planned_p": planned_p, "now_p": now_p,
            "saving_p": max(0.0, now_p - planned_p), "kwh": sum(k for _, k in cheapest)}  # fmt: skip


def _merge(picks: list[tuple[Slot, float]], need: Need) -> list[dict[str, Any]]:
    """Back-to-back slots as one run: from, to, kWh, average pence."""
    runs: list[dict[str, Any]] = []
    for s, k in picks:
        if runs and runs[-1]["end"] == s.start:
            r = runs[-1]
            r["end"], r["kwh"], r["_p"] = s.end, r["kwh"] + k, r["_p"] + k * s.pence
        else:
            runs.append({"start": s.start, "end": s.end, "kwh": k, "_p": k * s.pence})
    return [{"load": need.id, "name": need.name, "start": r["start"], "end": r["end"], "kwh": round(r["kwh"], 2),
             "kw": need.kw, "pence": round(r["_p"] / r["kwh"], 1)} for r in runs]  # fmt: skip


def build(
    now: datetime,
    slots: list[Slot],
    needs: list[Need],
    idle: list[dict[str, str]],
    min_saving_p: float,
    tz: ZoneInfo,
) -> dict[str, Any]:
    """Plan every need over the slots, then split what is planned between today and tomorrow (local days)."""
    local = now.astimezone(tz)
    today = local.date()
    tomorrow = today + timedelta(days=1)
    per_load = []
    for n in needs:
        p = plan_load(n, slots)
        per_load.append((n, p))
    days: dict[str, dict[str, Any]] = {}
    for label, day in (("today", today), ("tomorrow", tomorrow)):
        shifts: list[dict[str, Any]] = []
        saving = 0.0
        notes: list[str] = []
        for n, p in per_load:
            mine = [(s, k) for s, k in p["picks"] if s.start.astimezone(tz).date() == day]
            if not mine or p["kwh"] <= 0:
                continue
            share = sum(k for _, k in mine) / p["kwh"]
            saving += p["saving_p"] * share
            for run in _merge(mine, n):
                run["saving_p"] = round(p["saving_p"] * run["kwh"] / p["kwh"], 1)
                shifts.append(run)
        shifts.sort(key=lambda r: r["start"])
        worth = saving >= min_saving_p and bool(shifts)
        day_slots = [s for s in slots if s.start.astimezone(tz).date() == day]
        total_kwh = sum(r["kwh"] for r in shifts)
        if not worth:
            notes.append(
                _reason(label, day_slots, needs, idle, shifts, saving, total_kwh, min_saving_p)
            )
        days[label] = {
            "date": day.isoformat(),
            "worth": worth,
            "saving_p": round(saving if worth else 0.0, 1),
            "estimated_p": round(saving, 1),
            "shifts": shifts if worth else [],
            "reason": " ".join(notes),
        }
    return {"days": days, "needs": [{"id": n.id, "name": n.name, "kwh": round(n.kwh, 2), "kw": n.kw, "why": n.why} for n in needs],
            "idle": idle, "min_saving_p": min_saving_p}  # fmt: skip


def _reason(
    label: str,
    day_slots: list[Slot],
    needs: list[Need],
    idle: list[dict[str, str]],
    shifts: list[dict[str, Any]],
    saving: float,
    total_kwh: float,
    min_p: float,
) -> str:
    """One plain sentence for why nothing is worth moving that day, the most important blocker first."""
    when = "today" if label == "today" else "tomorrow"
    if not day_slots:
        return f"No electricity rates are known for {when} yet, so nothing can be planned."
    if not needs:
        why = "; ".join(f"{i['name']} {i['why']}" for i in idle if i.get("why"))
        return f"No demand {when}" + (f": {why}." if why else ": nothing needs power.")
    if not shifts:
        return f"Nothing is planned for {when}: the cheapest hours for what is needed fall on the other day."
    if saving < min_p:
        spread = max(s.pence for s in day_slots) - min(s.pence for s in day_slots)
        return (
            f"Moving {total_kwh:.1f} kWh {when} would save about {saving:.0f} p, under your {min_p:.0f} p minimum"
            + (f" (the price only varies by {spread:.1f} p)." if spread < 5 else ".")
        )
    return f"Nothing is worth moving {when}."
