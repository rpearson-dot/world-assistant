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


def test_valves_in_a_merged_room_count_for_the_other():
    from app.modules.rooms.api import _by_area

    vs = [{"area_id": "ds", "entity": "a"}, {"area_id": "gf", "entity": "b"}, {"area_id": "", "entity": "c"}]
    got = _by_area(vs, {"ds": "gf"})
    assert list(got) == ["gf"] and [v["entity"] for v in got["gf"]] == ["a", "b"]
    assert list(_by_area(vs)) == ["ds", "gf"]


async def test_merge_into_moves_devices_and_can_be_undone():
    import os

    import sqlalchemy as sa
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    url = os.environ.get("WA_TEST_DATABASE_URL")
    if not url:
        pytest.skip("WA_TEST_DATABASE_URL not set")
    sync = sa.create_engine(url)
    with sync.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS room_device"))
        c.execute(text("DROP TABLE IF EXISTS room"))
        c.execute(text("CREATE TABLE room (area_id text primary key, merged_into text, updated_at timestamptz)"))
        c.execute(text("CREATE TABLE room_device (identifier text primary key, area_id text not null)"))
        c.execute(text("INSERT INTO room (area_id) VALUES ('a'), ('b'), ('c')"))
        c.execute(text("INSERT INTO room_device VALUES ('d1', 'a'), ('d2', 'b')"))
    engine = create_async_engine(url, poolclass=NullPool)
    try:
        await rooms.merge_into(engine, "a", "b")
        with sync.begin() as c:
            assert {r[0]: r[1] for r in c.execute(text("SELECT identifier, area_id FROM room_device"))} == {"d1": "b", "d2": "b"}
        with pytest.raises(ValueError, match="itself"):
            await rooms.merge_into(engine, "b", "b")
        with pytest.raises(ValueError, match="merged into another"):
            await rooms.merge_into(engine, "c", "a")
        with pytest.raises(ValueError, match="No such"):
            await rooms.merge_into(engine, "zz", "b")
        await rooms.merge_into(engine, "b", "c")  # b moves under c, and a (already under b) follows
        with sync.begin() as c:
            assert {r[0]: r[1] for r in c.execute(text("SELECT area_id, merged_into FROM room"))} == {"a": "c", "b": "c", "c": None}
        await rooms.merge_into(engine, "a", None)
        with sync.begin() as c:
            assert c.execute(text("SELECT merged_into FROM room WHERE area_id = 'a'")).scalar() is None
    finally:
        await engine.dispose()
        with sync.begin() as c:
            c.execute(text("DROP TABLE IF EXISTS room_device"))
            c.execute(text("DROP TABLE IF EXISTS room"))
        sync.dispose()
