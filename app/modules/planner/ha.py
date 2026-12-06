"""The car's charging in Home Assistant, over MQTT, as one device ("Car charging"): World Assistant's decision and
why, the car's battery, and the settings that steer the decision, which Home Assistant can change:

    sensor.wa_car_charging_decision   charge, wait, full, unplugged or off; why, when and whether WA acts, as attributes
    sensor.wa_car_battery             the car's charge, %
    number.wa_car_charge_target       charge to this %, kept on the car (Vehicles page)
    switch.wa_car_boost               Boost to 100% for a long drive; clears itself once the car is full
    number.wa_car_low_level           below this %, charge whatever the price ...
    switch.wa_car_charge_when_low     ... when this is on

Home Assistant only steers: World Assistant's planner still decides when to charge. The charger's own Off/On/Auto
select (select.wa_ocpp_mode) is on the charger's device. Published after every planner tick and every change; Home
Assistant's changes come back through the listeners process (one listener at a time, by a Redis lease).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid
from typing import Any

from sqlalchemy import text

from app.config import get_settings
from app.mqtt_config import client, load

log = logging.getLogger("wa.planner.ha")
LEASE = "wa:planner:ha:listener"
DEVICE = {"identifiers": ["world_assistant_car_charging"], "name": "Car charging", "manufacturer": "World Assistant"}
DEFAULT_TARGET = 80
DEFAULT_LOW = 20


def _t(what: str) -> str:
    return f"{get_settings().mqtt_topic_prefix}/car_charging/{what}"


def messages(state: dict[str, Any]) -> list[tuple[str, str, bool]]:
    """Discovery and state for the device. Pure apart from the topic prefixes."""
    s = get_settings()
    st, avail = _t("state"), {"availability_topic": _t("online")}

    def cfg(kind: str, key: str, name: str, **extra: Any) -> tuple[str, str, bool]:
        uid = f"wa_car_{key}"
        body = {"name": name, "unique_id": uid, "default_entity_id": f"{kind}.{uid}", "device": DEVICE,
                "state_topic": st, **avail, **extra}  # fmt: skip
        return f"{s.mqtt_discovery_prefix}/{kind}/{uid}/config", json.dumps(body), True

    out = [
        cfg("sensor", "charging_decision", "Charging decision", value_template="{{ value_json.plan }}",
            json_attributes_topic=st, json_attributes_template="{{ value_json.about | tojson }}", icon="mdi:ev-station"),
        cfg("sensor", "battery", "Battery", value_template="{{ value_json.soc }}", unit_of_measurement="%",
            device_class="battery", state_class="measurement"),
        cfg("number", "charge_target", "Charge target", value_template="{{ value_json.target }}",
            command_topic=_t("set/target"), min=50, max=100, step=5, unit_of_measurement="%", mode="slider",
            icon="mdi:battery-charging-80"),
        cfg("switch", "boost", "Boost to 100%", value_template="{{ 'ON' if value_json.boost else 'OFF' }}",
            command_topic=_t("set/boost"), icon="mdi:battery-charging-100"),
        cfg("number", "low_level", "Low level", value_template="{{ value_json.low }}", command_topic=_t("set/low"),
            min=0, max=80, step=5, unit_of_measurement="%", mode="slider", icon="mdi:battery-low"),
        cfg("switch", "charge_when_low", "Charge when low", value_template="{{ 'ON' if value_json.low_on else 'OFF' }}",
            command_topic=_t("set/low_on"), icon="mdi:battery-alert-variant-outline"),
    ]  # fmt: skip
    return [*out, (_t("online"), "online", True), (st, json.dumps(state, default=str), True)]


def command(what: str, value: str) -> tuple[str, Any]:
    """A Home Assistant change as (setting, value): set/target 85, set/boost ON, set/low 25, set/low_on OFF."""
    v = value.strip()
    if what in ("target", "low"):
        n = round(float(v))
        lo, hi = (50, 100) if what == "target" else (0, 80)
        if not lo <= n <= hi:
            raise ValueError(f"{what} {n} is outside {lo} to {hi}")
        return what, n
    if what in ("boost", "low_on"):
        if v.upper() not in ("ON", "OFF"):
            raise ValueError(f"{what} is ON or OFF, not {value}")
        return what, v.upper() == "ON"
    raise ValueError(f"unknown setting {what}")


async def state(engine: Any) -> dict[str, Any]:
    """The device's state now: the latest decision, the car's battery from it, and the settings."""
    from app.modules.planner import api

    async with engine.connect() as conn:
        st = await api.settings(conn)
        ev = await api._ev_charge(conn)
        row = (await conn.execute(text(
            "SELECT at, plan, why, acted, inputs FROM planner_decision ORDER BY at DESC LIMIT 1"))).mappings().first()  # fmt: skip
    inputs = (row or {}).get("inputs") or {}
    if isinstance(inputs, str):
        inputs = json.loads(inputs)
    soc = inputs.get("soc")
    return {
        "plan": (row or {}).get("plan"),
        "soc": round(float(soc)) if soc is not None else None,
        "target": int((ev or {}).get("target_soc") or DEFAULT_TARGET),
        "boost": bool((ev or {}).get("charge_boost")),
        "low": int(st["low_soc"]) if st.get("low_soc") is not None else DEFAULT_LOW,
        "low_on": bool(st.get("low_on")),
        "about": {"why": (row or {}).get("why"), "at": (row or {}).get("at"), "acting": bool(st.get("act")),
                  "acted": (row or {}).get("acted"), "vehicle": (ev or {}).get("id")},
    }  # fmt: skip


async def publish(engine: Any) -> bool:
    """Send the device to Home Assistant (no broker set up: nothing to do)."""
    from app.mqtt import publish as send

    conf, _ = await load(engine)
    if not conf.active:
        return False
    return await send(messages(await state(engine)), conf)


async def apply(engine: Any, setting: str, value: Any) -> str:
    """Make Home Assistant's change: the target and boost on the car, the low level and switch in the planner's
    settings. Returns what was done, in words."""
    from app.modules.planner import api

    if setting in ("target", "boost"):
        from app.modules.vehicles import vehicles as vehstore

        async with engine.begin() as conn:
            ev = await vehstore.ev_charge(conn)
            if not ev:
                raise LookupError("no electric car is saved on the Vehicles page")
            if setting == "target":
                await vehstore.set_target(conn, ev["id"], int(value))
            else:
                await vehstore.set_charge_boost(conn, ev["id"], bool(value))
        words = f"charge target {value}%" if setting == "target" else f"boost to 100% {'on' if value else 'off'}"
    else:
        key = "low_soc" if setting == "low" else "low_on"
        async with engine.begin() as conn:
            await api.save_settings(conn, {**await api.settings(conn), key: value})
        words = f"low level {value}%" if setting == "low" else f"charge when low {'on' if value else 'off'}"
    log.info("Home Assistant set the car's %s", words)
    with contextlib.suppress(Exception):
        await publish(engine)
    return words


class Listener:
    def __init__(self) -> None:
        self.task: asyncio.Task[Any] | None = None
        self.me = uuid.uuid4().hex[:8]

    async def start(self, app: Any) -> None:
        self.task = asyncio.create_task(self._run(app.state.engine, app.state.redis), name="car-charging-ha")

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()

    async def _run(self, engine: Any, redis: Any) -> None:
        while True:
            try:
                ok = await redis.get(LEASE) == self.me or await redis.set(LEASE, self.me, ex=90, nx=True)
                conf, _ = await load(engine)
                if not ok or not conf.active:
                    await asyncio.sleep(45)
                    continue
                async with client(conf, timeout=15) as c:
                    await c.subscribe(_t("set/+"), qos=1)
                    renew = asyncio.create_task(self._renew(redis))
                    try:
                        async for msg in c.messages:
                            what = str(msg.topic).rsplit("/", 1)[-1]
                            body = (msg.payload.decode(errors="replace") if isinstance(msg.payload, (bytes, bytearray))
                                    else str(msg.payload))  # fmt: skip
                            try:
                                await apply(engine, *command(what, body))
                            except Exception as exc:  # noqa: BLE001 - a refused change is logged, the listener goes on
                                log.warning("Home Assistant's car %s %s not done: %s", what, body, exc)
                    finally:
                        renew.cancel()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.info("car charging: listener reconnecting", exc_info=True)
                await asyncio.sleep(30)

    async def _renew(self, redis: Any) -> None:
        while True:
            await asyncio.sleep(30)
            with contextlib.suppress(Exception):
                await redis.set(LEASE, self.me, ex=90)


LISTENER = Listener()


async def startup(app: Any) -> None:
    await LISTENER.start(app)


async def shutdown() -> None:
    await LISTENER.stop()
