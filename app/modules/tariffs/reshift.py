"""Would moving to another tariff really save money once the house shifts its use to suit it? Pure.

The plain comparison prices what the house did at each tariff's rates. That favours the tariff the house already fits:
a battery and a car that charge in three windows are priced as if nothing could change. Here the same hours of use are
re-planned for each tariff by the same rules, so the two are compared like with like:

- the car's energy is bought in the day's cheapest hours (up to the charger's rate), the day's total unchanged;
- a share of the heat pump (its hot water) is bought in the cheapest hours too; space heating stays where it was;
- the house battery fills in the tariff's cheap hours and covers use outside them, as far as its size and rate allow
  (so a tariff with one long window leaves it to bridge the longest gap);
- everything else stays where it was; solar and export are as they were.

The saving is then split by where it came from: the rates alone, the car and hot water moved, and the battery.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

DEFAULT = {"car_kw": 4.6, "hp_kw": 3.0, "water_share": 0.25, "capacity_kwh": 0.0, "charge_kw": 5.0, "efficiency": 0.9,
           "cheap_fraction": 0.25}  # fmt: skip


def hourly(pat: list[float]) -> list[float]:
    """A 48-slot day pattern as 24 hourly rates (the mean of each hour's two half-hours)."""
    return [(pat[2 * h] + pat[2 * h + 1]) / 2 for h in range(24)]


def cheap_hours(price: list[float], fraction: float) -> list[bool]:
    lo, hi = min(price), max(price)
    if hi - lo < 0.5:
        return [False] * 24
    return [p <= lo + fraction * (hi - lo) + 1e-9 for p in price]


def _place(kwh: float, price: list[float], per_hour: float) -> list[float]:
    """Spread `kwh` over the day's cheapest hours, at most `per_hour` in each."""
    out, left = [0.0] * 24, kwh
    for h in sorted(range(24), key=lambda h: (price[h], h)):
        if left <= 1e-9:
            break
        put = min(left, per_hour)
        out[h], left = put, left - put
    if left > 1e-9:  # more than the day can hold at that rate: the rest in the cheapest hour
        out[min(range(24), key=lambda h: price[h])] += left
    return out


def simulate(
    hours: list[dict[str, Any]],
    pat: list[float],
    tz: Any,
    opts: dict[str, Any] | None = None,
    *,
    shift_car: bool = True,
    shift_water: bool = True,
    battery: bool = True,
) -> dict[str, float]:
    """Pence for the hours, re-planned for this tariff's pattern. Switches turn each kind of shifting off, for the split."""
    o = {**DEFAULT, **(opts or {})}
    price = hourly(pat)
    cheap = cheap_hours(price, float(o["cheap_fraction"]))
    days: dict[Any, list[dict[str, Any]]] = defaultdict(list)
    for h in hours:
        days[h["hour"].astimezone(tz).date()].append(h)
    pence = kwh = 0.0
    soc = 0.0
    cap, rate, eff = (
        float(o["capacity_kwh"]) if battery else 0.0,
        float(o["charge_kw"]),
        float(o["efficiency"]),
    )
    for _, day in sorted(days.items()):
        car = sum(h["car"] for h in day)
        water = sum(h["heat_pump"] for h in day) * float(o["water_share"])
        placed_car = _place(car, price, float(o["car_kw"])) if shift_car else None
        placed_water = _place(water, price, float(o["hp_kw"])) if shift_water else None
        for h in sorted(day, key=lambda x: x["hour"]):
            lh = h["hour"].astimezone(tz).hour
            car_now = h["car"] if placed_car is None else placed_car[lh]
            water_now = (
                h["heat_pump"] * float(o["water_share"])
                if placed_water is None
                else placed_water[lh]
            )
            fixed = h["house"] + h["heat_pump"] * (1 - float(o["water_share"]))
            moved = (
                car_now + water_now
            )  # bought from the grid in this hour (the battery is left to the fixed use)
            need = fixed
            if cap > 0:
                soc = min(cap, soc + h["solar_to_battery"] * eff)
                if cheap[lh]:
                    put = min(rate, (cap - soc) / eff)
                    soc += put * eff
                    buy = need + put
                else:
                    use = min(need, soc, rate)
                    soc -= use
                    buy = need - use
            else:
                buy = need
            buy += moved
            kwh += buy
            pence += buy * price[lh]
    return {"kwh": kwh, "pence": pence}


def replay(
    hours: list[dict[str, Any]], pat: list[float], tz: Any, export_pat: list[float] | None = None
) -> dict[str, float]:
    """What the house actually bought, priced at this tariff's rates, less any export earned."""
    price, earn = hourly(pat), hourly(export_pat) if export_pat else None
    pence = sum(h["grid_import"] * price[h["hour"].astimezone(tz).hour] for h in hours)
    sold = (
        sum(h["grid_export"] * earn[h["hour"].astimezone(tz).hour] for h in hours) if earn else 0.0
    )
    return {"pence": pence, "export_pence": sold}


def verdict(
    hours: list[dict[str, Any]],
    now: dict[str, Any],
    new: dict[str, Any],
    tz: Any,
    opts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The current tariff against a candidate, each tariff {name, pattern, standing_p, export_pattern?, exit_fee_p?}, over
    these hours, as a year. Four views of each, so the answer can be seen to hold or not: what was bought, priced at the
    tariff; with the car and hot water moved; and with the battery too. Per year; pounds."""
    days = max(1, len({h["hour"].astimezone(tz).date() for h in hours}))
    scale = 365 / days

    def year(t: dict[str, Any]) -> dict[str, Any]:
        pat, standing = t["pattern"], (t.get("standing_p") or 0.0) * days
        sold = replay(hours, pat, tz, t.get("export_pattern"))["export_pence"]
        views = {"as_used": replay(hours, pat, tz)["pence"],
                 "car_and_water": simulate(hours, pat, tz, opts, battery=False)["pence"],
                 "with_battery": simulate(hours, pat, tz, opts)["pence"],
                 "battery_only": simulate(hours, pat, tz, opts, shift_car=False, shift_water=False)["pence"]}  # fmt: skip
        return {"name": t.get("name"), **{k: round((v + standing - sold) * scale / 100) for k, v in views.items()},
                "export_pounds": round(sold * scale / 100), "standing_pounds": round(standing * scale / 100),
                "exit_fee_pounds": round((t.get("exit_fee_p") or 0) / 100)}  # fmt: skip

    a, b = year(now), year(new)
    saving = {k: a[k] - b[k] for k in ("as_used", "car_and_water", "with_battery", "battery_only")}
    holds = saving["with_battery"] > b["exit_fee_pounds"] and saving["car_and_water"] > 0
    why = ("It saves money with and without the battery, so it does not rest on the battery model." if holds and saving["battery_only"] > 0 else
           "It saves money only with the battery model, so it depends on the battery doing what the model says." if saving["with_battery"] > 0 and saving["car_and_water"] <= 0 else
           "It does not save money once the use is moved to suit each tariff." if saving["with_battery"] <= 0 else
           "It saves money, but the exit fee eats the first year's saving." if saving["with_battery"] <= b["exit_fee_pounds"] else
           "The saving is small enough to depend on the assumptions.")  # fmt: skip
    return {"days": days, "now": a, "new": b, "saving": saving, "holds": holds, "why": why}
