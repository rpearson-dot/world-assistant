"""The heat pump's hourly electricity from the Ecodan's running daily counters."""

from datetime import UTC, datetime, timedelta

from app.modules.ecodan.energy import hourly

T = datetime(2026, 11, 29, 21, 0, tzinfo=UTC)


def r(minutes: int, kwh: float, device: str = "a") -> dict:
    return {"device": device, "at": T + timedelta(minutes=minutes), "kwh": kwh}


def test_each_step_is_the_energy_used_in_that_time():
    got = hourly([r(0, 1.0), r(10, 1.2), r(20, 1.5), r(30, 1.5)])
    assert got == [(T, 0.5)]


def test_a_step_across_an_hour_boundary_is_shared_by_time():
    got = dict(hourly([r(50, 2.0), r(70, 2.4)]))  # 21:50 to 22:10, 0.4 kWh: half each side
    assert got == {T: 0.2, T + timedelta(hours=1): 0.2}


def test_a_restarted_counter_counts_what_it_holds_and_a_long_gap_counts_nothing():
    got = dict(hourly([r(0, 9.0), r(10, 9.5), r(20, 0.3), r(30, 0.8)]))  # restarts between 21:10 and 21:20
    assert got == {T: 1.3}  # 0.5 + 0.3 (since the restart) + 0.5
    assert hourly([r(0, 1.0), r(300, 4.0)]) == []  # five hours of silence: not attributed


def test_two_heat_pumps_add_and_blank_readings_are_skipped():
    got = hourly([r(0, 1.0, "a"), r(10, 1.4, "a"), r(0, 0.0, "b"), r(10, 0.1, "b"), {"device": "a", "at": T, "kwh": None}])
    assert got == [(T, 0.5)]
