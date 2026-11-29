"""Where each part of the energy flow is read from: World Assistant's own records unless another source is chosen."""

from datetime import UTC, datetime, timedelta

from app.counters import hourly
from app.modules.energyflow.api import DEFAULT_SOURCE, OWN, effective
from app.modules.sunsynk import provide

T = datetime(2026, 11, 29, 21, 0, tzinfo=UTC)


def test_every_part_defaults_to_the_record_that_can_give_it():
    assert DEFAULT_SOURCE == {"solar": "inverter", "load": "inverter", "grid_import": "inverter",
                              "grid_export": "inverter", "battery_charge": "inverter",
                              "battery_discharge": "inverter", "car": "ocpp", "heat_pump": "melcloud"}  # fmt: skip
    assert all(k in OWN[src][1] for k, src in DEFAULT_SOURCE.items())


def test_blank_means_the_own_record_a_choice_wins_and_none_leaves_a_part_out():
    got = effective({"solar": "sensor.my_solar", "load": "none", "car": "", "heat_pump": "melcloud"})
    assert got["solar"] == "sensor.my_solar" and "load" not in got
    assert got["car"] == "ocpp" and got["heat_pump"] == "melcloud" and got["grid_import"] == "inverter"
    assert effective({}) == {k: v for k, v in DEFAULT_SOURCE.items()}


class _Conn:
    def __init__(self, rows):
        self._rows = rows

    async def execute(self, *_a, **_k):
        rows = self._rows

        class R:
            def mappings(self_):
                return self_

            def all(self_):
                return rows

        return R()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return None


class _Engine:
    def __init__(self, rows):
        self._rows = rows

    def connect(self):
        return _Conn(self._rows)


async def test_the_inverters_daily_counters_become_hours_for_each_part():
    cols = list(provide.ENERGY_COUNTERS.values())

    def row(minutes, **kw):
        return {"inverter": "x", "at": T + timedelta(minutes=minutes), **{c: kw.get(c) for c in cols}}

    rows = [row(0, pv_today_kwh=1.0, grid_import_today_kwh=5.0), row(30, pv_today_kwh=1.5, grid_import_today_kwh=7.0),
            row(60, pv_today_kwh=1.5, grid_import_today_kwh=9.0)]  # fmt: skip
    got = await provide.energy_hours(_Engine(rows), T, T + timedelta(hours=2))
    assert got["solar"] == [(T, 0.5)] and got["grid_import"] == [(T, 4.0)]
    assert "battery_charge" not in got  # no readings: left out


def test_the_counters_restart_at_midnight():
    midnight = datetime(2026, 11, 30, 0, 0, tzinfo=UTC)
    rs = [{"device": "x", "at": midnight - timedelta(minutes=5), "kwh": 20.0},
          {"device": "x", "at": midnight + timedelta(minutes=5), "kwh": 0.2}]  # fmt: skip
    assert sum(v for _h, v in hourly(rs)) == 0.2
