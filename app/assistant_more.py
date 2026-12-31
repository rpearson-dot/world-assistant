"""More of the core's assistant tools: bank holidays, and adding places and trips. They join the tools in
app/assistant.py (served over MCP at /mcp and to Siri at /v1/ask). Each module's own tools are in its folder
(app/modules/<id>/tools.py) and are gathered from the registry.

Some act, not just answer: add_to_list, price_list, send_to_basket, tick_off_order, clear_list, add_place and add_trip. None of them spends money:
the basket is filled, never checked out; places and trips are World Assistant's own records.
"""

from __future__ import annotations

import re
from typing import Any

from fastapi import HTTPException, Request
from sqlalchemy import text

from app.assistant_base import Tool, ToolError, _need, _props, _slug, _wrap

# --- adding ------------------------------------------------------------------------------------------------------


def _near(args: dict[str, Any]) -> tuple[float, float] | None:
    """The caller's current position, if sent, to bias a place search towards nearby matches."""
    lat, lon = args.get("near_lat"), args.get("near_lon")
    if lat is None or lon is None:
        return None
    try:
        return float(lat), float(lon)
    except (TypeError, ValueError):
        return None


def _by_distance(hits: list[Any], ref: tuple[float, float] | None) -> list[dict[str, Any]]:
    """Candidates with their distance from `ref` (km). The search's own order says how well each fits what was asked, so
    differently named places keep it; places with the same name (a dozen Springfield Roads) go nearest first."""
    from app.geoquery import haversine_km

    rows = [{"label": h.label, "lat": h.lat, "lon": h.lon, "postcode": h.postcode, "kind": h.kind,
             "km": round(haversine_km(ref, (h.lat, h.lon)), 1) if ref else None} for h in hits]  # fmt: skip
    if not ref:
        return rows
    first: dict[str, int] = {}
    for i, r in enumerate(rows):
        first.setdefault(_head(r["label"]), i)
    return sorted(rows, key=lambda r: (first[_head(r["label"])], r["km"]))


def _head(label: str) -> str:
    """A candidate's own name: "Springfield Road, Whitton" -> "springfield road"."""
    return label.split(",")[0].strip().lower()


def _candidates(hits: list[Any]) -> list[dict[str, Any]]:
    return [
        {"label": h.label, "lat": h.lat, "lon": h.lon, "postcode": h.postcode, "kind": h.kind}
        for h in hits
    ]


def _candidate_lines(hits: list[Any]) -> str:
    return "; ".join(
        f"{i + 1}) {h.label}" + (f" ({h.postcode})" if h.postcode else "")
        for i, h in enumerate(hits)
    )


def _rows_lines(rows: list[dict[str, Any]]) -> str:
    return " ".join(f"{i + 1}) {r['label']}" + (f" ({r['postcode']})" if r.get("postcode") else "")
                    + (f", {r['km']:g} km away" if r.get("km") is not None else "") + "." for i, r in enumerate(rows))  # fmt: skip


def _clear_nearest(rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The candidate to take without asking: the only one, or one within 25 km that is at least three times nearer
    than the next. Otherwise None, and the person is asked which."""
    from app.nearest import CLEAR_FACTOR, NEAR_KM

    if len(rows) == 1:
        return rows[0]
    if len({_head(r["label"]) for r in rows}) > 1:
        return None  # different things (an arena and some phone shops): the person says which
    if (
        len(rows) > 1
        and rows[0]["km"] is not None
        and rows[0]["km"] <= NEAR_KM
        and rows[1]["km"] >= CLEAR_FACTOR * max(rows[0]["km"], 0.5)
    ):
        return rows[0]
    return None


async def search_place_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.config import get_settings
    from app.geo import GeocodeError, search_places

    query = _need(args, "query")
    saved = await _saved_matches(
        request, query
    )  # what you have already saved answers first, with no outside lookup
    exact = [h for h in saved if h["exact"]]
    if exact:
        return {"text": "Already saved: " + "; ".join(f"{h['label']} (saved as {h['id']})" for h in exact) + ".",
                "data": {"saved": exact, "candidates": []}}  # fmt: skip
    tried: list[str] = []
    from app.assistant_base import default_ref

    ref = _near(args) or await default_ref(
        request
    )  # the caller's position, else home: nearer matches come first
    try:
        hits = await search_places(
            query, near=ref, base_url=get_settings().geocoder_url, tried=tried
        )
    except GeocodeError as exc:
        raise ToolError(f"Place search is unavailable right now ({exc}).") from exc
    mine = (
        (
            "Saved places that match: "
            + "; ".join(f"{h['label']} (saved as {h['id']})" for h in saved)
            + ". "
        )
        if saved
        else ""
    )
    if not hits:
        also = f" I also tried {', '.join(repr(t) for t in tried[1:])}." if len(tried) > 1 else ""
        return {"text": mine + f"I couldn't find anywhere matching {query!r}.{also} Try the name and the town, "
                        "or a postcode.", "data": {"saved": saved, "candidates": [], "tried": tried}}  # fmt: skip
    rows = _by_distance(hits, ref)
    pick = _clear_nearest(rows)
    data = {"saved": saved, "candidates": rows, "tried": tried, "needs_choice": pick is None}
    if pick is not None:
        away = f", {pick['km']:g} km away" if pick.get("km") is not None else ""
        others = f" Others: {_rows_lines(rows[1:4])}" if len(rows) > 1 else ""
        return {"text": mine + f"Found {pick['label']}" + (f" ({pick['postcode']})" if pick.get("postcode") else "") + away
                + f".{others} To save it, add it as a place with its lat and lon.", "data": data}  # fmt: skip
    where = (
        ""
        if ref
        else " (Tell me roughly where you are, or add the town, and I can pick the nearest.)"
    )
    return {"text": mine + f"More than one place matches {query!r}. Which did you mean? {_rows_lines(rows[:6])}{where}",
            "data": data}  # fmt: skip


async def _saved_matches(request: Request, query: str) -> list[dict[str, Any]]:
    """Saved places whose name or id contains the words asked for (``exact``: is exactly them)."""
    q = query.strip().lower()
    for lead in ("the ", "my "):
        q = q.removeprefix(lead)
    if not q:
        return []
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(
            text("SELECT id, name, lat, lon FROM place WHERE lower(name) LIKE :q OR lower(id) LIKE :q ORDER BY name LIMIT 5"),
            {"q": f"%{q}%"})).all()  # fmt: skip
    return [
        {
            "id": r.id,
            "label": r.name,
            "lat": r.lat,
            "lon": r.lon,
            "exact": q in (r.id.lower(), r.name.lower()),
        }
        for r in rows
    ]


async def add_place_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.config import get_settings
    from app.geo import GeocodeError, search_places
    from app.places import PlaceIn, put_place

    name = _need(args, "name")
    postcode = str(args.get("postcode") or "") or None
    lat, lon = args.get("lat"), args.get("lon")
    # No postcode and no coordinates: treat the name (or an explicit query) as a described place and look it up.
    if not postcode and (lat is None or lon is None):
        query = str(args.get("query") or name)
        try:
            hits = await search_places(
                query, near=_near(args), base_url=get_settings().geocoder_url
            )
        except GeocodeError as exc:
            raise ToolError(
                f"Place search is unavailable right now ({exc}). Give a postcode, or lat and lon."
            ) from exc
        if not hits:
            raise ToolError(
                f"I couldn't find a place matching {query!r}. Add the town, or give a postcode."
            )
        if len(hits) > 1:
            return {"text": f"More than one match for {query!r}: {_candidate_lines(hits)}. "
                            "Say which, then add that one with its lat and lon.",
                    "data": {"candidates": _candidates(hits)}}  # fmt: skip
        hit = hits[0]
        lat, lon = hit.lat, hit.lon
        # The name was itself the search text (no separate label or id given): adopt the matched place's name.
        if not args.get("id") and not args.get("query"):
            name = hit.label.split(",")[0].strip() or name
    pid = _slug(str(args.get("id") or name))
    if not pid:
        raise ToolError("Give the place a name with a letter or digit in it.")
    async with request.app.state.engine.connect() as conn:
        exists = (await conn.execute(text("SELECT 1 FROM place WHERE id = :p"), {"p": pid})).first()
    if exists and not args.get("replace"):
        raise ToolError(
            f"A place {pid!r} is already saved. Say replace to change it, or give another name."
        )
    try:
        body = PlaceIn(name=name, kind=str(args.get("kind") or "other"), postcode=postcode,
                       lat=float(lat) if lat is not None else None, lon=float(lon) if lon is not None else None)  # fmt: skip
    except ValueError as exc:
        raise ToolError(f"That place is not right: {exc}") from exc
    r = await _wrap(put_place(pid, body, request))
    return {
        "text": f"Saved {name} as {pid}"
        + (f", at {r['postcode']}" if r.get("postcode") else "")
        + ".",
        "data": r,
    }


async def add_trip_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.places import TripIn, build_route, put_trip

    a, b = _need(args, "from_place"), _need(args, "to_place")
    tid = _slug(str(args.get("id") or f"{a}-to-{b}"))
    r = await _wrap(
        put_trip(tid, TripIn(from_place=a, to_place=b, name=args.get("name") or None), request)
    )
    try:
        route = await build_route(tid, request)
        extra = (f" Routed: {route.get('distance_km', 0):.0f} km." if isinstance(route, dict) and route.get("distance_km")
                 else " Routed.")  # fmt: skip
    except HTTPException as exc:
        extra = f" It is saved, but not routed yet ({exc.detail}), so road conditions and costs wait for a route."
    return {"text": f"Saved the trip {r.get('name') or tid} as {tid}.{extra}", "data": r}


# --- Bank holidays ---------------------------------------------------------------------------------------------------
async def bank_holidays_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from datetime import date as _date

    from app.bankholidays import upcoming

    r = await _wrap(upcoming(request))
    nxt = r["next"][: int(args.get("count") or 3)]
    say = "; ".join(
        f"{_date.fromisoformat(x['date']).strftime('%A %-d %B %Y')}: {x['title']}" for x in nxt
    )
    head = f"Today is {r['today']}. " if r.get("today") else ""
    return {
        "text": head
        + (f"The next bank holidays: {say}." if say else "No bank holidays are listed ahead."),
        "data": r,
    }


async def what_it_did_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from datetime import timedelta

    from app import actions
    from app.clock import now, zone

    days = max(1, min(int(args.get("days") or 2), 30))
    since, words = now() - timedelta(days=days), [w for w in str(args.get("about") or "").lower().split() if w not in ("the", "my", "a")]
    got: list[dict[str, Any]] = []
    before = None
    for _ in range(10):  # a page at a time, back to the day asked for
        page = await actions.list_actions(request, by_itself=bool(args.get("by_itself")), limit=300, before=before)
        got += [a for a in page["actions"] if a["at"] >= since]
        before = page["next"]
        if not before or page["actions"][-1]["at"] < since:
            break
    hits = [a for a in got if all(re.search(rf"\b{re.escape(w)}", f"{a['what']} {a['why']} {a['name']} {a['module']}".lower()) for w in words)]
    span = "the last day" if days == 1 else f"the last {days} days"
    if not hits:
        return {"text": f"Nothing{' about ' + str(args['about']) if words else ''} is noted in {span}.", "data": {"actions": []}}
    zone = zone()
    lines = []
    for a in hits[:12]:
        t = a["at"].astimezone(zone)
        lines.append(f"{t:%a} {t.day} {t:%b} {t:%H:%M}: " + ("did not work: " if not a["ok"] else "") + a["what"] + (f", because {a['why']}" if a["why"] else "")
                     + (f" (asked by {a['who']})" if a["who"] else "") + (f" [{a['detail']}]" if not a["ok"] and a["detail"] else ""))  # fmt: skip
    more = f"\n{len(hits) - 12} more before that." if len(hits) > 12 else ""
    return {"text": "\n".join(lines) + more, "data": {"actions": [{**a, "at": a["at"].isoformat()} for a in hits[:100]]}}


MORE: list[Tool] = [
    Tool(
        "bank_holidays",
        "The next UK bank holidays (from GOV.UK), and whether today is one.",
        {"type": "object", "properties": _props(count=("integer", "how many, default 3"))},
        bank_holidays_tool,
        title="Next bank holidays",
        summary="The next UK bank holidays, and whether today is one.",
        phrases=("when's the next bank holiday", "is today a bank holiday"),
        kind="query",
    ),
    Tool(
        "search_place",
        "Find a described place (e.g. 'the O2 in London') and get a few candidates to choose from. "
        "Nearer matches come first (measured from near_lat and near_lon, else home); if it is not clear which is meant, it asks which. Nothing is saved.",
        {
            "type": "object",
            "properties": _props(
                query=("string", "what to look for, e.g. 'the O2 in London'"),
                near_lat=("number", "the caller's latitude, to prefer nearby matches"),
                near_lon=("number", "the caller's longitude"),
            ),
            "required": ["query"],
        },
        search_place_tool,
        title="Find a place",
        summary="Searches for a described place and returns candidates to pick from.",
        phrases=("find {query}", "where is {query}"),
        kind="query",
    ),
    Tool(
        "add_place",
        "Save a new place. Give a postcode, or lat and lon, or just describe it (e.g. 'the O2 in "
        "London') and it is looked up; if more than one match, you are asked which. Pass near_lat/near_lon to prefer "
        "nearby matches.",
        {
            "type": "object",
            "properties": _props(
                name=("string", "what to call it, e.g. Mum's"),
                postcode=("string", "UK postcode"),
                lat=("number", "latitude, instead of a postcode"),
                lon=("number", "longitude"),
                query=("string", "describe the place to look up, if no postcode or coordinates"),
                near_lat=("number", "the caller's latitude, to prefer nearby matches"),
                near_lon=("number", "the caller's longitude"),
                kind=("string", "home, work, school, family or other"),
                id=("string", "optional id; default made from the name"),
                replace=("boolean", "change a place already saved under that id"),
            ),
            "required": ["name"],
        },
        add_place_tool,
        title="Save a place",
        summary="Saves a new place by postcode, coordinates or a described name, so other features can use it.",
        phrases=("save {name} as a place", "add a place called {name}"),
        kind="action",
    ),
    Tool(
        "add_trip",
        "Save a trip between two saved places and route it, for road conditions, chargers along it and cost.",
        {
            "type": "object",
            "properties": _props(
                from_place=("string", "id of the start place"),
                to_place=("string", "id of the end place"),
                name=("string", "optional name"),
                id=("string", "optional id"),
            ),
            "required": ["from_place", "to_place"],
        },
        add_trip_tool,
        title="Save a trip",
        summary="Saves and routes a trip between two saved places, for road conditions, chargers and cost.",
        phrases=("save a trip from {from_place} to {to_place}", "add a trip to {to_place}"),
        kind="action",
    ),
    Tool(
        "what_it_did",
        "What World Assistant did in the house and why, newest first: a charge started or stopped, a room warmed early, a valve moved, the hot water or the air "
        "conditioning changed. Says who asked, or that it decided by itself, and what did not work. Filter by words such as car, heating or a room.",
        {
            "type": "object",
            "properties": _props(
                about=("string", "only what mentions this, e.g. car, hot water, kitchen"),
                days=("integer", "how far back, default 2, at most 30"),
                by_itself=("boolean", "only what it decided itself, not what someone asked for"),
            ),
        },
        what_it_did_tool,
        title="What it did and why",
        summary="What World Assistant changed in the house, when and why",
        phrases=("why did the car start charging", "what did World Assistant do today", "why did the heating come on"),
        kind="query",
    ),
]
