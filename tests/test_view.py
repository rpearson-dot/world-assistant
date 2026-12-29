"""Whose menu a page is served with (app/view.py): four tabs for everyone, and Admin for an administrator."""

from __future__ import annotations

import re
from types import SimpleNamespace as NS
from typing import Any

import pytest
from starlette.requests import Request

from app import pagestyle, view
from app.people import Person

ALL = frozenset(p[0] for p in pagestyle.PAGES)
HTML = "<html><head></head><body><!--NAV--><main><h1>X</h1></main></body></html>"


def page(v: view.View | None, here: str = "home", path: str = "/home") -> str:
    state = NS(wa_view=v) if v else NS()
    req = NS(state=state, url=NS(path=path), headers={}, query_params={}, client=None)
    return pagestyle.themed(HTML, here, req)  # type: ignore[arg-type]


def tabs(html: str) -> list[str]:
    return re.findall(r'data-g="\w+">.*?<span>(.*?)</span>', html.split('<nav class="tabs"')[1].split("</nav>")[0])


USER = view.View(admin=False, name="Person B", extras=frozenset(), why="known")
ADMIN = view.View(admin=True, name="Person A", extras=None, why="known")


def test_a_user_has_four_tabs_and_nothing_of_admins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pagestyle, "installed_pages", lambda: (ALL, frozenset(), "World Assistant"))
    html = page(USER)
    assert tabs(html) == ["Home", "Tasks", "Food", "Out"]
    for path in ("/settings", "/logs", "/people", "/ha", "/networking", "/places"):
        assert f'href="{path}"' not in html, path
    assert 'href="/inbox"' not in html and "WA.admin=false" in html
    assert 'href="/menu">Person B<' in html
    assert tabs(page(ADMIN)) == ["Home", "Tasks", "Food", "Out", "Admin"] and "WA.admin=true" in page(ADMIN)


def test_a_person_adds_the_pages_they_use(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pagestyle, "installed_pages", lambda: (ALL, frozenset(), "World Assistant"))
    html = page(view.View(admin=False, extras=frozenset({"bikes"}), why="known"))
    assert 'href="/bikes"' in html and 'href="/graph"' not in html
    assert set(pagestyle.EXTRAS) <= pagestyle.for_view(ALL, ADMIN)  # an administrator who has not chosen keeps them all
    assert not set(pagestyle.EXTRAS) & pagestyle.for_view(ALL, view.View(extras=frozenset()))
    # the front door of a product installed on its own is not optional
    assert pagestyle.for_view(ALL, USER, frozenset({"bikes"})) & set(pagestyle.EXTRAS) == {"bikes"}


def test_a_user_is_not_shown_the_working_out_tabs() -> None:
    assert "Planner" not in pagestyle._subnav("energy", False)
    assert "/charger" in pagestyle._subnav("energy", False) and "Planner" in pagestyle._subnav("energy", True)
    assert "Route log" not in pagestyle._subnav("bus", False)


def test_someone_unknown_is_told_where_their_own_view_is(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import notify_jobs

    monkeypatch.setattr(notify_jobs, "page_link", lambda p: "https://wa.example.ts.net" + p)
    html = page(view.View(admin=False, extras=frozenset(), why="unknown"), path="/rooms")
    assert 'href="https://wa.example.ts.net/rooms"' in html and "Read only: sign in" in html
    assert "Read only: not recognised" in page(view.View(admin=False, extras=frozenset(), why="unmatched"))
    assert 'class="who"' not in page(None) and "Admin" in tabs(page(None))  # an install that cannot tell anyone: as before


async def _of(monkeypatch: pytest.MonkeyPatch, person: Person | None, can_tell: bool, tailnet: bool = False, saved: Any = None) -> view.View:
    async def identify(request: Any) -> Person | None:
        return person

    async def tell(engine: Any) -> bool:
        return can_tell

    async def extras(engine: Any, pid: str) -> Any:
        return saved

    view.forget()
    monkeypatch.setattr("app.people.identify", identify)
    monkeypatch.setattr("app.localnet.from_tailnet", lambda r: tailnet)
    async def note(engine: Any) -> None:
        return None

    async def some(engine: Any, p: Any) -> bool:
        return True

    monkeypatch.setattr(view, "_any_apps", some)
    monkeypatch.setattr(view, "_can_tell", tell)
    monkeypatch.setattr(view, "_note_admin", note)
    monkeypatch.setattr(view, "saved_extras", extras)
    return await view.of(NS(app=NS(state=NS(engine=object()))))


async def test_who_gets_which_view(monkeypatch: pytest.MonkeyPatch) -> None:
    a, b = Person("1", "Person A", "admin"), Person("2", "Person B", "user")
    assert await _of(monkeypatch, a, True) == view.View(True, "Person A", None, "known")
    assert await _of(monkeypatch, b, True) == view.View(False, "Person B", frozenset(), "known")
    assert (await _of(monkeypatch, b, True, saved=frozenset({"bikes"}))).extras == {"bikes"}
    assert await _of(monkeypatch, None, True) == view.View(False, "", frozenset(), "unknown")
    assert (await _of(monkeypatch, None, True, tailnet=True)).why == "unmatched"
    # nobody could be told apart, so hiding Admin would leave no way to it
    assert await _of(monkeypatch, None, False) == view.View()


async def test_a_fault_shows_the_whole_menu(monkeypatch: pytest.MonkeyPatch) -> None:
    async def broken(request: Any) -> None:
        raise RuntimeError("no database")

    monkeypatch.setattr("app.people.identify", broken)
    assert await view.of(NS(app=NS(state=NS(engine=object())))) == view.View()


async def test_only_pages_are_looked_up(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = []

    async def of(request: Request) -> view.View:
        seen.append(request.url.path)
        return USER

    async def inner(scope: Any, receive: Any, send: Any) -> None:
        got.append(scope.get("state", {}).get("wa_view"))

    got: list[Any] = []
    monkeypatch.setattr(view, "of", of)
    for method, path in (("GET", "/home"), ("GET", "/v1/setup"), ("GET", "/static/a.js"), ("POST", "/home")):
        await view.Viewer(inner)({"type": "http", "method": method, "path": path, "headers": [], "query_string": b"", "server": ("h", 80), "scheme": "http"}, None, None)
    assert seen == ["/home"] and got == [USER, None, None, None]


def test_no_page_shows_a_token_box() -> None:
    """The box is in every page's own HTML; the shell hides it whoever is asking. /signin is the one place to type a token."""
    import re as _re
    from pathlib import Path

    from fastapi.testclient import TestClient

    from app.localnet import HIDE_TOKEN_BOX
    from app.main import app

    found = {m for f in Path("app").rglob("*.py") for m in _re.findall(r'page_router\.get\("(/[^"{]*)"', f.read_text())}
    checked = 0
    for client in (("192.168.1.20", 5000), ("8.8.8.8", 5000)):  # at home, and from somewhere it does not know
        c = TestClient(app, client=client, base_url="http://192.168.1.10:8010")
        for path in sorted(found):
            r = c.get(path)
            if r.status_code == 200 and "text/html" in r.headers.get("content-type", "") and 'id="t"' in r.text:
                assert HIDE_TOKEN_BOX in r.text, path
                checked += 1
    assert checked > 80
    away = TestClient(app, client=("8.8.8.8", 5000), base_url="http://192.168.1.10:8010").get("/home").text
    assert 'href="/signin"' in away and "wa-stranger" in away
