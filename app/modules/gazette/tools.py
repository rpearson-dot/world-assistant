"""The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

Declared on the module (provides "assistant.tools"); app/assistant.py gathers them."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request

from app.assistant_base import Tool, ToolError, _point_of, _props


async def gazette_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.gazette import api as A

    number = str(args.get("company_number") or "").strip()
    if number:
        try:
            d = await A.get_company(request, number.zfill(8) if number.isdigit() else number, args.get("company_name"))
        except HTTPException as exc:
            raise ToolError(str(exc.detail)) from exc
        lines = [f"{r['published'] and str(r['published'])[:10]}: {r['category']}: {r['title']} ({r['url']})" for r in d["notices"][:8]]
        return {"text": d["text"] + ("\n" + "\n".join(lines) if lines else ""), "data": d}
    lat, lon = args.get("lat"), args.get("lon")
    if not (isinstance(lat, (int, float)) and isinstance(lon, (int, float))):
        lat, lon = await _point_of(request, args)
    d = await A.get_near(request, float(lat), float(lon), args.get("postcode"))
    lines = [f"{str(r['published'])[:10]}: {r['category']}: {r['title']} ({r['url']})" for r in d["notices"][:8]]
    return {"text": d["text"] + ("\n" + "\n".join(lines) if lines else ""), "data": {k: d[k] for k in ("text", "notices")}}


TOOLS: list[Tool] = [
    Tool(
        "gazette_notices",
        "Notices in The Gazette, the UK's official public record: a company's (winding-up petitions, liquidation, "
        "administration, struck off or restored, by its Companies House number) or those around a place (planning, "
        "road traffic orders, environmental permits, water and energy, and company notices at addresses nearby). "
        "Notices about private individuals (bankruptcies, deceased estates) are never included.",
        {"type": "object", "properties": _props(
            company_number=("string", "a Companies House number, for that company's notices"),
            company_name=("string", "the company's name, to tell its notices from others that mention the number"),
            lat=("number", "latitude"), lon=("number", "longitude"),
            postcode=("string", "a UK postcode instead of lat and lon"),
            place=("string", "a saved place's name instead"),
        )},
        gazette_tool,
        title="The Gazette",
        summary="Official notices for a company or around a place: insolvency, planning, traffic orders",
        phrases=("gazette notices near {postcode}", "gazette notices for company {company_number}"),
        kind="query",
    ),
]
