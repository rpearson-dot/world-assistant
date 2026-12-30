"""The Sunsynk / Deye inverter (/v1/sunsynk, the Energy → Inverter tab): solar, battery, grid and house-load power and
today's energy, read from the Sunsynk (or Inteless) cloud every five minutes and kept, and sent to Home Assistant as
sensors. Read-only. The account email and password come from the Modules page (sunsynk_email, sunsynk_password); the
inverter serial number(s) are set here."""

from __future__ import annotations

import asyncio
import json
import logging
import re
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
from app.modules.sunsynk import cloud

log = logging.getLogger("wa.sunsynk")
router = APIRouter(prefix="/v1/sunsynk", tags=["sunsynk"], dependencies=[Depends(require_token)])
KEYS = ("sunsynk_email", "sunsynk_password")
SERIAL_KEY = (
    "sunsynk_serial"  # one serial, or several separated by commas (kept with the other keys)
)
SERIAL_RE = re.compile(r"[A-Za-z0-9-]{6,24}")
SETTINGS_KEY = "sunsynk.settings"
DEFAULTS: dict[str, Any] = {
    "server": "sunsynk",
    "serials": [],
    "mode": "shadow",
    "max_power_w": 5000,
}
COLS = ("pv_w", "grid_w", "battery_w", "load_w", "inverter_w", "soc", "battery_v", "battery_temp_c", "pv_today_kwh",
        "load_today_kwh", "grid_import_today_kwh", "grid_export_today_kwh", "battery_charge_today_kwh",
        "battery_discharge_today_kwh", "grid_hz")  # fmt: skip
STALE_MIN = 20


def _creds() -> dict[str, str]:
    return {k: read_secret(k) for k in KEYS}


async def settings(conn: Any) -> dict[str, Any]:
    v = (
        await conn.execute(
            text("SELECT value FROM app_setting WHERE key = :k"), {"k": SETTINGS_KEY}
        )
    ).scalar()
    v = json.loads(v) if isinstance(v, str) else v
    out = {**DEFAULTS, **(v or {})}
    keyed = serials_from_key()
    if keyed:  # the serial lives with the keys; one saved by an older version is only used while the key is empty
        out["serials"] = keyed
    return out


def serials_from_key() -> list[str]:
    parts = re.split(r"[,\s;]+", read_secret(SERIAL_KEY) or "")
    return [x for x in parts if SERIAL_RE.fullmatch(x)][:4]


async def latest(conn: Any) -> list[dict[str, Any]]:
    # each inverter's newest reading, one lookup per inverter through the primary key (DISTINCT ON read the whole table)
    rows = (await conn.execute(text("""
        WITH RECURSIVE k(inverter) AS (
            (SELECT inverter FROM sunsynk_reading ORDER BY inverter LIMIT 1)
            UNION ALL
            SELECT (SELECT inverter FROM sunsynk_reading WHERE inverter > k.inverter ORDER BY inverter LIMIT 1) FROM k WHERE k.inverter IS NOT NULL
        )
        SELECT r.* FROM k, LATERAL (
            SELECT inverter, at, pv_w, grid_w, battery_w, load_w, inverter_w, soc, battery_v, battery_temp_c, pv_today_kwh, load_today_kwh, grid_import_today_kwh, grid_export_today_kwh, battery_charge_today_kwh, battery_discharge_today_kwh, grid_hz FROM sunsynk_reading WHERE inverter = k.inverter ORDER BY at DESC LIMIT 1
        ) r WHERE k.inverter IS NOT NULL ORDER BY 1
        """))).mappings().all()  # fmt: skip
    return [dict(r) for r in rows]


def say(r: dict[str, Any]) -> str:
    """One inverter's reading in a sentence."""
    kw = lambda w: f"{abs(w) / 1000:.1f} kW"
    bits = []
    if r.get("pv_w") is not None:
        bits.append(f"solar {kw(r['pv_w'])}")
    if r.get("load_w") is not None:
        bits.append(f"house {kw(r['load_w'])}")
    if r.get("grid_w") is not None:
        bits.append(
            (
                "importing "
                if r["grid_w"] > 50
                else "exporting "
                if r["grid_w"] < -50
                else "grid idle "
            )
            + (kw(r["grid_w"]) if abs(r["grid_w"]) > 50 else "")
        )
    if r.get("battery_w") is not None and r.get("soc") is not None:
        d = "discharging" if r["battery_w"] > 50 else "charging" if r["battery_w"] < -50 else "idle"
        bits.append(
            f"battery {r['soc']:.0f}% {d}" + (f" {kw(r['battery_w'])}" if d != "idle" else "")
        )
    return ", ".join(b.strip() for b in bits)


@router.get("")
async def state(request: Request) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        st, cur = await settings(conn), await latest(conn)
    now = datetime.now(UTC)
    units = [{**r, "age_min": round((now - r["at"]).total_seconds() / 60, 1), "text": say(r),
              "balance_w": cloud.balance_w(r)} for r in cur]  # fmt: skip
    return {
        "configured": all(_creds().values()) and bool(st["serials"]),
        "settings": st,
        "units": units,
    }


class SettingsIn(BaseModel):
    server: str = "sunsynk"
    mode: str = "shadow"  # shadow: every change is checked and recorded, never sent. act: Send really writes to the inverter
    max_power_w: int = Field(
        5000, ge=500, le=30000
    )  # the most a slot's power may be set to (the inverter's rating)


@router.put("/settings")
async def put_settings(request: Request, body: SettingsIn) -> dict[str, Any]:
    """Which cloud (Sunsynk, or Inteless for a Deye), the mode and the power limit. The login and the inverter's serial
    number (the key sunsynk_serial) are on the Modules page."""
    if body.server not in cloud.SERVERS:
        raise HTTPException(422, f"server is one of: {', '.join(cloud.SERVERS)}")
    if body.mode not in ("shadow", "act"):
        raise HTTPException(422, "mode is shadow or act")
    st = {"server": body.server, "mode": body.mode, "max_power_w": body.max_power_w}
    async with request.app.state.engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"), {"k": SETTINGS_KEY, "v": json.dumps(st)})  # fmt: skip
    return st


async def _client(engine: Any, http: httpx.AsyncClient) -> tuple[cloud.Client, dict[str, Any]]:
    creds = _creds()
    async with engine.connect() as conn:
        st = await settings(conn)
    if not all(creds.values()) or not st["serials"]:
        raise HTTPException(
            409, "the Sunsynk login or the inverter serial number is not set up yet"
        )
    return cloud.Client(st["server"], creds["sunsynk_email"], creds["sunsynk_password"], http), st


async def read_config(
    engine: Any, sn: str, http: httpx.AsyncClient | None = None
) -> dict[str, Any]:
    """Read the inverter's settings from the cloud and keep them."""
    own = http is None
    http = http or httpx.AsyncClient(headers={"User-Agent": "WorldAssistant"})
    try:
        c, _ = await _client(engine, http)
        got = await cloud.read_settings(c, sn)
    except cloud.SunsynkError as exc:
        raise HTTPException(502, f"Sunsynk: {exc}") from exc
    finally:
        if own:
            await http.aclose()
    async with engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO sunsynk_config (inverter, at, settings) VALUES (:i, now(), CAST(:s AS jsonb)) "
            "ON CONFLICT (inverter) DO UPDATE SET at = now(), settings = EXCLUDED.settings"), {"i": sn, "s": json.dumps(got)})  # fmt: skip
    return got


@router.get("/config")
async def get_config(request: Request, inverter: str | None = None) -> dict[str, Any]:
    """The inverter's configuration as last read: the six charge/discharge slots (start, end, charge target, power,
    grid charge, discharge), the work mode and the battery limits. Read it afresh with POST /config/refresh."""
    from app.modules.sunsynk import config

    async with request.app.state.engine.connect() as conn:
        st = await settings(conn)
        sn = inverter or (st["serials"][0] if st["serials"] else None)
        row = (
            (
                await conn.execute(
                    text("SELECT at, settings FROM sunsynk_config WHERE inverter = :i"), {"i": sn}
                )
            ).first()
            if sn
            else None
        )
    if not row:
        return {
            "inverter": sn,
            "config": None,
            "note": "not read yet: press Read the configuration",
        }
    return {"inverter": sn, "at": row[0], "config": config.view(row[1] if isinstance(row[1], dict) else json.loads(row[1])),
            "mode": st["mode"]}  # fmt: skip


@router.post("/config/refresh")
async def refresh_config(request: Request, inverter: str | None = None) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        st = await settings(conn)
    sn = inverter or (st["serials"][0] if st["serials"] else None)
    if not sn:
        raise HTTPException(409, "no inverter serial number yet")
    await read_config(request.app.state.engine, sn)
    return await get_config(request, sn)


class SlotChange(BaseModel):
    n: int = Field(ge=1, le=6)
    start: str | None = None
    target_soc: int | None = Field(None, ge=0, le=100)
    power_w: int | None = Field(None, ge=0)
    grid_charge: bool | None = None
    discharge: bool | None = None
    generator: bool | None = None


class SlotsIn(BaseModel):
    inverter: str | None = None
    slots: list[SlotChange] = Field(min_length=1, max_length=6)
    send: bool = False  # false: check the change and show what would be sent, without sending it


WRITE_GAP_MIN = 10


@router.put("/slots")
async def put_slots(request: Request, body: SlotsIn, who: str = "page") -> dict[str, Any]:
    """Check a change to the charge/discharge slots. In shadow mode (the default) it is checked and recorded as what would
    be sent, and never sent. In act mode with `send` true it is sent: a fresh read, the change, the whole timer group written back, then a read to confirm it applied. Every attempt
    is kept (`sunsynk_write`). Never more than one write every ten minutes."""
    from app.modules.sunsynk import config

    engine = request.app.state.engine
    async with engine.connect() as conn:
        st = await settings(conn)
    sn = body.inverter or (st["serials"][0] if st["serials"] else None)
    if not sn:
        raise HTTPException(409, "no inverter serial number yet")
    changes = [c.model_dump(exclude_none=True) for c in body.slots]

    async def record(outcome: str, applied: bool | None) -> None:
        async with engine.begin() as conn:
            await conn.execute(text("INSERT INTO sunsynk_write (inverter, who, change, outcome, applied) VALUES (:i, :w, CAST(:c AS jsonb), :o, :a)"),
                               {"i": sn, "w": who, "c": json.dumps(changes), "o": outcome[:300], "a": applied})  # fmt: skip

    async with httpx.AsyncClient(headers={"User-Agent": "WorldAssistant"}) as http:
        c, _ = await _client(engine, http)
        try:
            current = await cloud.read_settings(
                c, sn
            )  # fresh, so a change made in the app since is not undone
            plan = config.check(current, changes, int(st["max_power_w"]))
        except ValueError as exc:
            await record(f"refused: {exc}", None)
            raise HTTPException(422, str(exc)) from exc
        except cloud.SunsynkError as exc:
            raise HTTPException(502, f"Sunsynk: {exc}") from exc
        out: dict[str, Any] = {"inverter": sn, "updates": plan["updates"], "sent": False}
        if not body.send or st["mode"] != "act":
            why = (
                "checked only"
                if not body.send
                else "shadow mode: recorded, not sent (switch to Act in the inverter's settings, under Modules, to send)"
            )
            await record(
                f"{'shadow: would send' if body.send else 'checked'}: {plan['updates']}", None
            )
            return out | {"note": why}
        async with engine.connect() as conn:
            last = (
                await conn.execute(
                    text(
                        "SELECT max(at) FROM sunsynk_write WHERE inverter = :i AND applied IS NOT NULL"
                    ),
                    {"i": sn},
                )
            ).scalar()
        if last and datetime.now(UTC) - last < timedelta(minutes=WRITE_GAP_MIN):
            await record("not sent: a write was made in the last ten minutes", None)
            raise HTTPException(429, f"the last change was less than {WRITE_GAP_MIN} minutes ago")
        try:
            await cloud.write_settings(c, sn, plan["payload"])
            await asyncio.sleep(8)  # the inverter takes a moment to take it up
            after = await cloud.read_settings(c, sn)
        except cloud.SunsynkError as exc:
            await record(f"send failed: {exc}", False)
            raise HTTPException(502, f"Sunsynk: {exc}") from exc
    ok = config.confirmed(after, plan["updates"])
    await record(
        f"sent {plan['updates']}; " + ("confirmed" if ok else "the inverter does not show it yet"),
        ok,
    )
    await actions.did(engine, "sunsynk", "Changed when the battery charges", ok=ok, detail="" if ok else "sent, but the inverter does not show it yet")
    async with engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO sunsynk_config (inverter, at, settings) VALUES (:i, now(), CAST(:s AS jsonb)) "
            "ON CONFLICT (inverter) DO UPDATE SET at = now(), settings = EXCLUDED.settings"), {"i": sn, "s": json.dumps(after)})  # fmt: skip
    return out | {
        "sent": True,
        "confirmed": ok,
        "note": "applied"
        if ok
        else "sent, but a fresh read does not show it yet: check the Sunsynk app",
    }


@router.get("/writes")
async def writes(request: Request, limit: int = 30) -> dict[str, Any]:
    """Every change attempted: what, by whom, and the outcome."""
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text("SELECT at, inverter, who, change, outcome, applied FROM sunsynk_write ORDER BY at DESC LIMIT :n"),
                                   {"n": max(1, min(limit, 200))})).mappings().all()  # fmt: skip
    return {"writes": [dict(r) for r in rows]}


@router.get("/history")
async def history(request: Request, inverter: str, hours: int = 24) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT at, pv_w, grid_w, battery_w, load_w, soc FROM sunsynk_reading WHERE inverter = :i "
            "AND at > now() - make_interval(hours => :h) ORDER BY at"), {"i": inverter, "h": max(1, min(hours, 24 * 30))})).mappings().all()  # fmt: skip
    return {"inverter": inverter, "points": [dict(r) for r in rows]}


@router.post("/refresh")
async def refresh(request: Request) -> dict[str, Any]:
    return await tracked(
        request.app.state.engine, "sunsynk_sync", lambda: sync(request.app.state.engine)
    )


async def sync(engine: Any, client: httpx.AsyncClient | None = None) -> dict[str, Any]:
    creds = _creds()
    async with engine.connect() as conn:
        st = await settings(conn)
    if not all(creds.values()):
        return {"not_set_up": "Sunsynk login not set (Modules page: sunsynk_email, sunsynk_password)"}
    if not st["serials"]:
        return {"not_set_up": "No inverter serial number yet (Modules page: sunsynk_serial)"}
    own = client is None
    client = client or httpx.AsyncClient(headers={"User-Agent": "WorldAssistant"})
    got: dict[str, dict[str, Any]] = {}
    errors: dict[str, str] = {}
    try:
        c = cloud.Client(st["server"], creds["sunsynk_email"], creds["sunsynk_password"], client)
        for sn in st["serials"]:
            try:
                got[sn] = await c.read(sn)
            except cloud.SunsynkError as exc:
                errors[sn] = str(exc)
    finally:
        if own:
            await client.aclose()
    now = datetime.now(UTC)
    if got:
        async with engine.begin() as conn:
            for sn, r in got.items():
                await conn.execute(text(
                    "INSERT INTO sunsynk_reading (inverter, at, pv_w, grid_w, battery_w, load_w, inverter_w, soc, battery_v, battery_temp_c, pv_today_kwh, load_today_kwh, grid_import_today_kwh, grid_export_today_kwh, battery_charge_today_kwh, battery_discharge_today_kwh, grid_hz) "
                    "VALUES (:inverter, :at, :pv_w, :grid_w, :battery_w, :load_w, :inverter_w, :soc, :battery_v, :battery_temp_c, :pv_today_kwh, :load_today_kwh, :grid_import_today_kwh, :grid_export_today_kwh, :battery_charge_today_kwh, :battery_discharge_today_kwh, :grid_hz) ON CONFLICT (inverter, at) DO NOTHING"),
                    {"inverter": sn, "at": now, **{c: r.get(c) for c in COLS}})  # fmt: skip
            await conn.execute(
                text("DELETE FROM sunsynk_reading WHERE at < now() - interval '400 days'")
            )
    out: dict[str, Any] = {"inverters": len(got)}
    for sn in got:  # the configuration changes rarely: read it hourly
        try:
            async with engine.connect() as conn:
                at = (
                    await conn.execute(
                        text("SELECT at FROM sunsynk_config WHERE inverter = :i"), {"i": sn}
                    )
                ).scalar()
            if at is None or now - at > timedelta(minutes=55):
                await read_config(engine, sn, client if not own else None)
        except Exception as exc:  # noqa: BLE001 - the readings are kept regardless
            log.warning("sunsynk: could not read its configuration: %s", exc)
            out["config"] = str(exc)[:120]
    if errors:
        out["errors"] = errors
    try:
        await ha_publish(engine, got)
    except Exception as exc:  # noqa: BLE001 - Home Assistant is optional
        log.warning("sunsynk: publishing to Home Assistant failed: %s", exc)
        out["ha"] = str(exc)[:120]
    if not got and errors:
        raise cloud.SunsynkError("; ".join(errors.values())[:200])
    return out


SENSORS = (("pv_w", "Solar power", "W", "power", "measurement"), ("grid_w", "Grid power (import +)", "W", "power", "measurement"),
           ("battery_w", "Battery power (discharge +)", "W", "power", "measurement"), ("load_w", "House load", "W", "power", "measurement"),
           ("soc", "Battery charge", "%", "battery", "measurement"),
           ("pv_today_kwh", "Solar today", "kWh", "energy", "total_increasing"),
           ("load_today_kwh", "House use today", "kWh", "energy", "total_increasing"),
           ("grid_import_today_kwh", "Grid import today", "kWh", "energy", "total_increasing"),
           ("grid_export_today_kwh", "Grid export today", "kWh", "energy", "total_increasing"),
           ("battery_charge_today_kwh", "Battery charged today", "kWh", "energy", "total_increasing"),
           ("battery_discharge_today_kwh", "Battery discharged today", "kWh", "energy", "total_increasing"))  # fmt: skip


async def ha_publish(engine: Any, got: dict[str, dict[str, Any]]) -> None:
    """Send the readings to Home Assistant as sensors (MQTT discovery), if an MQTT broker is set up."""
    from app.mqtt import publish
    from app.mqtt_config import load

    s = get_settings()
    conf, _ = await load(engine)
    if not conf.active or not got:
        return
    msgs: list[tuple[str, str, bool]] = []
    for sn, r in got.items():
        topic = f"{s.mqtt_topic_prefix}/sunsynk/{sn}/state"
        dev = {
            "identifiers": [f"world_assistant_sunsynk_{sn}"],
            "name": f"Inverter {sn}",
            "manufacturer": "Sunsynk / Deye (via World Assistant)",
        }
        for key, name, unit, dclass, sclass in SENSORS:
            uid = f"wa_sunsynk_{sn}_{key}"
            cfg = {"name": name, "unique_id": uid, "default_entity_id": f"sensor.{uid}", "device": dev, "state_topic": topic,
                   "value_template": f"{{{{ value_json.{key} }}}}", "unit_of_measurement": unit, "device_class": dclass,
                   "state_class": sclass, "expire_after": 1800}  # fmt: skip
            msgs.append((f"{s.mqtt_discovery_prefix}/sensor/{uid}/config", json.dumps(cfg), True))
        msgs.append((topic, json.dumps(r), True))
    await publish(msgs, conf)


async def sunsynk_sync(ctx: dict[str, Any]) -> Any:
    """Every five minutes (the cloud refreshes about that often): read the inverter and keep it."""
    return await tracked(ctx["engine"], "sunsynk_sync", lambda: sync(ctx["engine"]), record_every=QUIET)
