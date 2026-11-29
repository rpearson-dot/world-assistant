"""Home Assistant temperature sensors with their room and floor."""

from datetime import UTC, datetime

from app.ha_stats import temperature_sensors_from

NOW = datetime(2026, 11, 29, 9, 0, tzinfo=UTC)


def st(eid, state, name, unit="°C", dc="temperature", at="2026-11-29T08:50:00+00:00"):
    return {"entity_id": eid, "state": state, "last_updated": at,
            "attributes": {"device_class": dc, "unit_of_measurement": unit, "friendly_name": name}}  # fmt: skip


def test_sensors_keep_their_room_and_floor_from_the_entity_or_its_device():
    got = temperature_sensors_from(
        [
            st("sensor.a", "20.5", "Hall"),
            st("sensor.b", "68", "Bed", "°F"),
            st("sensor.c", "40", "Power", "W", "power"),
            st("sensor.d", "19", "WA unit"),
            st("sensor.e", "unavailable", "Loft"),
        ],
        [
            {"entity_id": "sensor.a", "area_id": "hall"},
            {"entity_id": "sensor.b", "device_id": "dev1"},
            {"entity_id": "sensor.d", "unique_id": "wa_airstage_1"},
        ],
        [{"id": "dev1", "area_id": "bed"}],
        [
            {"area_id": "hall", "name": "Hall", "floor_id": "g"},
            {"area_id": "bed", "name": "Bedroom", "floor_id": "f1"},
        ],
        [
            {"floor_id": "g", "name": "Ground", "level": 0},
            {"floor_id": "f1", "name": "First", "level": 1},
        ],
        NOW,
    )
    names = {x["entity"]: x for x in got}
    assert set(names) == {
        "sensor.a",
        "sensor.b",
        "sensor.e",
    }  # not the power sensor, not World Assistant's own
    assert (names["sensor.a"]["area"], names["sensor.a"]["floor"], names["sensor.a"]["c"]) == (
        "Hall",
        "Ground",
        20.5,
    )
    assert (names["sensor.b"]["area"], names["sensor.b"]["floor"], names["sensor.b"]["c"]) == (
        "Bedroom",
        "First",
        20.0,
    )
    assert names["sensor.e"]["c"] is None and names["sensor.e"]["area"] == ""
    assert [x["entity"] for x in got] == [
        "sensor.a",
        "sensor.b",
        "sensor.e",
    ]  # ground, first, then no floor
    assert names["sensor.a"]["age_min"] == 10.0
