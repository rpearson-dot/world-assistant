"""Nest control: the commands a wish needs (Eco first, mode before target), what the thermostat can do, how it shows
in Home Assistant, and the learned time to temperature."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from app.modules.nest import ha, sdm, warmup


def names(steps):
    return [
        c.rsplit(".", 2)[-2] + "." + c.rsplit(".", 1)[-1] + str(sorted(p.values()))
        for c, p in steps
    ]


def test_target_when_already_heating_is_one_command():
    st = {"mode": "HEAT", "eco": "OFF"}
    assert names(sdm.plan("heat", 21, st)) == ["ThermostatTemperatureSetpoint.SetHeat[21.0]"]


def test_target_from_eco_turns_eco_off_first_then_sets_mode_and_target():
    st = {"mode": "HEAT", "eco": "MANUAL_ECO"}
    assert names(sdm.plan("heat", 20.5, st)) == [
        "ThermostatEco.SetMode['OFF']", "ThermostatMode.SetMode['HEAT']", "ThermostatTemperatureSetpoint.SetHeat[20.5]"]  # fmt: skip


def test_target_when_off_sets_heat_first():
    st = {"mode": "OFF", "eco": "OFF"}
    assert [c.rsplit(".", 1)[-1] for c, _ in sdm.plan("heat", 19, st)] == ["SetMode", "SetHeat"]


def test_eco_on_and_off_and_already_so():
    assert sdm.plan("eco", True, {"mode": "HEAT", "eco": "OFF"})[0][1] == {"mode": "MANUAL_ECO"}
    assert sdm.plan("eco", False, {"mode": "HEAT", "eco": "MANUAL_ECO"})[0][1] == {"mode": "OFF"}
    assert sdm.plan("eco", True, {"mode": "HEAT", "eco": "MANUAL_ECO"}) == []
    assert sdm.plan("eco", False, {"mode": "HEAT", "eco": "OFF"}) == []


def test_refusals_have_a_plain_reason():
    with pytest.raises(sdm.NestError, match="between"):
        sdm.plan("heat", 40, {"mode": "HEAT"})
    with pytest.raises(sdm.NestError, match="Off"):
        sdm.plan("eco", True, {"mode": "OFF", "eco": "OFF"})
    with pytest.raises(sdm.NestError, match="doesn't offer Cool"):
        sdm.plan("mode", "cool", {"mode": "HEAT"}, {"modes": ["HEAT", "OFF"]})
    with pytest.raises(sdm.NestError, match="doesn't offer Eco"):
        sdm.plan("eco", True, {"mode": "HEAT"}, {"eco": False})


def test_capabilities_from_traits():
    dev = {"traits": {
        "sdm.devices.traits.ThermostatMode": {"availableModes": ["HEAT", "OFF"], "mode": "HEAT"},
        "sdm.devices.traits.ThermostatEco": {"availableModes": ["OFF", "MANUAL_ECO"], "heatCelsius": 16.0},
        "sdm.devices.traits.Settings": {"temperatureScale": "CELSIUS"},
        "sdm.devices.traits.ThermostatTemperatureSetpoint": {"heatCelsius": 20}}}  # fmt: skip
    c = sdm.capabilities(dev)
    assert (
        c["modes"] == ["HEAT", "OFF"]
        and c["eco"]
        and c["eco_heat_c"] == 16.0
        and not c["fan"]
        and c["target"]
    )


@pytest.mark.asyncio
async def test_execute_posts_the_command_and_reports_googles_reason():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"], seen["body"] = str(req.url), req.content
        return httpx.Response(400, json={"error": {"message": "Heat setpoint rejected in ECO"}})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        with pytest.raises(sdm.NestError, match="rejected in ECO"):
            await sdm.execute(
                c,
                "tok",
                "proj",
                "dev1",
                sdm.CMD + "ThermostatTemperatureSetpoint.SetHeat",
                {"heatCelsius": 21},
            )
    assert seen["url"].endswith("/enterprises/proj/devices/dev1:executeCommand")


def test_home_assistant_climate_and_commands():
    r = {"device": "d1", "name": "Living Room", "ambient_c": 20.3, "humidity": 47, "setpoint_c": 19.6, "mode": "HEAT",
         "hvac": "HEATING", "eco": "OFF", "online": True}  # fmt: skip
    msgs = ha.climate_messages(r, {"modes": ["HEAT", "OFF"], "eco": True})
    topics = [m[0] for m in msgs]
    assert any("/climate/wa_nest_d1/config" in t for t in topics)
    import json

    cfg = json.loads(msgs[0][1])
    assert (
        cfg["modes"] == ["heat", "off"]
        and cfg["preset_modes"] == ["eco"]
        and cfg["unique_id"] == "wa_nest_d1_climate"
    )
    st = json.loads(msgs[2][1])
    assert st["action"] == "heating" and st["preset"] == "none" and st["target"] == 19.6
    assert ha.command("mode", "heat_cool") == ("mode", "HEATCOOL")
    assert ha.command("heat", "21.5") == ("heat", 21.5)
    assert ha.command("preset", "eco") == ("eco", True) and ha.command("preset", "none") == (
        "eco",
        False,
    )
    eco = ha.climate_messages({**r, "eco": "MANUAL_ECO"}, {})
    assert json.loads(eco[2][1])["preset"] == "eco" and json.loads(eco[2][1])["target"] is None


def _series(rate_per_h, runs=4):
    """Readings every 5 min: `runs` heating runs of an hour each at rate_per_h, with an hour of cooling between."""
    t0 = datetime(2026, 11, 1, 6, tzinfo=UTC)
    out, temp, t = [], 17.0, t0
    for _ in range(runs):
        for _ in range(13):
            out.append({"at": t, "ambient_c": round(temp, 2), "hvac": "HEATING"})
            temp += rate_per_h / 12
            t += timedelta(minutes=5)
        for _ in range(12):
            out.append({"at": t, "ambient_c": round(temp, 2), "hvac": "OFF"})
            temp -= 0.05
            t += timedelta(minutes=5)
    return out


def test_usual_rate_and_minutes():
    r = warmup.usual_rate(_series(1.2))
    assert (
        r["runs"] == 4 and abs(r["rate_c_per_h"] - 1.3) < 0.15
    )  # 12 intervals of 5 min = 1h rise (13 samples)
    assert warmup.minutes_to(19.0, 20.0, 1.0) == 60 and warmup.minutes_to(20.0, 19.0, 1.0) == 0
    assert warmup.minutes_to(19.0, 20.0, None) is None


def test_too_few_runs_gives_no_rate():
    assert warmup.usual_rate(_series(1.2, runs=2))["rate_c_per_h"] is None


def test_start_by():
    by = datetime(2026, 11, 30, 7, 0, tzinfo=UTC)
    assert warmup.start_by(by, 18.0, 20.0, 1.0) == by - timedelta(minutes=120)
