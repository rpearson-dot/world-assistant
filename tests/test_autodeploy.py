"""The automatic-update switch: stored flag, last-run report, token required, shown on /status."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.main import app

URL = os.environ.get("WA_TEST_DATABASE_URL")
H = {"Authorization": "Bearer s3cret"}


@pytest.fixture
def table() -> Iterator[None]:
    sync = sa.create_engine(URL)  # type: ignore[arg-type]
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS app_setting"))
        conn.execute(
            text(
                "CREATE TABLE app_setting (key text primary key, value jsonb not null,"
                " updated_at timestamptz not null default now())"
            )
        )
    yield
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS app_setting"))
    sync.dispose()


def test_token_is_required(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_TOKEN", "s3cret")
    c = TestClient(app)
    assert c.get("/v1/auto-deploy").status_code == 401
    assert c.put("/v1/auto-deploy", json={"enabled": True}).status_code == 401
    assert c.post("/v1/auto-deploy/report", json={"result": "updated"}).status_code == 401


def test_the_report_rejects_unknown_results(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_TOKEN", "s3cret")
    r = TestClient(app).post("/v1/auto-deploy/report", json={"result": "great"}, headers=H)
    assert r.status_code == 422


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
def test_switch_and_report_round_trip(monkeypatch: pytest.MonkeyPatch, table: None) -> None:
    monkeypatch.setenv("API_TOKEN", "s3cret")
    app.state.engine = create_async_engine(URL, poolclass=NullPool)  # type: ignore[arg-type]
    c = TestClient(app)
    first = c.get("/v1/auto-deploy", headers=H).json()
    assert first["enabled"] is False and first["last_run"] is None
    assert c.put("/v1/auto-deploy", json={"enabled": True}, headers=H).json()["enabled"] is True
    assert c.get("/v1/auto-deploy", headers=H).json()["enabled"] is True
    body = {
        "result": "rolled_back",
        "message": "smoke failed",
        "from_version": "0.5.0",
        "to_version": "0.6.0",
    }
    d = c.post("/v1/auto-deploy/report", json=body, headers=H).json()
    assert d["last_run"]["result"] == "rolled_back" and d["last_run"]["to_version"] == "0.6.0"
    assert c.put("/v1/auto-deploy", json={"enabled": False}, headers=H).json()["enabled"] is False
    # the nightly time and waiting while the car charges (no Home Assistant set up: nothing to wait for)
    d = c.put(
        "/v1/auto-deploy",
        json={"enabled": True, "at": "13:20", "wait_while_charging": True},
        headers=H,
    ).json()
    assert (
        d["nightly_at"] == "13:20"
        and d["wait_while_charging"] is True
        and d["hold"]["held"] is False
    )
    assert (
        c.put("/v1/auto-deploy", json={"enabled": True, "at": "25:00"}, headers=H).status_code
        == 422
    )
    assert (
        c.post(
            "/v1/auto-deploy/report", json={"result": "held", "message": "waiting"}, headers=H
        ).json()["last_run"]["result"]
        == "held"
    )


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
def test_update_now_is_asked_claimed_and_cleared_by_the_report(
    monkeypatch: pytest.MonkeyPatch, table: None
) -> None:
    from datetime import UTC, datetime, timedelta

    from app import autodeploy as AD

    monkeypatch.setenv("API_TOKEN", "s3cret")
    app.state.engine = create_async_engine(URL, poolclass=NullPool)  # type: ignore[arg-type]
    c = TestClient(app)
    assert c.post("/v1/auto-deploy/request/claim", headers=H).status_code == 409  # nothing asked
    d = c.post("/v1/auto-deploy/request", headers=H).json()
    asked = d["request"]["asked"]
    assert d["pending"] is True and d["request"]["claimed"] is None
    assert (
        c.post("/v1/auto-deploy/request", headers=H).json()["request"]["asked"] == asked
    )  # asking again: the same one
    d = c.post("/v1/auto-deploy/request/claim", headers=H).json()
    assert d["pending"] is False and d["request"]["claimed"]
    assert c.post("/v1/auto-deploy/request/claim", headers=H).status_code == 409  # taken once
    assert c.delete("/v1/auto-deploy/request", headers=H).status_code == 409  # too late to cancel
    d = c.post(
        "/v1/auto-deploy/report", json={"result": "updated", "to_version": "9.9.9"}, headers=H
    ).json()
    assert d["request"] is None and d["last_run"]["result"] == "updated"
    # cancelling before it is picked up
    c.post("/v1/auto-deploy/request", headers=H)
    assert c.delete("/v1/auto-deploy/request", headers=H).json()["request"] is None
    # a claim that never reported counts as over
    old = (datetime.now(UTC) - timedelta(seconds=AD.STALE_S + 60)).isoformat()
    assert AD._ask_view({"asked": old, "claimed": old}, datetime.now(UTC)) is None
    assert AD._ask_view({"asked": old, "claimed": None}, datetime.now(UTC)) == {
        "asked": old,
        "claimed": None,
        "kind": "update",  # a request made before there were kinds is an update
        "backup": None,
    }


def test_status_page_has_the_switch() -> None:
    html = TestClient(app).get("/status").text
    assert (
        'id="au"' in html
        and "/v1/auto-deploy" in html
        and 'id="up"' in html
        and "/v1/auto-deploy/request" in html
    )


def _client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("API_TOKEN", "s3cret")
    return TestClient(app)


@pytest.mark.skipif(not URL, reason="needs WA_TEST_DATABASE_URL")
def test_a_check_is_asked_run_and_its_findings_kept(table: None, monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from sqlalchemy.ext.asyncio import create_async_engine

    async def go() -> None:
        engine = create_async_engine(URL, poolclass=NullPool)  # type: ignore[arg-type]
        app.state.engine = engine
        try:
            c = _client(monkeypatch)
            r = c.post("/v1/auto-deploy/request", json={"kind": "check"}, headers=H).json()
            assert r["request"]["kind"] == "check" and r["pending"] is True
            assert c.post("/v1/auto-deploy/request", json={"kind": "update"}, headers=H).status_code == 409
            assert c.post("/v1/auto-deploy/request/claim", headers=H).status_code == 200
            c.post("/v1/auto-deploy/progress", json={"kind": "check", "state": "start"}, headers=H)
            c.post("/v1/auto-deploy/progress", json={"step": "pull", "state": "done", "note": "0.9.0"}, headers=H)
            assert c.post("/v1/auto-deploy/progress", json={"step": "nope", "state": "done"}, headers=H).status_code == 422
            c.post("/v1/auto-deploy/available", headers=H, json={
                "version": "0.9.0", "newer": True, "notes": [{"version": "0.9.0", "text": "- nine"}]})
            d = c.post("/v1/auto-deploy/progress", json={"state": "finish", "note": "newest is 0.9.0"}, headers=H).json()
            assert d["request"] is None  # the check ends the ask
            assert d["available"]["notes"][0]["text"] == "- nine"
            assert [s["state"] for s in d["progress"]["steps"]] == ["done", "pending"]
            assert d["progress"]["finished"] and d["last_run"] is None  # a check is not an update
        finally:
            await engine.dispose()

    asyncio.run(go())


@pytest.mark.skipif(not URL, reason="needs WA_TEST_DATABASE_URL")
def test_a_failed_update_marks_the_running_step_failed(table: None, monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from sqlalchemy.ext.asyncio import create_async_engine

    async def go() -> None:
        engine = create_async_engine(URL, poolclass=NullPool)  # type: ignore[arg-type]
        app.state.engine = engine
        try:
            c = _client(monkeypatch)
            c.post("/v1/auto-deploy/progress", json={"kind": "update", "state": "start"}, headers=H)
            c.post("/v1/auto-deploy/progress", json={"step": "pull", "state": "done"}, headers=H)
            c.post("/v1/auto-deploy/progress", json={"step": "verify", "state": "running"}, headers=H)
            d = c.post("/v1/auto-deploy/report", json={"result": "refused", "message": "bad signature"}, headers=H).json()
            states = {s["id"]: s["state"] for s in d["progress"]["steps"]}
            assert states["pull"] == "done" and states["verify"] == "failed" and states["backup"] == "pending"
            assert d["progress"]["result"] == "refused"
        finally:
            await engine.dispose()

    asyncio.run(go())


def test_a_restore_needs_a_real_readable_backup_of_this_layout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    import io
    import json as _json
    import tarfile

    from app import backup

    monkeypatch.setenv("WA_BACKUP_DIR", str(tmp_path))

    def make(name: str, head: str) -> None:
        with tarfile.open(tmp_path / name, "w:gz") as tar:
            data = _json.dumps({"format": 1, "app_version": "0.5.0", "alembic_head": head, "tables": {}}).encode()
            info = tarfile.TarInfo("manifest.json")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))

    make("wa-20261020-040000-v0.5.0.tar.gz", "0012")
    make("wa-20261021-040000-v0.6.0.tar.gz", "0013")
    (tmp_path / "wa-20261022-040000.tar.gz").write_bytes(b"not a tar")
    monkeypatch.setattr(backup, "current_head", lambda *a, **k: "0013")
    from fastapi import HTTPException

    from app.autodeploy import _check_restorable

    assert asyncio.run(_check_restorable("wa-20261021-040000-v0.6.0.tar.gz")) == "wa-20261021-040000-v0.6.0.tar.gz"
    for name, code in [
        ("wa-20261020-040000-v0.5.0.tar.gz", 409),  # another schema version
        ("wa-20261022-040000.tar.gz", 409),  # not a backup
        ("wa-20991231-000000.tar.gz", 404),  # not there
        ("../etc/passwd", 404),  # not a backup name at all
        (None, 422),
    ]:
        with pytest.raises(HTTPException) as e:
            asyncio.run(_check_restorable(name))
        assert e.value.status_code == code, name
    listed = backup.annotate(backup.list_backups(tmp_path), "0013", tmp_path)
    assert {b["name"]: b["compatible"] for b in listed} == {
        "wa-20261022-040000.tar.gz": False,
        "wa-20261021-040000-v0.6.0.tar.gz": True,
        "wa-20261020-040000-v0.5.0.tar.gz": False,
    }
    assert next(b for b in listed if b["name"].endswith("v0.6.0.tar.gz"))["app_version"] == "0.5.0"
    backup.delete("wa-20261022-040000.tar.gz", tmp_path)
    assert not (tmp_path / "wa-20261022-040000.tar.gz").exists()
    with pytest.raises(FileNotFoundError):
        backup.delete("../x", tmp_path)


def test_the_update_estimate_is_the_recent_average_to_the_nearest_five_minutes() -> None:
    from app.autodeploy import estimate

    assert estimate(None) == {"minutes": 15, "from": 0}  # a guess until an update has been timed
    assert estimate([{"seconds": 11 * 60}, {"seconds": 13 * 60}]) == {"minutes": 10, "from": 2}  # 12 -> 10
    assert estimate([{"seconds": 13 * 60}, {"seconds": 13 * 60}]) == {"minutes": 15, "from": 2}  # 13 -> 15
    assert estimate([{"seconds": 60}]) == {"minutes": 5, "from": 1}  # never under 5
    old = [{"seconds": 60 * 60}] * 5
    assert estimate(old + [{"seconds": 20 * 60}] * 5)["minutes"] == 20  # only the last five count


@pytest.mark.skipif(not URL, reason="needs WA_TEST_DATABASE_URL")
def test_a_successful_update_is_timed(table: None, monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from sqlalchemy.ext.asyncio import create_async_engine

    async def go() -> None:
        engine = create_async_engine(URL, poolclass=NullPool)  # type: ignore[arg-type]
        app.state.engine = engine
        try:
            c = _client(monkeypatch)
            assert c.get("/v1/auto-deploy", headers=H).json()["update_takes"] == {"minutes": 15, "from": 0}
            c.post("/v1/auto-deploy/progress", json={"kind": "update", "state": "start"}, headers=H)
            c.post("/v1/auto-deploy/report", json={"result": "refused"}, headers=H)  # a failure is not timed
            assert c.get("/v1/auto-deploy", headers=H).json()["update_takes"]["from"] == 0
            c.post("/v1/auto-deploy/progress", json={"kind": "update", "state": "start"}, headers=H)
            d = c.post("/v1/auto-deploy/report", json={"result": "updated"}, headers=H).json()
            assert d["update_takes"] == {"minutes": 5, "from": 1}  # seconds here: rounded up to the 5-minute least
        finally:
            await engine.dispose()

    asyncio.run(go())
