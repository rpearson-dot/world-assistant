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


# --- the temperature marker on every room's slider (not only rooms with radiator valves) -----------------------------


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _Engine:
    """Stands in for the database: the latest air-conditioner indoor readings, as (unit, indoor_c, age in minutes)."""

    def __init__(self, ac_rows):
        self.ac_rows = ac_rows

    def connect(self):
        engine = self

        class Conn:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def execute(self, *a, **k):
                return _Rows(engine.ac_rows)

        return Conn()


def _room(area_id, name, devices=(), merged_into=None):
    return {"area_id": area_id, "name": name, "present": True, "merged_into": merged_into, "devices": list(devices)}


async def _temps(monkeypatch, listing, sensors, ac_rows=(), ha_down=False):
    from app import ha_stats, rooms
    from app.modules.rooms import api

    async def fake_listing(engine):
        return listing

    async def fake_radiators(engine):
        if ha_down:
            raise ha_stats.HassError("no route to host")
        return {"valves": [], "sensors": sensors}

    monkeypatch.setattr(rooms, "listing", fake_listing)
    monkeypatch.setattr(ha_stats, "radiators", fake_radiators)
    return await api.room_temps(_Engine(list(ac_rows)), {"stale_min": 60})


def _s(area, c, age=5.0, valve=False):
    return {"area": area, "c": c, "age_min": age, "valve": valve, "name": f"{area} sensor"}


@pytest.mark.asyncio
async def test_a_room_with_an_air_conditioner_uses_its_sensor_first(monkeypatch):
    out = await _temps(
        monkeypatch,
        [_room("mb", "Master bedroom", ["world_assistant_aircon_u1"])],
        [_s("Master bedroom", 19.4)],
        ac_rows=[("u1", 21.0, 2.0)],
    )
    assert out == {"mb": {"room_c": 19.4, "from": "sensor"}}  # not the unit's own reading


@pytest.mark.asyncio
async def test_a_room_with_only_a_sensor_has_a_reading(monkeypatch):
    out = await _temps(monkeypatch, [_room("en", "En-suite")], [_s("En-suite", 22.1)])
    assert out == {"en": {"room_c": 22.1, "from": "sensor"}}


@pytest.mark.asyncio
async def test_the_air_conditioner_is_the_fallback_when_there_is_no_sensor_or_home_assistant(monkeypatch):
    rooms_ = [_room("mb", "Master bedroom", ["world_assistant_aircon_u1", "some_other_device"])]
    out = await _temps(monkeypatch, rooms_, [], ac_rows=[("u1", 20.5, 4.0)], ha_down=True)
    assert out == {"mb": {"room_c": 20.5, "from": "air conditioner"}}


@pytest.mark.asyncio
async def test_a_valves_own_sensor_counts_only_when_the_room_has_no_other(monkeypatch):
    out = await _temps(monkeypatch, [_room("s", "Study")], [_s("Study", 23.0, valve=True)])
    assert out == {"s": {"room_c": 23.0, "from": "radiator valve"}}


@pytest.mark.asyncio
async def test_stale_readings_and_empty_rooms_are_left_out(monkeypatch):
    out = await _temps(
        monkeypatch,
        [_room("a", "Attic", ["world_assistant_aircon_u9"]), _room("h", "Hall")],
        [_s("Hall", 18.0, age=300.0)],  # five hours old
        ac_rows=[("u9", 19.0, 200.0)],  # the unit has not reported for over three hours
    )
    assert out == {}


@pytest.mark.asyncio
async def test_a_sensor_in_a_merged_room_counts_for_the_other(monkeypatch):
    out = await _temps(
        monkeypatch,
        [_room("gf", "Ground floor loo"), _room("dl", "Downstairs loo", merged_into="gf")],
        [_s("Downstairs loo", 20.2)],
    )
    assert out == {"gf": {"room_c": 20.2, "from": "sensor"}}
