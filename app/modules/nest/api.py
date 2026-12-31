"""The Nest thermostat (/v1/nest, the In the home → Heating tab): room temperature, humidity, the target, the mode and
whether it is calling for heat, read from Google's Smart Device Management API every few minutes and kept. Controls: the
mode, the heat target and Eco, sent straight to the thermostat (logged), and shown to Home Assistant as a climate. The one-time Google Device Access setup (the $5 registration and OAuth client) mints the four keys this
reads from the Modules page: nest_project_id, nest_client_id, nest_client_secret, nest_refresh_token.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from app import actions
from app.auth import require_token
from app.config import get_settings, read_secret
from app.jobs import QUIET, tracked
from app.modules.nest import sdm
from app.secretstore import clear_cache

log = logging.getLogger("wa.nest")
router = APIRouter(prefix="/v1/nest", tags=["nest"], dependencies=[Depends(require_token)])
CAPS_KEY = "nest.caps"
MAIN_KEY = "nest.main"  # which thermostat controls the whole house: {"device": id}
KEYS = ("nest_project_id", "nest_client_id", "nest_client_secret", "nest_refresh_token")


def _creds() -> dict[str, str]:
    return {k: read_secret(k) for k in KEYS}


async def latest(conn: Any) -> list[dict[str, Any]]:
    # each thermostat's newest reading, one index lookup per device (DISTINCT ON read the whole table)
    rows = (await conn.execute(text("""
        WITH RECURSIVE k(device) AS (
            (SELECT device FROM nest_reading ORDER BY device LIMIT 1)
            UNION ALL
            SELECT (SELECT device FROM nest_reading WHERE device > k.device ORDER BY device LIMIT 1) FROM k WHERE k.device IS NOT NULL
        )
        SELECT r.* FROM k, LATERAL (
            SELECT device, name, at, ambient_c, humidity, setpoint_c, mode, hvac, eco, online FROM nest_reading WHERE device = k.device ORDER BY at DESC LIMIT 1
        ) r WHERE k.device IS NOT NULL ORDER BY 1
        """))).mappings().all()  # fmt: skip
    return [dict(r) for r in rows]


@router.get("")
async def state(request: Request) -> dict[str, Any]:
    """Each thermostat as it stands, and whether the Google keys are set."""
    configured = all(_creds().values())
    async with request.app.state.engine.connect() as conn:
        cur = await latest(conn)
    out: dict[str, Any] = {"thermostats": cur, "configured": configured, "caps": await caps(request.app.state.engine), "main": await main_device(request.app.state.engine),
                           "commands": await commands(request.app.state.engine)}  # fmt: skip
    out["sign_in_again"] = configured and await sign_in_ended(request.app.state.engine)
    if not configured:
        out["not_set_up"] = (
            "Add the Google SDM keys on the Modules page: nest_project_id, nest_client_id, "
            "nest_client_secret, nest_refresh_token"
        )
    return out


async def sign_in_ended(engine: Any) -> bool:
    """Whether Google refused the saved sign-in at the newest reading (it must be given again, on the Heating page)."""
    async with engine.connect() as conn:
        r = (await conn.execute(text("SELECT status, error FROM job_run WHERE job = 'nest_sync' AND status <> 'running' ORDER BY id DESC LIMIT 1"))).first()
    return bool(r and r[0] == "error" and "invalid_grant" in (r[1] or ""))


async def caps(engine: Any) -> dict[str, Any]:
    """What each thermostat can do, as last read, by device id."""
    async with engine.connect() as conn:
        v = (
            await conn.execute(
                text("SELECT value FROM app_setting WHERE key = :k"), {"k": CAPS_KEY}
            )
        ).scalar()
    return (json.loads(v) if isinstance(v, str) else v) or {}


async def commands(engine: Any, limit: int = 10) -> list[dict[str, Any]]:
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT at, device, action, value, ok, detail FROM nest_command ORDER BY at DESC LIMIT :n"),
            {"n": limit})).mappings().all()  # fmt: skip
    return [dict(r) for r in rows]


async def main_device(engine: Any) -> str | None:
    """The thermostat flagged as controlling the whole house; the only one when there is just one and none is flagged."""
    async with engine.connect() as conn:
        v = (
            await conn.execute(
                text("SELECT value FROM app_setting WHERE key = :k"), {"k": MAIN_KEY}
            )
        ).scalar()
        cur = await latest(conn)
    v = (json.loads(v) if isinstance(v, str) else v) or {}
    dev = v.get("device")
    if dev and any(r["device"] == dev for r in cur):
        return str(dev)
    return str(cur[0]["device"]) if len(cur) == 1 else None


async def controller(engine: Any) -> dict[str, Any] | None:
    """The controlling thermostat as it stands (`heating.controller`), for the planner and the heat pump."""
    dev = await main_device(engine)
    if not dev:
        return None
    async with engine.connect() as conn:
        cur = await latest(conn)
    r = next((x for x in cur if x["device"] == dev), None)
    return (
        None
        if r is None
        else {
            k: r.get(k)
            for k in ("device", "name", "ambient_c", "setpoint_c", "mode", "eco", "hvac", "online")
        }
    )


class MainIn(BaseModel):
    device: str = Field(min_length=1, max_length=200)


@router.put("/main")
async def set_main(request: Request, body: MainIn) -> dict[str, Any]:
    """Flag this thermostat as the one that controls the whole house."""
    engine = request.app.state.engine
    async with engine.connect() as conn:
        known = {r["device"] for r in await latest(conn)}
    if body.device not in known:
        raise HTTPException(404, "That thermostat hasn't reported yet.")
    async with engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
            {"k": MAIN_KEY, "v": json.dumps({"device": body.device})})  # fmt: skip
    return {"main": body.device}


class CommandIn(BaseModel):
    device: str = Field(min_length=1, max_length=200)
    action: str = Field(
        pattern="^(mode|heat|eco)$",
        description="mode: HEAT/COOL/HEATCOOL/OFF; heat: °C; eco: true/false",
    )
    value: str | float | bool


async def apply(
    engine: Any, device: str, action: str, value: Any, source: str = "page"
) -> dict[str, Any]:
    """Send a change to the thermostat now and log it. Eco is turned off first when the change needs it (Google rejects
    a target or mode while Eco is on). Raises NestError with the reason when it can't be done."""
    creds = _creds()
    if not all(creds.values()):
        raise sdm.NestError("The Nest isn't connected yet.")
    async with engine.connect() as conn:
        cur = {r["device"]: r for r in await latest(conn)}
    if device not in cur:
        raise sdm.NestError("That thermostat hasn't reported yet.")
    cap = (await caps(engine)).get(device) or {}
    shown = str(value)
    try:
        steps = sdm.plan(action, value, cur[device], cap)
        sent: list[str] = []
        if steps:
            async with httpx.AsyncClient(headers={"User-Agent": "WorldAssistant"}) as client:
                token = await sdm.access_token(client, creds["nest_client_id"], creds["nest_client_secret"],
                                               creds["nest_refresh_token"])  # fmt: skip
                for command, params in steps:
                    await sdm.execute(
                        client, token, creds["nest_project_id"], device, command, params
                    )
                    sent.append(command.rsplit(".", 2)[-2] + "." + command.rsplit(".", 1)[-1])
        ok, detail = True, (f"{source}: " + ", ".join(sent)) if sent else f"{source}: already so"
    except sdm.NestError as e:
        ok, detail = False, f"{source}: {e}"
    except httpx.HTTPError:
        ok, detail = False, f"{source}: could not reach Google"
    async with engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO nest_command (device, action, value, ok, detail) VALUES (:d, :a, :v, :ok, :t)"),
            {"d": device, "a": action, "v": shown, "ok": ok, "t": detail})  # fmt: skip
        await conn.execute(text("DELETE FROM nest_command WHERE at < now() - interval '400 days'"))
    if not ok or not detail.endswith("already so"):
        said = {"heat": f"Set the thermostat to {shown}°", "eco": f"Turned Eco {'on' if value is True or shown.lower() == 'true' else 'off'}"}
        await actions.did(engine, "nest", said.get(action, f"Set the heating to {shown.capitalize()}"),
                          who="Home Assistant" if source == "Home Assistant" else None, ok=ok, detail="" if ok else detail.split(": ", 1)[-1])  # fmt: skip
    if not ok:
        raise sdm.NestError(detail.split(": ", 1)[-1])
    try:
        await sync(engine)
    except Exception:
        log.info("nest: could not re-read after a change", exc_info=True)
    return {"done": True, "detail": detail}


@router.post("/command")
async def command(request: Request, body: CommandIn) -> dict[str, Any]:
    """Change the thermostat: its mode, the heat target (°C) or Eco. Sent now; the reason is returned if Google refuses."""
    v: Any = body.value
    if body.action == "eco":
        v = v if isinstance(v, bool) else str(v).lower() in ("true", "on", "1", "eco")
    try:
        return await apply(request.app.state.engine, body.device, body.action, v)
    except sdm.NestError as e:
        raise HTTPException(400, str(e)) from None


@router.get("/warmup")
async def warmup_estimate(
    request: Request, device: str, target: float, by: str | None = None
) -> dict[str, Any]:
    """How long the room takes to reach `target` (°C), from this thermostat's own heating history, and when to start
    to be there by `by` (HH:MM today, or tomorrow if that has passed)."""
    from app.modules.nest import warmup

    since = datetime.now(UTC) - timedelta(days=45)
    async with request.app.state.engine.connect() as conn:
        pts = [dict(r) for r in (await conn.execute(text(
            "SELECT at, ambient_c, hvac FROM nest_reading WHERE device = :d AND at >= :s ORDER BY at"),
            {"d": device, "s": since})).mappings().all()]  # fmt: skip
        cur = (await latest(conn)) or []
    me = next((r for r in cur if r["device"] == device), None)
    rate = warmup.usual_rate(pts)
    amb = me["ambient_c"] if me else None
    mins = warmup.minutes_to(amb, target, rate["rate_c_per_h"])
    out: dict[str, Any] = {**rate, "ambient_c": amb, "target_c": target, "minutes": mins}
    if rate["rate_c_per_h"] is None:
        out["note"] = (
            f"Not enough heating history yet ({rate['runs']} of {warmup.MIN_RUNS} runs); it learns as the heating runs."
        )
    if by and mins is not None:
        try:
            hh, mm = (int(x) for x in by.split(":"))
        except ValueError:
            raise HTTPException(400, "Time must be HH:MM") from None
        from zoneinfo import ZoneInfo

        tz = ZoneInfo(get_settings().local_tz)
        now = datetime.now(tz)
        at = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if at <= now:
            at += timedelta(days=1)
        out["start_at"] = warmup.start_by(at, amb, target, rate["rate_c_per_h"]).isoformat()  # type: ignore[union-attr]
        out["by"] = at.isoformat()
    return out


class LinkIn(BaseModel):
    """Left empty, the saved ones are used: signing in again needs no key typed twice."""

    project_id: str = Field("", max_length=80)
    client_id: str = Field("", max_length=200)


class ConnectIn(LinkIn):
    client_secret: str = Field("", max_length=200)
    pasted: str = Field(min_length=4, max_length=3000)


def _given(body: LinkIn) -> dict[str, str]:
    """The keys to use: what was typed, else what is saved."""
    saved = _creds()
    out = {k: (getattr(body, k.removeprefix("nest_"), "") or "").strip() or saved[k] for k in KEYS[:3]}
    need = KEYS[:3] if isinstance(body, ConnectIn) else KEYS[:2]
    names = {"nest_project_id": "project ID", "nest_client_id": "OAuth client ID", "nest_client_secret": "OAuth client secret"}
    missing = [names[k] for k in need if not out[k]]
    if missing:
        raise HTTPException(422, "Fill in the " + " and the ".join(missing) + ".")
    return out


@router.post("/connect/link")
async def connect_link(body: LinkIn) -> dict[str, Any]:
    """The Google consent link for these two values (nothing is stored yet)."""
    k = _given(body)
    return {"url": sdm.auth_url(k["nest_project_id"], k["nest_client_id"])}


@router.post("/connect")
async def connect(body: ConnectIn) -> dict[str, Any]:
    """Finish the one-time setup: trade the pasted code for a refresh token, then keep the four keys. Nothing secret
    is returned or logged."""
    from app.keys import write_key

    k = _given(body)
    try:
        code = sdm.parse_code(body.pasted)
        async with httpx.AsyncClient() as client:
            refresh = await sdm.exchange_code(
                client, k["nest_client_id"], k["nest_client_secret"], code
            )
    except sdm.NestError as e:
        raise HTTPException(400, str(e)) from None
    except httpx.HTTPError:
        raise HTTPException(502, "Could not reach Google; try again") from None
    for name, v in {**k, "nest_refresh_token": refresh}.items():
        write_key(name, v)
    clear_cache()
    sdm._token.update(value="", until=0.0)
    return {"connected": True, "next": "The thermostat is read within five minutes."}


@router.get("/history")
async def history(request: Request, device: str, days: int = 7) -> dict[str, Any]:
    """A thermostat's readings over a day/week/month, for charting (room temp, target, humidity, heating on/off)."""
    days = max(1, min(days, 90))
    since = datetime.now(UTC) - timedelta(days=days)
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT at, ambient_c, setpoint_c, humidity, hvac FROM nest_reading WHERE device = :d AND at >= :s "
            "ORDER BY at"), {"d": device, "s": since})).mappings().all()  # fmt: skip
    return {"points": [dict(r) for r in rows]}


@router.post("/refresh")
async def refresh(request: Request) -> dict[str, Any]:
    """Read the thermostat now."""
    return await tracked(
        request.app.state.engine, "nest_sync", lambda: sync(request.app.state.engine)
    )


async def sync(engine: Any, client: httpx.AsyncClient | None = None) -> dict[str, Any]:
    creds = _creds()
    if not all(creds.values()):
        return {
            "not_set_up": "Nest keys not set (Modules page: nest_project_id, nest_client_id, nest_client_secret, nest_refresh_token)"
        }
    own = client is None
    client = client or httpx.AsyncClient(headers={"User-Agent": "WorldAssistant"})
    try:
        readings, capmap = await sdm.read_all(
            client,
            creds["nest_project_id"],
            creds["nest_client_id"],
            creds["nest_client_secret"],
            creds["nest_refresh_token"],
        )
    finally:
        if own:
            await client.aclose()
    now = datetime.now(UTC)
    if readings:
        async with engine.begin() as conn:
            await conn.execute(text(
                "INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
                {"k": CAPS_KEY, "v": json.dumps(capmap)})  # fmt: skip
            await conn.execute(text(
                "INSERT INTO nest_reading (device, at, name, ambient_c, humidity, setpoint_c, mode, hvac, eco, online) "
                "VALUES (:device, :at, :name, :ambient_c, :humidity, :setpoint_c, :mode, :hvac, :eco, :online) "
                "ON CONFLICT (device, at) DO NOTHING"), [{**r, "at": now} for r in readings])  # fmt: skip
            await conn.execute(
                text("DELETE FROM nest_reading WHERE at < now() - interval '400 days'")
            )
    out: dict[str, Any] = {"thermostats": len(readings)}
    try:
        await ha_publish(engine, readings)
    except Exception as exc:  # noqa: BLE001 - Home Assistant is optional
        log.warning("nest: publishing to Home Assistant failed: %s", exc)
        out["ha"] = str(exc)[:120]
    return out


async def ha_publish(engine: Any, readings: list[dict[str, Any]]) -> None:
    """Home Assistant sensors (read-only): room temperature, humidity, the target, and a heating binary sensor."""
    from app.mqtt import publish
    from app.mqtt_config import load

    s = get_settings()
    conf, _ = await load(engine)
    if not conf.active or not readings:
        return
    msgs: list[tuple[str, str, bool]] = []
    for r in readings:
        dev_id = r["device"]
        topic = f"{s.mqtt_topic_prefix}/nest/{dev_id}/state"
        dev = {
            "identifiers": [f"world_assistant_nest_{dev_id}"],
            "name": r["name"],
            "manufacturer": "Nest (via World Assistant)",
        }
        for key, name, field, unit in [
            ("temperature", "Temperature", "ambient_c", "°C"),
            ("humidity", "Humidity", "humidity", "%"),
            ("setpoint", "Target", "setpoint_c", "°C"),
        ]:
            uid = f"wa_nest_{dev_id}_{key}"
            cfg = {"name": name, "unique_id": uid, "default_entity_id": f"sensor.{uid}", "device": dev,
                   "state_topic": topic, "value_template": f"{{{{ value_json.{field} }}}}", "unit_of_measurement": unit,
                   "device_class": "humidity" if key == "humidity" else "temperature", "state_class": "measurement"}  # fmt: skip
            msgs.append((f"{s.mqtt_discovery_prefix}/sensor/{uid}/config", json.dumps(cfg), True))
        uid = f"wa_nest_{dev_id}_heating"
        cfg = {"name": "Heating", "unique_id": uid, "default_entity_id": f"binary_sensor.{uid}", "device": dev,
               "state_topic": topic, "value_template": "{{ 'ON' if value_json.hvac == 'HEATING' else 'OFF' }}",
               "device_class": "heat", "payload_on": "ON", "payload_off": "OFF"}  # fmt: skip
        msgs.append(
            (f"{s.mqtt_discovery_prefix}/binary_sensor/{uid}/config", json.dumps(cfg), True)
        )
        msgs.append((topic, json.dumps(r, default=str), True))
    from app.modules.nest import ha

    caps_by = await caps(engine)
    for r in readings:
        msgs.extend(ha.climate_messages(r, caps_by.get(r["device"]) or {}))
    await publish(msgs, conf)


async def nest_sync(ctx: dict[str, Any]) -> Any:
    """Every few minutes: read the thermostat and keep it."""
    return await tracked(ctx["engine"], "nest_sync", lambda: sync(ctx["engine"]), record_every=QUIET)
