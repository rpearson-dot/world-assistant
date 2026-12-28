"""The assistant's tool for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask)."""

from __future__ import annotations

from typing import Any

from fastapi import Request
from sqlalchemy import text

from app.assistant_base import Tool, _props


async def property_documents(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    """Each property's latest documents (subject and date), newest first."""
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT p.name, p.home, coalesce(m.orig_subject, m.subject) AS subject, m.collected_at FROM property p "
            "LEFT JOIN LATERAL (SELECT m.* FROM property_doc d JOIN inbox_message m ON m.id = d.message_id WHERE d.property_id = p.id "
            "AND m.status NOT IN ('quarantined', 'removed') ORDER BY m.collected_at DESC LIMIT 3) m ON true ORDER BY p.home DESC, p.name, m.collected_at DESC"))).mappings().all()  # fmt: skip
    if not rows:
        return {"text": "No properties yet: add one on the Properties page.", "data": None}
    by: dict[str, list[str]] = {}
    for r in rows:
        by.setdefault(r["name"] + (" (this house)" if r["home"] else ""), [])
        if r["subject"]:
            by[r["name"] + (" (this house)" if r["home"] else "")].append(f"{r['subject']} ({r['collected_at']:%d %b})")
    said = "; ".join(f"{k}: {', '.join(v) if v else 'nothing yet'}" for k, v in by.items())
    return {"text": "Latest post by property. " + said + ".", "data": by}


TOOLS: list[Tool] = [
    Tool(
        "property_documents",
        "The latest post (emailed and scanned documents) for each property World Assistant looks after, this house and "
        "any other.",
        {"type": "object", "properties": _props()},
        property_documents,
        title="Post by property",
        summary="The latest documents for each property.",
        phrases=("what post has come for the other house", "any letters for mum's house"),
        kind="query",
    ),
]
