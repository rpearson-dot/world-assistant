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
    elif str(args.get("where") or "").strip():
        from app.modules.buzz.buzz import resolve

        try:
            got = await resolve(request, str(args["where"]))
        except HTTPException as exc:
            raise ToolError(str(exc.detail)) from exc
        lat, lon = got["lat"], got["lon"]
    area = str(args.get("area") or "").strip() or None
    if area is None and lat is None:
        raise ToolError("Which area? Give a place name, a postcode, or a saved place.")
    try:
        d = await here_answer(request, lat, lon, area)
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from exc
    return {"text": d["text"], "data": {k: d.get(k) for k in ("area", "unusual", "confidence", "verdict", "mood", "posts_24h", "official", "problem", "honest")}}


async def watch_trip_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.buzz.buzz import TripIn, post_trip

    where = str(args.get("where") or "").strip()
    minutes = int(args.get("minutes") or 120)
    if not where and args.get("lat") is None and not args.get("postcode") and not args.get("place"):
        raise ToolError("Where are you going?")
    body = TripIn(q=where or None, minutes=minutes)
    if not where:
        body.lat, body.lon = await _point_of(request, args)
    try:
        d = await post_trip(request, body)
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from exc
    return {"text": f"Watching {d['area']} until about {d['watching_until'][11:16]} UTC. {d['text']}", "data": {k: d.get(k) for k in ("area", "unusual", "confidence", "watching_until")}}


async def chatter_alerts_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.buzz import service as V
    from app.modules.buzz import store as S

    name = V.clean_name(str(args.get("area") or ""))
    if not name:
        raise ToolError("Which area?")
    on = bool(args.get("on", True))
    async with request.app.state.engine.begin() as conn:
        if not await S.set_notify(conn, V.key_of(name), on):
            raise ToolError(f"{name} is not being watched yet: ask what is going on there first.")
    return {"text": f"Alerts for unusual chatter in {name} are {'on' if on else 'off'}. They are only sent when confidence is medium or better, at most twice a day.", "data": {"area": name, "on": on}}


TOOLS = [
    Tool(
        "area_chatter",
        "Is Bluesky unusually busy with talk of an incident (police, fire, road closed, crash...) in an area right now, and how do "
        "people sound about it. A rough, unverified count of posts naming the area; give an area name, a postcode or a saved place.",
        {"type": "object", "properties": _props(where=("string", "a place by name, e.g. London Bridge station"), area=("string", "council area, e.g. Epsom and Ewell"), **_PLACE)},
        area_chatter_tool,
        title="Is something going on there",
        summary="Is something happening: unusual incident talk on Bluesky in a place or area, with how far to trust it",
        phrases=("is something happening in {where}", "is there anything going on at {where}", "what is the buzz in {where}"),
    ),
    Tool(
        "watch_trip",
        "Watch a place you are heading to and send a notification if talk of an incident there turns unusual before you arrive. Also says how it looks now.",
        {"type": "object", "properties": _props(where=("string", "where you are going, by name"), minutes=("integer", "how long until you get there, default 120"), **_PLACE)},
        watch_trip_tool,
        title="Watch where I'm going",
        summary="Watch a destination until you arrive and notify if something is going on there",
        phrases=("watch {where} for me", "I am going to {where} in an hour", "tell me if anything happens at {where}"),
    ),
    Tool(
        "chatter_alerts",
        "Switch notifications on or off for unusual incident chatter in an area that is being watched (they start off, so you can judge them first).",
        {"type": "object", "properties": _props(area=("string", "council area, e.g. Southwark"), on=("boolean", "true to switch on, false to switch off")), "required": ["area"]},
        chatter_alerts_tool,
        title="Chatter alerts",
        summary="Switch alerts for unusual chatter on or off for an area",
        phrases=("turn on chatter alerts for {area}", "stop chatter alerts for {area}"),
    ),
]
