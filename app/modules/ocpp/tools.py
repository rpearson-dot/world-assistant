"""The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

Declared on the module (provides "assistant.tools"); app/assistant.py gathers them."""

from __future__ import annotations

from typing import Any

from fastapi import Request

from app.assistant_base import Tool, _props, _wrap


async def charger(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.ocpp.api import overview

    d = await _wrap(overview(request))
    if not d["chargers"]:
        return {"text": "No charger has connected to World Assistant yet.", "data": d}
    parts = []
    for c in d["chargers"]:
        s = c.get("session")
        st = c.get("state") or {}
        line = f"The charger {c['id']}: {st.get('word') or c.get('status') or 'unknown'}" + (
            f" ({st['why']})" if st.get("why") else ""
        )
        if c.get("error_code") and c["error_code"] != "NoError" and st.get("word") != "Fault":
            line += f", reporting {c['error_code']}"
        w = c["week"]
        line += f". This week: {w['boots']} restarts, {w['drops']} drops, {w['faults']} faults."
        if s and not s.get("stopped_at"):
            line += " A session is in progress."
        parts.append(line)
    return {"text": " ".join(parts), "data": d}


TOOLS: list[Tool] = [
    Tool(
        "charger",
        "The car charger: whether it is connected and charging, its power, and how often it has restarted, "
        "dropped off or reported a fault this week (World Assistant's own OCPP server).",
        {"type": "object", "properties": _props()},
        charger,
        title="Car charger",
        summary="Whether the car charger is connected and charging, its power, and recent restarts, drops and faults.",
        phrases=("is the car charging", "what's the charger doing"),
        kind="query",
    ),
]
