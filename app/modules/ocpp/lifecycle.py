"""The charger's two backends. The built-in OCPP WebSocket server (server.py) runs in the api, because the charger
connects to the api's own port. The ocpp2mqtt MQTT bridge (bridge.py) is a listener and runs in the listeners process
(app/listeners.py). The `backend` setting (Charger page) decides which one the charger uses and which one World
Assistant drives, switchable live. Each idles cheaply when it is not the chosen backend."""

from __future__ import annotations

from typing import Any

from app.modules.ocpp import bridge, server


async def startup(app: Any) -> None:
    await server.startup(app)


async def shutdown() -> None:
    await server.shutdown()


async def listen(app: Any) -> None:
    await bridge.startup(app)


async def unlisten() -> None:
    await bridge.shutdown()
