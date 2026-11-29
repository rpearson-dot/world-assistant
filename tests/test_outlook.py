"""The planner outlook: cheapest slots against charging at once, the minimum saving, and the reason when nothing moves."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from app.modules.planner import outlook as O

TZ = ZoneInfo("Europe/London")
NOW = datetime(2026, 11, 29, 18, 0, tzinfo=UTC)


def slots(prices_by_hour: dict[int, float], day0=datetime(2026, 11, 29, tzinfo=UTC)):
    """Half-hour slots from NOW to the end of tomorrow; the price of an hour of the day (UTC)."""
    out, t = [], NOW
    while t < day0 + timedelta(days=2):
        out.append(O.Slot(t, t + timedelta(minutes=30), prices_by_hour.get(t.hour, 30.0)))
        t += timedelta(minutes=30)
    return out


CHEAP = {h: 7.5 for h in (1, 2, 3, 4)}


def test_car_is_planned_into_the_cheap_hours_and_the_saving_is_against_charging_now():
    car = O.Need("car", "Car", kwh=10.0, kw=5.0)  # two hours of charging
    out = O.build(NOW, slots(CHEAP), [car], [], 30.0, TZ)
    t = out["days"]["tomorrow"]
    assert t["worth"] and [s["pence"] for s in t["shifts"]] == [7.5]
    assert t["shifts"][0]["kwh"] == 10.0
    assert t["saving_p"] == 225.0  # 10 kWh x (30 - 7.5)
    assert out["days"]["today"]["shifts"] == [] and out["days"]["today"]["saving_p"] == 0


def test_a_saving_under_the_minimum_is_not_claimed_and_says_why():
    water = O.Need("water", "Hot water", kwh=1.0, kw=3.0)
    out = O.build(NOW, slots({1: 28.0}), [water], [], 30.0, TZ)  # 1 kWh x 2 p = 2 p
    t = out["days"]["tomorrow"]
    assert not t["worth"] and t["shifts"] == [] and t["saving_p"] == 0
    assert "under your 30 p minimum" in t["reason"] and "only varies by" in t["reason"]


def test_the_minimum_is_a_variable():
    car = O.Need("car", "Car", kwh=10.0, kw=5.0)
    assert O.build(NOW, slots(CHEAP), [car], [], 300.0, TZ)["days"]["tomorrow"]["worth"] is False
    assert O.build(NOW, slots(CHEAP), [car], [], 30.0, TZ)["days"]["tomorrow"]["worth"] is True


def test_quiet_hours_block_slots():
    car = O.Need("car", "Car", kwh=10.0, kw=5.0, quiet=lambda t: 1 <= t.hour < 3)
    t = O.build(NOW, slots(CHEAP), [car], [], 30.0, TZ)["days"]["tomorrow"]
    assert {s["start"].hour for s in t["shifts"]} == {3} or all(
        s["start"].hour >= 3 for s in t["shifts"]
    )


def test_nothing_needed_says_why_for_each_load():
    idle = [
        {"id": "car", "name": "Car", "why": "is already charged (80% of its 80% target)"},
        {"id": "water", "name": "Hot water", "why": "is already at temperature (54°C of 50°C)"},
    ]
    out = O.build(NOW, slots(CHEAP), [], idle, 30.0, TZ)
    assert out["days"]["today"]["reason"] == (
        "No demand today: Car is already charged (80% of its 80% target); "
        "Hot water is already at temperature (54°C of 50°C)."
    )


def test_no_rates_says_so():
    car = O.Need("car", "Car", kwh=10.0, kw=5.0)
    out = O.build(NOW, [], [car], [], 30.0, TZ)
    assert "No electricity rates are known for today" in out["days"]["today"]["reason"]


def test_hot_water_kwh_from_degrees():
    from app.modules.ecodan.control import hot_water_kwh

    st = {"tank_litres": 200, "hot_water_cop": 3.0}
    assert round(hot_water_kwh(40.0, 50.0, st), 2) == 0.78  # 10 degrees x 200 l x 1.163 Wh / COP 3
    assert hot_water_kwh(54.0, 50.0, st) == 0.0


def test_efficiency_from_the_house_own_records() -> None:
    from app.modules.planner.outlook_api import cop_from_days, round_trip

    assert cop_from_days([(2.0, 6.4), (3.0, 9.3)]) == 3.14
    assert cop_from_days([(0.5, 1.0)]) is None  # too little electricity to say
    assert round_trip(100.0, 92.0) == 0.92
    assert round_trip(5.0, 4.6) is None  # too little charged
    assert round_trip(100.0, 120.0) is None  # no battery gives back more than it took
