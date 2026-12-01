"""Rooms copied from Home Assistant, quiet hours per room, and the air conditioner using its room's quiet hours."""

from datetime import UTC, datetime

import pytest

from app import loads as L
from app import rooms
from app.modules.airstage import loads as AL


def test_merge_floors_rooms_and_wa_devices():
    areas = [
        {"area_id": "mb", "name": "Master Bedroom", "floor_id": "up"},
        {"area_id": "lr", "name": "Living Room", "floor_id": None},
    ]
    floors = [{"floor_id": "up", "name": "Upstairs", "level": 1}]
    devices = [{"id": "d1", "identifiers": [["mqtt", "world_assistant_aircon_1"]], "area_id": "mb"},
               {"id": "d2", "identifiers": [["hue", "abc"]], "area_id": "lr"},
               {"id": "d3", "identifiers": [["mqtt", "world_assistant_nest_x"]], "area_id": None}]  # fmt: skip
    got = rooms.merge(areas, floors, devices)
    assert got["rooms"][0] == {
        "area_id": "mb",
        "name": "Master Bedroom",
        "floor": "Upstairs",
        "level": 1,
    }
    assert got["rooms"][1]["floor"] == "" and got["rooms"][1]["level"] is None
    assert got["devices"] == {
        "world_assistant_aircon_1": "mb"
    }  # other makers' devices and unplaced ones are left out


def test_parse_quiet():
    assert rooms.parse_quiet("22:30", "07:00") == [{"days": [], "start": "22:30", "end": "07:00"}]
    assert rooms.parse_quiet(None, "") == []
    with pytest.raises(ValueError, match="both"):
        rooms.parse_quiet("22:30", None)
    with pytest.raises(ValueError, match="22:30"):
        rooms.parse_quiet("25:00", "07:00")


def test_room_quiet_holds_a_unit():
    spec = rooms.parse_quiet("22:00", "07:00")
    assert L.quiet_now(spec, datetime(2026, 11, 30, 23, 0, tzinfo=UTC)) and not L.quiet_now(
        spec, datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
    )
    eff = {**AL.DEFAULTS, "quiet": spec}
    ld = AL.unit_load(
        "1",
        "Master Bedroom",
        {"indoor_c": 30.0, "mode": "cool", "power": True},
        eff,
        20,
        datetime(2026, 11, 30, 23, 0, tzinfo=UTC),
        False,
        False,
        False,
    )
    assert ld is not None and ld.quiet
