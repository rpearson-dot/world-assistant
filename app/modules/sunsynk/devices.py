"""The inverter and its battery as devices (`device.describe`; module SDK 8): both are read, neither is controlled through
here (the charge windows stay shadow-first on the inverter's own page)."""

from __future__ import annotations

from typing import Any

from app.devices import Device
from app.modules.sunsynk.api import serials_from_key


async def describe(engine: Any) -> list[Device]:
    out: list[Device] = []
    for sn in serials_from_key():
        out += [
            Device(f"world_assistant_sunsynk_{sn}", f"Inverter {sn}", "inverter", ("read_power", "read_energy")),
            Device(f"world_assistant_sunsynk_{sn}_battery", f"Battery {sn}", "battery", ("read_power", "read_battery_level")),
        ]
    return out
