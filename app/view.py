"""Which menu a page is served with: the administrator's or everyone's.

Everyone gets four tabs (Home, Tasks, Food, Out). An administrator gets the same and Admin. Who is asking comes from
app.people (the Tailscale login). When nobody can be told apart here at all (no Tailscale, or no administrator recognised yet
by a login in People), the whole menu is shown, as before: otherwise an install would lose its way in.

The same question decides who may only look (looks_only, asked by app/auth.py): where people can be told apart, someone who
cannot be may read and not change. A known person is not refused by role yet; that is separate work. With Tailscale down, an
administrator signs in for one tab with the main token at /signin (app/menu_page.py).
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
SEEN = "people.admin_recognised"  # an administrator has opened it at the Tailscale address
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
    apps: bool = True  # whether there is anything on the Apps page for them (app/apps.py); an administrator can always add one


def key(person_id: str) -> str:
    return f"menu.{person_id}"


def forget() -> None:
    _tell.update(at=-1e9, value=False, noted=False)
    _extras.clear()


async def _can_tell(engine: Any) -> bool:
    """Whether this install can tell people apart: an administrator has a login in People and has been recognised by it at least
    once (SEEN). Without that proof a mistyped login, or a Tailscale that passes no login on, would shut everyone out."""
    from sqlalchemy import text

    from app.config import get_settings
    from app.people import store

    s = get_settings()
    if not (s.tailscale_proxy and s.tailnet_web_no_token):
        return False
    if time.monotonic() - _tell["at"] > CACHE_S:
        async with engine.connect() as conn:
            seen = (await conn.execute(text("SELECT 1 FROM app_setting WHERE key = :k"), {"k": SEEN})).first() is not None
            _tell.update(at=time.monotonic(), value=seen and await store.an_admin_has_a_login(conn))
    return bool(_tell["value"])


async def _note_admin(engine: Any) -> None:
    """Remember that an administrator was recognised: from now on, whoever cannot be may only look."""
    from sqlalchemy import text

    if _tell.get("noted"):
        return
    async with engine.begin() as conn:
        await conn.execute(text("INSERT INTO app_setting (key, value, updated_at) VALUES (:k, 'true'::jsonb, now()) ON CONFLICT (key) DO NOTHING"), {"k": SEEN})
    _tell.update(noted=True, at=-1e9)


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


async def _any_apps(engine: Any, person: Any) -> bool:
    """Apps for them? A fault here leaves the page out of the menu and nothing more."""
    from app import apps

    try:
        return await apps.any_for(engine, person)
    except Exception as exc:  # noqa: BLE001
        log.info("menu: could not tell whether there are apps to show: %s", exc)
        return False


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
            return View(admin=False, extras=frozenset(), why="unmatched" if from_tailnet(request) else "unknown",
                        apps=await _any_apps(engine, None))
        if p.is_admin:
            await _note_admin(engine)
        hit = _extras.get(p.id)
        if hit is None or time.monotonic() - hit[0] > CACHE_S:
            got = await saved_extras(engine, p.id)
            # nobody has chosen: an administrator keeps every page, everyone else starts with the four plain tabs
            if got is None and not p.is_admin:
                got = frozenset()
            hit = (time.monotonic(), got)  # type: ignore[assignment]
            _extras[p.id] = hit  # type: ignore[assignment]
        return View(admin=p.is_admin, name=p.name, extras=hit[1], why="known", apps=p.is_admin or await _any_apps(engine, p))  # type: ignore[index]
    except Exception as exc:  # noqa: BLE001 - the menu must never be why a page fails
        log.warning("menu: could not tell whose menu to show: %s", exc)
        return View()


async def looks_only(request: Any) -> bool:
    """Whether whoever is asking, without a token, may only look: people can be told apart here, and they cannot be."""
    from app.people import identify

    engine = getattr(request.app.state, "engine", None)
    if engine is None or await identify(request) is not None:
        return False
    try:
        return await _can_tell(engine)
    except Exception as exc:  # noqa: BLE001 - no database: nothing can be changed without it either
        log.warning("could not tell whether changes need a login: %s", exc)
        return False


class Viewer:
    """ASGI middleware: works out the view once for each page, where the page is built without waiting on the database."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "http" and scope.get("method") == "GET" and not scope["path"].startswith(NOT_PAGES):
            request = Request(scope)
            request.state.wa_view = await of(request)
        await self.inner(scope, receive, send)
