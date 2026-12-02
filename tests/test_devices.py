"""Devices (module SDK 8): the shared description, the checks before a request reaches a module, and the API."""

import pytest

from app import devices
from app.devices import Device, Range
from app.modules import registry


def ac(**kw):
    base = {"identifier": "d1", "name": "Study", "kind": "air_conditioner",
                "capabilities": ("read_temperature", "switch", "set_target", "set_mode"),
                "ranges": {"set_target": Range("°C", 16, 30, 0.5)}, "modes": ("cool", "heat"), "warnings": ("noisy",)}
    return Device(**{**base, **kw})


def charger():
    return Device(identifier="c1", name="Charger", kind="ev_charger", capabilities=("read_power", "set_level"),
                  ranges={"set_level": Range("A", 6, 32, 1, zero_off=True)})


def test_a_good_description_has_no_problems():
    assert devices.problems(ac()) == [] and devices.problems(charger()) == []


@pytest.mark.parametrize("bad, word", [
    ({"capabilities": ("set_temp",)}, "unknown capability"),
    ({"warnings": ("loud",)}, "unknown warning"),
    ({"ranges": {}}, "needs its range"),
    ({"ranges": {"set_target": Range("°C", 30, 16)}}, "makes no sense"),
    ({"modes": ("cool",)}, "needs the modes"),
    ({"kind": "boiler"}, "kind_label"),
    ({"serves": ("d1",)}, "cannot serve itself"),
])
def test_a_bad_description_says_why(bad, word):
    assert any(word in p for p in devices.problems(ac(**bad)))


def test_a_module_may_add_a_kind_if_it_labels_it():
    assert devices.problems(ac(kind="boiler", kind_label="Gas boiler")) == []


def test_values_are_checked_against_the_range_and_made_exact():
    d = ac()
    assert devices.check_value(d, "set_target", "21.3") == 21.5
    assert devices.check_value(d, "switch", True) is True
    assert devices.check_value(d, "set_mode", "heat") == "heat"
    for cap, val in (("set_target", 40), ("set_target", "warm"), ("switch", "on"), ("set_mode", "turbo"), ("set_level", 5)):
        with pytest.raises(ValueError):
            devices.check_value(d, cap, val)


def test_a_level_can_be_zero_for_off_only_when_the_device_says_so():
    c = charger()
    assert devices.check_value(c, "set_level", 0) == 0.0
    assert devices.check_value(c, "set_level", 16) == 16.0
    with pytest.raises(ValueError):
        devices.check_value(c, "set_level", 3)
    no_zero = Device(**{**c.__dict__, "ranges": {"set_level": Range("A", 6, 32, 1)}})
    with pytest.raises(ValueError):
        devices.check_value(no_zero, "set_level", 0)


def fake_registry(monkeypatch, describers, controllers=None):
    table = {"device.describe": describers, "device.control": controllers or []}
    monkeypatch.setattr(registry, "provided", lambda point: table.get(point, []))


async def test_describe_all_marks_the_module_drops_bad_ones_and_keeps_the_first_of_a_duplicate(monkeypatch):
    async def a(engine):
        return [ac(), ac(identifier="bad", capabilities=("nope",))]

    async def b(engine):
        return [ac(name="Copy"), charger()]

    fake_registry(monkeypatch, [("airstage", a), ("ocpp", b)])
    got = await devices.describe_all(None)
    assert [(d.identifier, d.name, d.module) for d in got] == [("d1", "Study", "airstage"), ("c1", "Charger", "ocpp")]


async def test_a_failing_module_does_not_hide_the_others(monkeypatch):
    async def broken(engine):
        raise RuntimeError("down")

    async def fine(engine):
        return [charger()]

    fake_registry(monkeypatch, [("a", broken), ("b", fine)])
    assert [d.identifier for d in await devices.describe_all(None)] == ["c1"]


async def test_control_checks_then_passes_the_exact_value_to_the_owning_module(monkeypatch):
    calls = []

    async def describe(engine):
        return [ac()]

    async def control(engine, identifier, capability, value, who):
        calls.append((identifier, capability, value, who))
        return {"ok": True}

    fake_registry(monkeypatch, [("airstage", describe)], [("airstage", control)])
    assert await devices.control(None, "d1", "set_target", "21.2", who="test") == {"ok": True}
    assert calls == [("d1", "set_target", 21.0, "test")]
    with pytest.raises(ValueError):
        await devices.control(None, "d1", "set_target", 99)
    with pytest.raises(LookupError):
        await devices.control(None, "nope", "switch", True)
    assert len(calls) == 1


async def test_automatic_requests_respect_the_automation_switch_and_quiet_hours(monkeypatch):
    from app import rooms

    async def describe(engine):
        return [ac()]

    async def control(engine, identifier, capability, value, who):
        return {"ok": True}

    fake_registry(monkeypatch, [("airstage", describe)], [("airstage", control)])
    state = {"off": {"d1"}, "quiet": {}}

    async def off(engine):
        return state["off"]

    async def quiet(engine):
        return state["quiet"]

    monkeypatch.setattr(rooms, "automation_off_by_device", off)
    monkeypatch.setattr(rooms, "quiet_by_device", quiet)
    with pytest.raises(devices.Refused, match="Automation is off"):
        await devices.control(None, "d1", "switch", True, automatic=True)
    assert await devices.control(None, "d1", "switch", True) == {"ok": True}  # a person is never refused
    state["off"] = set()
    state["quiet"] = {"d1": [{"start": "00:00", "end": "23:59"}]}
    with pytest.raises(devices.Refused, match="quiet hours"):
        await devices.control(None, "d1", "switch", True, automatic=True)
    assert await devices.control(None, "d1", "switch", True, automatic=True, quiet_ok=True) == {"ok": True}


def test_the_airstage_units_describe_themselves_as_valid_devices():
    import asyncio

    from app.modules.airstage import devices as air

    class Conn:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    class Eng:
        def connect(self):
            return Conn()

    from app.modules.airstage import api

    async def units(conn):
        return [{"id": "u1", "name": "Study"}]

    orig = api.units
    api.units = units
    try:
        got = asyncio.run(air.describe(Eng()))
    finally:
        api.units = orig
    assert got[0].identifier == "world_assistant_aircon_u1" and devices.problems(got[0]) == []
    assert "noisy" in got[0].warnings


def test_a_module_that_uses_the_device_points_says_it_was_written_for_sdk_8():
    for m in registry.modules():
        if "device.describe" in m.provides or "device.control" in m.provides:
            assert m.sdk >= 8, m.id


def test_the_nest_modes_map_to_google_names():
    from app.modules.nest import devices as n

    assert n._TO_GOOGLE == {"Heat": "HEAT", "Cool": "COOL", "Heat/Cool": "HEATCOOL", "Off": "OFF"}


async def test_the_heat_pump_serves_its_space_heating_and_hot_water(monkeypatch):
    from app.modules.ecodan import api as eapi
    from app.modules.ecodan import devices as ed

    class Conn:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    class Eng:
        def connect(self):
            return Conn()

    async def latest(conn):
        return [{"device": "h1", "name": "Heat pump"}]

    monkeypatch.setattr(eapi, "latest", latest)
    got = await ed.describe(Eng())
    pump = got[0]
    assert pump.kind == "heat_pump" and {d.identifier for d in got[1:]} == set(pump.serves)
    assert {d.kind for d in got[1:]} == {"thermostat", "water_heater"}
    assert all(devices.problems(d) == [] for d in got)


def _scanned(found, cared=None, mac="aa:bb:cc:00:11:22", ip="10.0.0.5", name="Study"):
    return [({"mac": mac, "ip": ip, "name": name}, found, cared or {})]


def test_discovery_guesses_an_unlooked_after_device_and_leaves_out_one_a_module_has():
    from app.modules.discovery import devices as dd

    found = {"kind": "airstage", "sure": "likely", "module": "airstage"}
    got = dd.guesses(_scanned(found))
    assert [(d.identifier, d.kind, d.sure, d.capabilities) for d in got] == [("network_aabbcc001122", "air_conditioner", False, ())]
    assert devices.problems(got[0]) == []
    assert dd.guesses(_scanned(found, {"airstage": {"10.0.0.5"}})) == []  # a module looks after it
    assert dd.guesses(_scanned({"kind": "printer", "sure": "likely"})) == []  # not a kind of device
    assert dd.guesses(_scanned({"kind": None, "sure": None})) == []


async def test_a_person_may_correct_a_guess_but_not_a_declared_device(monkeypatch):
    async def a(engine):
        return [ac(), Device("network_x", "Thing", "plug", sure=False)]

    fake_registry(monkeypatch, [("m", a)])
    state = {"fix": {"network_x": {"kind": "light", "name": "Lamp"}, "d1": {"kind": "plug"}}}

    async def fixes(engine):
        return state["fix"]

    monkeypatch.setattr(devices, "overrides", fixes)
    got = {d.identifier: d for d in await devices.describe_all(None)}
    assert (got["network_x"].kind, got["network_x"].name, got["network_x"].sure) == ("light", "Lamp", False)
    assert got["d1"].kind == "air_conditioner"  # a declared device ignores a correction
