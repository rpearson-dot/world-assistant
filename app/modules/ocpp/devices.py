"""The charger as a device (`device.describe`; module SDK 8): its power and energy. Starting, stopping and the charge
current stay with its own page and the planner for now, so no control is declared."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from app.devices import Device


async def describe(engine: Any) -> list[Device]:
    async with engine.connect() as conn:
        ids = [r[0] for r in (await conn.execute(text("SELECT id FROM ocpp_charger ORDER BY id"))).all()]
    return [Device(f"world_assistant_ocpp_{c}", f"Charger {c}", "ev_charger", ("read_power", "read_energy")) for c in ids]
