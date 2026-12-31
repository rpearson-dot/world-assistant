"""Elevated rights end to end: sign-in methods, admin mode, the shadow report (database needed)."""

from __future__ import annotations

import importlib
import os
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

import app.people as P
from app.people import classes, totp
from app.people import webauthn as wa

sys.path.insert(0, str(Path(__file__).parent))
from test_people_crypto import Authenticator

URL = os.environ.get("WA_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
HOST = "wa.example.ts.net"
ME = {"tailscale-user-login": "a@example.test"}
OTHER = {"tailscale-user-login": "b@example.test"}


def test_what_counts_as_risky():
    c = classes.classify
    assert c("PUT", "/v1/rooms/control") == classes.HOUSE_CRITICAL  # radiator valves: a cold house
    assert c("PUT", "/v1/sunsynk/slots") == classes.HOUSE_CRITICAL  # the battery's charge windows
    assert c("PUT", "/v1/ecodan/control") == classes.HOUSE_CRITICAL  # handing the heat pump to World Assistant
    assert c("PUT", "/v1/rooms/preheat/acting") == classes.HOUSE_CRITICAL
    assert c("PUT", "/v1/settings/keys/octopus_api_key") == classes.SECRETS
    assert c("DELETE", "/v1/backups/x") == classes.SECRETS
    assert c("PATCH", "/v1/people/abc") == classes.PEOPLE
    # not critical to the household: ordinary or a setting
    for method, path in (("PUT", "/v1/ocpp/mode"), ("POST", "/v1/ocpp/U1HKP/stop"), ("POST", "/v1/airstage/set-all"),
                         ("POST", "/v1/pihole/devices/aa/block"), ("POST", "/v1/modules/ecodan/disable"), ("PUT", "/v1/shopping/list")):
        assert c(method, path) is None, path
    assert c("GET", "/v1/rooms/control") is None  # reading is never in the list
    assert c("POST", "/v1/me/totp/begin") is None  # adding your own sign-in method is how you get rights at all


@pytest.fixture
async def engine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[AsyncEngine]:
    monkeypatch.setenv("WA_KEYS_DIR", str(tmp_path))
    sync = sa.create_engine(URL)  # type: ignore[arg-type]
    drop = "DROP TABLE IF EXISTS person_challenge, person_elevation, person_backup_code, person_credential; DROP TABLE IF EXISTS person CASCADE; DROP TABLE IF EXISTS audit_log; DROP TABLE IF EXISTS app_setting"
    with sync.begin() as c:
        c.execute(text(drop))
        c.execute(text("CREATE TABLE app_setting (key text PRIMARY KEY, value jsonb NOT NULL, updated_at timestamptz NOT NULL DEFAULT now())"))
        c.execute(text("CREATE TABLE audit_log (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, at timestamptz NOT NULL DEFAULT now(), client text NOT NULL, method text NOT NULL, path text NOT NULL, status int NOT NULL, peer text)"))
        with Operations.context(MigrationContext.configure(c)):
            importlib.import_module("migrations.versions.0080_people").upgrade()
            importlib.import_module("migrations.versions.0085_people_credentials").upgrade()
    P.forget()
    monkeypatch.setattr("app.localnet.from_tailnet", lambda conn: True)
    monkeypatch.setattr("app.people.me_routes._fails", {})
    eng = create_async_engine(URL, poolclass=NullPool)  # type: ignore[arg-type]
    async with eng.begin() as c:
        for n, r, lg in (("Person A", "admin", "a@example.test"), ("Person B", "user", "b@example.test"), ("Person C", "admin", "c@example.test")):
            await c.execute(text("INSERT INTO person (name, role, login) VALUES (:n, :r, :l)"), {"n": n, "r": r, "l": lg})
    yield eng
    await eng.dispose()
    with sync.begin() as c:
        c.execute(text(drop))
    sync.dispose()


def _client(engine: AsyncEngine, base: str = f"https://{HOST}") -> httpx.AsyncClient:
    from fastapi import FastAPI

    from app.auth import require_token
    from app.people.me_routes import router

    app = FastAPI()
    app.state.engine = engine
    app.include_router(router)
    app.dependency_overrides[require_token] = lambda: None
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=base)


async def _add_authenticator(c: httpx.AsyncClient, headers: dict[str, str]) -> str:
    b = (await c.post("/v1/me/totp/begin", headers=headers)).json()
    assert b["qr_svg"].startswith("<svg") and b["secret"] not in b["qr_svg"]  # a picture of the link, scannable
    code = totp.code_at(b["secret"], totp.counter_now())
    r = await c.post("/v1/me/totp/confirm", headers=headers, json={"id": b["id"], "code": code})
    assert r.status_code == 200 and len(r.json()["backup_codes"]) == 8
    return b["secret"]


@needs_db
async def test_an_unknown_address_gets_no_person_and_no_elevation(engine: AsyncEngine) -> None:
    async with _client(engine) as c:
        assert (await c.get("/v1/me/access")).json()["person"] is None
        assert (await c.post("/v1/me/totp/begin")).status_code == 409
        assert (await c.post("/v1/elevate/begin")).status_code == 409


@needs_db
async def test_an_authenticator_app_gives_admin_mode_for_a_while_and_only_to_an_admin(engine: AsyncEngine) -> None:
    async with _client(engine) as c:
        before = (await c.get("/v1/me/access", headers=ME)).json()
        assert before["person"]["role"] == "admin" and before["can_elevate"] is False
        assert (await c.post("/v1/elevate/begin", headers=ME)).status_code == 409  # nothing to confirm with yet
        secret = await _add_authenticator(c, ME)
        assert (await c.get("/v1/me/access", headers=ME)).json()["can_elevate"] is True

        assert (await c.post("/v1/elevate", headers=ME, json={"method": "totp", "code": "000000"})).status_code == 401
        # the code that confirmed the authenticator cannot be used again, but the next one can
        nxt = totp.code_at(secret, totp.counter_now() + 1)
        r = await c.post("/v1/elevate", headers=ME, json={"method": "totp", "code": nxt})
        assert r.status_code == 200 and r.json()["how"] == "authenticator app"
        assert "wa_elevated" in r.headers["set-cookie"] and "HttpOnly" in r.headers["set-cookie"] and "Secure" in r.headers["set-cookie"]
        assert (await c.post("/v1/elevate", headers=ME, json={"method": "totp", "code": nxt})).status_code == 401  # a code works once

        # the cookie is what holds the rights, and only for the person it was given to
        assert (await c.get("/v1/me/access", headers=ME)).json()["elevated_until"] is not None
        P.forget()
        c.cookies.clear()
        assert (await c.get("/v1/me/access", headers=ME)).json()["elevated_until"] is None

        assert (await c.post("/v1/elevate/begin", headers=OTHER)).status_code == 403  # a user has no admin mode


@needs_db
async def test_done_ends_it_and_a_stolen_cookie_is_no_use_to_someone_else(engine: AsyncEngine) -> None:
    async with _client(engine) as c:
        secret = await _add_authenticator(c, ME)
        await c.post("/v1/elevate", headers=ME, json={"method": "totp", "code": totp.code_at(secret, totp.counter_now() + 1)})
        token = c.cookies.get("wa_elevated")
        assert token
        # Person C is an admin too, but the cookie belongs to Person A
        assert (await c.get("/v1/me/access", headers={"tailscale-user-login": "c@example.test"})).json()["elevated_until"] is None
        assert (await c.delete("/v1/elevate", headers=ME)).status_code == 200
        c.cookies.set("wa_elevated", token)
        assert (await c.get("/v1/me/access", headers=ME)).json()["elevated_until"] is None


@needs_db
async def test_a_backup_code_works_once_and_too_many_wrong_answers_lock_it(engine: AsyncEngine) -> None:
    async with _client(engine) as c:
        b = (await c.post("/v1/me/totp/begin", headers=ME)).json()
        conf = (await c.post("/v1/me/totp/confirm", headers=ME, json={"id": b["id"], "code": totp.code_at(b["secret"], totp.counter_now())})).json()
        code = conf["backup_codes"][0]
        assert (await c.post("/v1/elevate", headers=ME, json={"method": "backup", "code": code})).status_code == 200
        assert (await c.post("/v1/elevate", headers=ME, json={"method": "backup", "code": code})).status_code == 401
        assert (await c.get("/v1/me/access", headers=ME)).json()["backup_codes_left"] == 7
        for _ in range(4):
            assert (await c.post("/v1/elevate", headers=ME, json={"method": "totp", "code": "111111"})).status_code == 401
        assert (await c.post("/v1/elevate", headers=ME, json={"method": "totp", "code": "111111"})).status_code == 429
        good = conf["backup_codes"][1]
        assert (await c.post("/v1/elevate", headers=ME, json={"method": "backup", "code": good})).status_code == 429  # locked, even for a right answer


@needs_db
async def test_a_passkey_adds_and_confirms(engine: AsyncEngine) -> None:
    key = Authenticator()
    async with _client(engine) as c:
        opts = (await c.post("/v1/me/passkey/begin", headers=ME)).json()
        assert opts["rp"]["id"] == HOST and opts["authenticatorSelection"]["userVerification"] == "required"
        r = await c.post("/v1/me/passkey/finish", headers=ME, json={"label": "Phone", **key.register(opts["challenge"], rp=HOST, origin=f"https://{HOST}")})
        assert r.status_code == 200 and len(r.json()["backup_codes"]) == 8
        begin = (await c.post("/v1/elevate/begin", headers=ME)).json()
        assert begin["methods"] == ["passkey"] and begin["passkey"]["allowCredentials"][0]["id"] == wa.b64u(key.cred)
        resp = key.sign_in(begin["passkey"]["challenge"], rp=HOST, origin=f"https://{HOST}")
        ok = await c.post("/v1/elevate", headers=ME, json={"method": "passkey", "credential_id": wa.b64u(key.cred), **resp})
        assert ok.status_code == 200 and ok.json()["how"] == "passkey"
        # a second try with the same challenge is refused (it is used once)
        again = await c.post("/v1/elevate", headers=ME, json={"method": "passkey", "credential_id": wa.b64u(key.cred), **resp})
        assert again.status_code == 401
        # a forged answer from another key is refused
        begin = (await c.post("/v1/elevate/begin", headers=ME)).json()
        forged = Authenticator().sign_in(begin["passkey"]["challenge"], rp=HOST, origin=f"https://{HOST}")
        assert (await c.post("/v1/elevate", headers=ME, json={"method": "passkey", "credential_id": wa.b64u(key.cred), **forged})).status_code == 401


@needs_db
async def test_passkeys_need_https(engine: AsyncEngine) -> None:
    async with _client(engine, "http://192.168.1.10:8000") as c:
        assert (await c.post("/v1/me/passkey/begin", headers=ME)).status_code == 409
        assert (await c.get("/v1/me/access", headers=ME)).json()["passkeys_here"] is False


@needs_db
async def test_the_other_admin_clears_lost_sign_in_methods_but_not_their_own(engine: AsyncEngine) -> None:
    async with _client(engine) as c:
        await _add_authenticator(c, OTHER)  # a user may have one too
        pid_b = (await c.get("/v1/me/access", headers=OTHER)).json()["person"]["id"]
        pid_a = (await c.get("/v1/me/access", headers=ME)).json()["person"]["id"]
        assert (await c.delete(f"/v1/people/{pid_a}/credentials", headers=ME)).status_code == 409  # not your own
        assert (await c.delete(f"/v1/people/{pid_b}/credentials", headers=OTHER)).status_code == 403  # a user cannot
        r = await c.delete(f"/v1/people/{pid_b}/credentials", headers=ME)
        assert r.status_code == 200 and r.json()["cleared"] == 1
        assert (await c.get("/v1/me/access", headers=OTHER)).json()["credentials"] == []


@needs_db
async def test_the_shadow_report_says_what_would_have_needed_admin_mode(engine: AsyncEngine) -> None:
    from app.clients import _write

    async with engine.connect() as conn:
        pid = str((await conn.execute(text("SELECT id FROM person WHERE login = 'a@example.test'"))).scalar())
    await _write(engine, "web app (tailnet)", "PUT", "/v1/rooms/control", 200, "", pid, False)
    await _write(engine, "web app (tailnet)", "PUT", "/v1/rooms/control", 200, "", pid, True)
    await _write(engine, "web app (tailnet)", "PUT", "/v1/rooms/control", 500, "", pid, False)  # failed: not counted
    await _write(engine, "web app (tailnet)", "POST", "/v1/shopping/list", 200, "", pid, False)  # ordinary: not counted
    async with _client(engine) as c:
        d = (await c.get("/v1/people/shadow", headers=ME)).json()
    assert d["enforcing"] is False and d["of"] == 2 and d["would_have_needed"] == 1
    assert {i["class"] for i in d["items"]} == {"house_critical"} and d["items"][0]["person"] == "Person A"


@needs_db
async def test_the_key_that_seals_authenticator_secrets_is_kept_outside_the_database(engine: AsyncEngine, tmp_path: Path) -> None:
    async with _client(engine) as c:
        b = (await c.post("/v1/me/totp/begin", headers=ME)).json()
    assert (tmp_path / "people_key").stat().st_mode & 0o077 == 0
    async with engine.connect() as conn:
        stored = (await conn.execute(text("SELECT secret_enc FROM person_credential"))).scalar()
    assert stored and b["secret"] not in stored


@needs_db
async def test_the_server_console_clears_a_lost_sign_in_and_leaves_a_record(engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.people import credentials, reset_cli

    async def told(_engine: object) -> bool:
        return True

    monkeypatch.setattr(reset_cli, "tell", told)
    async with engine.begin() as c:
        pid = str((await c.execute(text("SELECT id FROM person WHERE name = 'Person A'"))).scalar_one())
        cid = await credentials.add_totp(c, pid, "phone", totp.new_secret())
        await credentials.confirm(c, cid, 1)
        await credentials.set_backup_codes(c, pid, ["aaaa-bbbb"])
        await c.execute(text("INSERT INTO person_elevation (person_id, token_hash, how, client, expires_at) VALUES (CAST(:p AS uuid), 'x', 'totp', 't', now() + interval '10 minutes')"), {"p": pid})

    async def go(*answers: str) -> tuple[int, str]:
        left, said = list(answers), []
        return await reset_cli.run(engine, ask=lambda _q: left.pop(0), say=said.append), "\n".join(said)

    async def left() -> tuple[bool, int, int]:
        async with engine.connect() as c:
            return (await credentials.has_any(c, pid), await credentials.backup_codes_left(c, pid),
                    (await c.execute(text("SELECT count(*) FROM person_elevation WHERE ended_at IS NULL"))).scalar_one())

    code, said = await go("")
    assert code == 0 and "1. Person A (administrator): 1 sign-in method, 1 backup code left" in said  # administrators first
    assert (await go("9"))[0] == 1 and (await go("1", "Person B"))[0] == 1  # not on the list; the wrong name typed
    assert await left() == (True, 1, 1)
    code, said = await go("1", "person a")
    assert code == 0 and "have been told" in said and await left() == (False, 0, 0)
    async with engine.connect() as c:
        row = (await c.execute(text("SELECT client, method, path FROM audit_log"))).one()
    assert row.client == "server console" and row.path == f"/v1/people/{pid}/credentials"
    assert "none to clear" in (await go("1"))[1]


def test_the_server_console_needs_a_keyboard(capsys: pytest.CaptureFixture[str]) -> None:
    from app.people import reset_cli

    assert reset_cli.main() == 2 and "exec -it" in capsys.readouterr().out
