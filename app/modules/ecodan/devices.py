"""The heat pump as devices (`device.describe`; module SDK 8). One outdoor unit is a heat *source* that serves two things: the
space heating (the radiator circuit) and the hot-water store. It carries the meter; the two it serves carry what can be set.
Nothing is controlled through `device.control` yet: hot water stays behind its shadow-first decisions (ecodan/control.py)."""

from __future__ import annotations

from typing import Any

from app.devices import Device

PREFIX = "world_assistant_ecodan_"


async def describe(engine: Any) -> list[Device]:
    from app.modules.ecodan.api import latest

    async with engine.connect() as conn:
        cur = await latest(conn)
    out: list[Device] = []
    for r in cur:
        pump, space, water = (f"{PREFIX}{r['device']}{s}" for s in ("", "_space", "_water"))
        name = r.get("name") or r["device"]
        out += [
            Device(pump, name, "heat_pump", ("read_temperature", "read_power", "read_energy"), serves=(space, water)),
            Device(space, f"{name} space heating", "thermostat", ("read_temperature",)),
            Device(water, f"{name} hot water", "water_heater", ("read_temperature",)),
        ]
    return out
