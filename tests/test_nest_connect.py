"""Connecting the Nest from its page: the Google link, reading the code from what was pasted, and the exchange."""

import httpx
import pytest

from app.modules.nest import sdm


def test_auth_url_has_what_google_needs():
    u = sdm.auth_url("abc-123-uuid", "cid.apps.googleusercontent.com")
    assert u.startswith("https://nestservices.google.com/partnerconnections/abc-123-uuid/auth?")
    for part in (
        "access_type=offline",
        "prompt=consent",
        "response_type=code",
        "client_id=cid.apps.googleusercontent.com",
        "redirect_uri=https%3A%2F%2Fwww.google.com",
        "scope=https%3A%2F%2Fwww.googleapis.com%2Fauth%2Fsdm.service",
    ):
        assert part in u


def test_parse_code_from_address_or_bare():
    assert (
        sdm.parse_code(
            "https://www.google.com/?state=x&code=4%2F0AbC&scope=https://www.googleapis.com/auth/sdm.service"
        )
        == "4/0AbC"
    )
    assert sdm.parse_code("  4/0AbC ") == "4/0AbC"
    with pytest.raises(sdm.NestError):
        sdm.parse_code("https://www.google.com/")


@pytest.mark.asyncio
async def test_exchange_returns_refresh_token():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen.update(dict(req.url.params))
        return httpx.Response(
            200, json={"access_token": "a", "refresh_token": "r-tok", "expires_in": 3599}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        assert await sdm.exchange_code(c, "cid", "sec", "code1") == "r-tok"
    assert (
        seen["grant_type"] == "authorization_code"
        and seen["redirect_uri"] == "https://www.google.com"
    )


@pytest.mark.asyncio
async def test_exchange_without_refresh_token_is_an_error():
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"access_token": "a"}))
    ) as c:
        with pytest.raises(sdm.NestError):
            await sdm.exchange_code(c, "cid", "sec", "code1")


@pytest.mark.asyncio
async def test_a_late_code_says_to_open_the_link_again():
    async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(400, json={"error": "invalid_grant"}))) as c:
        with pytest.raises(sdm.NestError, match="Open the link again"):
            await sdm.exchange_code(c, "cid", "sec", "code1")


@pytest.mark.asyncio
async def test_signing_in_again_uses_the_saved_project_and_client(monkeypatch):
    from fastapi import HTTPException

    from app import keys
    from app.modules.nest import api

    saved = {"nest_project_id": "saved-project", "nest_client_id": "saved-client", "nest_client_secret": "saved-secret", "nest_refresh_token": "old"}
    monkeypatch.setattr(api, "read_secret", lambda k: saved.get(k, ""))
    assert "saved-project" in (await api.connect_link(api.LinkIn()))["url"]
    used, wrote = [], {}

    async def exchange(client, cid, sec, code):
        used.append((cid, sec, code))
        return "new"

    monkeypatch.setattr(sdm, "exchange_code", exchange)
    monkeypatch.setattr(keys, "write_key", lambda k, v: wrote.update({k: v}))
    out = await api.connect(api.ConnectIn(pasted="https://www.google.com/?code=abcd"))
    assert out["connected"] and used == [("saved-client", "saved-secret", "abcd")] and wrote == {**saved, "nest_refresh_token": "new"}
    saved.clear()
    with pytest.raises(HTTPException, match="project ID"):
        await api.connect_link(api.LinkIn())


class _Engine:
    """Answers one query with one row."""

    def __init__(self, row):
        self.row = row

    def connect(self):
        return self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return None

    async def execute(self, q):
        assert "running" in str(q)  # a run in progress says nothing yet
        return self

    def first(self):
        return self.row


@pytest.mark.asyncio
async def test_the_page_knows_when_google_has_ended_the_sign_in():
    from app.modules.nest import api

    assert await api.sign_in_ended(_Engine(("error", "NestError: Google rejected the refresh token (invalid_grant)")))
    assert not await api.sign_in_ended(_Engine(("error", "SDM devices list failed (HTTP 500)")))
    assert not await api.sign_in_ended(_Engine(("ok", None)))
    assert not await api.sign_in_ended(_Engine(None))
