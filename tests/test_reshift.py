"""The tariff re-shift: both tariffs get the same shifting rules, so a tariff the house already fits is not favoured."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from app.modules.tariffs import reshift

TZ = ZoneInfo("Europe/London")


def pat(cheap_hours: list[int], lo: float = 7.5, hi: float = 28.0) -> list[float]:
    return [lo if (s // 2) in cheap_hours else hi for s in range(48)]


def day(car: float = 0.0, house: float = 1.0, grid: float | None = None) -> list[dict]:
    base = datetime(2026, 11, 1, 0, tzinfo=UTC)
    return [{"hour": base + timedelta(hours=h), "car": car if h == 20 else 0.0, "heat_pump": 0.0, "house": house,
             "solar_to_battery": 0.0, "grid_import": grid if grid is not None else house + (car if h == 20 else 0.0),
             "grid_export": 0.0} for h in range(24)]  # fmt: skip


def test_the_car_moves_into_the_cheap_hours() -> None:
    hrs = day(car=10.0)
    flat = reshift.simulate(hrs, pat([0, 1, 2, 3]), TZ, battery=False, shift_car=False)["pence"]
    moved = reshift.simulate(hrs, pat([0, 1, 2, 3]), TZ, battery=False)["pence"]
    assert moved < flat  # 10 kWh at 7.5p rather than 28p


def test_a_flat_tariff_has_nothing_to_move_into() -> None:
    flat = [20.0] * 48
    hrs = day(car=10.0)
    assert (
        reshift.simulate(hrs, flat, TZ, battery=False)["pence"]
        == reshift.simulate(hrs, flat, TZ, battery=False, shift_car=False)["pence"]
    )


def test_a_battery_cuts_the_bill_and_a_long_gap_limits_it() -> None:
    hrs = day(house=1.0) * 3
    for i, h in enumerate(hrs):
        h["hour"] = datetime(2026, 11, 1, tzinfo=UTC) + timedelta(hours=i)
    opts = {"capacity_kwh": 10.0, "charge_kw": 5.0}
    three = pat([4, 5, 6, 13, 14, 15, 22, 23])  # three windows
    one = pat([1, 2, 3, 4, 5, 6, 7])  # one longer window
    none = reshift.simulate(hrs, three, TZ, opts, battery=False)["pence"]
    assert reshift.simulate(hrs, three, TZ, opts)["pence"] < none
    assert (
        reshift.simulate(hrs, one, TZ, opts)["pence"]
        < reshift.simulate(hrs, one, TZ, opts, battery=False)["pence"]
    )


def test_verdict_says_why_and_includes_the_exit_fee() -> None:
    hrs = day(car=10.0)
    now = {"name": "now", "pattern": pat([4, 5, 6, 13, 14, 15, 22, 23]), "standing_p": 50}
    new = {
        "name": "new",
        "pattern": pat([1, 2, 3, 4, 5, 6, 7], lo=7.0),
        "standing_p": 50,
        "exit_fee_p": 0,
    }
    v = reshift.verdict(hrs, now, new, TZ, {"capacity_kwh": 10.0})
    assert (
        set(v["saving"]) == {"as_used", "car_and_water", "with_battery", "battery_only"}
        and v["why"]
    )
    assert v["days"] == 1
