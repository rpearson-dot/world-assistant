"""Pre-heating: the learned warm-up rate, the lead time and the next time a clock reading comes round. Pure."""

from datetime import UTC, datetime, timedelta

from app.modules.rooms import warmup as P


def run(start, mins, c0, c1, step=2):
    out, n = [], mins // step
    for i in range(n + 1):
        out.append({"at": start + timedelta(minutes=i * step), "power": True, "mode": "heat", "indoor_c": c0 + (c1 - c0) * i / n})
    return out


def test_rate_is_the_median_of_heating_runs_and_needs_three():
    t = datetime(2026, 12, 1, 5, tzinfo=UTC)
    rs = run(t, 60, 15, 17) + run(t + timedelta(days=1), 60, 15, 18) + run(t + timedelta(days=2), 60, 15, 19)
    assert P.warmup_rate(rs) == 3.0  # 2, 3 and 4 degrees an hour
    assert P.warmup_rate(rs[:-1] and run(t, 60, 15, 17) + run(t + timedelta(days=1), 60, 15, 18)) is None


def test_short_off_and_cooling_runs_are_ignored():
    t = datetime(2026, 12, 1, 5, tzinfo=UTC)
    ok = [x for d in range(3) for x in run(t + timedelta(days=d), 60, 15, 17)]
    short = run(t + timedelta(days=5), 20, 15, 19)
    off = [{**x, "power": False} for x in run(t + timedelta(days=6), 60, 15, 19)]
    down = run(t + timedelta(days=7), 60, 19, 15)
    assert P.warmup_rate(ok + short + off + down) == 2.0


def test_cooling_rate_uses_cool_mode_and_falling_temperature():
    t = datetime(2026, 7, 1, 13, tzinfo=UTC)
    rs = [{**x, "mode": "cool"} for d in range(3) for x in run(t + timedelta(days=d), 60, 28, 26)]
    assert P.warmup_rate(rs, cooling=True) == 2.0
    assert P.warmup_rate(rs) is None  # none of it was heating


def test_lead_time():
    assert P.lead_minutes(17.0, 19.0, 2.0) == (70, False, "heat")  # an hour for two degrees, and ten minutes' margin
    assert P.lead_minutes(17.0, 19.0, None) == (130, True, "heat")  # assumed one degree an hour
    assert P.lead_minutes(19.3, 19.0, 2.0)[0] == 0  # within half a degree
    assert P.lead_minutes(5.0, 25.0, 0.5)[0] == P.MAX_LEAD_MIN
    assert P.lead_minutes(27.0, 24.0, 2.0, 3.0) == (70, False, "cool")  # a hot room is cooled at the cooling rate
    assert P.lead_minutes(27.0, 24.0, 2.0, None) == (190, True, "cool")


def test_next_by_is_today_while_ahead_else_tomorrow_in_local_time():
    now = datetime(2026, 7, 1, 5, 0, tzinfo=UTC)  # 06:00 in London in summer
    assert P.next_by(now, "07:00", "Europe/London") == datetime(2026, 7, 1, 6, 0, tzinfo=UTC)
    assert P.next_by(now, "05:30", "Europe/London") == datetime(2026, 7, 2, 4, 30, tzinfo=UTC)


def test_valid_time():
    assert P.valid_time("07:00") and not P.valid_time("7:0") and not P.valid_time("25:00") and not P.valid_time(None)


async def test_start_units_reports_each_unit(monkeypatch):
    from app import devices
    from app.modules.rooms import preheat

    calls = []

    async def fake(engine, ident, capability, value, who="page", automatic=False, quiet_ok=False):
        calls.append((ident, capability, value, automatic))
        if ident.endswith("bad"):
            raise devices.Refused("quiet hours")

    monkeypatch.setattr(devices, "control", fake)
    out = await preheat.start_units(None, ["a", "bad"], "cool", 24.0)
    assert out == "; started a; could not start bad: quiet hours"
    assert calls[:3] == [("world_assistant_aircon_a", "set_mode", "cool", True), ("world_assistant_aircon_a", "set_target", 24.0, True),
                         ("world_assistant_aircon_a", "switch", True, True)]
