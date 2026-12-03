"""The updater's system account, and the break-glass account."""

from __future__ import annotations

import importlib
import os
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

import app.people as P
from app import clients
from app.clients import Client, allowed
from app.people import breakglass, system

URL = os.environ.get("WA_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
DROP = "DROP TABLE IF EXISTS break_glass, person_challenge, person_elevation, person_backup_code, person_credential, audit_log, api_client; DROP TABLE IF EXISTS person CASCADE"


def test_the_updater_may_make_only_its_own_calls() -> None:
    u = Client(1, "Updater", "full", (), True)
    for method, path in system.UPDATER_CALLS:
        assert allowed(u, method, path) is None
    assert allowed(u, "POST", "/v1/auto-deploy/progress/") is None  # a trailing slash is the same call
    assert allowed(u, "PUT", "/v1/auto-deploy") == "Updater may only report on updates"
    assert allowed(u, "POST", "/v1/auto-deploy/request") == "Updater may only report on updates"
    assert allowed(u, "GET", "/v1/settings/keys") == "Updater may only report on updates"
    assert allowed(Client(2, "Other", "full", ()), "PUT", "/v1/auto-deploy") is None  # not a system account: as before


def test_break_glass_passwords_are_long_unambiguous_and_hashed() -> None:
    pw = breakglass.new_password()
    assert re.fullmatch(r"([a-z2-9]{4}-){5}[a-z2-9]{4}", pw) and not set(pw) & set("0o1li")
    assert breakglass.new_username().startswith("breakglass-")
    h = breakglass.hash_password(pw)
    assert pw not in h and breakglass.check_password(pw, h)
    assert not breakglass.check_password(pw + "x", h) and not breakglass.check_password(pw, "garbage")


@pytest.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    sync = sa.create_engine(URL)  # type: ignore[arg-type]
    mods = [importlib.import_module(f"migrations.versions.{m}") for m in ("0052_clients_audit", "0080_people", "0085_people_credentials", "0087_system_accounts_break_glass")]
    with sync.begin() as c:
        c.execute(text(DROP))
        with Operations.context(MigrationContext.configure(c)):
            for m in mods:
                m.upgrade()
    P.forget()
    clients.forget()
    eng = create_async_engine(URL, poolclass=NullPool)  # type: ignore[arg-type]
    yield eng
    await eng.dispose()
    with sync.begin() as c:
        c.execute(text(DROP))
    sync.dispose()


@needs_db
async def test_the_updater_token_is_made_kept_and_remade(engine: AsyncEngine, tmp_path: Path) -> None:
    assert await system.ensure_updater(engine, tmp_path) == "made"
    token = (tmp_path / system.TOKEN_FILE).read_text().strip()
    assert token.startswith("wac_") and oct((tmp_path / system.TOKEN_FILE).stat().st_mode & 0o777) == "0o600"
    assert await system.ensure_updater(engine, tmp_path) == "kept" and (tmp_path / system.TOKEN_FILE).read_text().strip() == token
    c = await clients.lookup(engine, token)
    assert c is not None and c.system and c.name == "Updater"
    (tmp_path / system.TOKEN_FILE).unlink()  # the file lost: a new token, the same account
    assert await system.ensure_updater(engine, tmp_path) == "remade"
    clients.forget()
    assert await clients.lookup(engine, token) is None
    new = (tmp_path / system.TOKEN_FILE).read_text().strip()
    assert (await clients.lookup(engine, new)) is not None
    async with engine.connect() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM api_client WHERE system"))).scalar() == 1


@needs_db
async def test_the_updater_token_is_held_to_its_list_even_from_the_home_network(engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import FastAPI

    from app.clients import router as clients_router

    await system.ensure_updater(engine, tmp_path)
    token = (tmp_path / system.TOKEN_FILE).read_text().strip()
    monkeypatch.setattr("app.auth.is_local", lambda *a: True)
    monkeypatch.setattr("app.auth.tailnet_page_fetch", lambda *a: False)
    app = FastAPI()
    app.state.engine = engine
    app.include_router(clients_router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/v1/clients", headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 403 and "Updater may only report" in r.json()["detail"]
        assert (await c.get("/v1/clients")).status_code == 200  # the home network without a token, as before


def _bg_app(engine: AsyncEngine) -> Any:
    from fastapi import FastAPI

    from app.auth import require_token

    app = FastAPI()
    app.state.engine = engine
    app.include_router(breakglass.admin_router)
    app.include_router(breakglass.public_router)
    app.dependency_overrides[require_token] = lambda: None
    return app


@needs_db
async def test_break_glass_is_made_once_shown_once_and_clears_sign_in_only(engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    async with engine.begin() as conn:
        pid = (await conn.execute(text("INSERT INTO person (name, role) VALUES ('Person A', 'admin') RETURNING id"))).scalar_one()
        await conn.execute(text("INSERT INTO person_credential (person_id, kind) VALUES (:p, 'totp')"), {"p": pid})
        await conn.execute(text("INSERT INTO person_backup_code (person_id, code_hash) VALUES (:p, 'x')"), {"p": pid})
    monkeypatch.setattr("app.people.breakglass.is_local", lambda *a: True)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=_bg_app(engine)), base_url="http://t") as c:
        assert (await c.get("/v1/people/break-glass")).json() == {"exists": False}
        made = (await c.post("/v1/people/break-glass")).json()
        assert made["username"].startswith("breakglass-") and made["password"]
        status = (await c.get("/v1/people/break-glass")).json()
        assert status["exists"] and status["username"] == made["username"] and "password" not in status
        async with engine.connect() as conn:  # only a hash is kept
            assert made["password"] not in (await conn.execute(text("SELECT password_hash FROM break_glass"))).scalar_one()
        body = {"username": made["username"], "password": "wrong", "person_id": str(pid)}
        assert (await c.post("/v1/break-glass/reset", json=body)).status_code == 401
        body["password"] = made["password"].upper()  # pasted in capitals
        r = await c.post("/v1/break-glass/reset", json=body)
        assert r.status_code == 200 and r.json()["cleared"] == 1
        async with engine.connect() as conn:
            assert (await conn.execute(text("SELECT count(*) FROM person_credential WHERE disabled_at IS NULL"))).scalar() == 0
            assert (await conn.execute(text("SELECT count(*) FROM person_backup_code"))).scalar() == 0
        # a new one replaces the old: the old password stops working
        again = (await c.post("/v1/people/break-glass")).json()
        assert again["username"] != made["username"]
        body["password"] = made["password"]
        assert (await c.post("/v1/break-glass/reset", json=body)).status_code == 401


@needs_db
async def test_break_glass_refuses_the_tailnet_and_locks_after_five_wrong_tries(engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    breakglass._fails.clear()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=_bg_app(engine)), base_url="http://t") as c:
        made = (await c.post("/v1/people/break-glass")).json()
        body = {"username": made["username"], "password": made["password"], "person_id": "00000000-0000-0000-0000-000000000000"}
        monkeypatch.setattr("app.people.breakglass.is_local", lambda *a: False)  # the tailnet, or outside
        assert (await c.post("/v1/break-glass/reset", json=body)).status_code == 403
        monkeypatch.setattr("app.people.breakglass.is_local", lambda *a: True)
        for _ in range(breakglass.MAX_FAILS):
            assert (await c.post("/v1/break-glass/reset", json={**body, "password": "nope"})).status_code == 401
        assert (await c.post("/v1/break-glass/reset", json=body)).status_code == 429  # locked, even for the right password
    breakglass._fails.clear()
