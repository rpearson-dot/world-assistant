"""Which menu a page is served with: the administrator's or everyone's.

Everyone gets four tabs (Home, Tasks, Food, Out). An administrator gets the same and Admin. Who is asking comes from
app.people (the Tailscale login). When nobody can be told apart here at all (no Tailscale, or no administrator with a login in
People), the whole menu is shown, as before: otherwise an install would lose its way in.

This is only about what is shown. It refuses nothing: every address still answers as it did, so an administrator can always
open a page by its address when Tailscale is down. Refusing by role is separate work (docs/people-and-access.md).
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Any

from starlette.requests import Request

log = logging.getLogger("wa.view")

NOT_PAGES = ("/v1/", "/static/", "/healthz", "/readyz", "/mcp", "/sw.js", "/manifest", "/openapi")
CACHE_S = 30.0
_tell: dict[str, Any] = {"at": -1e9, "value": False}
_extras: dict[str, tuple[float, frozenset[str]]] = {}


@dataclass(frozen=True)
class View:
    admin: bool = True
    name: str = ""  # who it is, when it can be told
    extras: frozenset[str] | None = None  # the optional pages in this person's menu; None = all of them
    # known: a person in People. unknown: could be told apart at the Tailscale address, but not here. unmatched: a Tailscale
    # login that is nobody in People. open: nobody can be told apart on this install.
    why: str = "open"


def key(person_id: str) -> str:
    return f"menu.{person_id}"


def forget() -> None:
    _tell.update(at=-1e9, value=False)
    _extras.clear()


async def _can_tell(engine: Any) -> bool:
    """Whether this install can tell people apart, and an administrator would be one of them."""
    from app.config import get_settings
    from app.people import store

    s = get_settings()
    if not (s.tailscale_proxy and s.tailnet_web_no_token):
        return False
    if time.monotonic() - _tell["at"] > CACHE_S:
        async with engine.connect() as conn:
            _tell.update(at=time.monotonic(), value=await store.an_admin_has_a_login(conn))
    return bool(_tell["value"])


async def saved_extras(engine: Any, person_id: str) -> frozenset[str] | None:
    from sqlalchemy import text

    async with engine.connect() as conn:
        v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": key(person_id)})).scalar()
    v = json.loads(v) if isinstance(v, str) else v
    return frozenset(str(x) for x in v) if isinstance(v, list) else None


async def save_extras(engine: Any, person_id: str, pages: list[str]) -> None:
    from sqlalchemy import text

    async with engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"), {"k": key(person_id), "v": json.dumps(sorted(pages))})  # fmt: skip
    _extras.pop(person_id, None)


async def of(request: Any) -> View:
    """Whose menu to show. Never raises: with a doubt or a fault, the whole menu, as before."""
    from app.localnet import from_tailnet
    from app.people import identify

    try:
        engine = getattr(request.app.state, "engine", None)
        if engine is None:
            return View()
        p = await identify(request)
        if p is None:
            if not await _can_tell(engine):
                return View()
            return View(admin=False, extras=frozenset(), why="unmatched" if from_tailnet(request) else "unknown")
        hit = _extras.get(p.id)
        if hit is None or time.monotonic() - hit[0] > CACHE_S:
            got = await saved_extras(engine, p.id)
            # nobody has chosen: an administrator keeps every page, everyone else starts with the four plain tabs
            if got is None and not p.is_admin:
                got = frozenset()
            hit = (time.monotonic(), got)  # type: ignore[assignment]
            _extras[p.id] = hit  # type: ignore[assignment]
        return View(admin=p.is_admin, name=p.name, extras=hit[1], why="known")  # type: ignore[index]
    except Exception as exc:  # noqa: BLE001 - the menu must never be why a page fails
        log.warning("menu: could not tell whose menu to show: %s", exc)
        return View()


class Viewer:
    """ASGI middleware: works out the view once for each page, where the page is built without waiting on the database."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "http" and scope.get("method") == "GET" and not scope["path"].startswith(NOT_PAGES):
            request = Request(scope)
            request.state.wa_view = await of(request)
        await self.inner(scope, receive, send)
