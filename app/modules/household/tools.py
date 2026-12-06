"""The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

Declared on the module (provides "assistant.tools"); app/assistant.py gathers them.

Who is asking is the person signed in through Tailscale. An assistant that cannot be signed in (Claude over MCP from
outside, say) names the person instead: "for Person B", "done by Person B"; a signed-in person is always themselves."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import HTTPException, Request

from app.assistant_base import Tool, ToolError, _props
from app.modules.household.starters import AREAS, OFTEN


def _line(j: dict[str, Any]) -> str:
    when = {"overdue": "overdue since", "today": "due today", "soon": "due", "later": "due"}[j["status"]]
    day = "" if j["status"] == "today" else " " + date.fromisoformat(j["due"]).strftime("%a %-d %b")
    who = ", ".join(p["name"] for p in j["now_for"])
    where = f" in {j['room_name']}" if j.get("room_name") else ""
    return f"{j['title']}{where}: {when}{day}" + (f" ({who})" if who else "")


def _pick(items: list[dict[str, Any]], want: str, what: str) -> dict[str, Any]:
    """One of `items` by name: exactly, else the only one starting with it, else the only one containing it."""
    w = want.strip().lower()
    for test in (lambda n: n == w, lambda n: n.startswith(w), lambda n: w in n):
        hits = [i for i in items if test(i["name"].lower())]
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            raise ToolError(f"Which {what}? " + "; ".join(i["name"] for i in hits[:8]))
    raise ToolError(f"No {what} called {want!r}. " + (f"There are: {', '.join(i['name'] for i in items[:12])}." if items else ""))


def _names(v: Any) -> list[str]:
    if isinstance(v, list):
        return [str(x) for x in v if str(x).strip()]
    return [x.strip() for x in str(v or "").replace(" and ", ",").split(",") if x.strip()]


async def household_due_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.household import api as A
    from app.people import current_person

    engine = request.app.state.engine
    me = await current_person(request)
    d = await A.overview(engine, refresh=False)
    person = None
    if args.get("person"):
        person = _pick(d["people"], str(args["person"]), "person")
    elif me is not None and not args.get("everyone"):
        person = {"id": me.id, "name": me.name}
    room = _pick(d["rooms"], str(args["room"]), "room") if args.get("room") else None
    jobs = await A.due_soon(engine, person["id"] if person else None, int(args.get("days") or 7), room["id"] if room else None)
    head = (f"For {person['name']} (and anyone's)" if person else "For everyone") + (f", in {room['name']}" if room else "")
    if not jobs:
        return {"text": f"{head}: nothing due in that time.", "data": {"jobs": []}}
    return {"text": f"{head}: " + "; ".join(_line(j) for j in jobs) + ".", "data": {"jobs": jobs}}


async def household_done_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.household import api as A

    want = str(args.get("job") or "").strip().lower()
    if not want:
        raise ToolError("Which job? Give its name, such as vacuum or bed linen.")
    d = await A.overview(request.app.state.engine, refresh=False)
    open_jobs = [j for j in d["jobs"] if j["active"] and j["status"] != "done"]
    if args.get("room"):
        room = _pick(d["rooms"], str(args["room"]), "room")
        open_jobs = [j for j in open_jobs if j.get("room") == room["id"]]
    hits = [j for j in open_jobs if j["title"].lower() == want] or [j for j in open_jobs if want in j["title"].lower()]
    if not hits:
        raise ToolError(f"No open job called {args['job']!r}.")
    if len(hits) > 1:
        raise ToolError("Which one? " + "; ".join(j["title"] + (f" ({j['room_name']})" if j.get("room_name") else "") for j in hits[:6]))
    by = _pick(d["people"], str(args["by"]), "person")["id"] if args.get("by") else None
    try:
        j = await A.done(request, hits[0]["id"], A.DoneIn(note=args.get("note"), by=by))
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from exc
    return {"text": f"Ticked off {j['title']} ({j['last']['by_name']}). Next due {date.fromisoformat(j['due']).strftime('%a %-d %b')}.",
            "data": j}  # fmt: skip


async def household_add_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.household import api as A
    from app.people import current_person

    title = str(args.get("title") or "").strip()
    if not title:
        raise ToolError("What is the job? Such as clean the car or renew the passports.")
    d = await A.overview(request.app.state.engine, refresh=False)
    often = str(args.get("often") or ("once" if args.get("date") else "weekly"))
    when = args.get("date")
    if often == "once":
        if not when:
            raise ToolError("A one-off job needs the date it is due (YYYY-MM-DD).")
        rule: dict[str, Any] = {"once": str(when)}
    elif often in OFTEN:
        rule = dict(OFTEN[often][1]) | ({"start": str(when)} if when else {})
    else:
        raise ToolError("How often: once, or one of " + ", ".join(OFTEN) + ".")
    room = _pick(d["rooms"], str(args["room"]), "room") if args.get("room") else None
    names = _names(args.get("for"))
    who = [_pick(d["people"], n, "person")["id"] for n in names]
    if not who and not room and not args.get("anyone"):  # a job someone asks for is theirs unless they say otherwise
        me = await current_person(request)
        who = [me.id] if me else []
    area = str(args.get("area") or "home")
    if area not in AREAS:
        raise ToolError("Area: one of " + ", ".join(AREAS) + ".")
    try:
        j = await A.add_job(request, A.JobIn(title=title, area=area, notes=args.get("notes"), rule=rule, assignees=who,
                                             room=room["id"] if room else None, lead_days=int(args.get("lead_days") or 2)))  # fmt: skip
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from exc
    who_words = ", ".join(p["name"] for p in j["now_for"]) or "anyone"
    return {"text": f"Added {j['title']}" + (f" in {j['room_name']}" if j.get("room_name") else "")
                    + f": {j['rule_words']}, first due {date.fromisoformat(j['due']).strftime('%a %-d %b')}, for {who_words}.",
            "data": j}  # fmt: skip


TOOLS: list[Tool] = [
    Tool(
        "household_due",
        "The household's jobs (Home and life) that are overdue or due soon: chores, room cleaning, bills and renewals, a "
        "car's MOT and tax. For the person asking (with jobs nobody is assigned to), a named person, or everyone; "
        "optionally one room.",
        {"type": "object", "properties": _props(person=("string", "whose jobs, by name; default the person asking"),
                                                everyone=("boolean", "everyone's, not just one person's"),
                                                room=("string", "only this room's jobs, by name"),
                                                days=("integer", "how many days ahead, default 7"))},
        household_due_tool,
        title="Household jobs due",
        summary="What needs doing at home soon, and whose turn it is",
        phrases=("what jobs are due", "what needs doing this week", "what are {person}'s jobs"),
        kind="query",
    ),
    Tool(
        "household_done",
        "Tick a household job off as done, by the person asking (or, when they cannot be told, the person named in `by`), "
        "with an optional note. The next time it is due follows from how it repeats.",
        {"type": "object", "properties": _props(job=("string", "the job's name, such as vacuum or wash the bed linen"),
                                                room=("string", "the room, when several rooms have a job of that name"),
                                                by=("string", "who did it, by name, when the asker cannot be signed in"),
                                                note=("string", "an optional note")), "required": ["job"]},
        household_done_tool,
        title="Tick off a household job",
        summary="Mark a chore or bill as done",
        phrases=("I've done the {job}", "mark {job} as done"),
        kind="action",
    ),
    Tool(
        "household_add",
        "Add a job to Home and life: what, how often (" + ", ".join(OFTEN) + ", or once with a date), for whom (names "
        "from the People page; default the person asking), optionally a room (its people do it when nobody is named) "
        "and an area (" + ", ".join(AREAS) + ").",
        {"type": "object", "properties": _props(title=("string", "the job, such as clean the car"),
                                                often=("string", "how often: " + ", ".join(OFTEN) + " or once; default weekly"),
                                                date=("string", "YYYY-MM-DD: when a one-off is due, or when a repeating one starts"),
                                                room=("string", "the room it is in, by name"),
                                                anyone=("boolean", "for anyone, not the person asking"),
                                                area=("string", "home, kitchen, laundry, garden, car, money, health, safety or pets"),
                                                notes=("string", "optional notes"),
                                                lead_days=("integer", "how many days ahead it shows as coming up, default 2"))
                       | {"for": {"type": "array", "items": {"type": "string"}, "description": "who does it, by name"}},
         "required": ["title"]},
        household_add_tool,
        title="Add a household job",
        summary="Put a new chore, bill or renewal on the household's list",
        phrases=("add {title} to my jobs", "remind me to {title} every month"),
        kind="action",
    ),
]
