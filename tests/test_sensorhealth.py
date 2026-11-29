"""Sensor health: batteries found beside a sensor, offline and low-battery judgement, and the usual reading that stands in
for an offline sensor."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from app import housetemp as H
from app import sensorhealth as SH

TZ = ZoneInfo("Europe/London")
ENTS = [
    {"entity_id": "sensor.bed_temp", "device_id": "d1"},
    {"entity_id": "sensor.bed_battery", "device_id": "d1"},
    {"entity_id": "sensor.hall_temp", "device_id": "d2"},
    {"entity_id": "binary_sensor.den_low", "device_id": "d3"},
    {"entity_id": "sensor.den_temp", "device_id": "d3"},
]
STATES = {
    "sensor.bed_temp": {"state": "19.5", "attributes": {"device_class": "temperature"}},
    "sensor.bed_battery": {"state": "14", "attributes": {"device_class": "battery"}},
    "sensor.hall_temp": {"state": "20", "attributes": {"device_class": "temperature"}},
    "binary_sensor.den_low": {"state": "on", "attributes": {"device_class": "battery"}},
    "sensor.den_temp": {"state": "18", "attributes": {"device_class": "temperature"}},
}


def test_the_battery_is_found_on_the_same_device() -> None:
    b = SH.battery_of("sensor.bed_temp", STATES, ENTS)
    assert b and b.entity == "sensor.bed_battery" and b.level == 14.0
    assert SH.battery_of("sensor.hall_temp", STATES, ENTS) is None  # mains powered, or does not say
    flag = SH.battery_of("sensor.den_temp", STATES, ENTS)
    assert flag and flag.level is None and flag.low is True
    own = {"sensor.x": {"state": "20", "attributes": {"battery_level": 8}}}
    assert (
        SH.battery_of("sensor.x", own, [{"entity_id": "sensor.x", "device_id": None}]).level == 8.0
    )  # type: ignore[union-attr]


def test_assess() -> None:
    ok = SH.assess("19.5", 5, SH.Battery("b", 80))
    assert ok["status"] == "ok"
    assert SH.assess("19.5", 5, SH.Battery("b", 14))["status"] == "ok"  # warns at 10%
    assert SH.assess("19.5", 5, SH.Battery("b", 9))["status"] == "battery_low"
    assert SH.assess("19.5", 5, SH.Battery("b", None, True))["status"] == "battery_low"
    assert SH.assess("unavailable", 5, None)["status"] == "offline"
    assert (
        SH.assess("19.5", 7 * 60, SH.Battery("b", 5))["status"] == "offline"
    )  # silent for 7 h beats a low battery


def _history(days: int = 6) -> list[tuple[datetime, float]]:
    now = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
    return [
        (now - timedelta(days=d, minutes=m), 19.0 + 0.1 * d)
        for d in range(1, days + 1)
        for m in (0, 15, 30)
    ]


def test_the_usual_reading_at_this_hour() -> None:
    at = datetime(2026, 11, 29, 12, 5, tzinfo=UTC)
    assert SH.typical_c(_history(), at, TZ) == 19.4
    assert SH.typical_c(_history(1), at, TZ) is None  # too little history
    assert SH.typical_c([], at, TZ) is None


def test_a_stand_in_only_for_a_while() -> None:
    at = datetime(2026, 11, 29, 12, 5, tzinfo=UTC)
    got = SH.stand_in(_history(), 10, at, TZ)
    assert got and got["weight"] == 0.5 and "estimated" in got["note"]
    assert SH.stand_in(_history(), 100, at, TZ) is None  # gone too long


def test_the_house_temperature_marks_an_estimate_and_goes_on_without_the_dead_sensor() -> None:
    a = H.Sample("a", "Bed", 19.0, 5, area="Bed")
    b = H.Sample("b", "Den", 21.0, 5, area="Den")
    est = H.Sample(
        "c",
        "Hall",
        20.0,
        0,
        weight=0.5,
        area="Hall",
        estimate="estimated: its usual 20.0°C at this hour",
    )
    out = H.combine([a, b, est])
    assert out["c"] is not None and out["estimated"] == ["Hall"]
    assert H.combine([a, b])["estimated"] == []


def test_say_it_once_a_day() -> None:
    state: dict[str, str] = {}
    t = datetime(2026, 11, 29, 9, 0, tzinfo=UTC)
    assert (
        SH.due(state, "x", t)
        and not SH.due(state, "x", t + timedelta(hours=3))
        and SH.due(state, "x", t + timedelta(hours=25))
    )


def test_a_low_battery_is_said_once_a_week_and_an_offline_sensor_once_a_day() -> None:
    from datetime import timedelta as td

    state: dict[str, str] = {}
    t = datetime(2026, 11, 29, 9, 0, tzinfo=UTC)
    assert (
        SH.due(state, "b", t, td(days=7))
        and not SH.due(state, "b", t + td(days=6), td(days=7))
        and SH.due(state, "b", t + td(days=7, minutes=1), td(days=7))
    )
    assert SH.due(state, "o", t, td(hours=24)) and SH.due(
        state, "o", t + td(hours=25), td(hours=24)
    )
