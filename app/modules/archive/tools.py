"""The archive's assistant tools, served with the rest over MCP (/mcp) and to Siri (/v1/ask): find a filed document, and
what is due for review. Only when the shared inbox is shared with the assistant (Inbox page), and only what was recorded
about each document (its title, kind, sender, date, who it is for, review date and link): never what it says.
Destroying, keeping or filing stays on the Archive tab."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import Request
from sqlalchemy import text

from app.assistant_base import Tool, ToolError, _props


async def _allowed(request: Request) -> None:
    from app.modules.inbox import pipeline as P

    if not (await P.settings(request.app.state.engine))["assistant"]:
        raise ToolError("The archive is not shared with the assistant: tick 'Let the assistant read' in the Inbox's settings to allow it.")


def _line(r: dict[str, Any]) -> str:
    from app.modules.archive import records

    bits = [records.label(r["doc_type"]), r["title"]]
    if r.get("correspondent"):
        bits.append("from " + r["correspondent"])
    if r.get("doc_date"):
        bits.append(r["doc_date"].strftime("%-d %b %Y"))
    return "- " + ", ".join(bits) + (f" (review {r['review_on'].strftime('%-d %b %Y')})" if r.get("review_on") else "")


def _view(r: dict[str, Any]) -> dict[str, Any]:
    from app.modules.archive import paperless, records

    return {"id": r["id"], "title": r["title"], "kind": records.label(r["doc_type"]), "from": r.get("correspondent"),
            "date": r["doc_date"].isoformat() if r.get("doc_date") else None, "review_on": r["review_on"].isoformat() if r.get("review_on") else None,
            "on_hold": bool(r.get("hold")), "links": [paperless.link(a) for a in r.get("archive_ids") or [] if paperless.link(a)]}  # fmt: skip


async def records_search_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    """Filed documents matching some words: by their recorded details, and by Paperless's full-text search when it answers."""
    from app.modules.archive import paperless

    await _allowed(request)
    words = str(args.get("words") or "").strip()[:200]
    if not words:
        raise ToolError("Say what to look for, such as 'boiler warranty' or 'council tax'.")
    engine = request.app.state.engine
    found: list[int] = []
    if paperless.configured():
        try:
            async with paperless.Client() as c:
                found = await c.search(words)
        except paperless.ArchiveError:
            found = []
    like = "%" + words.replace("%", "").replace("_", "") + "%"
    async with engine.connect() as conn:
        rows = [dict(r) for r in (await conn.execute(text(
            "SELECT * FROM record WHERE state = 'filed' AND (title ILIKE :w OR correspondent ILIKE :w OR reference ILIKE :w "
            "OR EXISTS (SELECT 1 FROM jsonb_array_elements_text(archive_ids) a WHERE a::bigint = ANY(:f))) "
            "ORDER BY doc_date DESC NULLS LAST, id DESC LIMIT 10"), {"w": like, "f": found})).mappings()]  # fmt: skip
    if not rows:
        return {"text": f"Nothing filed in the archive matches '{words}'.", "data": {"records": []}}
    return {"text": f"In the archive, for '{words}':\n" + "\n".join(_line(r) for r in rows), "data": {"records": [_view(r) for r in rows]}}


async def records_due_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.inbox import pipeline as P

    await _allowed(request)
    days = max(0, min(int(args.get("days") or 0), 365))
    today = datetime.now(P.tz()).date()
    async with request.app.state.engine.connect() as conn:
        rows = [dict(r) for r in (await conn.execute(text(
            "SELECT * FROM record WHERE state = 'filed' AND NOT hold AND review_on IS NOT NULL "
            "AND review_on <= CAST(:t AS date) + make_interval(days => :d) ORDER BY review_on, id LIMIT 30"), {"t": today, "d": days})).mappings()]  # fmt: skip
    when = "now" if not days else f"in the next {days} days"
    if not rows:
        return {"text": f"No records are due for review {when}.", "data": {"records": []}}
    return {"text": f"{len(rows)} record{'s are' if len(rows) != 1 else ' is'} due for review {when} (keep, keep longer or destroy each on the Archive tab):\n"
            + "\n".join(_line(r) for r in rows), "data": {"records": [_view(r) for r in rows]}}  # fmt: skip


TOOLS: list[Tool] = [
    Tool(
        "records_search",
        "Find letters and emails filed in the household's archive (Paperless-ngx) by words: their title, sender, "
        "reference or full text, such as 'boiler warranty' or 'council tax 2027'. Gives each one's kind, sender, date, "
        "review date and a link to open it, not what it says.",
        {"type": "object", "properties": _props(words=("string", "what to look for")), "required": ["words"]},
        records_search_tool,
        title="Find a filed document",
        summary="Search the archive of filed letters and emails",
        phrases=("find the boiler warranty", "where's the council tax bill", "do we have the car's V5C"),
        kind="query",
    ),
    Tool(
        "records_due",
        "Filed records whose review date has come (or comes within some days): keep, keep longer or destroy each on the "
        "Archive tab. Records on hold are left out.",
        {"type": "object", "properties": _props(days=("integer", "also those due within this many days; default 0, those due now"))},
        records_due_tool,
        title="Records due for review",
        summary="Filed letters whose review date has come",
        phrases=("any records to review", "what paperwork can we throw away"),
        kind="query",
    ),
]
