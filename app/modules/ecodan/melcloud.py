"""MELCloud: reading a Mitsubishi Ecodan air-to-water (ATW) heat pump.

Logging in with the account email and password returns a context key; the device list then carries each unit's full
state. Tracking only here — this module never writes to the heat pump. MELCloud throttles hard, so the caller polls no
more than every 10 minutes.

    POST /Mitsubishi.Wifi.Client/Login/ClientLogin  -> LoginData.ContextKey
    GET  /Mitsubishi.Wifi.Client/User/ListDevices   (header X-MitsContextKey) -> buildings, each with its devices

Field names follow the MELCloud app's JSON (as pymelcloud and Home Assistant's melcloud integration use them). The
parser is tolerant: anything missing simply reads as unavailable, to be refined once a real unit has reported.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

log = logging.getLogger("wa.ecodan")
BASE = "https://app.melcloud.com/Mitsubishi.Wifi.Client"
ATW = 1  # DeviceType for air-to-water (the Ecodan); 0 is air-to-air


class MelcloudError(Exception):
    pass


# one cached context key per process; MELCloud keys are long-lived, re-login hourly to be safe
_key: dict[str, Any] = {"value": "", "until": 0.0}


async def context_key(client: httpx.AsyncClient, email: str, password: str) -> str:
    if _key["value"] and time.monotonic() < _key["until"]:
        return str(_key["value"])
    r = await client.post(f"{BASE}/Login/ClientLogin", json={
        "Email": email, "Password": password, "Language": 0, "AppVersion": "1.23.4.0",
        "Persist": True, "CaptchaResponse": None}, timeout=25)  # fmt: skip
    if r.status_code >= 400:
        raise MelcloudError(f"MELCloud login failed (HTTP {r.status_code})")
    data = r.json()
    if data.get("ErrorId"):
        raise MelcloudError(
            "MELCloud rejected the login — check the email and password on the Modules page"
        )
    key = (data.get("LoginData") or {}).get("ContextKey")
    if not key:
        raise MelcloudError("MELCloud did not return a context key")
    _key["value"] = key
    _key["until"] = time.monotonic() + 3600
    return str(key)


def _devices_in(node: dict[str, Any]) -> list[dict[str, Any]]:
    """Every device under a building Structure (which nests devices under areas and floors)."""
    out = list(node.get("Devices") or [])
    for area in node.get("Areas") or []:
        out += list(area.get("Devices") or [])
    for floor in node.get("Floors") or []:
        out += list(floor.get("Devices") or [])
        for area in floor.get("Areas") or []:
            out += list(area.get("Devices") or [])
    return out


async def devices(client: httpx.AsyncClient, key: str) -> list[dict[str, Any]]:
    r = await client.get(f"{BASE}/User/ListDevices", headers={"X-MitsContextKey": key}, timeout=25)
    if r.status_code == 401:
        _key["value"] = ""  # expired: force a fresh login next time
        raise MelcloudError("MELCloud session expired")
    if r.status_code >= 400:
        raise MelcloudError(f"MELCloud device list failed (HTTP {r.status_code})")
    out: list[dict[str, Any]] = []
    for building in r.json() or []:
        out += _devices_in(building.get("Structure") or {})
    return out


def _num(v: Any) -> float | None:
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


ZONE_MODES = {
    0: "Room thermostat",
    1: "Fixed flow temperature",
    2: "Weather curve",
    3: "Cooling, room thermostat",
    4: "Cooling, flow temperature",
}
STATUS = {
    0: "Idle",
    1: "Heating hot water",
    2: "Heating the house",
    3: "Cooling",
    4: "Defrosting",
    5: "Standby",
    6: "Legionella cycle",
}
# Other fields MELCloud may report on an ATW unit. Kept when present; a unit that lacks one simply omits it.
EXTRA = (
    "HeatPumpFrequency",
    "DefrostMode",
    "EcoHotWater",
    "MaxTankTemperature",
    "HolidayMode",
    "ProhibitHotWater",
    "FlowTemperatureBoiler",
    "ReturnTemperatureBoiler",
    "MixingTankWaterTemperature",
    "ErrorCode",
    "ErrorMessage",
    "HasError",
    "LastCommunication",
    "NextCommunication",
)
# Fields whose writes are known (the flags pymelcloud and Home Assistant use). Everything else stays read-only until a
# real unit's payload confirms how to write it.
WRITABLE = (
    "Power",
    "ForcedHotWaterMode",
    "SetTankWaterTemperature",
    "SetTemperatureZone1",
    "SetTemperatureZone2",
    "SetHeatFlowTemperatureZone1",
    "SetHeatFlowTemperatureZone2",
    "OperationModeZone1",
    "OperationModeZone2",
)
SECRET = ("serial", "mac", "ssid", "ip", "token", "password", "email", "key", "latitude", "longitude", "address",
          "postcode", "wifi")  # fmt: skip


def zone_numbers(dev: dict[str, Any], chosen: Any = "auto") -> list[int]:
    """Which heating zones to show: from the unit's own flags (auto), or 1 or 2 as the person set it. Pure."""
    if str(chosen) in ("1", "2"):
        return list(range(1, int(chosen) + 1))
    d = dev.get("Device") or {}
    return [1, 2] if d.get("HasZone2") and d.get("HasThermostatZone2", True) else [1]


def zones_of(
    dev: dict[str, Any], numbers: list[int], names: dict[str, str] | None = None
) -> list[dict[str, Any]]:
    """Each zone's room temperature, set point, mode, flow set points and whether it is calling for heat. Pure."""
    d = dev.get("Device") or {}
    out = []
    for n in numbers:
        mode = d.get(f"OperationModeZone{n}")
        label = (names or {}).get(str(n)) or d.get(f"Zone{n}Name") or f"Zone {n}"
        out.append({
            "n": n, "name": label, "room_c": _num(d.get(f"RoomTemperatureZone{n}")),
            "set_c": _num(d.get(f"SetTemperatureZone{n}")),
            "mode": ZONE_MODES.get(mode) if isinstance(mode, int) else None,
            "heat_flow_set_c": _num(d.get(f"SetHeatFlowTemperatureZone{n}")),
            "cool_flow_set_c": _num(d.get(f"SetCoolFlowTemperatureZone{n}")),
            "calling": (not d.get(f"IdleZone{n}")) if f"IdleZone{n}" in d else None,
            "prohibited": bool(d.get(f"ProhibitZone{n}")) if f"ProhibitZone{n}" in d else None,
        })  # fmt: skip
    return out


def redact(value: Any, key: str = "") -> Any:
    """A device payload with anything that identifies the house or the account blanked, for showing and sharing. Pure."""
    if isinstance(value, dict):
        return {k: redact(v, k) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v, key) for v in value]
    if isinstance(value, str) and any(w in key.lower() for w in SECRET):
        return "(hidden)"
    return value


def heatpump(
    dev: dict[str, Any], chosen: Any = "auto", names: dict[str, str] | None = None
) -> dict[str, Any]:
    """The tracked fields from one ATW device. Pure."""
    d = dev.get("Device") or {}
    code = d.get("OperationMode")
    detail: dict[str, Any] = {k: d[k] for k in EXTRA if k in d and d[k] not in (None, "")}
    detail["status"] = STATUS.get(code) if isinstance(code, int) else None
    detail["zones"] = zones_of(dev, zone_numbers(dev, chosen), names)
    return {
        "device": str(dev.get("DeviceID")),
        "name": dev.get("DeviceName") or "Ecodan",
        "tank_c": _num(d.get("TankWaterTemperature")),
        "tank_target_c": _num(d.get("SetTankWaterTemperature")),
        "forced_hot_water": bool(d.get("ForcedHotWaterMode")),
        "flow_c": _num(d.get("FlowTemperature")),
        "return_c": _num(d.get("ReturnTemperature")),
        "outdoor_c": _num(d.get("OutdoorTemperature")),
        "zone1_room_c": _num(d.get("RoomTemperatureZone1")),
        "zone1_set_c": _num(d.get("SetTemperatureZone1")),
        "power": bool(d.get("Power")),
        "operation_mode": d.get("OperationMode"),
        "heating_in_kwh": _num(d.get("DailyHeatingEnergyConsumed")),
        "water_in_kwh": _num(d.get("DailyHotWaterEnergyConsumed")),
        "heating_out_kwh": _num(d.get("DailyHeatingEnergyProduced")),
        "water_out_kwh": _num(d.get("DailyHotWaterEnergyProduced")),
        "offline": bool(d.get("Offline")),
        "detail": detail,
    }


async def read(
    client: httpx.AsyncClient,
    email: str,
    password: str,
    chosen: Any = "auto",
    names: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Every Ecodan (ATW) the account has, as tracked-field dicts; each also carries "raw", the unit's own record."""
    key = await context_key(client, email, password)
    units = [
        dev
        for dev in await devices(client, key)
        if (dev.get("Device") or {}).get("DeviceType") == ATW
    ]
    return [{**heatpump(dev, chosen, names), "raw": dev} for dev in units]


# EffectiveFlags per writable field: the values pymelcloud and Home Assistant's melcloud integration send.
FLAGS = {"Power": 0x1, "ForcedHotWaterMode": 0x10000, "SetTankWaterTemperature": 0x1000000000020,
         "SetTemperatureZone1": 0x200000080, "SetTemperatureZone2": 0x800000200,
         "SetHeatFlowTemperatureZone1": 0x1000000000000, "SetHeatFlowTemperatureZone2": 0x1000000000000,
         "OperationModeZone1": 0x08, "OperationModeZone2": 0x10}  # fmt: skip


def write_body(state: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    """The SetAtw body: the unit's own current state with the changes made and their flags set. Pure. A field
    that is not in FLAGS is refused: only writes with a known flag are ever sent."""
    unknown = [k for k in changes if k not in FLAGS]
    if unknown:
        raise MelcloudError(f"not a field World Assistant knows how to write: {', '.join(unknown)}")
    body = dict(state)
    flags = 0
    for k, v in changes.items():
        body[k] = v
        flags |= FLAGS[k]
    body["EffectiveFlags"] = flags
    body["HasPendingCommand"] = True
    return body


async def write(
    client: httpx.AsyncClient,
    email: str,
    password: str,
    device_id: Any,
    building_id: Any,
    changes: dict[str, Any],
) -> dict[str, Any]:
    """Change fields on one Ecodan: read its state (Device/Get), apply the changes with their flags, post to SetAtw.
    Two MELCloud calls, so the caller sends at most one write per cycle. Written from the interface pymelcloud uses;
    not yet seen against a live unit, so the caller shadows first and re-reads after."""
    key = await context_key(client, email, password)
    h = {"X-MitsContextKey": key}
    got = await client.get(
        f"{BASE}/Device/Get",
        params={"id": device_id, "buildingID": building_id},
        headers=h,
        timeout=25,
    )
    if got.status_code == 401:
        _key["value"] = ""
        raise MelcloudError("MELCloud session expired")
    if got.status_code >= 400:
        raise MelcloudError(f"MELCloud device read failed (HTTP {got.status_code})")
    body = write_body(got.json(), changes)
    r = await client.post(f"{BASE}/Device/SetAtw", json=body, headers=h, timeout=25)
    if r.status_code >= 400:
        raise MelcloudError(f"MELCloud write failed (HTTP {r.status_code})")
    return {
        k: r.json().get(k)
        for k in ("ForcedHotWaterMode", "SetTankWaterTemperature", "HasPendingCommand", "Power")
    }
