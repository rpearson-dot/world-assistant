"""The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

Declared on the module (provides "assistant.tools"); app/assistant.py gathers them."""

from __future__ import annotations

from typing import Any

from fastapi import Request

from app.assistant_base import Tool, ToolError, _point_of, _props


async def _where(request: Request, args: dict[str, Any]) -> tuple[float, float]:
    lat, lon = args.get("lat"), args.get("lon")
    if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
        return float(lat), float(lon)
    return await _point_of(request, args)


async def who_is_behind_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.enrich import profile as P
    from app.modules.enrich.enrich import open_clients

    name = str(args.get("name") or "").strip()
    if len(name) < 2:
        raise ToolError("Which business or place? Give its name.")
    lat = lon = None
    if args.get("lat") is not None or args.get("postcode") or args.get("place"):
        lat, lon = await _where(request, args)
    async with open_clients(request.app.state.redis) as clients:
        d = await P.business_lookup(request.app.state.engine, clients, name, args.get("postcode"), lat, lon, args.get("town"))
    return {"text": d["text"], "data": {k: d[k] for k in ("name", "matches", "card", "charity", "owners", "press", "problems", "honest")}}


async def ownership_changes_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.enrich import store as S
    from app.modules.enrich.enrich import changes_words

    lat, lon = await _where(request, args)
    days = int(args.get("days") or 90)
    async with request.app.state.engine.connect() as conn:
        rows = await S.changes_near(conn, lat, lon, float(args.get("km") or 2.0), min(max(days, 1), 365), 15,
                                    ["ownership_signal"] if args.get("signals_only") else None)  # fmt: skip
    return {"text": changes_words(rows), "data": {"changes": rows}}


async def place_profile_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    from app.modules.enrich import profile as P
    from app.modules.enrich.enrich import open_clients

    lat, lon = await _where(request, args)
    async with open_clients(request.app.state.redis) as clients:
        d = await P.place_profile(request.app.state.engine, clients, lat, lon, args.get("postcode"))
    return {"text": d["text"], "data": {k: d[k] for k in ("constraints", "titles", "sales", "sales_summary", "changes", "businesses", "problems")}}


_PLACE = {"lat": ("number", "latitude"), "lon": ("number", "longitude"), "postcode": ("string", "a UK postcode instead"),
          "place": ("string", "a saved place's name instead")}  # fmt: skip

TOOLS: list[Tool] = [
    Tool(
        "who_is_behind",
        "Who is behind a business or venue: its Companies House entry (who controls it, its directors, what has changed lately), "
        "whether a company owns the premises, a charity entry, and newspaper coverage. A match from names and postcodes can be wrong.",
        {"type": "object", "properties": _props(name=("string", "the business's or venue's name"), town=("string", "its town"), **_PLACE), "required": ["name"]},
        who_is_behind_tool,
        title="Who is behind a business",
        summary="Look up who runs or owns a business or venue from the public registers and the press",
        phrases=("who is behind {name}", "who owns {name}", "who runs {name}"),
    ),
    Tool(
        "ownership_changes",
        "Recent changes in the companies and charities near a place, from the public registers, with possible changes of ownership first. "
        "A filing can come weeks after the event.",
        {"type": "object", "properties": _props(days=("integer", "how many days back, default 90"), km=("number", "how far, default 2"),
                                                signals_only=("boolean", "only possible changes of ownership"), **_PLACE)},
        ownership_changes_tool,
        title="Ownership changes nearby",
        summary="Recent changes of control or management in businesses near a place",
        phrases=("any ownership changes near {place}", "what has changed at businesses near {place}"),
    ),
    Tool(
        "place_profile",
        "What the public registers say about a place: planning constraints (conservation area, listed buildings, green belt, flood zone), "
        "company-owned land nearby, what properties nearby sold for (Land Registry Price Paid), and recent changes in the organisations there.",
        {"type": "object", "properties": _props(**_PLACE)},
        place_profile_tool,
        title="Place profile",
        summary="Planning constraints, who owns land nearby and what has changed, from public registers",
        phrases=("place profile for {place}", "what do the registers say about {place}"),
    ),
]
