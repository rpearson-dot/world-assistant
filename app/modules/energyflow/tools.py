"""The assistant's tool for this module, served over MCP (/mcp) and to Siri (/v1/ask)."""

from __future__ import annotations

from typing import Any

from fastapi import Request

from app.assistant_base import Tool, _props


async def energy_flow_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.energyflow.api import energy_flow

    days = int(args.get("days") or 7)
    r = await energy_flow(request, max(1, min(days, 90)))
    if not r["set_up"]:
        return {
            "text": "The energy flow is not set up yet: choose the Home Assistant statistics on Energy → Energy flow.",
            "data": r,
        }
    return {"text": r["text"], "data": r}


TOOLS: list[Tool] = [
    Tool(
        "energy_flow",
        "Where the house's energy came from (solar, battery, grid) and where it went (house, car, heat pump, "
        "battery, export) over the last few days.",
        {"type": "object", "properties": _props(days=("integer", "days to look back, default 7"))},
        energy_flow_tool,
        title="Energy flow",
        summary="Where the house's energy came from and where it went.",
        phrases=("where did our energy go", "how much solar did we use"),
        kind="query",
    ),
]
