"""The assistant's tool for this module, served over MCP (/mcp) and to Siri (/v1/ask)."""

from __future__ import annotations

from typing import Any

from fastapi import Request

from app.assistant_base import Tool, _props


async def ecodan_status(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.ecodan.api import latest

    async with request.app.state.engine.connect() as conn:
        cur = await latest(conn)
    if not cur:
        return {
            "text": "There's no heat-pump reading yet — the MELCloud login may still need setting up on the Modules page.",
            "data": {"units": []},
        }
    bits = []
    for u in cur:
        part = u["name"]
        if u.get("tank_c") is not None:
            part += f": tank {u['tank_c']:.0f}°C"
        if u.get("tank_target_c") is not None:
            part += f" (target {u['tank_target_c']:.0f}°C)"
        if u.get("forced_hot_water"):
            part += ", heating water now"
        dt = u.get("detail") or {}
        if dt.get("status") and not u.get("forced_hot_water"):
            part += f", {dt['status'].lower()}"
        for z in dt.get("zones") or []:
            if z.get("room_c") is not None:
                part += f"; {z['name']} {z['room_c']:.1f}°C" + (
                    f" (set {z['set_c']:.1f}°C)" if z.get("set_c") is not None else ""
                )
        if dt.get("HasError"):
            part += f"; FAULT {dt.get('ErrorMessage') or dt.get('ErrorCode') or ''}".rstrip()
        bits.append(part)
    return {"text": "; ".join(bits) + ".", "data": {"units": cur}}


TOOLS: list[Tool] = [
    Tool(
        "ecodan_status",
        "What the Ecodan heat pump shows: hot-water tank temperature and target, what it is doing now, each heating zone's room temperature and set point, and any fault.",
        {"type": "object", "properties": _props()},
        ecodan_status,
        title="Heat pump",
        summary="The Ecodan heat pump's hot-water tank temperature and target, and whether it's heating water.",
        phrases=("what's the heat pump doing", "hot water tank temperature"),
        kind="query",
    ),
]
