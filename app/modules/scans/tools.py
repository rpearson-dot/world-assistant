"""Scanned post's assistant tool, served with the rest over MCP (/mcp) and to Siri (/v1/ask): is World Assistant on the
printer's panel, and are any pages waiting to be put together. It says nothing about what the letters say (that is
inbox_to_review, when the inbox is shared with the assistant)."""

from __future__ import annotations

from typing import Any

from fastapi import Request

from app.assistant_base import Tool


async def scanner_status_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.scans import letters

    s = letters.status()
    if not s.get("installed"):
        return {"text": "The scanner is not set up: run scripts/setup.sh on the server and answer yes to the scanner.", "data": s}
    if s.get("subscribed"):
        text = f'World Assistant is on the printer\'s panel as "{s.get("name") or "World Assistant"}" (Scan, then Computer (WSD)).'
    else:
        text = "World Assistant is not on the printer's panel" + (f": {s['error']}" if s.get("error") else "") + ". Is the printer on?"
    if s.get("waiting_pages"):
        n = s["waiting_pages"]
        text += f" {n} page{'s' if n != 1 else ''} waiting to be put together into a letter."
    if s.get("last_scan"):
        text += f" Last scan {s['last_scan'][:16].replace('T', ' ')} UTC."
    return {"text": text, "data": s}


TOOLS: list[Tool] = [
    Tool(
        "scanner_status",
        "Whether World Assistant is on the printer's panel as a place to scan post to (Scan, then Computer (WSD)), any "
        "pages waiting to be put together into a letter, and when the last page was scanned.",
        {"type": "object", "properties": {}},
        scanner_status_tool,
        title="Is the scanner ready",
        summary="Whether post can be scanned to World Assistant, and pages waiting",
        phrases=("is the scanner working", "can I scan the post", "are any scans waiting"),
        kind="query",
    ),
]
