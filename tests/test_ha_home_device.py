"""The read-only Home device World Assistant offers Home Assistant: house and floor temperature, the car decision, the shares."""

import pytest

from app.ha_publish import home_device


def test_home_device_has_temperatures_decision_and_shares():
    d = home_device(
        {"c": 20.4, "why": "3 rooms", "used": [1, 2, 3], "left_out": [], "rooms": [],
         "floors": [{"floor": "Ground floor", "c": 20.1, "rooms": 2}, {"floor": "First", "c": 21.0, "rooms": 1}]},
        {"latest": {"plan": "wait", "why": "waiting", "ha_plan": "wait", "at": "2026-11-29T10:00:00Z"}, "act": False},
        {"total_kw": 3.0, "window": "the cheap rate", "extra_kw": 3.0, "cap_kw": 5.0,
         "loads": [{"id": "car", "name": "Car", "kw": 2.0, "wants_kw": 4.6, "reason": "weight 50"},
                   {"id": "ecodan_hot_water", "name": "Hot water", "kw": 1.0, "wants_kw": 3.0, "reason": "weight 20"}]})  # fmt: skip
    got = {s.key: s for s in d.sensors}
    assert got["house_temperature"].state == 20.4 and got["house_temperature"].unit == "°C"
    assert got["floor_ground_floor"].state == 20.1 and "floor_first" in got
    assert (
        got["car_charging_plan"].state == "wait"
        and got["share_car"].state == 2.0
        and got["share_ecodan_hot_water"].unit == "kW"
    )
    assert got["planned_load_kw"].state == 3.0


def test_home_device_with_nothing_is_skipped():
    with pytest.raises(ValueError):
        home_device(None, None, None)
