"""What every assistant tool is built from: the core's (app/assistant.py, app/assistant_more.py) and each module's
(app/modules/<id>/tools.py). Part of the module SDK (docs/module-sdk.md)."""

from __future__ import annotations

import inspect
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException, Request
from fastapi.params import Depends as _Depends
from fastapi.params import Param as _Param
from pydantic.fields import FieldInfo as _FieldInfo
from pydantic_core import PydanticUndefined
from sqlalchemy import text

from app.places import place_or_default

KM_PER_MILE = 1.609344


class ToolError(Exception):
    pass


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict[str, Any]
    run: Callable[[Request, dict[str, Any]], Awaitable[dict[str, Any]]]
    # App-Intent metadata (for /v1/capabilities and an iOS Siri bridge). Optional on the type so existing positional
    # constructions stay valid; the enforcement test (tests/test_capabilities.py) requires them on every tool.
    title: str = ""  # a short label, e.g. "Air quality near a place"
    summary: str = ""  # one line of what it can do, shown to the user in the app
    phrases: tuple[
        str, ...
    ] = ()  # sample things to say, {slots} matching the schema, e.g. "air quality at {place}"
    kind: str = "query"  # "query" reads/answers; "action" changes something in the real world
    siri_safe: bool = True  # a read, or a safe action; False = a change that should confirm first
    # While the key/feed named in `feed` is switched off, show `plain` as the description and leave out the `drop`
    # arguments, so the tool does not talk about what is off.
    feed: str = ""
    plain: str = ""
    drop: tuple[str, ...] = ()


def tool_view(t: Tool) -> tuple[str, dict[str, Any]]:
    """The description and schema to show for a tool now: the plain ones while its feed is switched off."""
    from app import feeds

    if not (t.feed and feeds.is_off(t.feed)):
        return t.description, t.schema
    props = {k: v for k, v in t.schema.get("properties", {}).items() if k not in t.drop}
    return t.plain or t.description, {**t.schema, "properties": props}


def _props(**fields: tuple[str, str]) -> dict[str, Any]:
    return {k: {"type": t, "description": d} for k, (t, d) in fields.items()}


def _need(args: dict[str, Any], key: str) -> str:
    v = args.get(key)
    if not isinstance(v, str) or not v.strip():
        raise ToolError(f"Missing {key!r}. Try list_options to see what is set up.")
    return v.strip()


def call_route(fn: Callable[..., Awaitable[Any]], *args: Any, **kwargs: Any) -> Awaitable[Any]:
    """Call a web route's function from a tool, the way FastAPI would: any parameter not given gets its declared
    default. Called directly, a parameter written ``x: float | None = Query(None, ...)`` would otherwise arrive as
    the ``Query`` object itself (never None, never a number), and the route misreads it. A parameter with no
    default, or a ``Depends``, is left for the caller to pass."""
    sig = inspect.signature(fn)
    bound = sig.bind_partial(*args, **kwargs)
    for name, param in sig.parameters.items():
        if name in bound.arguments or isinstance(param.default, _Depends):
            continue
        d = param.default
        if isinstance(d, (_Param, _FieldInfo)):
            if d.default_factory is not None:
                bound.arguments[name] = d.default_factory()  # type: ignore[call-arg]
            elif d.default is not PydanticUndefined and d.default is not Ellipsis:
                bound.arguments[name] = d.default
    return fn(*bound.args, **bound.kwargs)


async def _wrap(coro: Awaitable[Any]) -> Any:
    try:
        return await coro
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from exc


def _miles(km: float) -> str:
    m = km / KM_PER_MILE
    return f"{m:.1f} mile{'s' if round(m, 1) != 1 else ''}"


def _ids(rows: Any) -> list[str]:
    return [r[0] for r in rows]


async def _point(request: Request, place: str | None) -> tuple[str, float, float]:
    """A saved place's name and position (the default place when none is given)."""
    pid = await _wrap(place_or_default(request, place or None))
    async with request.app.state.engine.connect() as conn:
        row = (
            await conn.execute(text("SELECT name, lat, lon FROM place WHERE id = :p"), {"p": pid})
        ).first()
    if row is None:
        raise ToolError(f"No saved place {pid!r}. Try list_options.")
    return str(row[0]), float(row[1]), float(row[2])


async def _locate(
    request: Request, args: dict[str, Any], ask: str = "Give a postcode, or lat and lon"
) -> tuple[str, float, float]:
    """Where to look, without needing a saved place: ``lat`` and ``lon``, else a ``postcode``, else a saved ``place``,
    else the default saved place. Says what to give when nothing is saved and nothing was given."""
    if args.get("lat") is not None and args.get("lon") is not None:
        try:
            return "that point", float(args["lat"]), float(args["lon"])
        except (TypeError, ValueError) as exc:
            raise ToolError("lat and lon should be numbers") from exc
    if args.get("postcode"):
        lat, lon = await _point_of(request, {"postcode": args["postcode"]})
        return str(args["postcode"]).upper(), lat, lon
    try:
        return await _point(request, args.get("place"))
    except (ToolError, HTTPException) as exc:
        if args.get("place"):
            raise
        raise ToolError(f"{ask} (no place is saved to start from).") from exc


async def default_ref(request: Request) -> tuple[float, float] | None:
    """The default saved place as a point, to measure "nearest" from; None when no place is saved."""
    try:
        _label, lat, lon = await _point(request, None)
    except Exception:  # noqa: BLE001 - nothing saved: rank without distance
        return None
    return lat, lon


LOCATE_PROPS: dict[str, tuple[str, str]] = {
    "postcode": ("string", "a UK postcode to look near, instead of a saved place"),
    "lat": ("number", "with lon: look near this point, instead of a saved place"),
    "lon": ("number", "longitude"),
}


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40]


PLACE = ("string", "id of a saved place; default: home")


async def _point_of(request: Request, args: dict[str, Any]) -> tuple[float, float]:
    """A saved place's or a postcode's point."""
    from app.geo import local_postcode

    if args.get("place"):
        from sqlalchemy import text as _text

        async with request.app.state.engine.connect() as c:
            want = str(args["place"]).lower()
            for r in await c.execute(_text("SELECT id, name, lat, lon FROM place")):
                if want in (str(r.id).lower(), str(r.name).lower()):
                    return float(r.lat), float(r.lon)
        raise ToolError(f"No saved place called {args['place']!r}")
    pc = str(args.get("postcode") or "").strip()
    if not pc:
        raise ToolError("Give lat and lon, a postcode, or a saved place")
    got = await local_postcode(request.app.state.engine, pc)
    if got is None:
        from app.geo import PostcodeError, lookup_postcode

        try:
            got = await lookup_postcode(pc)
        except PostcodeError as exc:
            raise ToolError(f"Could not find the postcode {pc!r} ({exc})") from exc
    return got.lat, got.lon
