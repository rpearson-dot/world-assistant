"""The inverter module's hand-off (inverter.now, inverter.daily) and the planner reading it."""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from app.modules import registry
from app.modules.planner import api as P
from app.modules.planner import charge
from app.modules.sunsynk import provide

LON = ZoneInfo("Europe/London")


def test_by_day_takes_the_most_the_counter_reached():
    rows = [
        (datetime(2026, 6, 1, 9, tzinfo=UTC), 2.0),
        (datetime(2026, 6, 1, 17, tzinfo=UTC), 9.5),
        (
            datetime(2026, 6, 1, 22, 30, tzinfo=UTC),
            0.0,
        ),  # 23:30 local, counter already reset: still the 1st
        (datetime(2026, 6, 2, 10, tzinfo=UTC), 4.0),
        (datetime(2026, 6, 2, 11, tzinfo=UTC), None),
    ]
    assert provide.by_day(rows, LON) == {"2026-06-01": 9.5, "2026-06-02": 4.0}


@pytest.mark.asyncio
async def test_planner_notes_the_inverter_and_uses_it_only_when_asked(monkeypatch):
    async def now(engine):
        return {"soc": 99.0, "grid_w": -4200.0, "pv_w": 5000.0, "age_min": 2.0}

    monkeypatch.setattr(
        registry, "provider", lambda point: now if point == "inverter.now" else None
    )
    n = charge.Now(battery_soc=50.0, export_w=None)
    info: dict = {}
    await P._inverter(None, {"use_inverter": False}, n, info)
    assert (n.battery_soc, n.export_w) == (50.0, None)  # compared, not used
    assert info["inverter"]["export_w"] == 4200.0 and info["inverter"]["used"] is False
    await P._inverter(None, {"use_inverter": True}, n, info)
    assert (n.battery_soc, n.export_w) == (
        99.0,
        4200.0,
    )  # the inverter's grid is positive for import, so export flips it
    assert charge.solar_spare(charge.Now(battery_soc=99.0, export_w=4200.0, settings={}))


@pytest.mark.asyncio
async def test_planner_without_a_current_reading_changes_nothing(monkeypatch):
    async def none(engine):
        return None

    monkeypatch.setattr(registry, "provider", lambda point: none)
    n = charge.Now(battery_soc=50.0, export_w=100.0)
    info: dict = {}
    await P._inverter(None, {"use_inverter": True}, n, info)
    assert (n.battery_soc, n.export_w) == (50.0, 100.0) and info["inverter"] == "no current reading"
