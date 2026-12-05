"""Send messages to MQTT (Home Assistant discovery and states, built in app/ha.py), with a back-off when the broker is down."""

from __future__ import annotations

import logging
import ssl
import time

import aiomqtt

from app.mqtt_config import MqttConf, client, explain, from_env

log = logging.getLogger("wa.mqtt")

Message = tuple[str, str, bool]  # topic, payload, retain

_BACKOFF_S = 300
_down_until = 0.0
last_error = ""  # why the last publish failed, for the status page ("" after a success)
_last_conf: MqttConf | None = None


async def publish(messages: list[Message], conf: MqttConf | None = None) -> bool:
    """Send messages over one connection. Never raises: MQTT trouble must not stop polling.

    `conf` is the broker from Settings (app/mqtt_config.py); without it, the one in .env.
    """
    global _down_until, last_error, _last_conf
    conf = conf or from_env()
    if conf != _last_conf:  # new settings: try them now rather than after the back-off
        _down_until, _last_conf = 0.0, conf
    if not conf.host:
        last_error = "no broker set (Settings > MQTT, or WA_MQTT_HOST)"
        return False
    if not messages or time.monotonic() < _down_until:
        return False
    try:
        async with client(conf) as c:
            for topic, payload, retain in messages:
                await c.publish(topic, payload, qos=1, retain=retain)
    except (aiomqtt.MqttError, OSError, ssl.SSLError) as exc:
        _down_until = time.monotonic() + _BACKOFF_S
        last_error = explain(exc, conf)
        log.warning("MQTT publish failed (%s); retrying in %d s", type(exc).__name__, _BACKOFF_S)
        return False
    last_error = ""
    return True
