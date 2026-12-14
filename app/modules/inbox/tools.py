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
        raise ToolError("The shared inbox is not shared with the assistant: tick it on the Inbox page to allow it.")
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


TOOLS: list[Tool] = [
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
