"""The assistant's tool for this module: "is something happening in Epsom?"."""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException, Request

from app.assistant_base import Tool, ToolError, _point_of, _props

_PLACE = {
    "postcode": ("string", "a postcode"),
    "place": ("string", "a saved place"),
    "lat": ("number", "latitude"),
    "lon": ("number", "longitude"),
}


async def area_chatter_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.buzz.buzz import here_answer

    lat = lon = None
    if args.get("lat") is not None or args.get("postcode") or args.get("place"):
        lat, lon = await _point_of(request, args)
    area = str(args.get("area") or "").strip() or None
    if area is None and lat is None:
        raise ToolError("Which area? Give its name, a postcode, or a saved place.")
    try:
        d = await here_answer(request, lat, lon, area)
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from exc
    return {"text": d["text"], "data": {k: d[k] for k in ("area", "unusual", "verdict", "mood", "posts_24h", "problem", "honest")}}


TOOLS = [
    Tool(
        "area_chatter",
        "Is Bluesky unusually busy with talk of an incident (police, fire, road closed, crash...) in an area right now, and how do "
        "people sound about it. A rough, unverified count of posts naming the area; give an area name, a postcode or a saved place.",
        {"type": "object", "properties": _props(area=("string", "council area, e.g. Epsom and Ewell"), **_PLACE)},
        area_chatter_tool,
        title="Area chatter",
        summary="Is something happening: unusual incident talk on Bluesky in an area",
        phrases=("is something happening in {area}", "is there anything going on near me", "what is the buzz in {area}"),
    ),
]
