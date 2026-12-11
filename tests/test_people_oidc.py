"""The sign-in service on trial (Pocket ID, app/people/oidc.py): the token checks, the flow's pieces, and that linking only
records and compares, never grants."""

from __future__ import annotations

import importlib
import json
import os
import time
from collections.abc import AsyncIterator
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from app.people import oidc as O

ISS, CID, NONCE = "https://id.example.ts.net", "wa-client", "n-123"


def _rsa() -> tuple[Any, dict[str, Any]]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key()))
    return key, {**jwk, "kid": "k1", "use": "sig", "alg": "RS256"}


KEY, JWK = _rsa()


def _token(alg: str = "RS256", key: Any = KEY, kid: str = "k1", **claims: Any) -> str:
    now = int(time.time())
    body = {"iss": ISS, "aud": CID, "sub": "user-1", "iat": now, "exp": now + 300, "nonce": NONCE,
            "preferred_username": "alex", "email": "a@example.test", "groups": ["family"], **claims}  # fmt: skip
    return jwt.encode({k: v for k, v in body.items() if v is not None}, key, algorithm=alg, headers={"kid": kid})


def test_a_good_token_is_accepted() -> None:
    c = O.verify_id_token(_token(), [JWK], ISS, CID, NONCE)
    assert c["sub"] == "user-1" and c["groups"] == ["family"]


@pytest.mark.parametrize(("change", "why"), [
    ({"aud": "someone-else"}, "did not check out"),
    ({"iss": "https://evil.example"}, "did not check out"),
    ({"nonce": "other"}, "nonce"),
    ({"exp": int(time.time()) - 3600}, "did not check out"),
    ({"aud": [CID, "other"], "azp": "other"}, "another app"),
    ({"sub": None}, "did not check out"),
])  # fmt: skip
def test_a_bad_token_is_refused(change: dict[str, Any], why: str) -> None:
    with pytest.raises(O.OIDCError, match=why):
        O.verify_id_token(_token(**change), [JWK], ISS, CID, NONCE)


def test_only_asymmetric_signatures_and_known_keys() -> None:
    with pytest.raises(O.OIDCError, match="does not accept"):
        O.verify_id_token(_token(alg="HS256", key="x" * 32), [JWK], ISS, CID, NONCE)
    with pytest.raises(O.OIDCError, match="do not include"):
        O.verify_id_token(_token(kid="unknown"), [JWK], ISS, CID, NONCE)
    other, _ = _rsa()  # signed by a key the provider does not publish, under its key id
    with pytest.raises(O.OIDCError, match="did not check out"):
        O.verify_id_token(_token(key=other), [JWK], ISS, CID, NONCE)
    ek = ec.generate_private_key(ec.SECP256R1())
    ejwk = {**json.loads(jwt.algorithms.ECAlgorithm.to_jwk(ek.public_key())), "kid": "e1"}
    assert O.verify_id_token(_token(alg="ES256", key=ek, kid="e1"), [ejwk], ISS, CID, NONCE)["sub"] == "user-1"


def test_pkce_and_the_sign_in_address() -> None:
    import base64
    import hashlib

    v, ch = O.pkce()
    assert ch == base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()
    url = O.authorize_url({"authorization_endpoint": ISS + "/authorize"}, CID, "https://wa.example.ts.net/people/oidc/callback", "s", "n", ch)
    q = parse_qs(urlsplit(url).query)
    assert q["code_challenge_method"] == ["S256"] and q["code_challenge"] == [ch] and q["state"] == ["s"] and q["nonce"] == ["n"]
    assert q["response_type"] == ["code"] and "openid" in q["scope"][0]
    with pytest.raises(O.OIDCError):
        O.authorize_url({"authorization_endpoint": "http://id.example/authorize"}, CID, "x", "s", "n", ch)


def test_return_address_internal_address_and_settings() -> None:
    assert O.redirect_uri("WA.example.ts.net") == "https://wa.example.ts.net/people/oidc/callback"
    for bad in ("", "evil.example/x", "a@b"):
        with pytest.raises(O.OIDCError):
            O.redirect_uri(bad)
    assert O.via_internal(ISS + "/api/oidc/token", ISS, "http://pocket-id:1411") == "http://pocket-id:1411/api/oidc/token"
    assert O.via_internal("https://elsewhere/x", ISS, "http://pocket-id:1411") == "https://elsewhere/x"
    s = O.check_settings({"mode": "shadow", "issuer": ISS + "/", "client_id": " c "})
    assert s["issuer"] == ISS and s["client_id"] == "c"
    for bad in ({"mode": "on", "issuer": ISS, "client_id": "c"}, {"mode": "shadow", "issuer": "http://id", "client_id": "c"},
                {"mode": "shadow", "issuer": "", "client_id": ""}):  # fmt: skip
        with pytest.raises(O.OIDCError):
            O.check_settings(bad)


def test_the_address_is_taken_from_the_compose_file(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WA_POCKETID_URL", "https://id.tail1.ts.net")
    assert O._defaults()["issuer"] == "https://id.tail1.ts.net"
    monkeypatch.setenv("WA_POCKETID_URL", "https://id.")  # no tailnet set
    assert O._defaults()["issuer"] == ""


def test_compare() -> None:
    assert O.compare(None, "a") == "linked"
    assert O.compare({"subject": "a"}, "a") == "match"
    assert O.compare({"subject": "a"}, "b") == "other"


# --- stored links and the return page (database) ---------------------------------------------------------------------
URL = os.environ.get("WA_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
A, B = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"


@pytest.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    sync = sa.create_engine(URL)  # type: ignore[arg-type]
    with sync.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS person_oidc, person_challenge, person_elevation, person_backup_code, person_credential"))
        c.execute(text("DROP TABLE IF EXISTS person CASCADE"))
        c.execute(text("CREATE TABLE IF NOT EXISTS audit_log (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, at timestamptz NOT NULL DEFAULT now(), client text NOT NULL, method text NOT NULL, path text NOT NULL, status int NOT NULL, peer text)"))
        c.execute(text("CREATE TABLE IF NOT EXISTS app_setting (key text PRIMARY KEY, value jsonb NOT NULL, updated_at timestamptz NOT NULL DEFAULT now())"))
        c.execute(text("DELETE FROM app_setting WHERE key = 'people.oidc'"))
        with Operations.context(MigrationContext.configure(c)):
            c.execute(text("ALTER TABLE audit_log DROP COLUMN IF EXISTS class, DROP COLUMN IF EXISTS elevated, DROP COLUMN IF EXISTS person_id"))
            for m in ("0080_people", "0085_people_credentials", "0098_person_oidc"):  # gitleaks:allow (migration names)
                importlib.import_module("migrations.versions." + m).upgrade()
        c.execute(text("INSERT INTO person (id, name, role, login) VALUES (:a, 'A', 'admin', 'a@example.test'), (:b, 'B', 'user', 'b@example.test')"), {"a": A, "b": B})
    sync.dispose()
    e = create_async_engine(URL.replace("postgresql+psycopg", "postgresql+psycopg"), poolclass=NullPool)  # type: ignore[union-attr]
    yield e
    await e.dispose()


@needs_db
async def test_a_link_is_recorded_compared_and_never_moved(engine: AsyncEngine) -> None:
    claims = O.verify_id_token(_token(), [JWK], ISS, CID, NONCE)
    async with engine.begin() as c:
        assert await O.record(c, A, ISS, claims) == "linked"
        assert await O.record(c, A, ISS, claims) == "match"
        assert await O.record(c, B, ISS, claims) == "taken"  # one account, one person
        other = {**claims, "sub": "user-2"}
        assert await O.record(c, A, ISS, other) == "other"
        link = await O.link_of(c, A)
    assert link is not None and link["subject"] == "user-1" and link["last_result"] == "other" and link["checks"] == 3
    assert link["groups"] == ["family"] and link["username"] == "alex"
    async with engine.begin() as c:
        assert await O.unlink(c, A) and not await O.unlink(c, A)


class _Req(SimpleNamespace):
    pass


def _request(engine: AsyncEngine) -> Any:
    return _Req(app=SimpleNamespace(state=SimpleNamespace(engine=engine)), headers={"host": "wa.example.ts.net"},
                state=SimpleNamespace(), cookies={})  # fmt: skip


@needs_db
async def test_the_return_page_checks_the_attempt_and_grants_nothing(engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    from app import localnet
    from app.people import Person
    from app.people import credentials as cr
    from app.people import oidc_routes as R

    async with engine.begin() as c:
        await O.save_settings(c, O.check_settings({"mode": "shadow", "issuer": ISS, "client_id": CID}))
    monkeypatch.setattr(localnet, "from_tailnet", lambda conn: True)

    async def who(req: Any) -> Person:
        return Person(A, "A", "admin")

    monkeypatch.setattr(R, "identify", who)

    async def meta(s: dict[str, Any]) -> dict[str, Any]:
        return {"issuer": ISS, "authorization_endpoint": ISS + "/authorize", "token_endpoint": ISS + "/api/oidc/token", "jwks_uri": ISS + "/.well-known/jwks.json"}

    async def keys(s: dict[str, Any], m: dict[str, Any]) -> list[dict[str, Any]]:
        return [JWK]

    seen: dict[str, Any] = {}

    async def exchange(s: dict[str, Any], m: dict[str, Any], code: str, redirect: str, verifier: str) -> dict[str, Any]:
        seen.update(code=code, redirect=redirect, verifier=verifier)
        return {"id_token": _token(nonce=want["nonce"])}

    monkeypatch.setattr(O, "discover", meta)
    monkeypatch.setattr(O, "signing_keys", keys)
    monkeypatch.setattr(O, "exchange", exchange)

    req = _request(engine)
    start = await R.start_link(req)
    q = parse_qs(urlsplit(start["url"]).query)
    async with engine.connect() as c:
        want = json.loads((await c.execute(text("SELECT challenge FROM person_challenge WHERE kind = 'oidc'"))).scalar())
    assert q["state"] == [want["state"]] and want["redirect"] == "https://wa.example.ts.net/people/oidc/callback"

    bad = await R.callback(req, code="c", state="wrong")
    assert "oidc=refused" in bad.headers["location"]  # and the attempt is used up
    again = await R.callback(req, code="c", state=want["state"])
    assert "expired" in again.headers["location"]

    await R.start_link(req)
    async with engine.connect() as c:
        want = json.loads((await c.execute(text("SELECT challenge FROM person_challenge WHERE kind = 'oidc'"))).scalar())
    ok = await R.callback(req, code="the-code", state=want["state"])
    assert ok.headers["location"] == "/people?oidc=linked" and seen["verifier"] == want["verifier"]
    assert not ok.headers.get("set-cookie")  # nothing granted: no session, no admin mode
    async with engine.connect() as c:
        assert await cr.take_challenge(c, A, O.CHALLENGE) is None

    monkeypatch.setattr(localnet, "from_tailnet", lambda conn: False)
    off_net = await R.callback(req, code="c", state="s")
    assert "oidc=refused" in off_net.headers["location"]
