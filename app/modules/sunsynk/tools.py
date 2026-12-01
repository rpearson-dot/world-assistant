"""The assistant's tool for this module, served over MCP (/mcp) and to Siri (/v1/ask)."""

from __future__ import annotations

from typing import Any

from fastapi import Request

from app.assistant_base import Tool, _props


async def solar_battery(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.sunsynk.api import latest, say

    async with request.app.state.engine.connect() as conn:
        cur = await latest(conn)
    if not cur:
        return {
            "text": "There's no inverter reading yet: the Sunsynk login and serial number may still need setting up (Modules page, then Energy → Inverter).",
            "data": {"units": []},
        }
    return {"text": "; ".join(say(r) for r in cur) + ".", "data": {"units": cur}}


TOOLS: list[Tool] = [
    Tool(
        "solar_battery",
        "How much solar the house is making now, how much it is using, whether it is importing or exporting, and the "
        "house battery's charge and whether it is charging or discharging.",
        {"type": "object", "properties": _props()},
        solar_battery,
        title="Solar and battery",
        summary="Solar, house use, grid and battery now.",
        phrases=("how much solar are we making", "is the battery charging"),
        kind="query",
    ),
]
