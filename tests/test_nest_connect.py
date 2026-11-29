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
