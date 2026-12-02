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
    assert (
        AL.effective(CONF, "c")["floor_c"] == AL.DEFAULTS["floor_c"]
        and AL.effective(CONF, "c")["quiet"] == []
    )


def test_quiet_hours_hold_a_unit_that_would_otherwise_start() -> None:
    eff = AL.effective(CONF, "a")
    ld = AL.unit_load("a", "Bed", st(15.0), eff, 20, NIGHT, False, False, False)
    assert ld and ld.quiet and ld.floor_kw == 0.0


def test_floor_override_lets_the_only_heat_run_quietly() -> None:
    conf = {
        "units": {
            "m": {"quiet": [{"days": [], "start": "22:00", "end": "07:00"}], "quiet_override": True}
        }
    }
    ld = AL.unit_load(
        "m", "Master", st(15.0), AL.effective(conf, "m"), 20, NIGHT, False, False, False
    )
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


def test_a_room_above_the_cool_point_is_always_cooled_and_below_the_warm_point_always_warmed() -> (
    None
):
    eff = AL.effective({}, "x")
    assert (eff["floor_c"], eff["ceiling_c"]) == (16.0, 27.0)
    hot = AL.unit_load("x", "X", st(28.0, mode="cool"), eff, 20, DAY, False, False, False)
    cold = AL.unit_load("x", "X", st(15.0), eff, 20, DAY, False, False, False)
    fine = AL.unit_load("x", "X", st(21.0), eff, 20, DAY, False, False, False)
    assert hot and hot.floor_kw > 0 and "cools" in hot.why
    assert cold and cold.floor_kw > 0 and "warms" in cold.why
    assert fine and fine.floor_kw == 0 and fine.wants_kw == 0


def test_quiet_hours_still_hold_a_hot_room_unless_it_may_run_quietly() -> None:
    q = [{"days": [], "start": "22:00", "end": "07:00"}]
    held = AL.effective({"units": {"a": {"quiet": q}}}, "a")
    ok = AL.effective({"units": {"a": {"quiet": q, "quiet_override": True}}}, "a")
    assert (
        AL.unit_load("a", "A", st(29.0, mode="cool"), held, 20, NIGHT, False, False, False).floor_kw
        == 0
    )
    assert (
        AL.unit_load("a", "A", st(29.0, mode="cool"), ok, 20, NIGHT, False, False, False).floor_kw
        > 0
    )


def test_the_comfortable_range_decides_three_bands() -> None:
    """Inside it nothing; just outside it only on cheap or spare power; past the unit's ceiling or floor whatever the cost."""
    eff = {**AL.effective({}, "x"), "comfort_low_c": 19.0, "comfort_high_c": 23.0}
    cool = lambda t, cheap, power=False: AL.unit_load("x", "X", st(t, power, "cool"), eff, 20, DAY, cheap, False, False)
    assert cool(21.0, True).wants_kw == 0  # comfortable: even cheap power is not spent
    assert cool(24.0, False).wants_kw == 0 and cool(24.0, False).floor_kw == 0  # a little warm, standard rate: leave it
    assert cool(24.0, True).wants_kw > 0 and cool(24.0, True).floor_kw == 0  # a little warm, cheap power: cool it
    assert cool(30.0, False).floor_kw > 0  # past the ceiling: cool it whatever it costs
    warm = AL.unit_load("x", "X", st(18.0, False, "heat"), eff, 20, DAY, True, False, False)
    assert warm.wants_kw > 0 and warm.floor_kw == 0


def test_a_running_unit_keeps_going_half_a_degree_into_the_range() -> None:
    eff = {**AL.effective({}, "x"), "comfort_low_c": 19.0, "comfort_high_c": 23.0}
    on = AL.unit_load("x", "X", st(22.7, True, "cool"), eff, 20, DAY, True, False, False)
    off = AL.unit_load("x", "X", st(22.7, False, "cool"), eff, 20, DAY, True, False, False)
    assert on.wants_kw > 0 and off.wants_kw == 0  # no stopping and starting at the edge
