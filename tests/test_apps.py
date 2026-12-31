"""The Apps page: what is known, what is added, and who sees each (app/apps.py)."""

from __future__ import annotations

import asyncio
import importlib
import os
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app import applogo, apps, pagestyle, view
from app.main import app
from app.people import Person

URL = os.environ.get("WA_TEST_DATABASE_URL")
H = {"Authorization": "Bearer tok"}
A, B, C = Person("1", "Person A", "admin"), Person("2", "Person B", "user"), Person("3", "Person C", "user")


@pytest.mark.parametrize(("typed", "want"), [
    ("https://app.example.ts.net/", "https://app.example.ts.net/"), (" app.example.ts.net ", "https://app.example.ts.net"),
    ("tower:8000", "http://tower:8000"), ("192.168.1.5:8080/x", "http://192.168.1.5:8080/x"), ("http://tower/admin", "http://tower/admin")])  # fmt: skip
def test_an_address_as_people_type_it(typed: str, want: str) -> None:
    assert apps.clean_url(typed) == want


@pytest.mark.parametrize("bad", ["javascript:alert(1)", "data:text/html,x", "file:///etc/passwd", "https://", "", "https://me:pw@x.example.test/", "https://x.test/ y", 'https://x.test/"><script>', "https://x.test:99999/"])
def test_what_is_not_an_address_to_send_anyone_to(bad: str) -> None:
    with pytest.raises(ValueError):
        apps.clean_url(bad)


def test_which_addresses_work_only_at_home() -> None:
    for u in ("http://tower:8000", "http://192.168.1.5", "http://nas.local", "http://[fd00::1]/"):
        assert apps.home_only(u), u
    for u in ("https://id.example.ts.net", "http://100.100.1.2:8080", "https://example.com"):  # Tailscale's addresses go anywhere
        assert not apps.home_only(u), u


FOUND = [{"id": "notes", "name": "Notes", "about": "", "url": "https://notes.example.ts.net", "who": "everyone"},
         {"id": "files", "name": "Files", "about": "", "url": "http://tower:8000", "who": "admins"}]  # fmt: skip


def test_the_known_and_the_added_in_one_list_and_who_sees_each() -> None:
    got = apps.merge(FOUND, {"changed": {"notes": {"hidden": True}}, "added": [{"id": "x1", "name": "Games", "url": "https://g.example.test", "who": ["2"]}]})
    assert [a["name"] for a in got] == ["Files", "Games", "Notes"]
    assert [a["name"] for a in got if apps.sees(a, B)] == ["Games"] and not [a for a in got if apps.sees(a, C)]
    assert not [a for a in got if apps.sees(a, None)]
    assert [a["name"] for a in apps.merge(FOUND, {"changed": {}, "added": []}) if apps.sees(a, None)] == ["Notes"]


def test_the_page_is_in_the_menu_only_with_something_on_it() -> None:
    every = frozenset(p[0] for p in pagestyle.PAGES)
    assert "apps" in pagestyle.for_view(every, view.View()) and "apps" not in pagestyle.for_view(every, view.View(admin=False, apps=False))


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    if not URL:
        pytest.skip("WA_TEST_DATABASE_URL not set")
    who: dict[str, Any] = {"p": A}

    async def identify(request: Any) -> Person | None:
        return who["p"]

    async def everyone(engine: Any) -> list[Person]:
        return [A, B, C]

    async def known(engine: Any) -> list[dict[str, Any]]:
        return [dict(a) for a in FOUND]

    monkeypatch.setenv("API_TOKEN", "tok")
    monkeypatch.setattr(apps, "identify", identify)
    monkeypatch.setattr(apps, "everyone", everyone)
    monkeypatch.setattr(apps, "known", known)
    sync = sa.create_engine(URL)
    with sync.begin() as c:
        c.exec_driver_sql("DROP TABLE IF EXISTS app_setting, app_logo CASCADE")
        with Operations.context(MigrationContext.configure(c)):
            importlib.import_module("migrations.versions.0119_app_logo").upgrade()
        c.exec_driver_sql("CREATE TABLE app_setting (key text PRIMARY KEY, value jsonb, updated_at timestamptz)")
    app.state.engine = create_async_engine(URL, poolclass=NullPool)
    apps._any.clear()
    try:
        yield TestClient(app, headers=H), who
    finally:
        asyncio.run(app.state.engine.dispose())
        del app.state.engine
        with sync.begin() as c:
            c.exec_driver_sql("DROP TABLE app_setting, app_logo")
        sync.dispose()


def names(d: dict[str, Any]) -> list[str]:
    return [a["name"] for a in d["apps"] if not a.get("hidden")]


def test_add_change_and_remove(client: Any) -> None:
    c, who = client
    r = c.post("/v1/apps", json={"name": "Games", "url": "games.example.ts.net", "who": ["2"]})
    assert r.status_code == 201 and names(r.json()) == ["Files", "Games", "Notes"] and r.json()["may_edit"]
    mine = next(a for a in r.json()["apps"] if a["name"] == "Games")
    who["p"] = B
    d = c.get("/v1/apps").json()
    assert names(d) == ["Games", "Notes"] and not d["may_edit"] and d["people"] == [] and "who" not in d["apps"][0]
    who["p"] = C
    assert names(c.get("/v1/apps").json()) == ["Notes"]
    who["p"] = A
    assert names(c.put(f"/v1/apps/{mine['id']}", json={"name": "Chess", "url": mine["url"], "who": "everyone"}).json()) == ["Chess", "Files", "Notes"]
    assert names(c.delete(f"/v1/apps/{mine['id']}").json()) == ["Files", "Notes"]
    assert c.delete(f"/v1/apps/{mine['id']}").status_code == 404


def test_a_known_app_is_hidden_and_shown_and_keeps_only_what_was_changed(client: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    c, _ = client
    same = {k: FOUND[0][k] for k in ("name", "url", "who")}
    c.put("/v1/apps/notes", json={**same, "who": "admins"})
    assert names(c.delete("/v1/apps/notes").json()) == ["Files"]
    back = next(a for a in c.put("/v1/apps/notes", json={**same, "who": "admins"}).json()["apps"] if a["id"] == "notes")
    assert not back["hidden"] and back["who"] == "admins"

    async def moved(engine: Any) -> list[dict[str, Any]]:
        return [{**FOUND[0], "url": "https://new.example.ts.net"}]

    monkeypatch.setattr(apps, "known", moved)  # its address was not what was changed, so a new one is followed
    assert next(a for a in c.get("/v1/apps").json()["apps"])["url"] == "https://new.example.ts.net"


def test_only_an_administrator_changes_the_list(client: Any) -> None:
    c, who = client
    who["p"] = B
    body = {"name": "Games", "url": "https://g.example.test"}
    assert c.post("/v1/apps", json=body).status_code == 403 and c.delete("/v1/apps/notes").status_code == 403
    who["p"] = A
    assert c.post("/v1/apps", json={**body, "url": "javascript:alert(1)"}).status_code == 422
    assert c.post("/v1/apps", json={**body, "who": ["9"]}).status_code == 422
    assert c.post("/v1/apps", json={**body, "name": "  "}).status_code == 422


async def test_one_module_that_fails_does_not_lose_the_others(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules import gate, registry

    async def broken(engine: Any) -> list[dict[str, Any]]:
        raise RuntimeError("no database")

    async def fine(engine: Any) -> list[dict[str, Any]]:
        return [dict(FOUND[0])]

    async def on(engine: Any) -> set[str]:
        return {"a", "b"}

    monkeypatch.setattr(apps, "_core", broken)
    monkeypatch.setattr(gate, "enabled", on)
    monkeypatch.setattr(registry, "provided", lambda p: [("a", broken), ("b", fine), ("off", fine)])
    assert [a["id"] for a in await apps.known(object())] == ["notes"]


def test_the_modules_that_bring_an_app() -> None:
    from app.modules import registry

    assert {m for m, _ in registry.provided("apps")} == {"shopping", "archive", "tariffs", "pihole"}


PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 40
SVG = b'<svg xmlns="http://www.w3.org/2000/svg"><circle r="1"/></svg>'


def test_what_counts_as_a_picture() -> None:
    assert applogo.picture_type(PNG) == "image/png" and applogo.picture_type(SVG) == "image/svg+xml" and applogo.picture_type(b"\x00\x00\x01\x00x") == "image/x-icon"
    assert applogo.picture_type(b"<!doctype html><html><svg></svg></html>") is None and applogo.picture_type(b"") is None and applogo.picture_type(b"<!-- x --><p>") is None


def test_the_icons_a_page_names_best_first_and_only_its_own() -> None:
    page = """<base href="/app/"><link rel="mask-icon" href="/mask.svg"><link rel="shortcut icon" href="favicon.ico"><link rel="icon" sizes="16x16 256x256" href="/big.ico">
      <link rel="apple-touch-icon" href="touch.png"><link rel="icon" type="image/svg+xml" href="/i.svg"><link rel="icon" href="https://elsewhere.example/x.png">
      <link rel="icon" href="javascript:alert(1)"><link rel="stylesheet" href="/x.css">"""
    assert applogo.icons(page, "http://tower:8000/login") == ["http://tower:8000/i.svg", "http://tower:8000/big.ico", "http://tower:8000/app/touch.png", "http://tower:8000/app/favicon.ico"]


def _site(routes: dict[str, httpx.Response], asked: list[str]) -> httpx.AsyncClient:
    def answer(req: httpx.Request) -> httpx.Response:
        asked.append(str(req.url))
        return routes.get(str(req.url), httpx.Response(404, text="no"))

    return httpx.AsyncClient(transport=httpx.MockTransport(answer))


def test_a_logo_is_found_through_a_sign_in_page_and_never_off_the_apps_host() -> None:
    async def go() -> None:
        asked: list[str] = []
        home = httpx.Response(200, text='<link rel="icon" href="/static/i.svg"><link rel="icon" href="/static/i.png">')
        async with _site({"http://tower:80/": httpx.Response(302, headers={"location": "/login"}), "http://tower/login": home, "http://tower:80/login": home,
                          "http://tower/": httpx.Response(302, headers={"location": "/login"}),
                          "http://tower/static/i.svg": httpx.Response(200, text="<html>signed out</html>"), "http://tower/static/i.png": httpx.Response(200, content=PNG)}, asked) as c:  # fmt: skip
            assert await applogo.find(c, "http://tower/") == ("image/png", PNG)  # what said it was an SVG was a page
        async with _site({"http://tower/": httpx.Response(302, headers={"location": "http://169.254.169.254/latest"}), "http://tower/favicon.ico": httpx.Response(200, content=SVG)}, asked) as c:
            assert await applogo.find(c, "http://tower/") == ("image/svg+xml", SVG)
        async with _site({"http://tower/": httpx.Response(200, text="<p>"), "http://tower/favicon.ico": httpx.Response(200, content=b"\x89PNG\r\n\x1a\n" + b"x" * applogo.MAX_PICTURE)}, asked) as c:
            assert await applogo.find(c, "http://tower/") is None  # too large
        assert not [u for u in asked if "169.254" in u]

    asyncio.run(go())


def test_logos_are_kept_shown_to_those_who_see_the_app_and_can_be_chosen(client: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    c, who = client
    looked: list[str] = []
    there: dict[str, Any] = {"pic": ("image/svg+xml", SVG)}

    async def look(app: dict[str, Any], _client: Any) -> Any:
        looked.append(app["id"])
        return there["pic"]

    monkeypatch.setattr(applogo, "_look", look)
    r = c.get("/v1/apps/files/logo")
    assert r.status_code == 200 and r.content == SVG and "sandbox" in r.headers["content-security-policy"] and r.headers["x-content-type-options"] == "nosniff"
    c.get("/v1/apps/files/logo")
    assert looked == ["files"]  # kept
    d = {a["id"]: a for a in c.get("/v1/apps").json()["apps"]}
    assert d["files"]["logo"] > 0 and d["notes"]["logo"] == 0 and "inner" not in d["files"]
    assert "max-age" in c.get(f"/v1/apps/files/logo?v={d['files']['logo']}").headers["cache-control"]

    there["pic"] = None
    assert c.get("/v1/apps/notes/logo").status_code == 404 and c.get("/v1/apps/notes/logo").status_code == 404
    assert looked == ["files", "notes"]  # not asked again within the hour
    assert c.put("/v1/apps/notes/logo", content=b"<html>").status_code == 422 and c.put("/v1/apps/notes/logo", content=SVG).status_code == 422
    assert c.put("/v1/apps/notes/logo", content=PNG + b"x" * applogo.MAX_CHOSEN).status_code == 413
    got = {a["id"]: a for a in c.put("/v1/apps/notes/logo", content=PNG).json()["apps"]}
    assert got["notes"]["logo_chosen"] and c.get("/v1/apps/notes/logo").content == PNG and looked == ["files", "notes"]

    who["p"] = B  # an ordinary person: only the apps they see, and no changes
    assert c.get("/v1/apps/files/logo").status_code == 404 and c.get("/v1/apps/notes/logo").status_code == 200
    assert c.put("/v1/apps/notes/logo", content=PNG).status_code == 403 and c.delete("/v1/apps/notes/logo").status_code == 403
    who["p"] = A
    assert not next(a for a in c.delete("/v1/apps/notes/logo").json()["apps"] if a["id"] == "notes")["logo"]
    c.get("/v1/apps/notes/logo")
    assert looked[-1] == "notes" and c.put("/v1/apps/nope/logo", content=PNG).status_code == 404
