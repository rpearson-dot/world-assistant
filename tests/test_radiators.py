"""Radiator valves: finding them in Home Assistant, a room's temperature, and how far to move a valve."""

from datetime import UTC, datetime

from app import radiators as R

NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)


def test_valves_from_home_assistant():
    states = [
        {"entity_id": "climate.trv_lounge", "state": "heat", "last_updated": NOW.isoformat(),
         "attributes": {"friendly_name": "Lounge radiator", "current_temperature": 22.1, "temperature": 21, "hvac_action": "heating", "min_temp": 5, "max_temp": 28}},
        {"entity_id": "sensor.trv_lounge_battery", "state": "8", "attributes": {"device_class": "battery"}},
        {"entity_id": "climate.wa_nest_x", "state": "heat", "attributes": {}},
        {"entity_id": "sensor.other", "state": "1", "attributes": {}},
    ]  # fmt: skip
    ents = [{"entity_id": "climate.trv_lounge", "device_id": "d1", "unique_id": "zwave_1"},
            {"entity_id": "sensor.trv_lounge_battery", "device_id": "d1"},
            {"entity_id": "climate.wa_nest_x", "unique_id": "wa_nest_x_climate"}]  # fmt: skip
    got = R.valves_from(states, ents, [{"id": "d1", "area_id": "lr"}], [{"area_id": "lr", "name": "Living Room", "floor_id": "g"}],
                        [{"floor_id": "g", "name": "Ground", "level": 0}], NOW)  # fmt: skip
    assert len(got) == 1  # World Assistant's own climate and non-climate entities are left out
    v = got[0]
    assert (
        v["area"] == "Living Room"
        and v["floor"] == "Ground"
        and v["current_c"] == 22.1
        and v["target_c"] == 21.0
    )
    assert v["battery_pct"] == 8.0 and v["battery_low"] and v["action"] == "heating"


def test_room_temp_uses_fresh_sensors_only():
    assert (
        R.room_temp(
            [{"c": 19.0, "age_min": 5}, {"c": 21.0, "age_min": 5}, {"c": 30.0, "age_min": 600}]
        )
        == 20.0
    )
    assert R.room_temp([{"c": 19.0, "age_min": 900}]) is None


V = {"target_c": 20.0, "state": "heat", "min_c": 5, "max_c": 28}


def test_three_states_not_fine_control():
    up, why = R.desired(18.0, 20.0, V, None)  # well below: open to target + 2
    assert up == 22.0 and "below" in why
    V19 = {**V, "target_c": 19.0}
    down, why = R.desired(21.0, 20.0, V19, None)  # above: ease to target - 2
    assert down == 18.0 and "above" in why
    back, _ = R.desired(
        20.1, 20.0, {**V, "target_c": 22.0}, None
    )  # within the dead band: back to the target
    assert back == 20.0


def test_leaves_the_valve_alone_when_it_should():
    assert R.desired(20.0, 20.0, V, None)[0] is None  # already at target
    assert (
        R.desired(20.3, 20.0, {**V, "target_c": 20.5}, None)[0] is None
    )  # a half degree off is left
    assert R.desired(18.0, 20.0, V, 30)[0] is None  # changed 30 min ago: an hour must pass
    assert R.desired(None, 20.0, V, None)[1] == "no fresh room temperature"
    assert R.desired(18.0, None, V, None)[1] == "the room has no target"
    assert (
        R.desired(18.0, 20.0, {**V, "state": "unavailable"}, None)[1]
        == "the valve is not reporting"
    )


def test_never_beyond_the_limits():
    assert R.desired(10.0, 25.0, {**V, "target_c": 20.0}, None)[0] == 26.0  # capped at max_c
    assert R.desired(30.0, 9.0, {**V, "target_c": 20.0}, None)[0] == 8.0  # and at the floor


def test_lagging_rooms():
    rooms = [
        {"name": "A", "room_c": 18.0, "target_c": 20.0},
        {"name": "B", "room_c": 19.8, "target_c": 20.0},
        {"name": "C", "room_c": None, "target_c": 20.0},
    ]
    assert R.lagging(rooms) == ["A"]


def test_the_nest_and_air_conditioners_count_as_room_sensors_but_not_valves():
    states = [
        {"entity_id": "climate.wa_nest_x", "state": "heat", "last_updated": "2026-11-30T09:00:00+00:00",
         "last_reported": NOW.isoformat(), "attributes": {"friendly_name": "Living Room", "current_temperature": 20.3}},
        {"entity_id": "climate.trv_a", "state": "heat", "last_updated": NOW.isoformat(),
         "attributes": {"current_temperature": 24.0}},
        {"entity_id": "climate.wa_dead", "state": "heat", "last_updated": NOW.isoformat(), "attributes": {}},
    ]  # fmt: skip
    ents = [{"entity_id": "climate.wa_nest_x", "device_id": "n", "unique_id": "wa_nest_x_climate"},
            {"entity_id": "climate.trv_a", "unique_id": "zwave_1"},
            {"entity_id": "climate.wa_dead", "unique_id": "wa_dead_climate"}]  # fmt: skip
    got = R.thermostat_readings(states, ents, [{"id": "n", "area_id": "lr"}], [{"area_id": "lr", "name": "Living Room"}], NOW)
    assert [(g["entity"], g["c"], g["area"], g["age_min"]) for g in got] == [("climate.wa_nest_x", 20.3, "Living Room", 0.0)]


def test_a_valves_own_device_is_named_so_its_sensor_can_be_left_out():
    states = [{"entity_id": "climate.trv_a", "state": "heat", "last_updated": NOW.isoformat(), "attributes": {}}]
    ents = [{"entity_id": "climate.trv_a", "device_id": "d9", "unique_id": "zwave_1"}]
    assert R.valves_from(states, ents, [], [], [], NOW)[0]["device_id"] == "d9"
