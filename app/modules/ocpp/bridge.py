"""The charger over MQTT, through the external ocpp2mqtt bridge (https://github.com/gyzod/ocpp2mqtt).

ocpp2mqtt is the OCPP central system the charger connects to; it runs the proven `ocpp` + `websockets` stack (the
same one Home Assistant uses), and speaks to World Assistant over MQTT. World Assistant subscribes to its state
topics and writes them into the same ocpp_charger / ocpp_session / ocpp_event tables (store.py) the built-in server
uses, so the Charger page, logs and Home Assistant entities work unchanged; and it drives the charger by publishing
commands to ocpp2mqtt's command topic.

This runs only while the charger backend is "ocpp2mqtt" (Charger page, switchable live). One api process holds a
Redis lease so nothing is written twice during an update. Topics (base path from settings, e.g. wa/ocpp):

    <base>/<station>/state/<param>      ocpp2mqtt -> us (status, meter, connection, firmware, ...)
    <base>/<station>/cmd                us -> ocpp2mqtt  {"action": "<snake>", "args": {...}}
    <base>/<station>/cmd_result/status  ocpp2mqtt -> us (the charger's answer / an error)
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text

from app import actions
from app.modules.ocpp import ha, protocol, store
from app.mqtt_config import client, load

log = logging.getLogger("wa.ocpp.mqtt")
LEASE = "wa:ocpp:mqtt:listener"
LEASE_S = 60

# ocpp2mqtt state param -> how to record it. Meter params go into the merged meter JSON; the rest are handled by name.
_METER = {"current_import": "current_a", "voltage": "voltage_v", "power_active_import": "power_w",
          "energy_active_import_register": "energy_wh"}  # fmt: skip
# Charger statuses that mean a session is live (plugged and charging or paused mid-session).
_CHARGING = {"Charging", "SuspendedEV", "SuspendedEVSE"}


def _num(v: str) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _now() -> datetime:
    return datetime.now(UTC)


def meter_due(
    status: str | None, connected: bool, last: float | None, now: float, every: int
) -> bool:
    """Whether to ask the charger for a meter reading now: a car is plugged in and it has not been asked within `every`
    seconds (at least 15). The Sync EV never sends meter values unprompted, so without this the page shows 0 kW and no
    energy. Any plugged-in status counts, not only "Charging": if the change to Charging was missed, asking only while
    charging meant never asking."""
    return bool(
        connected
        and status in protocol.PLUGGED_IN
        and (last is None or now - last >= max(15, every))
    )


def status_due(connected: bool, last: float | None, now: float, every: int = protocol.STATUS_EVERY_S) -> bool:
    """Whether to ask a connected charger for its status again, so a status change missed while it was dropping off
    (or while World Assistant restarted) does not stick."""
    return bool(connected and (last is None or now - last >= every))


BOOT_GAP_S = 60.0  # one start-up sends its details a few times over


class Bridge:
    """Subscribes to ocpp2mqtt's state topics and records them; one api process at a time (a Redis lease)."""

    def __init__(self) -> None:
        self.engine: Any = None
        self.redis: Any = None
        self.me = uuid.uuid4().hex[:8]
        self.task: asyncio.Task[Any] | None = None
        self.status: dict[str, str] = {}  # station -> last status, to spot transitions and sessions
        self.boot: dict[str, dict[str, Any]] = {}  # station -> accumulated vendor/model/firmware
        self.asked: dict[
            str, float
        ] = {}  # station -> when a meter reading was last asked for (monotonic seconds)
        self.status_asked: dict[str, float] = {}  # station -> when its status was last asked for
        self.quiet_until: dict[
            str, float
        ] = {}  # station -> until when an "Accepted" answer is not worth logging
        # station -> last connection state seen. ocpp2mqtt repeats "CONNECTED" (it did every 10 seconds, each answered
        # with the mode again, which made it say it again); only a change is a connection.
        self.connected: dict[str, bool] = {}
        self.code: dict[str, str] = {}  # station -> the error code it last gave
        self.began: dict[str, float] = {}  # station -> when its last start-up was noted (monotonic seconds)
        self.was_up: dict[str, bool] = {}  # station -> whether it was connected when World Assistant last knew
        self.known: set[str] = set()  # stations whose last state has been read back from the database

    async def start(self, app: Any) -> None:
        self.engine, self.redis = app.state.engine, app.state.redis
        self.task = asyncio.create_task(self._run(), name="ocpp-mqtt")

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            with contextlib.suppress(BaseException):
                await self.task
        with contextlib.suppress(Exception):
            if await self.redis.get(LEASE) == self.me:
                await self.redis.delete(LEASE)

    async def _lease(self) -> bool:
        if await self.redis.get(LEASE) == self.me:
            await self.redis.set(LEASE, self.me, ex=LEASE_S)
            return True
        return bool(await self.redis.set(LEASE, self.me, ex=LEASE_S, nx=True))

    async def _settings(self) -> dict[str, Any]:
        async with self.engine.connect() as conn:
            return await store.settings(conn)

    async def mode(self) -> str:
        """The master-switch mode (ha.changed reads this, like the built-in Hub)."""
        async with self.engine.connect() as conn:
            return str((await store.settings(conn)).get("mode") or "auto")

    async def _run(self) -> None:
        while True:
            try:
                st = await self._settings()
                if st.get("backend") != "ocpp2mqtt":  # the built-in server is in charge; idle
                    await asyncio.sleep(20)
                    continue
                if not await self._lease():
                    await asyncio.sleep(LEASE_S / 2)
                    continue
                conf, _ = await load(self.engine)
                if not conf.active:
                    await asyncio.sleep(30)
                    continue
                await self._listen(conf, str(st.get("mqtt_base") or "wa/ocpp").strip("/"))
            except asyncio.CancelledError:
                raise
            except Exception:
                log.info("ocpp-mqtt: listener reconnecting", exc_info=True)
                await asyncio.sleep(15)

    async def _poll_meter(self) -> None:
        """While a car is plugged in, ask the charger for meter readings every `meter_every_s` seconds, and ask any
        connected charger for its status every few minutes (TriggerMessage, as the built-in server does); the answers
        arrive as the usual state topics."""
        while True:
            await asyncio.sleep(10)
            with contextlib.suppress(Exception):
                st = await self._settings()
                async with self.engine.connect() as conn:
                    rows = await store.chargers(conn)
                now = asyncio.get_running_loop().time()
                for r in rows:
                    cid, up = r["id"], bool(r["connected"])
                    if status_due(up, self.status_asked.get(cid), now):
                        self.status_asked[cid] = now
                        self.quiet_until[cid] = now + 15
                        await publish_command(self.engine, cid, "trigger_message",
                                              {"requested_message": "StatusNotification", "connector_id": 1},
                                              quiet=True)  # fmt: skip
                    if meter_due(r["status"], up, self.asked.get(cid), now,
                                 int(st.get("meter_every_s") or 60)):  # fmt: skip
                        self.asked[cid] = now
                        self.quiet_until[cid] = now + 15
                        await publish_command(
                            self.engine,
                            cid,
                            "trigger_message",
                            {"requested_message": "MeterValues", "connector_id": 1},
                            quiet=True,
                        )

    async def _listen(self, conf: Any, base: str) -> None:
        keep = asyncio.create_task(self._renew())
        poll = asyncio.create_task(self._poll_meter())
        try:
            async with client(conf, timeout=15) as c:
                await c.subscribe(f"{base}/+/state/#", qos=0)
                await c.subscribe(f"{base}/+/cmd_result/#", qos=1)
                # Home Assistant's charging switch and mode select (app/modules/ocpp/ha.py); the built-in server
                # listens for these itself, but with ocpp2mqtt in charge nothing did, so its "stop" went nowhere.
                ha_base = ha.ha_base()
                await c.subscribe(f"{ha_base}/+/charging/set", qos=1)
                await c.subscribe(f"{ha_base}/+/mode/set", qos=1)
                async for msg in c.messages:
                    with contextlib.suppress(Exception):
                        topic = str(msg.topic)
                        if topic.startswith(ha_base + "/") and topic.endswith(("/charging/set", "/mode/set")):
                            await self._ha_command(topic[len(ha_base) + 1 :], msg.payload)
                            continue
                        await self._message(base, topic, msg.payload, bool(getattr(msg, "retain", False)))
        finally:
            keep.cancel()
            poll.cancel()

    async def _renew(self) -> None:
        while True:
            await asyncio.sleep(LEASE_S / 3)
            with contextlib.suppress(Exception):
                await self.redis.set(LEASE, self.me, ex=LEASE_S)

    async def _recall(self, cid: str) -> None:
        """What was last known of a charger, once: World Assistant restarting (each update does) is not the charger
        dropping off, starting up or finding a new fault."""
        if cid in self.known:
            return
        try:
            async with self.engine.connect() as conn:
                row = (await conn.execute(text("SELECT connected, error_code, boot FROM ocpp_charger WHERE id = :c"), {"c": cid})).first()
        except Exception:
            log.debug("ocpp-mqtt: could not read what was known of %s", cid, exc_info=True)
            return
        self.known.add(cid)
        if row:
            self.code.setdefault(cid, row[1] or "NoError")
            self.boot.setdefault(cid, dict(row[2] or {}))
            self.was_up[cid] = bool(row[0])

    async def _message(self, base: str, topic: str, payload: Any, old: bool = False) -> None:
        """`old`: the broker kept this message and is giving it again because we have just joined (MQTT's retain flag), so
        it says how things stand, not that something has just happened."""
        parts = topic.split("/")
        prefix = base.split("/")
        if parts[: len(prefix)] != prefix or len(parts) < len(prefix) + 3:
            return
        station = parts[len(prefix)]
        section = parts[len(prefix) + 1]
        name = "/".join(parts[len(prefix) + 2 :])
        value = (
            payload.decode(errors="replace")
            if isinstance(payload, (bytes, bytearray))
            else str(payload)
        )
        if section == "cmd_result":
            if (
                value.strip() == "Accepted"
                and asyncio.get_running_loop().time() < self.quiet_until.get(station, 0.0)
            ):
                return  # the answer to a routine meter request: not worth a line in the log
            await self._record(
                station,
                events=[("command", f"ocpp2mqtt command result: {value[:200]}", {"raw": value})],
            )
            return
        if section == "state":
            await self._recall(station)
            await self._state(station, name, value, old)

    async def _state(self, cid: str, param: str, value: str, old: bool = False) -> None:
        if param in _METER:
            n = _num(value)
            if n is not None:
                await self._record(cid, meter={_METER[param]: n, "at": _now().isoformat()})
                if param == "power_active_import" and n > 200 and self.status.get(cid) != "Charging":
                    self.status_asked.pop(cid, None)  # drawing power but not known to be charging: ask its status now
            return
        if param == "transaction_id":  # the charger's own number for its charge (ocpp2mqtt hands it out; not ours)
            n = _num(value)
            if n is not None:
                await self._record(cid, meter={"charger_tx": int(n)})
            return
        if param == "connection_state":
            up = value.upper() == "CONNECTED"
            if self.connected.get(cid) == up:  # said again, nothing changed
                await self._record(cid, last_seen=_now())
                return
            first = cid not in self.connected
            self.connected[cid] = up
            same = first and self.was_up.get(cid) == up  # as it was before World Assistant restarted: nothing happened
            await self._record(cid, connected=up, last_seen=_now(),
                               events=[] if same else [("connected" if up else "disconnected",
                                                        "Connected (ocpp2mqtt)" if up else "Disconnected (ocpp2mqtt)", {})])  # fmt: skip
            if up:
                self.status_asked.pop(cid, None)  # ask its status again soon after it comes back
                ha.changed(self, cid, with_discovery=True)
                asyncio.create_task(self._apply_after_connect(cid))
            return
        if param == "status":
            await self._status(cid, value)
            return
        if param == "error_code":
            code = value or "NoError"
            events = protocol.fault_events(code, self.code.get(cid))
            self.code[cid] = code
            await self._record(cid, error_code=code, events=events)
            return
        if param in ("charge_point_vendor", "charge_point_model", "firmware_version"):
            b = self.boot.setdefault(cid, {})
            b[param] = value
            now = asyncio.get_running_loop().time()
            # ocpp2mqtt sends these from the charger's BootNotification, so a new one means it has just started up
            if param == "charge_point_vendor" and not old and now - self.began.get(cid, -BOOT_GAP_S) >= BOOT_GAP_S:
                self.began[cid] = now
                what = " ".join(x for x in (b.get("charge_point_vendor"), b.get("charge_point_model")) if x)
                fw = b.get("firmware_version")
                await self._record(cid, boot=b, booted_at=_now(),
                                   events=[("boot", "Charger started up" + (f" ({what}" + (f", firmware {fw}" if fw else "") + ")" if what else ""), dict(b))])  # fmt: skip
            else:
                await self._record(cid, boot=b)
            return
        if param == "service_started":  # the bridge itself has just started, having first said the charger was gone
            if not old:
                with contextlib.suppress(Exception):
                    async with self.engine.begin() as conn:
                        await conn.execute(text(
                            "UPDATE ocpp_event SET kind = 'status', text = 'Disconnected: ocpp2mqtt itself restarted' WHERE id = "
                            "(SELECT max(id) FROM ocpp_event WHERE charger = :c AND kind = 'disconnected' AND at > now() - interval '15 seconds')"), {"c": cid})  # fmt: skip
            return
        if param == "last_seen":
            await self._record(cid, last_seen=_now())

    async def _status(self, cid: str, status: str) -> None:
        prev = self.status.get(cid)
        self.status[cid] = status
        events = [("status", f"Charger: {status}", {})] if status != prev else []
        await self._record(cid, status=status, last_seen=_now(), events=events)
        # Infer a session from the status: a charge begins when it starts charging with none open, and ends when it
        # leaves the charging states. ocpp2mqtt abstracts the OCPP StartTransaction/StopTransaction into status + meter.
        async with self.engine.connect() as conn:
            open_tx = await store.open_transaction(conn, cid)
        if status in _CHARGING and open_tx is None:
            async with self.engine.begin() as conn:
                tid = await store.next_transaction(conn, cid)
                meter = await _last_energy(conn, cid)
                await store.session_start(conn, cid, {"transaction_id": tid, "connector": 1, "id_tag": protocol.ID_TAG,
                                                      "started_at": _now().isoformat(), "meter_start_wh": meter})  # fmt: skip
                await store.event(
                    conn, cid, "session", f"Charging session {tid} started", {"via": "ocpp2mqtt"}
                )
        elif status not in _CHARGING and open_tx is not None:
            async with self.engine.begin() as conn:
                meter = await _last_energy(conn, cid)
                await store.session_stop(conn, cid, {"transaction_id": open_tx, "stopped_at": _now().isoformat(),
                                                    "meter_stop_wh": meter, "reason": "Local"})  # fmt: skip
                await store.event(
                    conn,
                    cid,
                    "session",
                    f"Charging session {open_tx} stopped",
                    {"via": "ocpp2mqtt"},
                )
        if events:
            ha.changed(self, cid)

    async def _ha_command(self, rest: str, payload: Any) -> None:
        """Home Assistant's switch ("<cid>/charging/set" ON or OFF) and mode ("<cid>/mode/set"), as the built-in server
        handles them: in Auto, ON starts a charge (not past the car's target) and OFF stops it."""
        cid, _, what = rest.partition("/")
        want = (payload.decode(errors="replace") if isinstance(payload, (bytes, bytearray)) else str(payload)).strip()
        if what != "mode/set" and not await ha.control_on(self.engine):
            await self._record(cid, events=[("command", f"Home Assistant asked to {want.lower()}: {ha.REFUSED}", {})])
            return
        if what == "mode/set":
            from app.modules.ocpp import chargenow

            mode = want.lower()
            if mode == "charge now":
                await chargenow.start(self.engine, self.redis, "from Home Assistant")
                ha.changed(self, cid)
                return
            if mode in store.MODES:
                await chargenow.end(self.engine, self.redis, "a mode was chosen in Home Assistant", apply_mode=False)
                async with self.engine.begin() as conn:
                    st = await store.settings(conn)
                    await store.save_settings(conn, {**st, "mode": mode})
                await apply_mode(self.engine, cid, mode, "from Home Assistant")
                ha.changed(self, cid)
            return
        want = want.upper()
        if want not in ("ON", "OFF"):
            return
        mode = await self.mode()
        if mode != "auto":
            await self._record(cid, events=[("command", f"Home Assistant asked to {want.lower()}: not done, the charger is set to {mode.capitalize()}", {})])  # fmt: skip
            ha.changed(self, cid)
            return
        if self.redis is not None and await self.redis.get("wa:planner:acting"):
            await self._record(cid, events=[("command", f"Home Assistant asked to {want.lower()}: not done, World Assistant's planner is choosing when to charge", {})])  # fmt: skip
            return
        from app.modules.ocpp import guard, server

        if want == "ON" and (why := await guard.refuse_start(self.engine)):
            await self.redis.set(server.wanted_key(cid), "0", ex=86400)
            await self._record(cid, events=[("command", f"Home Assistant asked to charge: {why}", {})])
            ha.changed(self, cid)
            return
        await self.redis.set(server.wanted_key(cid), "1" if want == "ON" else "0", ex=86400)
        async with self.engine.connect() as conn:
            tid = await store.open_transaction(conn, cid)
        if want == "ON":
            answer = await command(self.engine, cid, "RemoteStartTransaction",
                                   protocol.command_payload("RemoteStartTransaction", {}, transaction_id=None))  # fmt: skip
        else:
            answer = (
                await command(self.engine, cid, "RemoteStopTransaction", {"transactionId": int(tid)})
                if tid is not None
                else {"enabled": await set_enabled(self.engine, cid, False)}
            )
        await self._record(cid, events=[("command", f"Home Assistant asked to {want.lower()}", {"answer": answer})])
        ha.changed(self, cid)

    async def _apply_after_connect(self, cid: str) -> None:
        await asyncio.sleep(8)
        with contextlib.suppress(Exception):
            async with self.engine.connect() as conn:
                mode = str((await store.settings(conn)).get("mode") or "auto")
            await apply_mode(self.engine, cid, mode, reason="on connecting")

    async def _record(
        self,
        cid: str,
        *,
        events: list[tuple[str, str, dict[str, Any]]] = (),  # type: ignore[assignment]
        meter: dict[str, Any] | None = None,
        **cols: Any,
    ) -> None:
        try:
            async with self.engine.begin() as conn:
                if meter is not None:
                    cols["meter"] = meter
                await store.charger(conn, cid, **cols)
                for kind, words, detail in events:
                    await store.event(conn, cid, kind, words, detail)
        except Exception:
            log.exception("ocpp-mqtt: could not record for %s", cid)
        if cols or meter:
            ha.changed(self, cid)


async def _last_energy(conn: Any, cid: str) -> float | None:
    row = (
        await conn.execute(
            text("SELECT (meter->>'energy_wh')::float FROM ocpp_charger WHERE id = :c"), {"c": cid}
        )
    ).scalar()
    return float(row) if row is not None else None


# --- commands: publish to ocpp2mqtt -------------------------------------------------------------------------------


# WA action -> ocpp2mqtt action name (snake_case) and how to shape its args.
async def publish_command(
    engine: Any, cid: str, action: str, args: Any, quiet: bool = False
) -> dict[str, Any]:
    """Publish one command to ocpp2mqtt's cmd topic. The charger's answer is asynchronous (logged from cmd_result),
    so this reports that the command was sent, not the charger's reply. `args` is a dict for OCPP commands, or a
    bare value for ocpp2mqtt's own locals such as charging_enabled."""
    conf, _ = await load(engine)
    if not conf.active:
        return {"ok": False, "error": "no MQTT broker configured (Settings -> Home Assistant)"}
    async with engine.connect() as conn:
        base = str((await store.settings(conn)).get("mqtt_base") or "wa/ocpp").strip("/")
    body = json.dumps({"action": action, "args": args})
    try:
        async with client(conf, timeout=10) as c:
            await c.publish(f"{base}/{cid}/cmd", body, qos=1)
    except Exception as exc:  # noqa: BLE001 - reported back to the caller
        log.warning("ocpp: publishing a command to MQTT failed: %s", exc)
        return {"ok": False, "error": f"MQTT publish failed: {exc}"}
    if not quiet:
        with contextlib.suppress(Exception):
            async with engine.begin() as conn:
                await store.event(
                    conn, cid, "command", f"Sent {action} via ocpp2mqtt", {"args": args}
                )
    return {"ok": True, "answer": None, "sent": {"action": action, "args": args}, "error": None}


async def set_enabled(engine: Any, cid: str, on: bool) -> dict[str, Any]:
    """Flip ocpp2mqtt's own `charging_enabled` gate. It authorizes a StartTransaction only while this is ON (and the
    id tag is allowed), so a RemoteStart with it OFF is answered Blocked and the charger stops. It is an ocpp2mqtt
    local (it does not reach the charger)."""
    return await publish_command(engine, cid, "charging_enabled", "ON" if on else "OFF")


async def apply_mode(engine: Any, cid: str, mode: str, reason: str = "") -> dict[str, Any]:
    """Off blocks charging (stopping a session first); On allows it and starts a charge; Auto blocks it until the
    planner decides to charge. The lever is ocpp2mqtt's `charging_enabled` plus RemoteStart/Stop — not
    ChangeAvailability, which this charger ignores. The charger does not free-vend, so "allowed but not started" never
    charges on its own."""
    done: dict[str, Any] = {}
    if mode == "on":
        done["start"] = await command(engine, cid, "RemoteStartTransaction",
                                      protocol.command_payload("RemoteStartTransaction", {}, transaction_id=None))  # fmt: skip
    else:  # off and auto both block; off also stops anything running (command() turns the gate off after a stop)
        async with engine.connect() as conn:
            tid = await store.open_transaction(conn, cid)
        if mode == "off" and tid is not None:
            done["stop"] = await command(
                engine, cid, "RemoteStopTransaction", {"transactionId": int(tid)}
            )
        else:
            done["enabled"] = await set_enabled(engine, cid, False)
    with contextlib.suppress(Exception):
        async with engine.begin() as conn:
            await store.event(conn, cid, "mode", f"Set to {mode.capitalize()}" + (f" ({reason})" if reason else ""),
                              {"done": done})  # fmt: skip
    if reason == "from Home Assistant":
        await actions.did(engine, "ocpp", f"Set the charger to {mode.capitalize()}", who="Home Assistant")
    return done


async def command(engine: Any, cid: str, action: str, args: dict[str, Any]) -> dict[str, Any]:
    """Translate a World Assistant OCPP command into ocpp2mqtt's snake_case command and publish it. A RemoteStart is
    preceded by enabling the gate (or ocpp2mqtt answers the resulting StartTransaction Blocked); a RemoteStop is
    followed by disabling it, so the charger cannot be re-authorized until World Assistant asks again."""
    name = _ACTIONS.get(action)
    if name is None:
        return {"ok": False, "error": f"{action} is not available over ocpp2mqtt"}
    if name == "remote_start_transaction":
        await set_enabled(engine, cid, True)
    if name == "remote_stop_transaction":
        args = {**args, "transactionId": await charger_transaction(engine, cid)}
    out = await publish_command(engine, cid, name, _shape(action, args))
    if name == "remote_stop_transaction":
        await set_enabled(engine, cid, False)
    return out


async def charger_transaction(engine: Any, cid: str) -> int:
    """The number the charger knows its charge by. ocpp2mqtt gives every StartTransaction its own running number
    (starting at 1, then whatever the charger last reported in MeterValues), not World Assistant's session number, and
    the charger refuses a RemoteStopTransaction for any other number."""
    async with engine.connect() as conn:
        v = (await conn.execute(text("SELECT (meter->>'charger_tx')::int FROM ocpp_charger WHERE id = :c"),
                                {"c": cid})).scalar()  # fmt: skip
    return int(v) if v is not None else 1


_ACTIONS = {"RemoteStartTransaction": "remote_start_transaction", "RemoteStopTransaction": "remote_stop_transaction",
            "ChangeAvailability": "change_availability", "SetChargingProfile": "set_charging_profile",
            "ClearChargingProfile": "clear_charging_profile", "TriggerMessage": "trigger_message",
            "GetConfiguration": "get_configuration", "ChangeConfiguration": "change_configuration",
            "Reset": "reset", "UnlockConnector": "unlock_connector", "ClearCache": "clear_cache"}  # fmt: skip


def _shape(action: str, payload: dict[str, Any]) -> dict[str, Any]:
    """OCPP camelCase payload -> ocpp2mqtt snake_case args (the ocpp library's keyword names)."""
    m = {"connectorId": "connector_id", "idTag": "id_tag", "transactionId": "transaction_id",
         "requestedMessage": "requested_message", "csChargingProfiles": "cs_charging_profiles"}  # fmt: skip
    return {m.get(k, k): v for k, v in payload.items()}


BRIDGE = Bridge()


async def startup(app: Any) -> None:
    await BRIDGE.start(app)


async def shutdown() -> None:
    await BRIDGE.stop()
