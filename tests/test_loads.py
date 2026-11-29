"""Flexible loads: the sharing, quiet hours, the car's weight."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app import loads as L


def _ld(i: str, wants: float, w: float = 1.0, **kw: object) -> L.Load:
    return L.Load(i, i, wants_kw=wants, weight=w, **kw)  # type: ignore[arg-type]


def test_shares_follow_the_weights_and_pass_on_what_a_load_cannot_use() -> None:
    out = L.allocate(
        [_ld("car", 7, 50), _ld("battery", 5, 30), _ld("water", 1, 20)], extra_kw=10, cap_kw=18
    )
    assert out["water"].kw == pytest.approx(1.0)  # capped at what it can use
    assert out["car"].kw + out["battery"].kw == pytest.approx(
        9.0
    )  # the rest, split 50:30 then topped up
    assert out["car"].kw > out["battery"].kw


def test_nothing_is_spent_at_the_standard_rate_except_floors() -> None:
    out = L.allocate(
        [_ld("car", 4.6, 50, floor_kw=2.0), _ld("battery", 5, 30)], extra_kw=0, cap_kw=18
    )
    assert out["car"].kw == pytest.approx(2.0) and "floor" in out["car"].reason
    assert out["battery"].kw == 0 and out["battery"].reason == "waiting for cheap or spare power"


def test_the_cap_holds_even_for_floors() -> None:
    out = L.allocate([_ld("a", 5, floor_kw=5), _ld("b", 5, floor_kw=5)], extra_kw=0, cap_kw=6)
    assert sum(s.kw for s in out.values()) == pytest.approx(6.0)


def test_an_on_off_load_gets_a_duty_cycle_from_a_small_share() -> None:
    out = L.allocate([_ld("water", 3.0, min_kw=3.0)], extra_kw=1.2, cap_kw=18)
    assert (
        out["water"].duty == pytest.approx(0.4)
        and out["water"].kw == 0.0
        and "40%" in out["water"].reason
    )
    full = L.allocate([_ld("water", 3.0, min_kw=3.0)], extra_kw=5, cap_kw=18)
    assert full["water"].duty == 1.0 and full["water"].kw == pytest.approx(3.0)


def test_quiet_hours_hold_a_load_as_it_is_and_still_count_against_the_budget() -> None:
    quiet = _ld("bedroom", 1.5, 50, quiet=True, running_kw=0.0)
    out = L.allocate([quiet, _ld("car", 7, 50)], extra_kw=20, cap_kw=18)
    assert out["bedroom"].kw == 0 and out["bedroom"].reason == "held: quiet hours"
    running = L.allocate(
        [_ld("bedroom", 1.5, quiet=True, running_kw=1.0), _ld("car", 20)], extra_kw=20, cap_kw=18
    )
    assert running["bedroom"].kw == 1.0 and running["car"].kw == pytest.approx(17.0)


def test_a_disabled_load_is_shown_and_given_nothing() -> None:
    out = L.allocate([_ld("aircon", 2, enabled=False)], extra_kw=10, cap_kw=18)
    assert out["aircon"].kw == 0 and "not enabled" in out["aircon"].reason


def test_quiet_windows_including_over_midnight_and_by_day() -> None:
    spec = [{"start": "22:30", "end": "07:00"}]
    sat_2300, sun_0300, sun_0800 = (
        datetime(2026, 11, 28, 23, 0, tzinfo=UTC),
        datetime(2026, 11, 29, 3, 0, tzinfo=UTC),
        datetime(2026, 11, 29, 8, 0, tzinfo=UTC),
    )
    assert (
        L.quiet_now(spec, sat_2300)
        and L.quiet_now(spec, sun_0300)
        and not L.quiet_now(spec, sun_0800)
    )
    weekdays = [{"days": [0, 1, 2, 3, 4], "start": "22:30", "end": "07:00"}]  # Mon-Fri nights
    assert not L.quiet_now(weekdays, sat_2300)  # Saturday night is not listed
    assert L.quiet_now(
        weekdays, datetime(2026, 11, 28, 3, 0, tzinfo=UTC)
    )  # Saturday 03:00 belongs to Friday's night
    assert not L.quiet_now(None, sat_2300) and not L.quiet_now([{"start": "x"}], sat_2300)
    assert L.quiet_now(
        [{"start": "13:00", "end": "14:00"}], datetime(2026, 11, 28, 13, 30, tzinfo=UTC)
    )


def test_the_cars_weight_by_temperature_and_charge() -> None:
    assert L.car_weight(50, 3, 40) == 50  # cold, low charge: full
    assert L.car_weight(50, 18, 40) == 20  # warm: 0.4
    assert L.car_weight(50, None, 40) == 50  # unknown temperature counts as cold
    assert L.car_weight(50, 3, 75) == pytest.approx(
        50 * (1 - 0.7 * 0.5), abs=0.01
    )  # half way up the taper
    assert L.car_weight(50, 3, 80) == pytest.approx(15.0)  # at the target: the taper floor
    assert L.car_weight(50, 3, 60) == 50


def test_what_may_be_spent_and_the_mains_cap() -> None:
    assert L.window_kw(False, True, 0, 18) == (18, "a free hour")
    assert L.window_kw(True, False, 0, 18) == (18, "the cheap rate")
    assert L.window_kw(False, False, 4.0, 18) == (4.0, "spare solar")
    assert L.window_kw(False, False, 0, 18) == (0.0, "the standard rate")
    assert L.mains_cap_kw(100, 80) == pytest.approx(18.4)


def test_the_planners_shadow_plan_shares_power_between_the_car_the_battery_and_a_module_load(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    from app.modules import registry
    from app.modules.planner import api, charge, loadplan

    async def temp(engine: object) -> float:
        return 3.0

    async def water(engine: object, ctx: dict) -> list[L.Load]:
        return [
            L.Load(
                "water", "Hot water", wants_kw=3.0, min_kw=3.0, weight=20, why="tank 41 C of 54 C"
            )
        ]

    monkeypatch.setattr(loadplan, "outdoor_c", temp)
    monkeypatch.setattr(
        registry, "provided", lambda point: [("ecodan", water)] if point == "planner.loads" else []
    )
    n = charge.Now(
        mode="auto",
        status="Preparing",
        soc=40.0,
        target=80.0,
        cheap=True,
        battery_soc=60.0,
        settings=dict(api.DEFAULTS),
    )
    out = asyncio.run(loadplan.build(object(), n, {}))
    by = {x["id"]: x for x in out["loads"]}
    assert out["window"] == "the cheap rate" and out["cap_kw"] == pytest.approx(18.4)
    assert set(by) == {"car", "battery", "water"} and by["water"]["kw"] == pytest.approx(3.0)
    assert by["car"]["weight"] == 50 and by["car"]["kw"] > 0 and by["battery"]["kw"] > 0
    unplugged = charge.Now(mode="auto", status="Available", soc=40.0, settings=dict(api.DEFAULTS))
    car = loadplan.car_load(unplugged, dict(api.DEFAULTS), 3.0)
    assert car.wants_kw == 0 and car.why == "not plugged in"
