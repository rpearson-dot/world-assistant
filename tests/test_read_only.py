"""Where people can be told apart, someone who cannot be may look and not change (app/auth.py, app/view.py)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import Depends, FastAPI, Request
from fastapi.testclient import TestClient

from app import auth, view
from app.config import get_settings
from app.people import Person


@pytest.fixture(autouse=True)
def settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("API_TOKEN", "tok")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def client(monkeypatch: pytest.MonkeyPatch, *, can_tell: bool, person: Person | None = None) -> TestClient:
    async def tell(engine: Any) -> bool:
        return can_tell

    async def identify(request: Any) -> Person | None:
        return person

    monkeypatch.setattr(view, "_can_tell", tell)
    monkeypatch.setattr("app.people.identify", identify)
    app = FastAPI()
    app.state.engine = _NoClients()

    @app.api_route("/{path:path}", methods=["GET", "POST", "PUT", "DELETE"], dependencies=[Depends(auth.require_token)])
    def anything(path: str, request: Request) -> dict[str, str]:
        return {"as": request.state.client, "access": request.state.client_access}

    return TestClient(app, client=("192.168.1.20", 5000), base_url="http://192.168.1.10:8010")


class _NoClients:
    """An engine with no client tokens in it."""

    def connect(self) -> Any:
        raise RuntimeError("no database here")


def test_unknown_may_look_and_not_change(monkeypatch: pytest.MonkeyPatch) -> None:
    c = client(monkeypatch, can_tell=True)
    assert c.get("/v1/shopping/list").json() == {"as": "home network", "access": "read"}
    for method, path in (("POST", "/v1/shopping/list"), ("PUT", "/v1/modules"), ("DELETE", "/v1/places/x"), ("POST", "/v1/ocpp/x/start")):
        r = c.request(method, path)
        assert r.status_code == 403 and "Tailscale address" in r.json()["detail"], path
    # a token kept by a page from before, or a wrong one, is no better than none
    assert c.post("/v1/shopping/list", headers={"Authorization": "Bearer local"}).status_code == 403


def test_what_only_looks_things_up_still_works(monkeypatch: pytest.MonkeyPatch) -> None:
    c = client(monkeypatch, can_tell=True)
    for path in ("/v1/ask/weather", "/v1/graph/query", "/v1/subject/email-check", "/v1/epaper/report", "/v1/epaper/button"):
        assert c.post(path).status_code == 200, path
    assert c.post("/v1/ask/add_to_list").json()["access"] == "read"  # and the assistant refuses a reader what changes things


def test_looking_does_not_reach_what_would_let_you_change(monkeypatch: pytest.MonkeyPatch) -> None:
    c = client(monkeypatch, can_tell=True)
    for path in ("/v1/ha/token", "/v1/backups/wa-1.zip", "/v1/shopping/login/ocado/screenshot"):
        assert c.get(path).status_code == 403, path
    assert c.get("/v1/backups").status_code == 200  # the list is only names and dates
    assert client(monkeypatch, can_tell=False).get("/v1/ha/token").status_code == 200


def test_the_token_still_does_everything(monkeypatch: pytest.MonkeyPatch) -> None:
    """Home Assistant, the updater and the scripts send it from inside the house."""
    c = client(monkeypatch, can_tell=True)
    r = c.post("/v1/ha/locations", headers={"Authorization": "Bearer tok"})
    assert r.status_code == 200 and r.json() == {"as": "main token", "access": "full"}


def test_a_known_person_and_an_install_that_knows_nobody(monkeypatch: pytest.MonkeyPatch) -> None:
    assert client(monkeypatch, can_tell=True, person=Person("1", "Person B", "user")).post("/v1/shopping/list").json()["access"] == "full"
    assert client(monkeypatch, can_tell=False).put("/v1/modules").json()["access"] == "full"  # a new install must be able to set itself up
