"""The car's OVMS data (/v1/ovms): each car's state and warnings, its notifications and a metric's history, and the
settings. Reading only: commands (lock, climate) wait for the MQTT broker to have TLS."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from app import actions
from app.auth import require_token
from app.jobs import tracked
from app.modules.ovms import listener, parse, store

log = logging.getLogger("wa.ovms")
router = APIRouter(prefix="/v1/ovms", tags=["ovms"], dependencies=[Depends(require_token)])


@router.get("")
async def overview(request: Request) -> dict[str, Any]:
    """Every car heard from: battery, range, 12 V, charging, locked, where, how recently it reported, its warnings
    now and its last notifications. `vehicle` links an OVMS vehicle id to a vehicle on the Vehicles page."""
    async with request.app.state.engine.connect() as conn:
        st = await store.settings(conn)
        out = []
        for v in await store.vehicles(conn):
            m = await store.metrics(conn, v)
            out.append({"id": v, "vehicle": (st.get("vehicles") or {}).get(v), **parse.summary(m),
                        "warnings": parse.warnings(m, datetime.now(UTC)), "notices": await store.notices(conn, v, 14, 10)})  # fmt: skip
    return {"settings": st, "listening": await listener.listening(request.app.state.redis), "cars": out}


@router.get("/{vehicle}/metrics")
async def all_metrics(request: Request, vehicle: str) -> dict[str, Any]:
    """Every metric the car has sent, as it stands, with when."""
    async with request.app.state.engine.connect() as conn:
        m = await store.metrics(conn, vehicle)
    return {
        "vehicle": vehicle,
        "metrics": {k: {"value": v, "at": at} for k, (v, at) in sorted(m.items())},
    }


@router.get("/{vehicle}/history")
async def metric_history(
    request: Request,
    vehicle: str,
    metric: str = Query(..., max_length=80),
    days: int = Query(7, ge=1, le=730),
) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT at, value FROM ovms_metric_log WHERE vehicle = :v AND metric = :m AND at > now() - make_interval(days => :d) "
            "ORDER BY at"), {"v": vehicle, "m": metric, "d": days})).all()  # fmt: skip
    return {
        "vehicle": vehicle,
        "metric": metric,
        "points": [{"at": r[0], "value": r[1]} for r in rows],
    }


@router.get("/{vehicle}/notices")
async def notices(
    request: Request, vehicle: str, days: int = Query(30, ge=1, le=730)
) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        return {"vehicle": vehicle, "notices": await store.notices(conn, vehicle, days, 1000)}


class CommandIn(BaseModel):
    command: str = Field(min_length=1, max_length=200)


class ChargeIn(BaseModel):
    on: bool


class ClimateIn(BaseModel):
    on: bool


class LockIn(BaseModel):
    lock: bool
    pin: str = Field(min_length=1, max_length=20)


def _clean(words: str) -> str:
    """Text for the car's messages: the database refuses a NUL character, and a car's reply can carry stray control bytes."""
    return "".join(c for c in words if c == "\n" or c >= " ")[:500]


async def _send(request: Request, vehicle: str, command: str, note: str, said: str = "") -> dict[str, Any]:
    """Send one OVMS command, record it in the car's messages, and return the module's reply. Whatever goes wrong comes
    back as {ok: false, error} for the page to show, never as a bare 500."""
    from app.modules.ovms import commands

    try:
        r = await commands.run(request.app.state.engine, vehicle, command)
    except Exception as exc:
        log.warning("ovms command %r to %s failed", command, vehicle, exc_info=True)
        r = {"ok": False, "error": f"{type(exc).__name__}: {exc}"[:200]}
    if isinstance(r.get("response"), str):
        r["response"] = _clean(r["response"])
    try:
        async with request.app.state.engine.begin() as conn:
            await store.notice(conn, vehicle, "command", command.split()[0],
                               _clean(f"{note}: {r.get('response') or r.get('error') or 'sent'}"))  # fmt: skip
    except Exception:
        log.warning("ovms: could not record the command note", exc_info=True)
    if said:
        await actions.did(request.app.state.engine, "ovms", said, ok=bool(r.get("ok", True)) and not r.get("error"), detail=str(r.get("error") or ""))
    return {"command": command, **r}


@router.post("/{vehicle}/command")
async def send_command(request: Request, vehicle: str, body: CommandIn) -> dict[str, Any]:
    """Run any OVMS console command on the car and return its output (e.g. "stat", "charge start", "climatecontrol ?").
    Needs the broker on TLS with World Assistant's login allowed to write ovms/#."""
    return await _send(request, vehicle, body.command.strip(), "command")


@router.post("/{vehicle}/charge")
async def set_charge(request: Request, vehicle: str, body: ChargeIn) -> dict[str, Any]:
    """Start or stop charging the car."""
    from app.modules.ovms import commands

    return await _send(
        request, vehicle, commands.charge_cmd(body.on), "charge " + ("start" if body.on else "stop"),
        "Asked the car to start charging" if body.on else "Asked the car to stop charging",
    )


@router.post("/{vehicle}/climate")
async def set_climate(request: Request, vehicle: str, body: ClimateIn) -> dict[str, Any]:
    """Turn the car's remote climate (pre-heat/cool) on or off."""
    from app.modules.ovms import commands

    return await _send(
        request, vehicle, commands.climate_cmd(body.on), "climate " + ("on" if body.on else "off"),
        "Turned the car's heating or cooling on" if body.on else "Turned the car's heating or cooling off",
    )


@router.post("/{vehicle}/lock")
async def set_lock(request: Request, vehicle: str, body: LockIn) -> dict[str, Any]:
    """Lock or unlock the car (needs the OVMS module PIN). The PIN is not stored or logged."""
    from app.modules.ovms import commands

    r = await commands.run(
        request.app.state.engine, vehicle, commands.lock_cmd(body.lock, body.pin)
    )
    async with request.app.state.engine.begin() as conn:  # never record the PIN
        await store.notice(conn, vehicle, "command", "lock" if body.lock else "unlock",
                           f"{'lock' if body.lock else 'unlock'}: {r.get('response') or r.get('error') or 'sent'}"[:500])  # fmt: skip
    await actions.did(request.app.state.engine, "ovms", "Locked the car" if body.lock else "Unlocked the car",
                      ok=bool(r.get("ok", True)) and not r.get("error"), detail=_clean(str(r.get("error") or "")))  # fmt: skip
    return {"command": "lock" if body.lock else "unlock", **r}


class SettingsIn(BaseModel):
    enabled: bool = True
    prefix: str = Field("ovms/+/+/", max_length=120)
    vehicles: dict[str, str] = Field(default_factory=dict)


@router.put("/settings")
async def put_settings(request: Request, body: SettingsIn) -> dict[str, Any]:
    """Whether to listen, the topic prefix the car publishes under (OVMS: Config → Server V3 → topic prefix; "+" for
    any part), and which Vehicles-page vehicle each OVMS vehicle id is."""
    p = body.prefix.strip()
    if (
        not p
        or "#" in p
        or any(c.isspace() for c in p)
        or any(part not in ("+",) and "+" in part for part in p.split("/"))
    ):
        raise HTTPException(422, "a topic prefix such as ovms/+/+/ or ovms/rob/HV66BZD/")
    st = {
        "enabled": body.enabled,
        "prefix": p if p.endswith("/") else p + "/",
        "vehicles": dict(list(body.vehicles.items())[:20]),
    }
    async with request.app.state.engine.begin() as conn:
        await store.save_settings(conn, st)
    from app import changes

    await changes.mark(request.app.state.redis, "ovms")  # the listener (its own process) listens again with the new prefix
    return st


async def ovms_housekeep(ctx: dict[str, Any]) -> Any:
    async def work() -> dict[str, Any]:
        async with ctx["engine"].begin() as conn:
            return await store.housekeep(conn)

    return await tracked(ctx["engine"], "ovms_housekeep", work)


async def ovms_watch(ctx: dict[str, Any]) -> Any:
    """Every 15 minutes: warnings that come from time passing (the car gone quiet), which no message would raise."""
    engine = ctx["engine"]

    async def work() -> dict[str, Any]:
        async with engine.connect() as conn:
            cars = await store.vehicles(conn)
        if not cars:
            return {
                "not_set_up": "Nothing heard from a car yet: the OVMS module publishes to the broker in Settings → "
                "Home Assistant (Server V3), and World Assistant's broker user must be able to read ovms/#"
            }
        for v in cars:
            await listener.check(engine, v)
        return {"cars": len(cars)}

    return await tracked(engine, "ovms_watch", work)
