"""The Ecodan heat pump (/v1/ecodan, the Energy → Heat pump tab): tank temperature and target, the hot-water boost
state, flow/return and outdoor temperatures, the heating zone, power and daily energy, read from MELCloud every ten
minutes and kept. Tracking only — no control (that comes in a later phase, shadow-first). See claude/ecodan-design.md.

MELCloud throttles hard, so the poll is every 10 minutes; the email and password come from the Modules page
(melcloud_email, melcloud_password).
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import text

from app.auth import require_token
from app.config import get_settings, read_secret
from app.jobs import QUIET, tracked
from app.modules.ecodan import melcloud

log = logging.getLogger("wa.ecodan")
router = APIRouter(prefix="/v1/ecodan", tags=["ecodan"], dependencies=[Depends(require_token)])
KEYS = ("melcloud_email", "melcloud_password")
COLS = ("name", "tank_c", "tank_target_c", "forced_hot_water", "flow_c", "return_c", "outdoor_c", "zone1_room_c",
        "zone1_set_c", "power", "operation_mode", "heating_in_kwh", "water_in_kwh", "heating_out_kwh", "water_out_kwh",
        "offline")  # fmt: skip


SETTINGS_KEY = "ecodan.settings"
DEFAULTS: dict[str, Any] = {"zones": "auto", "zone_names": {"1": "", "2": ""}}


def _creds() -> dict[str, str]:
    return {k: read_secret(k) for k in KEYS}


def _json(v: Any) -> Any:
    return json.loads(v) if isinstance(v, str) else v


async def settings(conn: Any) -> dict[str, Any]:
    v = _json(
        (
            await conn.execute(
                text("SELECT value FROM app_setting WHERE key = :k"), {"k": SETTINGS_KEY}
            )
        ).scalar()
    )
    return {**DEFAULTS, **(v or {})}


async def latest(conn: Any) -> list[dict[str, Any]]:
    cols = ", ".join(COLS)
    # each unit's newest reading, one index lookup per unit (DISTINCT ON read the whole table); cols are COLS above
    rows = (await conn.execute(text(f"""
        WITH RECURSIVE k(device) AS (
            (SELECT device FROM ecodan_reading ORDER BY device LIMIT 1)
            UNION ALL
            SELECT (SELECT device FROM ecodan_reading WHERE device > k.device ORDER BY device LIMIT 1) FROM k WHERE k.device IS NOT NULL
        )
        SELECT r.* FROM k, LATERAL (
            SELECT device, at, {cols}, detail FROM ecodan_reading WHERE device = k.device ORDER BY at DESC LIMIT 1
        ) r WHERE k.device IS NOT NULL ORDER BY 1
        """))).mappings().all()  # fmt: skip
    return [{**r, "detail": _json(r["detail"]) or {}} for r in rows]


class SettingsIn(BaseModel):
    zones: str = "auto"  # auto (from the unit), 1, or 2
    zone_names: dict[str, str] = {}


@router.get("/settings")
async def get_settings_(request: Request) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        return await settings(conn)


@router.put("/settings")
async def put_settings(request: Request, body: SettingsIn) -> dict[str, Any]:
    """How many heating zones to show: Auto reads it from the unit; 1 or 2 overrides it. Optional zone names."""
    if body.zones not in ("auto", "1", "2"):
        raise HTTPException(422, "zones is auto, 1 or 2")
    st = {
        "zones": body.zones,
        "zone_names": {n: (body.zone_names.get(n) or "").strip()[:30] for n in ("1", "2")},
    }
    async with request.app.state.engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"), {"k": SETTINGS_KEY, "v": json.dumps(st)})  # fmt: skip
    return st


class ControlIn(BaseModel):
    mode: str = "shadow"
    behaviours: dict[str, bool] = {}
    pv_tank_c: float = 54.0
    cheap_tank_c: float = 50.0
    min_tank_c: float = 40.0
    draw_kw: float = 3.0
    min_on_min: int = 20
    min_off_min: int = 20
    quiet: list[dict[str, Any]] = []
    house_target_c: float = 20.0
    preheat_tolerance_c: float = 1.0
    house_sensors: list[dict[str, Any]] = []
    floor_offsets: dict[str, float] = {}
    unit_rooms: dict[str, dict[str, str]] = {}
    running_weight: float = 0.4
    stale_min: int = 45
    outlier_c: float = 4.0
    min_sensors: int = 2
    sensor_battery_low_pct: float = 10.0
    sensor_offline_alert_h: float = 6.0
    estimate_max_h: float = 48.0
    estimate_weight: float = 0.5


@router.get("/house")
async def house(request: Request) -> dict[str, Any]:
    """The whole-house temperature: the air conditioners' room sensors (counted less while a unit runs) and the Home
    Assistant sensors you tag, with each reading's weight and anything left out."""
    from app.modules.ecodan import control

    async with request.app.state.engine.connect() as conn:
        st = await control.settings(conn)
    return await control.house_temp(request.app.state.engine, st)


@router.get("/sensors/health")
async def sensor_health(request: Request) -> dict[str, Any]:
    """Each ticked sensor's battery and whether it is reporting, as last checked (every 15 minutes), and which readings
    the whole-house temperature is standing in for with the sensor's usual reading."""
    from app.modules.ecodan import health

    return await health.saved(request.app.state.engine)


@router.get("/sensors")
async def sensors(request: Request) -> dict[str, Any]:
    """The picker for the whole-house temperature: every Home Assistant temperature sensor with its room and floor, which
    are ticked (with their weight and correction), and the air conditioners' own sensors, so each can be given a room."""
    import inspect

    from app.ha_stats import HassError, temperature_sensors
    from app.modules import registry
    from app.modules.ecodan import control

    engine = request.app.state.engine
    async with engine.connect() as conn:
        st = await control.settings(conn)
    out: dict[str, Any] = {"sensors": [], "units": [], "floor_offsets": st["floor_offsets"]}
    try:
        found = await temperature_sensors(engine)
    except HassError as exc:
        found, out["error"] = [], str(exc)
    except Exception as exc:  # noqa: BLE001 - shown on the page
        log.warning("ecodan: could not read temperature sensors from Home Assistant: %s", exc)
        found, out["error"] = [], f"Home Assistant: {exc}"[:200]
    kept = {x["entity"]: x for x in st["house_sensors"]}
    for f in found:
        k = kept.pop(f["entity"], None)
        out["sensors"].append(
            {
                **f,
                "ticked": k is not None,
                "weight": (k or {}).get("weight", 1.0),
                "offset_c": (k or {}).get("offset_c", 0.0),
            }
        )
    for k in kept.values():  # ticked before but not found now (offline, or Home Assistant not read): keep them, with what was saved
        out["sensors"].append({"entity": k["entity"], "name": k.get("name") or k["entity"], "c": None, "age_min": None, "area": k.get("area", ""),
                               "floor": k.get("floor", ""), "level": None, "ticked": True, "weight": k.get("weight", 1.0), "offset_c": k.get("offset_c", 0.0)})  # fmt: skip
    for mid, fn in registry.provided("house.temps"):
        try:
            got = fn(engine)
            for s in list(await got if inspect.isawaitable(got) else got or []):
                where = st["unit_rooms"].get(s.id) or {}
                out["units"].append(
                    {
                        "id": s.id,
                        "name": s.name,
                        "c": s.c,
                        "area": where.get("area", ""),
                        "floor": where.get("floor", ""),
                    }
                )
        except Exception:
            log.warning("module %s: house.temps failed", mid, exc_info=True)
    return out


@router.get("/control")
async def get_control(request: Request) -> dict[str, Any]:
    """Hot-water control settings: shadow or act, which behaviours are on, targets, quiet hours."""
    from app.modules.ecodan import control

    async with request.app.state.engine.connect() as conn:
        return await control.settings(conn)


@router.put("/control")
async def put_control(request: Request, body: ControlIn) -> dict[str, Any]:
    from app.modules.ecodan import control

    if body.mode not in ("shadow", "act"):
        raise HTTPException(422, "mode is shadow or act")
    if not 30 <= body.min_tank_c <= body.cheap_tank_c <= body.pv_tank_c <= 60:
        raise HTTPException(
            422, "tank temperatures must satisfy 30 <= minimum <= cheap <= solar <= 60"
        )
    if (
        not 0.5 <= body.draw_kw <= 8
        or not 0 <= body.min_on_min <= 240
        or not 0 <= body.min_off_min <= 240
    ):
        raise HTTPException(422, "draw_kw 0.5-8 and the minimum on/off times 0-240 minutes")
    if (
        body.preheat_tolerance_c < 0
        or round(body.preheat_tolerance_c * 2) != body.preheat_tolerance_c * 2
        or body.preheat_tolerance_c > 4
    ):
        raise HTTPException(422, "the pre-heat tolerance is 0 to 4 °C in half-degree steps")
    if (
        not 10 <= body.house_target_c <= 26
        or not 0.1 <= body.running_weight <= 1
        or not 1 <= body.min_sensors <= 12
    ):
        raise HTTPException(422, "target 10-26 °C, running weight 0.1-1, minimum sensors 1-12")
    if (
        not 5 <= body.sensor_battery_low_pct <= 50
        or not 1 <= body.sensor_offline_alert_h <= 72
        or not 0 <= body.estimate_max_h <= 336
        or not 0.1 <= body.estimate_weight <= 1
    ):
        raise HTTPException(
            422,
            "battery warning 5-50%, offline warning 1-72 h, stand in for 0-336 h, estimate weight 0.1-1",
        )
    sensors = []
    for x in body.house_sensors[:60]:
        ent = str(x.get("entity") or "").strip()
        if ent and not ent.startswith("sensor."):
            raise HTTPException(
                422, f"{ent}: a Home Assistant temperature sensor is sensor.something"
            )
        if ent:
            sensors.append({"entity": ent, "name": str(x.get("name") or "")[:60], "weight": max(0.5, min(2.0, float(x.get("weight") or 1.0))),
                            "offset_c": max(-5.0, min(5.0, float(x.get("offset_c") or 0.0))),
                            "area": str(x.get("area") or "").strip()[:60], "floor": str(x.get("floor") or "").strip()[:60]})  # fmt: skip
    body.house_sensors = sensors
    body.floor_offsets = {
        str(k)[:60]: max(-5.0, min(5.0, float(v)))
        for k, v in list(body.floor_offsets.items())[:12]
        if float(v)
    }
    body.unit_rooms = {str(k)[:60]: {"area": str(v.get("area") or "").strip()[:60], "floor": str(v.get("floor") or "").strip()[:60]}
                       for k, v in list(body.unit_rooms.items())[:20] if v.get("area")}  # fmt: skip
    st = {
        **body.model_dump(),
        "behaviours": {k: bool(body.behaviours.get(k)) for k in control.DEFAULTS["behaviours"]},
    }
    async with request.app.state.engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"), {"k": control.CONTROL_KEY, "v": json.dumps(st)})  # fmt: skip
    return st


@router.get("/decisions")
async def decisions(request: Request, limit: int = 50) -> dict[str, Any]:
    """What World Assistant decided for the hot water, and what it did about it (shadow: nothing sent)."""
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT at, device, behaviour, intent, reason, tank_c, target_c, mode, acted FROM ecodan_decision "
            "ORDER BY at DESC LIMIT :n"), {"n": max(1, min(limit, 500))})).mappings().all()  # fmt: skip
    return {"decisions": [dict(r) for r in rows]}


@router.get("/capabilities")
async def capabilities(request: Request) -> dict[str, Any]:
    """What each unit reports: its own record (account and house details blanked), which fields it has, the zones it
    says it has, and which of them World Assistant knows how to write. Read from the last poll, so it costs no MELCloud
    call."""
    async with request.app.state.engine.connect() as conn:
        rows = (
            (
                await conn.execute(
                    text("SELECT device, name, updated, payload FROM ecodan_device ORDER BY device")
                )
            )
            .mappings()
            .all()
        )
    units = []
    for r in rows:
        raw = _json(r["payload"]) or {}
        d = raw.get("Device") or {}
        units.append({
            "device": r["device"], "name": r["name"], "updated": r["updated"],
            "zones_reported": melcloud.zone_numbers(raw, "auto"),
            "has": sorted(k for k, v in d.items() if v is not None),
            "writable": [k for k in melcloud.WRITABLE if k in d],
            "not_yet_writable": sorted(k for k in d if k.startswith(("Prohibit", "Holiday", "Eco"))),
            "record": melcloud.redact(raw),
        })  # fmt: skip
    return {"units": units}


@router.get("/energy")
async def energy(request: Request, device: str, days: int = 30) -> dict[str, Any]:
    """Each day's electricity used and heat made for hot water and heating, and the CoP (heat out per kWh in). MELCloud's
    day totals are read as the largest value seen that day."""
    days = max(1, min(days, 400))
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT (at AT TIME ZONE :tz)::date AS day, max(heating_in_kwh) AS heating_in, max(water_in_kwh) AS water_in, "
            "max(heating_out_kwh) AS heating_out, max(water_out_kwh) AS water_out FROM ecodan_reading "
            "WHERE device = :d AND at >= now() - make_interval(days => :n) GROUP BY 1 ORDER BY 1"),
            {"tz": get_settings().local_tz, "d": device, "n": days})).mappings().all()  # fmt: skip
    out = []
    for r in rows:
        tin = (r["heating_in"] or 0) + (r["water_in"] or 0)
        tout = (r["heating_out"] or 0) + (r["water_out"] or 0)
        out.append({"day": str(r["day"]), "heating_in_kwh": r["heating_in"], "water_in_kwh": r["water_in"],
                    "heating_out_kwh": r["heating_out"], "water_out_kwh": r["water_out"],
                    "cop": round(tout / tin, 1) if tin > 0.5 else None,
                    "heating_cop": round(r["heating_out"] / r["heating_in"], 1) if r["heating_in"] and r["heating_in"] > 0.5 and r["heating_out"] is not None else None,
                    "water_cop": round(r["water_out"] / r["water_in"], 1) if r["water_in"] and r["water_in"] > 0.5 and r["water_out"] is not None else None})  # fmt: skip
    return {"days": out}


@router.get("")
async def state(request: Request) -> dict[str, Any]:
    """Each heat pump as it stands, and whether the MELCloud login is set."""
    configured = all(_creds().values())
    async with request.app.state.engine.connect() as conn:
        cur = await latest(conn)
    out: dict[str, Any] = {"units": cur, "configured": configured}
    if not configured:
        out["not_set_up"] = (
            "Add the MELCloud login on the Modules page: melcloud_email and melcloud_password"
        )
    return out


@router.get("/history")
async def history(request: Request, device: str, days: int = 7) -> dict[str, Any]:
    """A heat pump's readings over a day/week/month, for charting (tank, flow/return, outdoor, hot-water boost)."""
    days = max(1, min(days, 90))
    since = datetime.now(UTC) - timedelta(days=days)
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT at, tank_c, tank_target_c, flow_c, return_c, outdoor_c, forced_hot_water "
            "FROM ecodan_reading WHERE device = :d AND at >= :s ORDER BY at"), {"d": device, "s": since})).mappings().all()  # fmt: skip
    return {"points": [dict(r) for r in rows]}


@router.post("/refresh")
async def refresh(request: Request) -> dict[str, Any]:
    """Read the heat pump now (uses one of MELCloud's sparse allowed calls)."""
    return await tracked(
        request.app.state.engine, "ecodan_sync", lambda: sync(request.app.state.engine)
    )


async def sync(engine: Any, client: httpx.AsyncClient | None = None) -> dict[str, Any]:
    creds = _creds()
    if not all(creds.values()):
        return {
            "not_set_up": "MELCloud login not set (Modules page: melcloud_email, melcloud_password)"
        }
    own = client is None
    client = client or httpx.AsyncClient(headers={"User-Agent": "WorldAssistant"})
    try:
        async with engine.connect() as conn:
            st = await settings(conn)
        units = await melcloud.read(
            client,
            creds["melcloud_email"],
            creds["melcloud_password"],
            st["zones"],
            st["zone_names"],
        )
    finally:
        if own:
            await client.aclose()
    now = datetime.now(UTC)
    if units:
        placeholders = ", ".join(f":{c}" for c in COLS)
        rows = [
            {
                "device": u["device"],
                "at": now,
                "detail": json.dumps(u["detail"], default=str),
                **{c: u[c] for c in COLS},
            }
            for u in units
        ]
        async with engine.begin() as conn:
            await conn.execute(text(
                f"INSERT INTO ecodan_reading (device, at, {', '.join(COLS)}, detail) VALUES (:device, :at, {placeholders}, "
                "CAST(:detail AS jsonb)) ON CONFLICT (device, at) DO NOTHING"), rows)  # fmt: skip
            for u in units:
                await conn.execute(text(
                    "INSERT INTO ecodan_device (device, name, updated, payload) VALUES (:d, :n, :at, CAST(:p AS jsonb)) "
                    "ON CONFLICT (device) DO UPDATE SET name = EXCLUDED.name, updated = EXCLUDED.updated, payload = EXCLUDED.payload"),
                    {"d": u["device"], "n": u["name"], "at": now, "p": json.dumps(u["raw"], default=str)})  # fmt: skip
            await conn.execute(
                text("DELETE FROM ecodan_reading WHERE at < now() - interval '400 days'")
            )
    out: dict[str, Any] = {"units": len(units)}
    try:
        await ha_publish(engine, units)
    except Exception as exc:  # noqa: BLE001 - Home Assistant is optional
        log.warning("ecodan: publishing to Home Assistant failed: %s", exc)
        out["ha"] = str(exc)[:120]
    return out


async def ha_publish(engine: Any, units: list[dict[str, Any]]) -> None:
    """Home Assistant sensors (read-only): tank temperature and target, flow/return and outdoor, and a hot-water-boost
    binary sensor."""
    from app.mqtt import publish
    from app.mqtt_config import load

    s = get_settings()
    conf, _ = await load(engine)
    if not conf.active or not units:
        return
    msgs: list[tuple[str, str, bool]] = []
    for u in units:
        dev_id = u["device"]
        topic = f"{s.mqtt_topic_prefix}/ecodan/{dev_id}/state"
        dev = {
            "identifiers": [f"world_assistant_ecodan_{dev_id}"],
            "name": u["name"],
            "manufacturer": "Mitsubishi Ecodan (via World Assistant)",
        }
        for key, name, field in [
            ("tank", "Tank temperature", "tank_c"),
            ("tank_target", "Tank target", "tank_target_c"),
            ("flow", "Flow temperature", "flow_c"),
            ("return", "Return temperature", "return_c"),
            ("outdoor", "Outdoor temperature", "outdoor_c"),
        ]:
            uid = f"wa_ecodan_{dev_id}_{key}"
            cfg = {"name": name, "unique_id": uid, "default_entity_id": f"sensor.{uid}", "device": dev,
                   "state_topic": topic, "value_template": f"{{{{ value_json.{field} }}}}", "unit_of_measurement": "°C",
                   "device_class": "temperature", "state_class": "measurement"}  # fmt: skip
            msgs.append((f"{s.mqtt_discovery_prefix}/sensor/{uid}/config", json.dumps(cfg), True))
        uid = f"wa_ecodan_{dev_id}_hotwater"
        cfg = {"name": "Hot water boost", "unique_id": uid, "default_entity_id": f"binary_sensor.{uid}", "device": dev,
               "state_topic": topic, "value_template": "{{ 'ON' if value_json.forced_hot_water else 'OFF' }}",
               "device_class": "running", "payload_on": "ON", "payload_off": "OFF"}  # fmt: skip
        msgs.append(
            (f"{s.mqtt_discovery_prefix}/binary_sensor/{uid}/config", json.dumps(cfg), True)
        )
        msgs.append((topic, json.dumps(u, default=str), True))
    await publish(msgs, conf)


async def ecodan_sync(ctx: dict[str, Any]) -> Any:
    """Every ten minutes (MELCloud throttles): read the heat pump and keep it."""
    return await tracked(ctx["engine"], "ecodan_sync", lambda: sync(ctx["engine"]), record_every=QUIET)


async def ecodan_control(ctx: dict[str, Any]) -> Any:
    """Every ten minutes, a few minutes after the poll: decide the hot water (shadow unless switched on)."""
    from app.modules.ecodan import control

    return await tracked(ctx["engine"], "ecodan_control", lambda: control.step(ctx["engine"]), record_every=QUIET)
