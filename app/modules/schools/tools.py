"""The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

Declared on the module (provides "assistant.tools"); app/assistant.py gathers them."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request

from app.assistant_base import Tool, ToolError, _point_of, _props


async def schools_near_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.schools import api as A

    lat, lon = args.get("lat"), args.get("lon")
    if not (isinstance(lat, (int, float)) and isinstance(lon, (int, float))):
        lat, lon = await _point_of(request, args)
    km = float(args.get("km") or A.NEAR_KM)
    d = await A.get_near(request, float(lat), float(lon), min(max(km, 0.2), 10.0), args.get("phase"), 15)
    lines = [f"{s['name']} (id {s['id']}, {s['km']} km): {A.describe(s)}" for s in d["schools"]]
    return {"text": d["text"] + ("\n" + "\n".join(lines) if lines else ""), "data": {"schools": d["schools"]}}


async def school_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.schools import api as A

    urn = str(args.get("urn") or args.get("id") or "").strip().lower()
    if not (urn.isdigit() or urn.startswith(("wal-", "sco-", "ni-"))):
        name = str(args.get("name") or "").strip()
        if not name:
            raise ToolError("Give the school's URN or its name.")
        found = (await A.get_search(request, name))["schools"]
        if not found:
            raise ToolError(f"No school called {name!r} in the register.")
        if len(found) > 1 and found[0]["name"].lower() != name.lower():
            return {"text": "Which one? " + "; ".join(f"{s['name']}, {s.get('town') or s.get('la') or ''} (id {s['id']})" for s in found[:8]),
                    "data": {"schools": found[:8]}}  # fmt: skip
        urn = str(found[0]["id"])
    try:
        d = await A.get_school(request, urn)
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from exc
    more = "\n".join(f"{x['label']}: {x['url']}" for x in d["links"])
    return {"text": d["text"] + "\n" + more, "data": {k: d[k] for k in ("school", "performance", "links", "problems")}}


async def _from_site(request: Request, args: dict[str, Any], by_id: Any, by_address: Any, keys: tuple[str, ...]) -> dict[str, Any]:
    from app.modules.schools import api as A

    url = str(args.get("url") or "").strip()
    key = str(args.get("id") or args.get("urn") or "").strip().lower()
    if not key and not url:
        name = str(args.get("name") or "").strip()
        found = (await A.get_search(request, name))["schools"] if name else []
        if not found:
            raise ToolError("Give the school's id (from schools_near or school), its name or its web address.")
        if len(found) > 1 and found[0]["name"].lower() != name.lower():
            return {"text": "Which one? " + "; ".join(f"{s['name']}, {s.get('town') or s.get('la') or ''} (id {s['id']})" for s in found[:8]), "data": {"schools": found[:8]}}
        key = str(found[0]["id"])
    try:
        d = await (by_address(request, url, 0) if url else by_id(request, key, 0))
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from exc
    return {"text": d["text"], "data": {k: d.get(k) for k in keys}}


async def school_boards_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.schools import api as A

    return await _from_site(request, args, A.get_boards, A.get_boards_by_address, ("boards", "pages", "problem"))


async def school_calendar_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.schools import api as A

    return await _from_site(request, args, A.get_calendar, A.get_calendar_by_address, ("terms", "breaks", "inset", "notes", "unsure", "documents", "pages", "problem"))


TOOLS: list[Tool] = [
    Tool(
        "schools_near",
        "Schools and colleges around a place anywhere in the UK, nearest first, from each nation's own list (England: "
        "Get Information about Schools, with ages, trust and last Ofsted inspection; Wales, Scotland and Northern Ireland: "
        "their governments' lists): phase, type, size, religious character and, in Wales and Scotland, Welsh or Gaelic medium.",
        {"type": "object", "properties": _props(
            lat=("number", "latitude"), lon=("number", "longitude"),
            postcode=("string", "a UK postcode instead of lat and lon"),
            place=("string", "a saved place's name instead"),
            km=("number", "how far to look, in km (default 1.5)"),
            phase=("string", "only this phase: Primary, Secondary, Nursery, All-through or 16 plus"),
        )},
        schools_near_tool,
        title="Schools nearby",
        summary="Schools around a place, with their type, ages and size",
        phrases=("schools near {postcode}", "primary schools near {place}"),
        kind="query",
    ),
    Tool(
        "school",
        "One school or college in the UK: its entry in its nation's list and, in England, its latest results and pupil "
        "numbers from Explore Education Statistics (key stage 2, GCSE, 16 to 18, January census), with links to the "
        "inspectorate and the school's website. By its id (a URN in England, e.g. sco-5244439 elsewhere) or by name.",
        {"type": "object", "properties": _props(
            urn=("string", "the school's id: its URN in England, or as given by schools_near elsewhere (sco-5244439)"),
            name=("string", "the school's name, if the URN is not known"),
        )},
        school_tool,
        title="A school",
        summary="A school's register entry, results and pupils",
        phrases=("tell me about {name} school",),
        kind="query",
    ),
    Tool(
        "school_exam_boards",
        "Which exam boards (AQA, Pearson Edexcel, OCR, WJEC Eduqas, CCEA, SQA...) a school uses for each subject, as its "
        "own website says, with the boards' codes where it gives them: no official source publishes this. Reads its curriculum, "
        "subject and exam pages, PDFs and shared Google Sheets; kept until the next July to October, when boards may change. "
        "Says so when the site does not name them; never guesses.",
        {"type": "object", "properties": _props(
            id=("string", "the school's id (a URN in England; sco-, wal-, ni- elsewhere)"),
            name=("string", "the school's name, if the id is not known"),
            url=("string", "a web address instead, for a sixth form with its own site or a school not in the lists"),
        )},
        school_boards_tool,
        title="A school's exam boards",
        summary="Exam boards by subject, from the school's own website",
        phrases=("which exam boards does {name} use",),
        kind="query",
    ),
    Tool(
        "school_calendar",
        "A school's or college's term dates, holidays, INSET days and exam dates, as its own website says: no official source "
        "publishes them. Each comes with the page and line it was read from; what could not be read safely is listed apart, "
        "never guessed, and exam and mock timetables are given as links. Check with the school before relying on them.",
        {"type": "object", "properties": _props(
            id=("string", "the school's id (a URN in England; sco-, wal-, ni- elsewhere)"),
            name=("string", "the school's name, if the id is not known"),
            url=("string", "a web address instead, for a school not in the lists"),
        )},
        school_calendar_tool,
        title="A school's term dates",
        summary="Terms, holidays, INSET days and exam dates, from the school's own website",
        phrases=("when does {name} break up", "term dates for {name}"),
        kind="query",
    ),
]
