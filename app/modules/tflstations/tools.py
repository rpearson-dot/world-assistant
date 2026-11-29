"""The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

Declared on the module (provides "assistant.tools"); app/assistant.py gathers them."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import HTTPException, Request

from app.assistant_base import (
    LOCATE_PROPS,
    Tool,
    ToolError,
    _locate,
    _props,
    _wrap,
    call_route,
)

log = logging.getLogger("wa.stations")


def _closure_text(items: list[dict[str, Any]]) -> str:
    if not items:
        return "No lifts, escalators or entrances reported closed."
    return (
        "Closed now: "
        + " ".join(
            f"{i['description'].rstrip('.')}."
            + (f" (until {i['until'][:10]})" if i.get("until") else "")
            for i in items[:4]
        )
        + (f" And {len(items) - 4} more." if len(items) > 4 else "")
    )


async def _rail_near(request: Request, lat: float, lon: float, km: float) -> list[dict[str, Any]]:
    """Stations of any kind of railway near a point, from NaPTAN: a station once, nearest first."""
    from app.modules.naptan.stops import near as stops_near

    try:
        r = await call_route(
            stops_near, request, lat=lat, lon=lon, radius_km=km, kind="rail", limit=40
        )
    except HTTPException:
        return []
    except Exception:
        log.warning("rail stops near %s,%s unavailable", lat, lon, exc_info=True)
        return []
    stops = [x for x in r["stops"] if x.get("stop_type") == "RLY"] or r[
        "stops"
    ]  # the station, not its entrances
    seen: set[str] = set()
    out = []
    for x in stops:
        name = x["name"].removesuffix(" Rail Station").removesuffix(" Station")
        if name.lower() not in seen:
            seen.add(name.lower())
            out.append({"name": name, "km": x["km"], "id": x["id"]})
    return out[:6]


async def _by_name(
    request: Request, name: str, args: dict[str, Any], ref: tuple[float, float] | None = None
) -> dict[str, Any]:
    from app.modules.tfl.tfl import rail_stations_named
    from app.modules.tflstations.stations import one, search

    found = await _wrap(call_route(search, request, name, 3))
    if found["stations"]:
        st = await _wrap(one(found["stations"][0]["id"], request))
        fac = st["facilities"].get("Facility", {})
        has = ", ".join(f"{k.lower()} {v}" if v not in ("yes", "Yes") else k.lower()
                        for k, v in fac.items() if k in ("Lifts", "Toilets", "Escalators", "Car park") and v)  # fmt: skip
        head = (f"{st['name']}" + (f", zone {st['zone']}" if st.get("zone") else "")
                + (f": {', '.join(st['lines'][:6])}." if st["lines"] else ".")
                + (f" {st['entrances']} entrances, {st['platforms']} platforms." if st["entrances"] else "")
                + (f" Has {has}." if has else "") + (f" Step-free: {st['step_free']}." if st.get("step_free") else ""))  # fmt: skip
        items = (
            st["closures"]
            if not args.get("lifts_only")
            else [c for c in st["closures"] if c["kind"] in ("lift", "step_free")]
        )
        return {"text": f"{head} {_closure_text(items)}", "data": st}
    # not a TfL station: National Rail, anywhere in Great Britain, nearest first when a name is shared
    from app.modules.tfl.tfl import default_ref
    from app.nearest import best_group, clear_winner

    group = best_group(await rail_stations_named(request, name, ref or await default_ref(request)))
    winner = clear_winner(group)
    if winner:
        bits = [
            b
            for b in (
                winner.get("where"),
                f"{winner['km']:g} km away" if winner.get("km") is not None else "",
            )
            if b
        ]
        away = f" ({', '.join(bits)})" if bits else ""
        others = [g for g in group if g is not winner][:3]
        more = (
            (
                " Other stations with that name: "
                + ", ".join(
                    f"{g['name']} ({g['crs']})" + (f", {g['where']}" if g.get("where") else "")
                    for g in others
                )
                + "."
            )
            if others
            else ""
        )
        return {"text": f"{winner['name']} ({winner['crs']}){away} is a National Rail station. I have lifts, facilities and "
                        f"closures only for TfL stations; ask for the trains there for its departures.{more}",
                "data": {"source": "nr", "stations": [winner, *others]}}  # fmt: skip
    if group:
        listed = " ".join(f"{i + 1}) {g['name']} ({g['crs']})" + (f", {g['where']}" if g.get("where") else "")
                          + (f", {g['km']:g} km away" if g.get("km") is not None else "") + "."
                          for i, g in enumerate(group[:6]))  # fmt: skip
        return {"text": f"More than one National Rail station matches {name!r}. Which did you mean? {listed} "
                        "I have lifts, facilities and closures only for TfL stations.",
                "data": {"source": "nr", "stations": group[:6], "needs_choice": True}}  # fmt: skip
    from app.modules.tfl.tfl import NR_NEEDS_CODE, rail_names_in_naptan

    named = await rail_names_in_naptan(request, name)
    if named:
        return {
            "text": f"{', '.join(named)}: a railway station, but I have no lift or closure data for it "
            f"(TfL stations only). {NR_NEEDS_CODE}",
            "data": {"source": "naptan", "stations": named},
        }
    if not found["loaded"]:
        return {
            "text": "TfL's station data has not been loaded yet, and National Rail did not answer.",
            "data": found,
        }
    return {"text": f"No station matches {name!r}, on TfL (Underground, Overground, DLR, Elizabeth line, tram) or "
                    "National Rail.", "data": found}  # fmt: skip


async def station_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.tflstations.stations import alerts, near

    name = str(args.get("name") or "").strip()
    if name:
        ref = None
        if any(args.get(k) is not None for k in ("lat", "lon", "postcode", "place")):
            try:
                _l, lat0, lon0 = await _locate(request, args)
                ref = (lat0, lon0)
            except (ToolError, HTTPException):
                ref = None
        return await _by_name(request, name, args, ref)
    if args.get("everywhere") and not (
        args.get("place") or args.get("postcode") or args.get("lat") is not None
    ):
        r = await _wrap(alerts(request, None, bool(args.get("lifts_only"))))
        return {"text": f"{r['count']} closures across TfL stations now.", "data": r}
    label, lat, lon = await _locate(
        request, args, "Say which station, or give a postcode or lat and lon"
    )
    km = float(args.get("km") or 2)
    r = await _wrap(call_route(near, request, None, km, 8, lat=lat, lon=lon))
    rail = await _rail_near(request, lat, lon, km)
    lines = []
    for st in r["stations"]:
        items = [
            c
            for c in st["closures"]
            if not args.get("lifts_only") or c["kind"] in ("lift", "step_free")
        ]
        lines.append(
            f"{st['name']} ({st['km']} km): "
            + (_closure_text(items) if items else "nothing closed")
        )
    tfl_names = {st["name"].lower() for st in r["stations"]}
    others = [x for x in rail if x["name"].lower() not in tfl_names]
    parts = []
    if lines:
        parts.append("TfL: " + "; ".join(lines))
    if others:
        parts.append("Railway stations: " + ", ".join(f"{x['name']} ({x['km']:.1f} km)" for x in others)
                     + " (I have lift and closure information only for TfL stations)")  # fmt: skip
    if not parts:
        return {"text": f"No stations within {km:g} km of {label}.", "data": {**r, "rail": rail}}
    return {"text": f"Near {label}: " + ". ".join(parts) + ".", "data": {**r, "rail": rail}}


TOOLS: list[Tool] = [
    Tool(
        "station",
        "A station's details and what is closed there now: a TfL station's lines, zone, entrances, platforms, facilities "
        "(lifts, toilets, step-free) and closures, especially lifts out of service; a National Rail station anywhere in Great "
        "Britain is found by name; or the stations near a postcode, a point or a saved place.",
        {
            "type": "object",
            "properties": _props(
                name=(
                    "string",
                    "station name, e.g. Waterloo or Stoneleigh (the nearest to the place or point given, else home, when two share a name); omit to list stations near a place",
                ),
                **{k: v for k, v in LOCATE_PROPS.items()},
                place=("string", "id of a saved place; default: home, if one is saved"),
                km=("number", "how far from the place, default 2"),
                lifts_only=("boolean", "only lift and step-free closures"),
            ),
        },
        station_tool,
        title="Station info",
        summary="A station's lines and facilities, what's closed there now (TfL), or stations near a postcode or place.",
        phrases=("is the lift working at {name}", "step-free stations near {postcode}"),
        kind="query",
    ),
]
