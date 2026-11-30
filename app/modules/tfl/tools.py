"""The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

Declared on the module (provides "assistant.tools"); app/assistant.py gathers them."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Request

from app.assistant_base import (
    LOCATE_PROPS,
    Tool,
    _need,
    _props,
    _wrap,
)
from app.config import get_settings
from app.modules.tfl.tfl import (
    _adhoc_nr_board,
    board_departures,
    default_ref,
    rail_stations_named,
    rail_stations_near,
    resolve_board,
    vehicle_stops,
)


async def _ref(request: Request, args: dict[str, Any]) -> tuple[float, float] | None:
    """Where to measure "nearest" from: a given point, postcode or place, else the default saved place, else nowhere."""
    from app.assistant_base import ToolError, _locate

    if not any(args.get(k) is not None for k in ("lat", "lon", "postcode", "place")):
        return None  # resolve_board falls back to the default place itself
    try:
        _label, lat, lon = await _locate(request, args)
    except (ToolError, HTTPException):
        return None
    return lat, lon


def which_station(candidates: list[dict[str, Any]]) -> str:
    return " ".join(
        f"{i + 1}) {c['name']} ({c['id']})" + (f", {c['where']}" if c.get("where") else "")
        + (f", {c['km']:g} km away" if c.get("km") is not None else "") + f", {c['type']}."
        for i, c in enumerate(candidates))  # fmt: skip


async def trains(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    # The "board" may be a saved board's id or name, a CRS code (SNL), or a station name (Stoneleigh) resolved live.
    ref = await _ref(request, args)
    resolved = await _wrap(resolve_board(request, _need(args, "board"), ref))
    if "candidates" in resolved:
        return {"text": "More than one station matches that. Which one did you mean? "
                        + which_station(resolved["candidates"]) + " Say the three-letter code to be sure.",
                "data": {**resolved, "needs_choice": True}}  # fmt: skip
    r = await _wrap(board_departures(request, resolved))
    deps = r["departures"][: int(args.get("count") or 3)]
    if not deps:
        return {"text": f"No upcoming trains found on {r['board']}.", "data": r}
    bits = []
    for d in deps:
        mins = d.get("minutes")
        when = (
            "now"
            if mins is not None and mins <= 0
            else f"in {mins} minutes"
            if mins is not None
            else ""
        )
        extra = ", cancelled" if d.get("status") == "Cancelled" else (
            f", {d['delay_minutes']} minutes late" if (d.get("delay_minutes") or 0) > 0 else "")  # fmt: skip
        plat = f", platform {d['platform']}" if d.get("platform") else ""
        bits.append(f"{d.get('destination') or 'a train'} {when}{plat}{extra}".strip())
    return {"text": f"{r['board']}: " + "; ".join(bits) + ".", "data": r}


def _clock(iso: str | None, tz: ZoneInfo) -> str:
    return datetime.fromisoformat(iso).astimezone(tz).strftime("%H:%M") if iso else ""


async def train_stops(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    """The stops one service has still to make. The service is picked by its time ("07:58") and/or a destination
    word; with neither, it is the next one."""
    ref = await _ref(request, args)
    resolved = await _wrap(resolve_board(request, _need(args, "board"), ref))
    if "candidates" in resolved:
        return {"text": "More than one station matches that. Which one did you mean? "
                        + which_station(resolved["candidates"]) + " Say the three-letter code to be sure.",
                "data": {**resolved, "needs_choice": True}}  # fmt: skip
    r = await _wrap(board_departures(request, resolved))
    tz = ZoneInfo(get_settings().tfl_naive_tz)
    at, to = str(args.get("time") or "").strip(), str(args.get("destination") or "").strip().lower()
    deps = [d for d in r["departures"]
            if (not at or at in (_clock(d.get("scheduled"), tz), _clock(d.get("expected"), tz)))
            and (not to or to in (d.get("destination") or "").lower())]  # fmt: skip
    if not deps:
        return {"text": f"No matching service on {r['board']}.", "data": r}
    d = deps[0]
    if resolved.get("source") == "nationalrail":
        stops = d.get("calling") or []
    elif d.get("service"):
        stops = (await _wrap(vehicle_stops(d["service"], request, resolved["station"])))["stops"]
    else:
        stops = []
    label = f"The {_clock(d.get('scheduled') or d.get('expected'), tz)} to {d.get('destination') or 'its destination'}"
    if not stops:
        return {"text": f"{label} has no later stops listed yet.", "data": {"service": d, "stops": []}}
    bits = [f"{s['name']} {_clock(s.get('expected') or s.get('scheduled'), tz)}"
            + (", cancelled" if s.get("status") == "Cancelled" else ", late" if s.get("status") == "Delayed" else "")
            for s in stops[:10]]  # fmt: skip
    more = f", and {len(stops) - 10} more" if len(stops) > 10 else ""
    return {"text": f"{label} calls at " + "; ".join(bits) + more + ".", "data": {"service": d, "stops": stops}}


async def trains_home(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    """The next trains from the station nearest where you are, towards the station nearest home (or another station
    named in `to`). The trains are those that call at the destination, so there is no changing and no guessing the
    direction; the arrival time there comes with each."""
    from app.assistant_base import ToolError, _locate

    home = await default_ref(request)
    to = str(args.get("to") or "").strip()
    if to:
        if re.fullmatch(r"[A-Za-z]{3}", to):
            dest = {"crs": to.upper(), "name": to.upper()}
        else:
            found = await rail_stations_named(request, to, home)
            if not found:
                return {"text": f"I can't find a station called {to}.", "data": {"found": False}}
            dest = found[0]
    else:
        if home is None:
            return {"text": "No home is saved, so I don't know which station is home. Say the station, or save a place.",
                    "data": {"needs": "home"}}  # fmt: skip
        nearest = await rail_stations_near(request, home[0], home[1], 1)
        if not nearest:
            return {"text": "I can't find a station near home yet; the station list may still be loading.", "data": {}}
        dest = nearest[0]
    if not any(args.get(k) is not None and args.get(k) != "" for k in ("lat", "lon", "postcode", "place")):
        return {"text": "I don't know where you are. Share your location, or give a postcode.",
                "data": {"needs": "location", "to": dest["name"]}}  # fmt: skip
    try:
        _label, lat, lon = await _locate(request, args)
    except (ToolError, HTTPException) as exc:
        return {"text": str(getattr(exc, "detail", exc)), "data": {}}
    starts = [s for s in await rail_stations_near(request, lat, lon, 5) if s["crs"] != dest["crs"]]
    if not starts:
        near = await rail_stations_near(request, lat, lon, 1)
        if near and near[0]["crs"] == dest["crs"]:
            return {"text": f"You're nearest {dest['name']} already.", "data": {"here": dest["name"]}}
        return {"text": "I can't find a station near you.", "data": {}}
    tz = ZoneInfo(get_settings().tfl_naive_tz)
    tried = []
    for s in starts[:3]:  # the nearest station that has a train to the destination
        board = {**_adhoc_nr_board(s["crs"], s["name"]), "include": [dest["crs"]]}
        r = await _wrap(board_departures(request, board))
        deps = r["departures"][: int(args.get("count") or 3)]
        tried.append(s["name"])
        if deps:
            break
    else:
        return {"text": f"No trains from {' or '.join(tried)} to {dest['name']} in the next couple of hours.",
                "data": {"to": dest, "tried": tried}}  # fmt: skip
    bits = []
    for d in deps:
        arrive = next((c for c in d.get("calling") or [] if (c.get("crs") or "").upper() == dest["crs"]), None)
        mins = d.get("minutes")
        when = "now" if mins is not None and mins <= 0 else f"in {mins} minutes" if mins is not None else ""
        late = ", cancelled" if d.get("status") == "Cancelled" else (
            f", {d['delay_minutes']} minutes late" if (d.get("delay_minutes") or 0) > 0 else "")  # fmt: skip
        plat = f", platform {d['platform']}" if d.get("platform") else ""
        end = f", arriving {_clock((arrive or {}).get('expected') or (arrive or {}).get('scheduled'), tz)}" if arrive else ""
        bits.append(f"the {_clock(d.get('scheduled') or d.get('expected'), tz)} to {d.get('destination') or dest['name']}"
                    f" {when}{plat}{late}{end}".replace("  ", " "))  # fmt: skip
    away = f" ({s['km']:g} km away)" if s.get("km") is not None else ""
    return {"text": f"From {s['name']}{away} towards {dest['name']}: " + "; ".join(bits) + ".",
            "data": {"from": s, "to": dest, "departures": deps}}  # fmt: skip


TOOLS: list[Tool] = [
    Tool(
        "trains",
        "Next trains from a saved board, or from any station by name or code — National Rail anywhere in "
        "Great Britain (e.g. Stoneleigh, Waterloo, SNL) and London Tube, DLR, Overground and Elizabeth line (e.g. "
        "Oxford Circus). When two stations share a name the nearest to home (or to the place, postcode or point you give) is taken if it is clearly the closer; otherwise it asks which.",
        {
            "type": "object",
            "properties": _props(
                board=(
                    "string",
                    (
                        "a saved board's id or name, or a station name or CRS code, "
                        "e.g. 'Stoneleigh', 'Waterloo', 'SNL' or 'Oxford Circus'"
                    ),
                ),
                count=("integer", "how many, default 3"),
                **LOCATE_PROPS,
                place=(
                    "string",
                    'id of a saved place to measure "nearest" from when two stations share a name; default home',
                ),
            ),
            "required": ["board"],
        },
        trains,
        title="Next trains",
        summary="Next trains from a saved board or any National Rail, Tube, DLR, Overground or Elizabeth line station.",
        phrases=("next trains from {board}", "when's my train", "next train from {board}"),
        kind="query",
    ),
    Tool(
        "train_stops",
        "The stops a train (or London bus) has still to make, with expected times. Pick the service by its time "
        "(e.g. 07:58) and/or a word from its destination; with neither it is the next one from that station.",
        {
            "type": "object",
            "properties": _props(
                board=("string", "a saved board's id or name, or a station name or CRS code, e.g. 'Stoneleigh' or 'SNL'"),
                time=("string", "the departure time to look at, 24-hour HH:MM, e.g. 07:58"),
                destination=("string", "a word from where it is going, e.g. 'Waterloo'"),
                **LOCATE_PROPS,
                place=("string", 'id of a saved place to measure "nearest" from when two stations share a name'),
            ),
            "required": ["board"],
        },
        train_stops,
        title="Where a train calls",
        summary="The later stops of a train or London bus, with expected times.",
        phrases=("where does the next train from {board} stop", "what stops does the train from {board} make"),
        kind="query",
    ),
    Tool(
        "trains_home",
        "The next trains from the station nearest where you are to the station nearest home (or another station), "
        "only those that call there, with when they arrive. Needs your location (lat and lon, or a postcode).",
        {
            "type": "object",
            "properties": _props(
                to=("string", "the destination station, a name or code; default: the station nearest home"),
                count=("integer", "how many trains, default 3"),
                **LOCATE_PROPS,
                place=("string", "id of a saved place to start from instead of a point"),
            ),
            "required": [],
        },
        trains_home,
        title="Check trains home",
        summary="The next trains from the station nearest you to the station nearest home.",
        phrases=("check trains home", "next train home", "when is the next train home"),
        kind="query",
    ),
]
