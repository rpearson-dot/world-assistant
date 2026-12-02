"""The air conditioning units as devices (`device.describe`, `device.control`; module SDK 8): each can be switched, set to a
mode and a target temperature, read for its room temperature and power, and is noisy (quiet hours apply)."""

from __future__ import annotations

from typing import Any

from app.devices import Device, Range
from app.modules.airstage import unit

MODES = tuple(unit.MODE_CODES)  # auto, cool, dry, fan_only, heat
PREFIX = "world_assistant_aircon_"


async def describe(engine: Any) -> list[Device]:
    from app.modules.airstage import api

    async with engine.connect() as conn:
        us = await api.units(conn)
    return [
        Device(
            identifier=PREFIX + u["id"], name=u["name"], kind="air_conditioner",
            capabilities=("read_temperature", "read_power", "switch", "set_target", "set_mode"),
            ranges={"set_target": Range("°C", 16.0, 30.0, 0.5)}, modes=MODES, warnings=("noisy",),
        )
        for u in us
    ]  # fmt: skip


async def control(engine: Any, identifier: str, capability: str, value: Any, who: str) -> dict[str, Any]:
    from app.modules.airstage import api

    want = {"switch": {"power": value}, "set_target": {"target_c": value}, "set_mode": {"mode": value}}[capability]
    return await api.change(engine, identifier.removeprefix(PREFIX), want, who=who)
