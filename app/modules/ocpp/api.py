"""The charger API (/v1/ocpp): how each charger stands, its settings, starting and stopping, other commands, and its
record (events, messages, sessions). Plus the worker's watch: a phone notification when the charger restarts, reports
a fault, or stays disconnected."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from app import actions
from app.auth import require_token
from app.jobs import QUIET, tracked
from app.modules.ocpp import bridge, protocol, server, store
from app.modules.ocpp.state import car_state

router = APIRouter(prefix="/v1/ocpp", tags=["ocpp"], dependencies=[Depends(require_token)])
QUIET_S = 900  # disconnected this long is worth a notification


def address(host_header: str | None, saved: str = "") -> str:
    """The address a charger on the home network uses: this server's home-network address and port 8010. Opened by
    a home-network address it is that one; opened another way (through Tailscale or a name) it cannot be known here,
    so it is left for you to fill in."""
    import ipaddress

    if saved:
        return address(saved)
    host = (host_header or "").split(",")[0].strip().rsplit(":", 1)[0].strip("[]")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private and not ip.is_loopback and not str(ip).startswith("100."):
            return f"ws://{ip}:8010/ocpp/"
    except ValueError:
        pass
    return "ws://<this server's home network address>:8010/ocpp/"


async def car_charging(conn: Any) -> bool | None:
    """Whether the car itself says it is charging (its OVMS report), or None when it has said nothing in the last half
    hour or the car module is off. The charger's own power reading can be missing, so the car is the second witness."""
    try:
        from app.modules.ovms import parse as vparse
        from app.modules.ovms import store as vstore

        now = datetime.now(UTC)
        for v in await vstore.vehicles(conn):
            item = (await vstore.metrics(conn, v)).get("v.c.charging")
            if item and (now - item[1]).total_seconds() <= 1800:
                return vparse.truthy(item[0])
    except Exception:  # noqa: BLE001 - no car module or table: the charger alone decides
        return None
    return None


NO_WEEK: dict[str, Any] = {"boots": 0, "drops": 0, "faults": 0, "weak_signal": 0, "main_fault": None}


async def the_week(conn: Any) -> dict[str, dict[str, Any]]:
    """Each charger's last seven days: restarts, drops, faults, times its own signal was weak, and the commonest fault.

    A code given again within the hour is the same fault still there. It is noted once now, but lines from before 0.172.0 are
    one for each time the charger said it, as many as every five minutes. Start-ups noted before then on the ocpp2mqtt route
    ("Charger: ...") were World Assistant's own restarts, so they are left out."""
    out: dict[str, dict[str, Any]] = {}
    for cid, boots, drops in (await conn.execute(text(
            "SELECT charger, count(*) FILTER (WHERE kind = 'boot' AND text NOT LIKE 'Charger: %'), count(*) FILTER (WHERE kind = 'disconnected') "
            "FROM ocpp_event WHERE at > now() - interval '7 days' GROUP BY charger"))).all():  # fmt: skip
        out[cid] = {**NO_WEEK, "boots": boots, "drops": drops}
    for cid, code, n in (await conn.execute(text(
            "SELECT charger, code, count(*) FROM (SELECT charger, code, at, lag(at) OVER (PARTITION BY charger, code ORDER BY at) AS before "
            "FROM (SELECT charger, at, coalesce(substring(text FROM '^Fault: ([A-Za-z]+)'), 'OtherError') AS code FROM ocpp_event "
            "WHERE kind = 'fault' AND at > now() - interval '7 days') f) s "
            "WHERE before IS NULL OR at - before > interval '1 hour' GROUP BY charger, code ORDER BY count(*) DESC, code"))).all():  # fmt: skip
        w = out.setdefault(cid, dict(NO_WEEK))
        if code == protocol.WEAK:
            w["weak_signal"] = n
            continue
        w["faults"] += n
        w["main_fault"] = w["main_fault"] or {"code": code, "words": protocol.FAULTS.get(code, code), "times": n}
    return out


@router.get("")
async def overview(request: Request) -> dict[str, Any]:
    """Every charger World Assistant has heard from, with its state, the last week's restarts, drops and faults, and
    the address to give a charger."""
    async with request.app.state.engine.connect() as conn:
        st = await store.settings(conn)
        rows = await store.chargers(conn)
        week = await the_week(conn)
        sessions = {r[0]: dict(r._mapping) for r in (await conn.execute(text(
            "SELECT DISTINCT ON (charger) charger, transaction_id, started_at, stopped_at, meter_start_wh, last_meter_wh, "
            "meter_stop_wh, last_power_w, reason FROM ocpp_session ORDER BY charger, started_at DESC"))).all()}  # fmt: skip
        car_says = await car_charging(conn)
    backend = str(st.get("backend") or "builtin")
    out = []
    for r in rows:
        # Built-in: the charger is only really connected while an api process holds its live WebSocket (a Redis
        # holder key). ocpp2mqtt: the charger connects to that container, not here, so trust the stored flag the
        # bridge sets from ocpp2mqtt's connection_state.
        if backend == "ocpp2mqtt":
            connected = bool(r["connected"])
        else:
            connected = bool(r["connected"]) and bool(
                await request.app.state.redis.get(server.holder_key(r["id"]))
            )
        sess = sessions.get(r["id"])
        live = sess is not None and sess.get("stopped_at") is None
        done_wh = sess.get("last_meter_wh") if sess else None
        if done_wh is None and r["meter"]:
            done_wh = (r["meter"] or {}).get("energy_wh")
        kwh = (
            ((done_wh - sess["meter_start_wh"]) / 1000)
            if live and done_wh is not None and sess.get("meter_start_wh") is not None
            else None
        )
        state = car_state(
            {**{k: r[k] for k in ("status", "error_code", "meter")}, "connected": connected},
            str(st.get("mode") or "auto"),
            kwh,
            car_says,
        )
        out.append({**{k: r[k] for k in ("id", "status", "error_code", "connected", "heartbeat_s")}, "state": state,
                    "connected": connected, "first_seen": r["first_seen"], "last_seen": r["last_seen"],
                    "connected_at": r["connected_at"], "booted_at": r["booted_at"], "boot": r["boot"], "meter": r["meter"],
                    "status_info": r["status_info"], "config": r["config"], "week": week.get(r["id"], dict(NO_WEEK)),
                    "session": sessions.get(r["id"])})  # fmt: skip
    return {
        "settings": st,
        "chargers": out,
        "address": address(request.headers.get("host"), st.get("server_address") or ""),
    }


class SettingsIn(BaseModel):
    chargers: list[str] = Field(default_factory=list, max_length=10)
    meter_every_s: int = Field(60, ge=15, le=900)
    publish_ha: bool = True
    ha_control: bool = Field(False, description="Home Assistant's charging switch may start and stop charges")
    server_address: str = Field(
        "", max_length=45, description="this server's address on the home network, e.g. 192.168.1.10"
    )


@router.put("/settings")
async def put_settings(request: Request, body: SettingsIn) -> dict[str, Any]:
    """Which chargers may connect (by id; none listed: any on the home network), how often to ask for meter readings
    while charging, whether to publish the charger to Home Assistant, and whether Home Assistant may control it."""
    ids = [c.strip() for c in body.chargers if c.strip()]
    if any(len(c) > 48 or not c.replace("-", "").replace("_", "").isalnum() for c in ids):
        raise HTTPException(422, "a charger id is letters, digits, - and _ (up to 48)")
    server = body.server_address.strip()
    if server and address(server, "") != f"ws://{server}:8010/ocpp/":
        raise HTTPException(
            422, "the server's address is its IP address on your home network, such as 192.168.1.10"
        )
    async with request.app.state.engine.connect() as conn:
        old = await store.settings(conn)
    st = {
        **old,
        "chargers": ids,
        "meter_every_s": body.meter_every_s,
        "publish_ha": body.publish_ha,
        "ha_control": body.ha_control,
        "server_address": server,
    }  # keeps mode and max_current_a, which have their own endpoints
    async with request.app.state.engine.begin() as conn:
        await store.save_settings(conn, st)
    return st


class BackendIn(BaseModel):
    backend: str = Field(pattern="^(builtin|ocpp2mqtt)$")
    mqtt_base: str | None = Field(
        None, max_length=120, description="the ocpp2mqtt MQTT base path, e.g. wa/ocpp"
    )


@router.put("/backend")
async def put_backend(request: Request, body: BackendIn) -> dict[str, Any]:
    """Switch which OCPP central system drives the charger, live and without a redeploy: "builtin" (World Assistant's
    own WebSocket server) or "ocpp2mqtt" (the external bridge, driven over MQTT). Both run; this chooses the one in
    charge. Optionally set the MQTT base path ocpp2mqtt publishes under."""
    async with request.app.state.engine.begin() as conn:
        st = await store.settings(conn)
        new = {**st, "backend": body.backend}
        if body.mqtt_base is not None:
            new["mqtt_base"] = body.mqtt_base.strip().strip("/") or "wa/ocpp"
        await store.save_settings(conn, new)
    return {"backend": new["backend"], "mqtt_base": new.get("mqtt_base")}


class ModeIn(BaseModel):
    mode: str = Field(pattern="^(off|on|auto)$")


@router.put("/mode")
async def put_mode(request: Request, body: ModeIn) -> dict[str, Any]:
    """The master switch: off (the charger refuses to charge), on (charges whenever the car is plugged in) or auto
    (Home Assistant's charging plan decides). Kept, and applied to every connected charger now."""
    engine = request.app.state.engine
    from app.modules.ocpp import chargenow

    await chargenow.end(engine, request.app.state.redis, "a mode was chosen", apply_mode=False)  # a mode chosen ends Charge now
    async with engine.begin() as conn:
        st = await store.settings(conn)
        await store.save_settings(conn, {**st, "mode": body.mode})
        ids = [r["id"] for r in await store.chargers(conn)]
    backend = str(st.get("backend") or "builtin")
    applied = {}
    for cid in ids:
        try:
            if backend == "ocpp2mqtt":
                applied[cid] = await bridge.apply_mode(engine, cid, body.mode, "set here")
            else:
                applied[cid] = await server.ask(
                    request.app.state.redis, cid, "WA.Mode", {"mode": body.mode}
                )
        except LookupError as exc:
            applied[cid] = {"ok": False, "error": str(exc)}
    await actions.did(engine, "ocpp", f"Set the charger to {body.mode.capitalize()}")
    return {"mode": body.mode, "backend": backend, "applied": applied}


@router.post("/charge-now")
async def post_charge_now(request: Request) -> dict[str, Any]:
    """Charge now, whatever else is set: the charger to On (which the charging plan, Home Assistant's switch, the
    planner and the car's target guard leave alone), any current limit lifted, and a charge started. Until the car is
    unplugged (or a day passes), then back to the mode from before. The car's own charge limit still applies."""
    from app.modules.ocpp import chargenow

    return await chargenow.start(request.app.state.engine, request.app.state.redis)


@router.delete("/charge-now")
async def delete_charge_now(request: Request) -> dict[str, Any]:
    """End Charge now: back to the mode and current limit from before."""
    from app.modules.ocpp import chargenow

    return await chargenow.end(request.app.state.engine, request.app.state.redis)


async def _noted(request: Request, what: str, out: dict[str, Any]) -> dict[str, Any]:
    """The charger's answer, noted for the Activity page."""
    refused = ((out.get("answer") or {}) if isinstance(out.get("answer"), dict) else {}).get("status") in ("Rejected", "NotSupported")
    await actions.did(request.app.state.engine, "ocpp", what, ok=out.get("ok") is not False and not refused,
                      detail=str(out.get("error") or ("the charger refused" if refused else "")))  # fmt: skip
    return out


async def _send(request: Request, cid: str, action: str, args: dict[str, Any]) -> dict[str, Any]:
    engine = request.app.state.engine
    tid = None
    if action == "RemoteStopTransaction" and "transaction_id" not in args:
        async with engine.connect() as conn:
            tid = await store.open_transaction(conn, cid)
    try:
        payload = protocol.command_payload(action, args, transaction_id=tid)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    async with engine.connect() as conn:
        backend = str((await store.settings(conn)).get("backend") or "builtin")
    if backend == "ocpp2mqtt":
        # The charger's own reply comes back asynchronously (logged from cmd_result), so this reports the send.
        out = await bridge.command(engine, cid, action, payload)
        return {
            "action": action,
            "sent": payload,
            "backend": backend,
            "ok": out.get("ok"),
            "answer": out.get("answer"),
            "error": out.get("error"),
        }
    try:
        out = await server.ask(request.app.state.redis, cid, action, payload)
    except LookupError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"action": action, "sent": payload, "backend": backend, **out}


@router.post("/{cid}/start")
async def start(request: Request, cid: str) -> dict[str, Any]:
    """Start charging now (OCPP RemoteStartTransaction on connector 1)."""
    return await _noted(request, "Started charging the car", await _send(request, cid, "RemoteStartTransaction", {}))


@router.post("/{cid}/stop")
async def stop(request: Request, cid: str) -> dict[str, Any]:
    """Stop the charging session the charger last said it started."""
    return await _noted(request, "Stopped charging the car", await _send(request, cid, "RemoteStopTransaction", {}))


class CurrentIn(BaseModel):
    amps: int | None = Field(
        None, ge=1, le=100, description="the maximum charging current in amps, or null to clear it"
    )


@router.put("/{cid}/current")
async def put_current(request: Request, cid: str, body: CurrentIn) -> dict[str, Any]:
    """Set (or clear, with null) a maximum charging current, sent to the charger as an OCPP charging profile and kept.
    Not every charger honours it, so the result carries the charger's own answer (Accepted / Rejected / NotSupported),
    and the charger's log (Logs, from the car charger) shows what it then did."""
    async with request.app.state.engine.begin() as conn:
        st = await store.settings(conn)
        await store.save_settings(conn, {**st, "max_current_a": body.amps})
    action, args = (
        ("ClearChargingProfile", {})
        if body.amps is None
        else ("SetChargingProfile", {"amps": body.amps})
    )
    try:
        out = await _send(request, cid, action, args)
    except HTTPException as exc:  # saved, but the charger is not connected to receive it now
        if exc.status_code == 409:
            return {"max_current_a": body.amps, "sent": False, "note": str(exc.detail)}
        raise
    what = "Took the charging limit off" if body.amps is None else f"Limited charging to {body.amps} A"
    return {"max_current_a": body.amps, **await _noted(request, what, out)}


class CommandIn(BaseModel):
    action: str
    args: dict[str, Any] = Field(default_factory=dict)


@router.post("/{cid}/command")
async def command(request: Request, cid: str, body: CommandIn) -> dict[str, Any]:
    """Any of the commands in protocol.COMMANDS: Reset {type: Soft|Hard}, GetConfiguration {keys}, ChangeConfiguration
    {key, value}, TriggerMessage {message}, UnlockConnector, ChangeAvailability {type}, ClearCache."""
    return await _send(request, cid, body.action, body.args)


@router.get("/{cid}/events")
async def events(
    request: Request, cid: str, days: int = Query(7, ge=1, le=730), kind: str | None = None
) -> dict[str, Any]:
    q = "SELECT at, kind, text, detail FROM ocpp_event WHERE charger = :c AND at > now() - make_interval(days => :d)"
    args: dict[str, Any] = {"c": cid, "d": days}
    if kind:
        q += " AND kind = :k"
        args["k"] = kind
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(q + " ORDER BY at DESC LIMIT 1000"), args)).all()
    return {
        "charger": cid,
        "events": [{"at": r[0], "kind": r[1], "text": r[2], "detail": r[3]} for r in rows],
    }


@router.get("/{cid}/messages")
async def messages(
    request: Request, cid: str, limit: int = Query(200, ge=1, le=2000), action: str | None = None
) -> dict[str, Any]:
    """The newest messages either way, exactly as they went."""
    q = "SELECT id, at, direction, kind, unique_id, action, raw FROM ocpp_message WHERE charger = :c"
    args: dict[str, Any] = {"c": cid, "n": limit}
    if action:
        q += " AND action = :a"
        args["a"] = action
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(q + " ORDER BY id DESC LIMIT :n"), args)).all()
    return {"charger": cid, "messages": [{"id": r[0], "at": r[1], "direction": r[2], "kind": r[3], "unique_id": r[4],
                                          "action": r[5], "raw": r[6]} for r in rows]}  # fmt: skip


@router.get("/{cid}/sessions")
async def sessions(
    request: Request, cid: str, days: int = Query(60, ge=1, le=730)
) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT transaction_id, connector, id_tag, started_at, stopped_at, meter_start_wh, coalesce(meter_stop_wh, last_meter_wh), "
            "reason FROM ocpp_session WHERE charger = :c AND started_at > now() - make_interval(days => :d) ORDER BY started_at DESC"),
            {"c": cid, "d": days})).all()  # fmt: skip
    return {"charger": cid, "sessions": [
        {"transaction": r[0], "connector": r[1], "id_tag": r[2], "started_at": r[3], "stopped_at": r[4], "reason": r[7],
         "kwh": round((r[6] - r[5]) / 1000, 2) if r[5] is not None and r[6] is not None else None} for r in rows]}  # fmt: skip


# --- the worker's watch ------------------------------------------------------------------------------------------


async def ocpp_watch(ctx: dict[str, Any]) -> Any:
    """Every 5 minutes: a notification for a restart or fault since last time, and for a charger that has been
    disconnected (or silent while connected) for 15 minutes. Each is sent once."""
    from app import notify

    engine = ctx["engine"]
    async with engine.connect() as conn:
        rows = await store.chargers(conn)
        new = (await conn.execute(text(
            "SELECT id, at, charger, kind, text FROM ocpp_event WHERE kind IN ('boot', 'fault') AND at > now() - interval '1 day' "
            "ORDER BY id"))).all()  # fmt: skip
    if not rows:

        async def nothing() -> dict[str, Any]:
            return {
                "not_set_up": "No charger has connected yet: point its OCPP 1.6J central system at "
                "ws://<this server>:8010/ocpp/<charge point ID> (see docs/ocpp.md)"
            }

        return await tracked(engine, "ocpp_watch", nothing, record_every=QUIET)

    async def work() -> dict[str, Any]:
        from app.modules.ocpp import guard

        stopped = await guard.enforce(engine, ctx.get("redis"))  # in Auto, no charge past the car's target
        from app.modules.ocpp import chargenow

        over = await chargenow.watch(engine, ctx.get("redis"))  # Charge now lasts until the car is unplugged
        sent = 0
        for r in new:
            res = await notify.send(engine, "home", f"ocpp:event:{r[0]}", "Charger restarted" if r[3] == "boot" else "Charger fault",
                                    f"{r[2]}: {r[4]}", tags=["electric_plug"], click="/charger")  # fmt: skip
            sent += bool(res.get("sent"))
        now = datetime.now(UTC)
        for c in rows:
            seen = c["last_seen"]
            hb = c["heartbeat_s"] or protocol.HEARTBEAT_S
            if seen is None:
                continue
            quiet = (now - seen).total_seconds()
            if quiet > max(QUIET_S, 2 * hb + 60):
                what = "disconnected" if not c["connected"] else "connected but silent"
                day = seen.strftime("%Y%m%d%H%M")
                res = await notify.send(engine, "home", f"ocpp:quiet:{c['id']}:{day}", f"Charger {what}",
                                        f"{c['id']} has said nothing since {seen.astimezone().strftime('%H:%M %d %b')}.",
                                        tags=["electric_plug", "warning"], click="/charger")  # fmt: skip
                sent += bool(res.get("sent"))
        return {"notified": sent, **({"stopped_at_target": stopped} if stopped else {}), **({"charge_now": over} if over else {})}

    return await tracked(engine, "ocpp_watch", work, record_every=QUIET)


async def ocpp_housekeep(ctx: dict[str, Any]) -> Any:
    async def work() -> dict[str, Any]:
        async with ctx["engine"].begin() as conn:
            return {
                "messages_deleted": await store.housekeep(conn),
                "log_lines_deleted": await store.log_trim(conn),
            }

    return await tracked(ctx["engine"], "ocpp_housekeep", work)
