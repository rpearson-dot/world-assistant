"""The Nest in Home Assistant, over MQTT, as a climate entity (climate.wa_nest_<device>): the mode (heat, off, and
cool or heat/cool when the thermostat has them), the heat target, an "eco" preset, whether it is heating, and the room
temperature and humidity. It sits on the same Home Assistant device as the sensors. Home Assistant's changes come back
through the api (startup: one listener at a time, by a Redis lease) and go to the thermostat like a change from the page."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid
from typing import Any

from app.config import get_settings
from app.mqtt_config import client, load

log = logging.getLogger("wa.nest")
LEASE = "wa:nest:listener"
HA_MODE = {"HEAT": "heat", "COOL": "cool", "HEATCOOL": "heat_cool", "OFF": "off"}
FROM_HA = {v: k for k, v in HA_MODE.items()}


def _t(dev: str, what: str) -> str:
    return f"{get_settings().mqtt_topic_prefix}/nest/{dev}/{what}"


def hvac_mode(r: dict[str, Any]) -> str:
    """What Home Assistant shows as the mode. Eco shows as the heat mode with the eco preset."""
    m = HA_MODE.get((r.get("mode") or "OFF").upper(), "off")
    return m


def hvac_action(r: dict[str, Any]) -> str:
    if (r.get("mode") or "").upper() == "OFF":
        return "off"
    return {"HEATING": "heating", "COOLING": "cooling"}.get(r.get("hvac") or "", "idle")


def preset(r: dict[str, Any]) -> str:
    return "eco" if (r.get("eco") or "OFF") not in ("OFF", "") else "none"


def climate_messages(r: dict[str, Any], caps: dict[str, Any]) -> list[tuple[str, str, bool]]:
    """Discovery and state for one thermostat. Pure apart from the topic prefix."""
    s = get_settings()
    dev = r["device"]
    uid = f"wa_nest_{dev}"
    modes = [HA_MODE[m] for m in (caps.get("modes") or ["HEAT", "OFF"]) if m in HA_MODE]
    cfg: dict[str, Any] = {
        "name": None, "unique_id": f"{uid}_climate", "default_entity_id": f"climate.{uid}".lower(),
        "device": {"identifiers": [f"world_assistant_nest_{dev}"], "name": r["name"], "manufacturer": "Nest (via World Assistant)"},
        "modes": modes, "temperature_unit": "C", "precision": 0.1, "temp_step": 0.5,
        "min_temp": caps.get("heat_min_c", 9), "max_temp": caps.get("heat_max_c", 32),
        "mode_state_topic": _t(dev, "climate"), "mode_state_template": "{{ value_json.mode }}", "mode_command_topic": _t(dev, "set/mode"),
        "temperature_state_topic": _t(dev, "climate"), "temperature_state_template": "{{ value_json.target }}",
        "temperature_command_topic": _t(dev, "set/heat"),
        "current_temperature_topic": _t(dev, "climate"), "current_temperature_template": "{{ value_json.current }}",
        "current_humidity_topic": _t(dev, "climate"), "current_humidity_template": "{{ value_json.humidity }}",
        "action_topic": _t(dev, "climate"), "action_template": "{{ value_json.action }}",
        "availability_topic": _t(dev, "online"),
    }  # fmt: skip
    if caps.get("eco", True):
        cfg.update({"preset_modes": ["eco"], "preset_mode_state_topic": _t(dev, "climate"),
                    "preset_mode_value_template": "{{ value_json.preset }}", "preset_mode_command_topic": _t(dev, "set/preset")})  # fmt: skip
    state = {"mode": hvac_mode(r), "action": hvac_action(r), "preset": preset(r), "current": r.get("ambient_c"),
             "humidity": r.get("humidity"), "target": None if preset(r) == "eco" else r.get("setpoint_c")}  # fmt: skip
    return [
        (f"{s.mqtt_discovery_prefix}/climate/{uid}/config", json.dumps(cfg), True),
        (_t(dev, "online"), "online" if r.get("online", True) else "offline", True),
        (_t(dev, "climate"), json.dumps(state), True),
    ]


def command(what: str, value: str) -> tuple[str, Any]:
    """A Home Assistant command as (action, value) for the thermostat: set/mode heat|off|cool|heat_cool,
    set/heat 21.5, set/preset eco|none."""
    v = value.strip().lower()
    if what == "mode":
        if v not in FROM_HA:
            raise ValueError(f"unknown mode {value}")
        return "mode", FROM_HA[v]
    if what == "heat":
        return "heat", float(v)
    if what == "preset":
        return "eco", v == "eco"
    raise ValueError(f"unknown command {what}")


class Listener:
    def __init__(self) -> None:
        self.task: asyncio.Task[Any] | None = None
        self.me = uuid.uuid4().hex[:8]

    async def start(self, app: Any) -> None:
        self.task = asyncio.create_task(
            self._run(app.state.engine, app.state.redis), name="nest-ha"
        )

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()

    async def _run(self, engine: Any, redis: Any) -> None:
        from app.modules.nest.api import apply

        while True:
            try:
                ok = await redis.get(LEASE) == self.me or await redis.set(
                    LEASE, self.me, ex=90, nx=True
                )
                conf, _ = await load(engine)
                if not ok or not conf.active:
                    await asyncio.sleep(45)
                    continue
                async with client(conf, timeout=15) as c:
                    await c.subscribe(f"{get_settings().mqtt_topic_prefix}/nest/+/set/+", qos=1)
                    renew = asyncio.create_task(self._renew(redis))
                    try:
                        async for msg in c.messages:
                            parts = str(msg.topic).split("/")
                            dev, what = parts[-3], parts[-1]
                            body = (msg.payload.decode(errors="replace") if isinstance(msg.payload, (bytes, bytearray))
                                    else str(msg.payload))  # fmt: skip
                            try:
                                action, value = command(what, body)
                                await apply(engine, dev, action, value, "Home Assistant")
                            except Exception as exc:  # noqa: BLE001 - a refused change is logged, the listener goes on
                                log.warning(
                                    "nest: Home Assistant's %s %s for %s not done: %s",
                                    what,
                                    body,
                                    dev,
                                    exc,
                                )
                    finally:
                        renew.cancel()
            except asyncio.CancelledError:
                raise
            except Exception:
                log.info("nest: listener reconnecting", exc_info=True)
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


async def entities(engine: Any) -> list[dict[str, str]]:
    """The climate entity each thermostat should have in Home Assistant (`ha.entities`)."""
    from app.modules.nest.api import latest

    async with engine.connect() as conn:
        cur = await latest(conn)
    return [
        {
            "entity_id": f"climate.wa_nest_{r['device']}".lower(),
            "unique_id": f"wa_nest_{r['device']}_climate",
            "group": "Thermostat",
            "note": "",
        }
        for r in cur
    ]


async def resend(engine: Any) -> None:
    """Send the thermostat to Home Assistant now, from the latest reading (`ha.resend`)."""
    from app.modules.nest.api import ha_publish, latest

    async with engine.connect() as conn:
        cur = await latest(conn)
    await ha_publish(engine, cur)


async def devices(engine: Any) -> list[dict[str, str]]:
    """The thermostat's Home Assistant device, to be put in the room its name matches (`ha.devices`)."""
    from app.modules.nest.api import latest

    async with engine.connect() as conn:
        cur = await latest(conn)
    return [{"identifier": f"world_assistant_nest_{r['device']}", "name": r["name"]} for r in cur]
