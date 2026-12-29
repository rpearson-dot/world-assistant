"""The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

Declared on the module (provides "assistant.tools"); app/assistant.py gathers them."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request

from app.assistant_base import Tool, ToolError, _point_of, _props

WHERE = {
    "lat": ("number", "latitude"),
    "lon": ("number", "longitude"),
    "postcode": ("string", "a UK postcode instead of lat and lon"),
    "place": ("string", "a saved place's name instead (default: home)"),
}


async def _where(request: Request, args: dict[str, Any]) -> tuple[float, float]:
    lat, lon = args.get("lat"), args.get("lon")
    if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
        return float(lat), float(lon)
    if args.get("postcode") or args.get("place"):
        return await _point_of(request, args)
    from app.modules.bigevents.api import home

    async with request.app.state.engine.connect() as conn:
        h = await home(conn)
    if h is None:
        raise ToolError("Give a place, a postcode, or lat and lon (no home is saved)")
    return h


async def big_events_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.bigevents import api as A

    lat, lon = await _where(request, args)
    days = max(1, min(60, int(args.get("days") or 7)))
    km = max(1.0, min(50.0, float(args.get("km") or 20)))
    d = await A.near_point(request.app.state.engine, lat, lon, days, km, await A.tfl_special(request, lat, lon, km))
    return {"text": d["text"], "data": {k: d[k] for k in ("events", "special")}}


async def parking_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.bigevents import api as A

    lat, lon = await _where(request, args)
    try:
        d = await A.get_parking(request, lat=lat, lon=lon, radius_m=int(args.get("radius_m") or 600), limit=8)
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from exc
    return {"text": d["text"] + "\n(© OpenStreetMap contributors)", "data": {"car_parks": d["car_parks"]}}


TOOLS: list[Tool] = [
    Tool(
        "big_events",
        "Matches, concerts and other big events at the stadiums, arenas and racecourses near a place (home by default), "
        "the household's own teams' games wherever they are, and TfL's special-event road warnings, with when to expect "
        "busy roads and trains. Fixtures come from the club and venue calendars added on the Big events page.",
        {"type": "object", "properties": _props(days=("integer", "how many days ahead (default 7)"),
                                                km=("number", "how far from the place, in km (default 20)"), **WHERE)},
        big_events_tool,
        title="Big events nearby",
        summary="Matches and concerts at big venues nearby, and your teams' games",
        phrases=("big events near {place}", "is there a match on this weekend", "when is the next game"),
        kind="query",
    ),
    Tool(
        "parking_near",
        "Car parks near a place, from OpenStreetMap: how far, how many spaces, free or paid, how to pay (RingGo and its "
        "location code where mapped, card, cash, app), longest stay, customers only, park and ride.",
        {"type": "object", "properties": _props(radius_m=("integer", "how far to look, in metres (default 600)"), **WHERE)},
        parking_tool,
        title="Parking nearby",
        summary="Car parks near a place: fee, spaces, how to pay",
        phrases=("parking near {postcode}", "where can I park near {place}"),
        kind="query",
    ),
]
