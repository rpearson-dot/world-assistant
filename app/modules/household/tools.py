"""The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

Declared on the module (provides "assistant.tools"); app/assistant.py gathers them."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import HTTPException, Request

from app.assistant_base import Tool, ToolError, _props


def _line(j: dict[str, Any]) -> str:
    when = {"overdue": "overdue since", "today": "due today", "soon": "due", "later": "due"}[j["status"]]
    day = "" if j["status"] == "today" else " " + date.fromisoformat(j["due"]).strftime("%a %-d %b")
    who = ", ".join(p["name"] for p in j["now_for"])
    return f"{j['title']}: {when}{day}" + (f" ({who})" if who else "")


async def household_due_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.household import api as A
    from app.people import current_person

    me = await current_person(request)
    everyone = bool(args.get("everyone")) or me is None
    jobs = await A.due_soon(request.app.state.engine, None if everyone else me.id, int(args.get("days") or 7))  # type: ignore[union-attr]
    if not jobs:
        return {"text": "Nothing household is due in that time.", "data": {"jobs": []}}
    return {"text": ("For everyone: " if everyone else f"For {me.name}: ") + "; ".join(_line(j) for j in jobs) + ".",  # type: ignore[union-attr]
            "data": {"jobs": jobs}}  # fmt: skip


async def household_done_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.household import api as A

    want = str(args.get("job") or "").strip().lower()
    if not want:
        raise ToolError("Which job? Give its name, such as vacuum or bed linen.")
    d = await A.overview(request.app.state.engine, refresh=False)
    open_jobs = [j for j in d["jobs"] if j["active"] and j["status"] != "done"]
    hits = [j for j in open_jobs if j["title"].lower() == want] or [j for j in open_jobs if want in j["title"].lower()]
    if not hits:
        raise ToolError(f"No open job called {args['job']!r}.")
    if len(hits) > 1:
        raise ToolError("Which one? " + "; ".join(j["title"] for j in hits[:6]))
    try:
        j = await A.done(request, hits[0]["id"], A.DoneIn(note=args.get("note")))
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from exc
    return {"text": f"Ticked off {j['title']} ({j['last']['by_name']}). Next due {date.fromisoformat(j['due']).strftime('%a %-d %b')}.",
            "data": j}  # fmt: skip


TOOLS: list[Tool] = [
    Tool(
        "household_due",
        "The household's jobs that are overdue or due soon (chores, bills and renewals, a car's MOT and tax), for the "
        "person asking (with jobs nobody is assigned to), or for everyone.",
        {"type": "object", "properties": _props(everyone=("boolean", "everyone's, not just mine"),
                                                days=("integer", "how many days ahead, default 7"))},
        household_due_tool,
        title="Household jobs due",
        summary="What needs doing at home soon, and whose turn it is",
        phrases=("what jobs are due", "what needs doing this week"),
        kind="query",
    ),
    Tool(
        "household_done",
        "Tick a household job off as done, by the person asking, with an optional note. The next time it is due "
        "follows from how it repeats.",
        {"type": "object", "properties": _props(job=("string", "the job's name, such as vacuum or wash the bed linen"),
                                                note=("string", "an optional note")), "required": ["job"]},
        household_done_tool,
        title="Tick off a household job",
        summary="Mark a chore or bill as done",
        phrases=("I've done the {job}", "mark {job} as done"),
        kind="action",
    ),
]
