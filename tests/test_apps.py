"""The Apps page: what is known, what is added, and who sees each (app/apps.py)."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Iterator
from typing import Any

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app import apps, pagestyle, view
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
        c.exec_driver_sql("DROP TABLE IF EXISTS app_setting CASCADE")
        c.exec_driver_sql("CREATE TABLE app_setting (key text PRIMARY KEY, value jsonb, updated_at timestamptz)")
    app.state.engine = create_async_engine(URL, poolclass=NullPool)
    apps._any.clear()
    try:
        yield TestClient(app, headers=H), who
    finally:
        asyncio.run(app.state.engine.dispose())
        del app.state.engine
        with sync.begin() as c:
            c.exec_driver_sql("DROP TABLE app_setting")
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
