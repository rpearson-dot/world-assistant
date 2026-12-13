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
    lines = [f"{s['name']} (URN {s['urn']}, {s['km']} km): {A.describe(s)}" for s in d["schools"]]
    return {"text": d["text"] + ("\n" + "\n".join(lines) if lines else ""), "data": {"schools": d["schools"]}}


async def school_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.schools import api as A

    urn = str(args.get("urn") or "").strip()
    if not urn.isdigit():
        name = str(args.get("name") or "").strip()
        if not name:
            raise ToolError("Give the school's URN or its name.")
        found = (await A.get_search(request, name))["schools"]
        if not found:
            raise ToolError(f"No school called {name!r} in the register.")
        if len(found) > 1 and found[0]["name"].lower() != name.lower():
            return {"text": "Which one? " + "; ".join(f"{s['name']}, {s.get('town') or ''} (URN {s['urn']})" for s in found[:8]),
                    "data": {"schools": found[:8]}}  # fmt: skip
        urn = str(found[0]["urn"])
    try:
        d = await A.get_school(request, int(urn))
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from exc
    more = "\n".join(f"{x['label']}: {x['url']}" for x in d["links"])
    return {"text": d["text"] + "\n" + more, "data": {k: d[k] for k in ("school", "performance", "links", "problems")}}


TOOLS: list[Tool] = [
    Tool(
        "schools_near",
        "Schools and colleges around a place in England, nearest first, from the Department for Education's register "
        "(Get Information about Schools): phase, ages, type, trust, size, religious character and last Ofsted inspection.",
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
        "One school or college in England: its register entry (Get Information about Schools) and latest results and pupil "
        "numbers from Explore Education Statistics (key stage 2, GCSE, 16 to 18, January census), with links to Ofsted and "
        "the school's website. By its URN, or by name (asks which if several match).",
        {"type": "object", "properties": _props(
            urn=("string", "the school's unique reference number (URN)"),
            name=("string", "the school's name, if the URN is not known"),
        )},
        school_tool,
        title="A school",
        summary="A school's register entry, results and pupils",
        phrases=("tell me about {name} school",),
        kind="query",
    ),
]
