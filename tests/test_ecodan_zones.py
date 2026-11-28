"""Ecodan: the zones a unit reports (or the person chose), the extra state, and what is hidden in the capabilities."""

from __future__ import annotations

from typing import Any

from app.modules.ecodan import melcloud


def _dev(**d: Any) -> dict[str, Any]:
    return {"DeviceID": 7, "DeviceName": "Ecodan", "Device": {"DeviceType": 1, **d}}


def test_one_zone_unless_the_unit_reports_a_second() -> None:
    assert melcloud.zone_numbers(_dev()) == [1]
    assert melcloud.zone_numbers(_dev(HasZone2=False, HasThermostatZone2=True)) == [1]
    assert melcloud.zone_numbers(_dev(HasZone2=True, HasThermostatZone2=True)) == [1, 2]


def test_the_person_can_override_the_unit() -> None:
    two = _dev(HasZone2=True, HasThermostatZone2=True)
    assert melcloud.zone_numbers(two, "1") == [1]
    assert melcloud.zone_numbers(_dev(), "2") == [1, 2]
    assert melcloud.zone_numbers(two, "auto") == [1, 2]


def test_zone_fields_and_names() -> None:
    dev = _dev(RoomTemperatureZone1=20.5, SetTemperatureZone1=21, OperationModeZone1=2, IdleZone1=False,
               SetHeatFlowTemperatureZone1=35, Zone1Name="Zone 1")  # fmt: skip
    z = melcloud.zones_of(dev, [1], {"1": "Radiators"})[0]
    assert z["name"] == "Radiators" and z["room_c"] == 20.5 and z["set_c"] == 21.0
    assert z["mode"] == "Weather curve" and z["calling"] is True and z["heat_flow_set_c"] == 35.0
    assert z["prohibited"] is None  # a field the unit does not report stays unknown, not false
    assert melcloud.zones_of(dev, [1])[0]["name"] == "Zone 1"


def test_heatpump_keeps_the_extra_state_it_finds() -> None:
    hp = melcloud.heatpump(_dev(OperationMode=4, HeatPumpFrequency=42, DefrostMode=1, HasError=False, EcoHotWater=True,
                                RoomTemperatureZone1=19))  # fmt: skip
    d = hp["detail"]
    assert d["status"] == "Defrosting" and d["HeatPumpFrequency"] == 42 and d["EcoHotWater"] is True
    assert "MaxTankTemperature" not in d and len(d["zones"]) == 1
    assert hp["zone1_room_c"] == 19.0  # the zone 1 columns still fill


def test_the_capabilities_record_hides_account_and_house_details() -> None:
    raw = {"BuildingID": 1, "Device": {"SerialNumber": "ABC123", "MacAddress": "aa:bb", "Power": True, "WifiSSID": "home"},
           "Structure": {"Address": "1 High St"}}  # fmt: skip
    out = melcloud.redact(raw)
    assert out["Device"]["SerialNumber"] == "(hidden)" and out["Device"]["MacAddress"] == "(hidden)"
    assert out["Device"]["WifiSSID"] == "(hidden)" and out["Structure"]["Address"] == "(hidden)"
    assert out["Device"]["Power"] is True and out["BuildingID"] == 1
