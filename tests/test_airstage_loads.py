"""Air conditioners as loads: settings inherit from a group, quiet hours hold, and the floor override."""

from __future__ import annotations

from datetime import UTC, datetime

from app.modules.airstage import loads as AL

NIGHT = datetime(2026, 11, 28, 3, 0, tzinfo=UTC)  # Saturday 03:00
DAY = datetime(2026, 11, 28, 14, 0, tzinfo=UTC)
CONF = {"groups": {"bedrooms": {"floor_c": 18.0, "quiet": [{"days": [], "start": "22:00", "end": "07:00"}]}},
        "units": {"a": {"group": "bedrooms"}, "b": {"group": "bedrooms", "floor_c": 16.0}, "c": {}}}  # fmt: skip


def st(indoor: float, power: bool = False, mode: str = "heat") -> dict:
    return {"indoor_c": indoor, "power": power, "mode": mode}


def test_unit_beats_group_beats_default() -> None:
    assert AL.effective(CONF, "a")["floor_c"] == 18.0
    assert AL.effective(CONF, "b")["floor_c"] == 16.0
    assert AL.effective(CONF, "c")["floor_c"] == AL.DEFAULTS["floor_c"] and AL.effective(CONF, "c")["quiet"] == []


def test_quiet_hours_hold_a_unit_that_would_otherwise_start() -> None:
    eff = AL.effective(CONF, "a")
    ld = AL.unit_load("a", "Bed", st(15.0), eff, 20, NIGHT, False, False, False)
    assert ld and ld.quiet and ld.floor_kw == 0.0


def test_floor_override_lets_the_only_heat_run_quietly() -> None:
    conf = {"units": {"m": {"quiet": [{"days": [], "start": "22:00", "end": "07:00"}], "quiet_override": True}}}
    ld = AL.unit_load("m", "Master", st(15.0), AL.effective(conf, "m"), 20, NIGHT, False, False, False)
    assert ld and not ld.quiet and ld.floor_kw > 0


def test_pre_heat_only_in_a_cheap_window_and_when_enabled() -> None:
    conf = {"units": {"x": {"pre_heat": True}}}
    eff = AL.effective(conf, "x")
    assert AL.unit_load("x", "X", st(19.0), eff, 20, DAY, True, False, False).wants_kw > 0
    assert AL.unit_load("x", "X", st(19.0), eff, 20, DAY, False, False, False).wants_kw == 0
    assert AL.unit_load("x", "X", st(None), eff, 20, DAY, True, False, False) is None


def test_publish_says_why_when_no_broker_is_set_up(monkeypatch) -> None:
    import asyncio
    from types import SimpleNamespace

    from app.modules.airstage import ha

    async def load(engine):
        return SimpleNamespace(active=False, host=""), None

    seen = {}

    async def status(engine, **f):
        seen.update(f)

    monkeypatch.setattr(ha, "load", load)
    monkeypatch.setattr(ha, "_status", status)
    out = asyncio.run(ha.publish(None, [{"id": "a", "name": "A"}], {}))
    assert out["ok"] is False and "MQTT" in out["error"] and seen["ok"] is False
