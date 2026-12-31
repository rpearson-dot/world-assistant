"""Reading Home Assistant (for the planner, the solar forecast and any module): entity states (REST /api/states), and the long-term statistics it keeps
forever (hourly energy, through its websocket API: recorder/list_statistic_ids, recorder/statistics_during_period).
Uses the address and token set in Admin → Modules → System → Home Assistant. Reading only."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import websockets

from app.ha_discover import ha_api, live_states


class HassError(Exception):
    pass


async def access(engine: Any) -> tuple[str, str]:
    a = await ha_api(engine)
    if a is None:
        raise HassError(
            "Home Assistant's address and token are not set (Admin → Modules → System → Home Assistant)"
        )
    return a


async def states(engine: Any, ids: list[str]) -> dict[str, dict[str, Any]]:
    url, token = await access(engine)
    got = await live_states(url, token)
    if "error" in got:
        raise HassError(got["error"])
    want = set(ids)
    return {s["entity_id"]: s for s in got["states"] if s.get("entity_id") in want}


def _ws_url(url: str) -> str:
    u = url.rstrip("/")
    return (
        "wss://" + u[8:] if u.startswith("https://") else "ws://" + u.removeprefix("http://")
    ) + "/api/websocket"


async def _ask(url: str, token: str, messages: list[dict[str, Any]]) -> list[Any]:
    """One websocket session: authenticate, send each message, collect each result in order."""
    out = []
    async with websockets.connect(_ws_url(url), max_size=64 * 1024 * 1024, open_timeout=15) as ws:
        hello = json.loads(await ws.recv())
        if hello.get("type") != "auth_required":
            raise HassError("not Home Assistant's websocket")
        await ws.send(json.dumps({"type": "auth", "access_token": token}))
        if json.loads(await ws.recv()).get("type") != "auth_ok":
            raise HassError("Home Assistant refused the token")
        for i, m in enumerate(messages, start=1):
            await ws.send(json.dumps({"id": i, **m}))
            while True:
                r = json.loads(await ws.recv())
                if r.get("id") == i and r.get("type") == "result":
                    if not r.get("success"):
                        raise HassError(f"{m['type']}: {(r.get('error') or {}).get('message')}")
                    out.append(r.get("result"))
                    break
    return out


async def energy_statistics(engine: Any) -> list[dict[str, Any]]:
    """Every statistic Home Assistant keeps a running total of in kWh (the candidates for the house's demand)."""
    url, token = await access(engine)
    (ids,) = await _ask(
        url, token, [{"type": "recorder/list_statistic_ids", "statistic_type": "sum"}]
    )
    return [{"id": s["statistic_id"], "name": s.get("name") or s["statistic_id"]} for s in ids or []
            if (s.get("statistics_unit_of_measurement") or s.get("unit_of_measurement")) == "kWh"]  # fmt: skip


async def hourly_kwh(
    engine: Any, statistic_id: str, start: datetime, end: datetime
) -> list[tuple[datetime, float]]:
    """kWh in each hour from a running-total statistic (its hourly change)."""
    url, token = await access(engine)
    (res,) = await _ask(url, token, [{"type": "recorder/statistics_during_period", "start_time": start.isoformat(),
                                      "end_time": end.isoformat(), "statistic_ids": [statistic_id], "period": "hour",
                                      "types": ["change"], "units": {"energy": "kWh"}}])  # fmt: skip
    out = []
    for r in (res or {}).get(statistic_id) or []:
        at = r.get("start")
        when = (
            datetime.fromtimestamp(at / 1000, tz=start.tzinfo)
            if isinstance(at, (int, float))
            else datetime.fromisoformat(at)
        )
        if r.get("change") is not None and r["change"] >= 0:
            out.append((when, float(r["change"])))
    return out


def temperature_sensors_from(
    states: list[dict[str, Any]],
    entities: list[dict[str, Any]],
    devices: list[dict[str, Any]],
    areas: list[dict[str, Any]],
    floors: list[dict[str, Any]],
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Every Home Assistant temperature sensor with where it is: its room (area) and floor. A sensor's room is its own, else
    its device's. Pure. Sensors World Assistant publishes itself (unique id starting wa_) are left out, and so are disabled
    ones. Fahrenheit readings are converted."""
    from datetime import UTC

    now = now or datetime.now(UTC)
    ent = {e["entity_id"]: e for e in entities}
    dev = {d["id"]: d for d in devices}
    area = {a["area_id"]: a for a in areas}
    floor = {f["floor_id"]: f for f in floors}
    out = []
    for st in states:
        eid = st.get("entity_id", "")
        a = st.get("attributes") or {}
        if not eid.startswith("sensor.") or a.get("device_class") != "temperature":
            continue
        unit = a.get("unit_of_measurement")
        if unit not in ("°C", "°F"):
            continue
        reg = ent.get(eid) or {}
        if reg.get("disabled_by") or str(reg.get("unique_id") or "").startswith("wa_"):
            continue
        area_id = reg.get("area_id") or (dev.get(reg.get("device_id")) or {}).get("area_id")
        ar = area.get(area_id) or {}
        fl = floor.get(ar.get("floor_id")) or {}
        try:
            c = float(st.get("state"))
            c = round((c - 32) * 5 / 9, 1) if unit == "°F" else c
        except (TypeError, ValueError):
            c = None
        age = None
        seen = st.get("last_reported") or st.get("last_updated")  # a steady reading still counts as fresh
        if seen:
            age = round((now - datetime.fromisoformat(str(seen))).total_seconds() / 60, 1)
        out.append({"entity": eid, "name": a.get("friendly_name") or eid, "c": c, "age_min": age,
                    "device_id": reg.get("device_id") or "",
                    "area": ar.get("name") or "", "floor": fl.get("name") or "", "level": fl.get("level")})  # fmt: skip
    return sorted(
        out, key=lambda x: (x["level"] is None, x["level"] or 0, x["floor"], x["area"], x["name"])
    )


async def temperature_sensors(engine: Any) -> list[dict[str, Any]]:
    """Home Assistant's temperature sensors with their room and floor (the picker for the whole-house temperature)."""
    url, token = await access(engine)
    got = await live_states(url, token)
    if "error" in got:
        raise HassError(got["error"])
    ents, devs, areas = await _ask(url, token, [{"type": "config/entity_registry/list"}, {"type": "config/device_registry/list"},
                                                {"type": "config/area_registry/list"}])  # fmt: skip
    try:  # floors came with Home Assistant 2024.4; older ones simply have none
        (floors,) = await _ask(url, token, [{"type": "config/floor_registry/list"}])
    except HassError:
        floors = []
    return temperature_sensors_from(
        got["states"], ents or [], devs or [], areas or [], floors or []
    )


async def sensor_status(engine: Any, entities: list[str]) -> dict[str, dict[str, Any]]:
    """For each Home Assistant sensor: its state, how long since it last said anything (minutes), and its battery (found
    beside it, see app/sensorhealth.py). Sensors Home Assistant does not know are left out."""
    from app import sensorhealth as SH

    url, token = await access(engine)
    got = await live_states(url, token)
    if "error" in got:
        raise HassError(got["error"])
    (ents,) = await _ask(url, token, [{"type": "config/entity_registry/list"}])
    by = {s.get("entity_id", ""): s for s in got["states"]}
    now = datetime.now(UTC)
    out: dict[str, dict[str, Any]] = {}
    for eid in entities:
        st = by.get(eid)
        if not st:
            continue
        age = None
        if st.get("last_updated"):
            age = (now - datetime.fromisoformat(str(st["last_updated"]))).total_seconds() / 60
        b = SH.battery_of(eid, by, ents or [])
        out[eid] = {
            "state": st.get("state"),
            "age_min": age,
            "battery": b and {"entity": b.entity, "level": b.level, "low": b.low},
        }
    return out


async def radiators(engine: Any) -> dict[str, Any]:
    """The radiator valves in Home Assistant (its climate entities other than World Assistant's own), with their room,
    and each room's temperature sensors, for deciding what the valves should do."""
    from app import radiators as R

    url, token = await access(engine)
    got = await live_states(url, token)
    if "error" in got:
        raise HassError(got["error"])
    ents, devs, areas = await _ask(url, token, [{"type": "config/entity_registry/list"}, {"type": "config/device_registry/list"},
                                                {"type": "config/area_registry/list"}])  # fmt: skip
    try:
        (floors,) = await _ask(url, token, [{"type": "config/floor_registry/list"}])
    except HassError:
        floors = []
    valves = R.valves_from(got["states"], ents or [], devs or [], areas or [], floors or [])
    valve_devices = {v["device_id"] for v in valves if v["device_id"]}
    sensors = [  # a valve's own sensor is marked: it measures beside the radiator and reads warm
        {**s, "valve": bool(s.get("device_id") and s["device_id"] in valve_devices)}
        for s in temperature_sensors_from(got["states"], ents or [], devs or [], areas or [], floors or [])
    ]
    sensors += R.thermostat_readings(got["states"], ents or [], devs or [], areas or [])
    return {"valves": valves, "sensors": sensors}


async def set_target(engine: Any, entity_id: str, c: float) -> None:
    """Set a climate entity's target temperature (a Home Assistant service call)."""
    url, token = await access(engine)
    await _ask(url, token, [{"type": "call_service", "domain": "climate", "service": "set_temperature",
                             "target": {"entity_id": entity_id}, "service_data": {"temperature": c}}])  # fmt: skip
