"""The assistant's Recipes tool: scanned recipes still to be read, checked or sent. It only reads."""

from __future__ import annotations

from typing import Any

from fastapi import Request
from sqlalchemy import text

from app.assistant_base import Tool

SAY = {"queued": "waiting to be read", "reading": "being read", "draft": "ready to check", "failed": "could not be read"}


async def recipes_to_check_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        rows = [dict(r) for r in (await conn.execute(text(
            "SELECT id, state, recipe->>'title' AS title, error FROM recipe_draft WHERE state <> 'sent' ORDER BY id DESC LIMIT 50"))).mappings()]  # fmt: skip
    if not rows:
        return {"text": "No scanned recipes are waiting.", "data": {"recipes": []}}
    lines = [f"{r['title'] or 'A scan'}: {SAY.get(r['state'], r['state'])}" + (f" ({r['error']})" if r["state"] == "failed" and r["error"] else "") for r in rows]
    return {"text": f"{len(rows)} scanned recipe{'s' if len(rows) != 1 else ''} not yet in KitchenOwl. " + "; ".join(lines[:12]) + ".", "data": {"recipes": rows}}


TOOLS: list[Tool] = [
    Tool("recipes_to_check",
         "Scanned recipes that are not in KitchenOwl yet: waiting to be read, being read, ready to check, or could not be read and why. Checking and sending "
         "happen on the Recipes page.",
         {"type": "object", "properties": {}}, recipes_to_check_tool,
         title="Recipes waiting to be checked", summary="Scanned recipes still being read, ready to check, or not read",
         phrases=("is my recipe ready", "any recipes to check", "has the recipe I scanned been read")),
]  # fmt: skip
