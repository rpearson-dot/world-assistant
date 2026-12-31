"""The shared inbox's assistant tool, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

It answers only when "Let the assistant read what the inbox added" is ticked on the Inbox page: what it gives is what was
accepted from the household's emails (events and things to do), never the emails themselves."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import Request

from app.assistant_base import Tool, ToolError, _props


async def inbox_coming_up_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.inbox import pipeline as P
    from app.people import current_person, everyone

    engine = request.app.state.engine
    st = await P.settings(engine)
    if not st["assistant"]:
        raise ToolError("The shared inbox is not shared with the assistant: tick it in the Inbox's settings to allow it.")
    days = max(1, min(int(args.get("days") or 7), 60))
    person = None
    if args.get("person"):
        want = str(args["person"]).strip().lower()
        hits = [p for p in await everyone(engine) if p.name.lower() == want or p.name.lower().startswith(want)]
        if len(hits) != 1:
            raise ToolError("Which person? Use a name from the People page.")
        person = hits[0]
    elif not args.get("everyone"):
        person = await current_person(request)
    items = await P.coming_up(engine, days, person.id if person else None)
    head = (f"For {person.name}" if person else "For everyone") + f", the next {days} days"
    if not items:
        return {"text": head + ": nothing from the shared inbox.", "data": {"items": []}}
    lines = [f"{date.fromisoformat(i['when']).strftime('%a %-d %b')}" + (f" {i['time']}" if i.get("time") else "") + f": {i['what']}"
             + (" (to do)" if i["kind"] == "action" else "") + (f", at {i['where']}" if i.get("where") else "")
             + (f"; bring {i['bring']}" if i.get("bring") else "") for i in items[:20]]  # fmt: skip
    return {"text": head + ":\n" + "\n".join(lines), "data": {"items": items}}


async def _allowed(request: Request) -> dict[str, Any]:
    from app.modules.inbox import pipeline as P

    st = await P.settings(request.app.state.engine)
    if not st["assistant"]:
        raise ToolError("The shared inbox is not shared with the assistant: tick it in the Inbox's settings to allow it.")
    return st


async def inbox_to_review_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    """What is waiting for someone on the Inbox and Scans tabs: suggestions, choices, hard-to-read letters, post to file."""
    from sqlalchemy import text

    await _allowed(request)
    async with request.app.state.engine.connect() as conn:
        rows = [dict(r) for r in (await conn.execute(text(
            "SELECT p.kind, p.data, m.mailbox = 'scan' AS post, coalesce(m.orig_subject, m.subject, '') AS subject, "
            "EXISTS (SELECT 1 FROM jsonb_array_elements(m.parts) x, jsonb_array_elements(coalesce(x->'quality', '[]'::jsonb)) q "
            "        WHERE (q->>'poor')::boolean) AS hard "
            "FROM inbox_proposal p JOIN inbox_message m ON m.id = p.message_id "
            "WHERE p.state = 'proposed' AND m.status NOT IN ('quarantined', 'removed') ORDER BY p.id LIMIT 200"))).mappings()]  # fmt: skip
    if not rows:
        return {"text": "Nothing is waiting to be reviewed in the shared inbox.", "data": {"items": []}}
    words = {"event": "event", "action": "thing to do", "order": "order", "decision": "choice to make", "file": "letter to file"}
    counts: dict[str, int] = {}
    for r in rows:
        counts[r["kind"]] = counts.get(r["kind"], 0) + 1
    many = {"action": "things to do", "decision": "choices to make", "file": "letters to file"}
    parts = [f"{n} {words.get(k, k) if n == 1 else many.get(k, words.get(k, k) + 's')}" for k, n in counts.items()]
    lines = []
    for r in rows[:12]:
        d = r["data"] or {}
        what = d.get("what") or d.get("question") or d.get("title") or d.get("shop") or r["subject"]
        when = d.get("date") or d.get("due") or d.get("deadline")
        lines.append(f"- {words.get(r['kind'], r['kind'])}: {what}" + (f" ({when})" if when else "") + (" [from the post]" if r["post"] else "")
                     + (" [hard to read: check the original]" if r["hard"] else ""))  # fmt: skip
    hard = sum(1 for r in rows if r["hard"])
    text_ = ("Waiting on the Inbox and Scans tabs: " + ", ".join(parts) + "." + (f" {hard} came from pages that were hard to read." if hard else "")
             + "\n" + "\n".join(lines))  # fmt: skip
    return {"text": text_, "data": {"counts": counts, "items": [{"kind": r["kind"], "post": r["post"], "hard": r["hard"], "subject": r["subject"],
                                                                  **{k: (r["data"] or {}).get(k) for k in ("what", "question", "title", "date", "due", "deadline")}} for r in rows]}}  # fmt: skip


TOOLS: list[Tool] = [
    Tool(
        "inbox_to_review",
        "What is waiting for someone to review from the shared inbox and the scanned post: suggested events, things to do "
        "and orders, choices to make (optional requests), and letters to file, noting any that came from pages that were "
        "hard to read. It reads the list only; accepting happens on the Inbox and Scans tabs.",
        {"type": "object", "properties": {}},
        inbox_to_review_tool,
        title="What's waiting to review",
        summary="Suggestions, choices and letters to file, waiting on the Inbox and Scans tabs",
        phrases=("anything to review in the inbox", "what's waiting from the post", "do I need to decide anything from school emails"),
        kind="query",
    ),
    Tool(
        "inbox_coming_up",
        "What the household's shared inbox has added for the coming days: school and club events (trips, non-uniform days, "
        "camps) and things to do (forms, payments, replies), as accepted on the Inbox page. For the person asking, a named "
        "person, or everyone.",
        {"type": "object", "properties": _props(person=("string", "whose, by name; default the person asking"),
                                                everyone=("boolean", "everyone's"),
                                                days=("integer", "how many days ahead, default 7"))},
        inbox_coming_up_tool,
        title="What's coming up from the inbox",
        summary="School and club dates and things to do, from the shared inbox",
        phrases=("what's on for the kids this week", "anything from school this week", "what do I need to send in to school"),
        kind="query",
    ),
]
