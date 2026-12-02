"""The thermostat as a device (`device.describe`, `device.control`; module SDK 8): a room temperature, a heat target and a
mode. Eco and the rest stay on its own page."""

from __future__ import annotations

from typing import Any

from app.devices import Device, Range
from app.modules.nest import sdm

PREFIX = "world_assistant_nest_"
MODES = tuple(m.title() if m != "HEATCOOL" else "Heat/Cool" for m in sdm.MODES)
_TO_GOOGLE = dict(zip(MODES, sdm.MODES, strict=True))


async def describe(engine: Any) -> list[Device]:
    from app.modules.nest.api import latest

    async with engine.connect() as conn:
        cur = await latest(conn)
    return [
        Device(
            identifier=PREFIX + r["device"], name=r["name"], kind="thermostat",
            capabilities=("read_temperature", "set_target", "set_mode"),
            ranges={"set_target": Range("°C", sdm.HEAT_MIN, sdm.HEAT_MAX, 0.5)}, modes=MODES,
        )
        for r in cur
    ]  # fmt: skip


async def control(engine: Any, identifier: str, capability: str, value: Any, who: str) -> dict[str, Any]:
    from app.modules.nest.api import apply

    device = identifier.removeprefix(PREFIX)
    if capability == "set_target":
        return await apply(engine, device, "heat", value, source=who)
    return await apply(engine, device, "mode", _TO_GOOGLE[value], source=who)
