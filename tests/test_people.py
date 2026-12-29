"""People (core, phase 1): who is acting is noted, never required; the last admin stays; modules keep no user details."""

from __future__ import annotations

import importlib
import os
from collections.abc import AsyncIterator
from types import SimpleNamespace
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

URL = os.environ.get("WA_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")


@pytest.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    sync = sa.create_engine(URL)  # type: ignore[arg-type]
    mig = importlib.import_module("migrations.versions.0080_people")
    mig_cred = importlib.import_module("migrations.versions.0085_people_credentials")
    mig_mail = importlib.import_module("migrations.versions.0101_person_email")
    mig_prof = importlib.import_module("migrations.versions.0114_profiles")
    with sync.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS person_profile, household_school"))
        c.execute(text("CREATE TABLE IF NOT EXISTS app_setting (key text primary key, value jsonb not null, updated_at timestamptz not null default now())"))
        c.execute(text("DROP TABLE IF EXISTS person_email, person_challenge, person_elevation, person_backup_code, person_credential; DROP TABLE IF EXISTS person CASCADE; DROP TABLE IF EXISTS audit_log"))
        c.execute(
            text(
                "CREATE TABLE audit_log (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, at timestamptz NOT NULL DEFAULT now(), client text NOT NULL, method text NOT NULL, path text NOT NULL, status int NOT NULL, peer text)"
            )
        )
        with Operations.context(MigrationContext.configure(c)):
            mig.upgrade()
            mig_cred.upgrade()
            mig_mail.upgrade()
            mig_prof.upgrade()
    P.forget()
    eng = create_async_engine(URL, poolclass=NullPool)  # type: ignore[arg-type]
    yield eng
    await eng.dispose()
    with sync.begin() as c:
        c.execute(text("DROP TABLE IF EXISTS person_profile, household_school"))
        c.execute(text("DROP TABLE IF EXISTS person_email, person_challenge, person_elevation, person_backup_code, person_credential; DROP TABLE IF EXISTS person CASCADE; DROP TABLE IF EXISTS audit_log"))
    sync.dispose()


def _app(engine: AsyncEngine) -> Any:
    from fastapi import FastAPI

    from app.auth import require_token
    from app.people.routes import router

    app = FastAPI()
    app.state.engine = engine
    app.include_router(router)
    app.dependency_overrides[require_token] = lambda: None
    return app


@needs_db
async def test_email_addresses_and_who_may_email_home_and_life(engine: AsyncEngine) -> None:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=_app(engine)), base_url="http://t") as c:
        a = (await c.post("/v1/people", json={"name": "Person A", "role": "admin"})).json()["id"]
        b = (await c.post("/v1/people", json={"name": "Person B"})).json()["id"]
        assert (await c.post(f"/v1/people/{a}/emails", json={"address": " A@Example.test "})).json() == {"address": "a@example.test"}
        assert (await c.post(f"/v1/people/{b}/emails", json={"address": "a@example.test"})).status_code == 409  # one person's
        assert (await c.post(f"/v1/people/{b}/emails", json={"address": "nope"})).status_code == 422
        assert (await c.patch(f"/v1/people/{a}", json={"may_email_household": True})).status_code == 200
        got = {p["id"]: p for p in (await c.get("/v1/people")).json()["people"]}
        assert got[a]["emails"] == [{"address": "a@example.test", "sources": ["added"], "clash": False}] and got[a]["may_email_household"]
        assert got[b]["emails"] == [] and got[b]["may_email_household"] is False
        assert set(await P.mail_senders(engine)) == {"a@example.test"}
        assert (await c.delete(f"/v1/people/{a}/emails/a@example.test")).status_code == 200
        assert (await c.delete(f"/v1/people/{a}/emails/a@example.test")).status_code == 404
        assert await P.mail_senders(engine) == {}


@needs_db
async def test_people_are_added_listed_changed_and_the_last_admin_stays(
    engine: AsyncEngine,
) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=_app(engine)), base_url="http://t"
    ) as c:
        a = (
            await c.post(
                "/v1/people", json={"name": "Person A", "role": "admin", "login": "A@example.test"}
            )
        ).json()["id"]
        b = (await c.post("/v1/people", json={"name": "Person B", "role": "user"})).json()["id"]
        assert (
            await c.post("/v1/people", json={"name": "Person C", "login": "a@EXAMPLE.test"})
        ).status_code == 409  # one login, one person
        listed = (await c.get("/v1/people")).json()
        assert [p["name"] for p in listed["people"]] == ["Person A", "Person B"] and listed[
            "enforcing"
        ] is False
        assert listed["people"][0]["login"] == "a@example.test"
        assert listed["people"][0]["signin"] == {"totp": False, "passkeys": 0, "backup_codes": 0}
        assert (
            await c.patch(f"/v1/people/{b}", json={"name": "Person B2", "login": "B@example.test"})
        ).status_code == 200  # a name and a login are editable
        got = {p["id"]: p for p in (await c.get("/v1/people")).json()["people"]}
        assert got[b]["name"] == "Person B2" and got[b]["login"] == "b@example.test"
        assert (await c.patch(f"/v1/people/{b}", json={"clear_login": True})).status_code == 200
        assert {p["id"]: p for p in (await c.get("/v1/people")).json()["people"]}[b]["login"] is None
        assert (
            await c.patch(f"/v1/people/{a}", json={"disabled": True})
        ).status_code == 409  # the last admin
        assert (await c.patch(f"/v1/people/{a}", json={"role": "user"})).status_code == 409
        assert (await c.patch(f"/v1/people/{b}", json={"role": "admin"})).status_code == 200
        assert (
            await c.patch(f"/v1/people/{a}", json={"disabled": True})
        ).status_code == 200  # now there is another
        assert (await c.patch("/v1/people/not-an-id", json={"disabled": True})).status_code == 422
        assert (
            await c.patch("/v1/people/00000000-0000-0000-0000-000000000000", json={"name": "x"})
        ).status_code == 404


def _request(engine: Any, headers: dict[str, str]) -> Any:
    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(engine=engine)),
        state=SimpleNamespace(),
        headers=headers,
    )


@needs_db
async def test_a_tailnet_request_is_matched_to_its_person_and_anything_else_is_not(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.people import store

    async with engine.begin() as conn:
        await store.add(conn, "Person A", "admin", "a@example.test")
    monkeypatch.setattr("app.localnet.from_tailnet", lambda conn: True)
    got = await P.identify(_request(engine, {"tailscale-user-login": "A@example.test"}))
    assert got is not None and got.name == "Person A" and got.is_admin
    P.forget()
    assert (
        await P.identify(_request(engine, {"tailscale-user-login": "stranger@example.test"}))
        is None
    )
    assert await P.identify(_request(engine, {})) is None
    monkeypatch.setattr(
        "app.localnet.from_tailnet", lambda conn: False
    )  # the header alone is never believed
    assert await P.identify(_request(engine, {"tailscale-user-login": "a@example.test"})) is None


async def test_identifying_never_fails_a_request_even_when_the_database_is_down() -> None:
    class Broken:
        def connect(self) -> Any:
            raise RuntimeError("down")

    import app.localnet as L

    L.from_tailnet = lambda conn: True  # type: ignore[assignment]
    try:
        assert (
            await P.identify(_request(Broken(), {"tailscale-user-login": "a@example.test"})) is None
        )
    finally:
        importlib.reload(L)


def test_the_core_publishes_people_to_modules_and_the_sdk_says_so() -> None:
    from app.modules import sdk

    assert "app.people" in sdk.CORE and sdk.SDK_VERSION >= 5


def test_the_private_names_check_finds_a_listed_word_and_does_nothing_without_a_list(
    tmp_path: Any,
) -> None:
    import subprocess

    script = importlib.import_module("importlib").util.spec_from_file_location(
        "cpn", "scripts/check-private-names.py"
    )  # type: ignore[attr-defined]
    mod = importlib.util.module_from_spec(script)  # type: ignore[attr-defined]
    script.loader.exec_module(mod)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "a.md").write_text("hello Zebedee here\nnothing\n")
    (tmp_path / "b.md").write_text("clean\n")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    assert mod.scan(tmp_path, []) == []
    assert mod.scan(tmp_path, mod.words("zebedee, x")) == [
        "a.md:1"
    ]  # ignoring case; a too-short entry is dropped
    assert mod.scan(tmp_path, mod.words("zeb")) == []  # whole words only
