"""The assistant's whats_wrong and read_logs (app/diagnose.py): what they say, what they blank, who may ask."""

from __future__ import annotations

import asyncio
import importlib
import json
import os
import time
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy import text

from app import diagnose as D
from app import people
from app.assistant import TOOLS
from app.assistant_base import ToolError

URL = os.environ.get("WA_TEST_DATABASE_URL")
TRACE = '''Traceback (most recent call last):
  File "/opt/venv/lib/python3.14/site-packages/fastapi/routing.py", line 187, in app
  File "/srv/app/modules/example/api.py", line 54, in _setting
  File "/usr/local/lib/python3.14/json/__init__.py", line 352, in loads
json.decoder.JSONDecodeError: Extra data: line 1 column 5 (char 4)'''


def test_secrets_and_addresses_are_blanked_and_the_rest_is_kept() -> None:
    for raw, gone in (
        ("Authorization: Bearer abcdef1234567890", "abcdef1234567890"),
        ("GET https://api.example.test/x?api_key=s3cr3tvalue&lat=51.5", "s3cr3tvalue"),
        ('{"refresh_token": "1//0abcDEF-xyz", "ok": 1}', "1//0abcDEF-xyz"),
        ("mqtt password=hunter22 refused", "hunter22"),
        ("http://user:pa55word@192.168.1.5/feed", "pa55word"),
        ("https://calendar.google.com/calendar/ical/x/private-0a1b2c3d4e5f/basic.ics", "0a1b2c3d4e5f"),
        ("could not send to a.person@example.test", "a.person"),
        ("410 Gone for url 'https://api.octopus.energy/v1/accounts/A-1A2B3C4D/'", "1A2B3C4D"),
        ("GET /electricity-meter-points/1200000000001/meters/Z99X000001/consumption/", "1200000000001"),
        ("GET /electricity-meter-points/1200000000001/meters/Z99X000001/consumption/", "Z99X000001"),
        ("token was sk-ant-api03-abcdefghijklmnop", "abcdefghijklmnop"),
    ):  # fmt: skip
        assert gone not in D.clean(raw), raw
    assert "lat=51.5" in D.clean("https://api.example.test/x?api_key=s3cr3tvalue&lat=51.5")
    assert D.clean("running: cron:graph_build:1798751280123 (61.9 s)") == "running: cron:graph_build:1798751280123 (61.9 s)"
    plain = "GET /v1/bigevents/venues failed: HTTP 500 after 0.3 s"
    assert D.clean(plain) == plain and D.clean(None) == ""


def test_a_long_line_is_not_slow() -> None:
    t = time.perf_counter()
    for piece in ("a", "token", "a@", "http://a", "/private-", "a.", "="):
        D.clean(piece * 20000)
    assert time.perf_counter() - t < 2


def test_the_cause_says_what_happened_and_where_in_our_code() -> None:
    assert D.cause(TRACE) == "json.decoder.JSONDecodeError: Extra data: line 1 column 5 (char 4) (at app/modules/example/api.py:54, _setting)"
    assert D.cause(None) == "" and D.cause("ValueError: no") == "ValueError: no"


def test_they_only_read_and_a_known_user_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    assert TOOLS["whats_wrong"].kind == TOOLS["read_logs"].kind == "query"

    async def someone(_r: Any) -> Any:
        return SimpleNamespace(is_admin=False)

    monkeypatch.setattr(people, "identify", someone)
    for name in ("whats_wrong", "read_logs", "update_status", "start_update"):
        with pytest.raises(ToolError, match="administrator"):
            asyncio.run(TOOLS[name].run(SimpleNamespace(), {}))  # type: ignore[arg-type]


@pytest.fixture
def db(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    if not URL:
        pytest.skip("needs WA_TEST_DATABASE_URL")
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    async def nobody(_r: Any) -> None:
        return None

    monkeypatch.setattr(people, "identify", nobody)
    sync = sa.create_engine(URL)
    drop = "DROP TABLE IF EXISTS app_log, job_run, app_setting CASCADE"
    with sync.begin() as c:
        c.execute(text(drop))
        c.execute(text("CREATE TABLE app_setting (key text PRIMARY KEY, value jsonb NOT NULL, updated_at timestamptz NOT NULL DEFAULT now())"))
        c.execute(text("CREATE TABLE job_run (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, job text, started_at timestamptz DEFAULT now(), status text, error text)"))
        with Operations.context(MigrationContext.configure(c)):
            importlib.import_module("migrations.versions.0086_app_log").upgrade()
    yield URL
    with sync.begin() as c:
        c.execute(text(drop))
    sync.dispose()


def _ask(db: str, fill: list[tuple[str, dict[str, Any]]], problems: list[str] | None, *asks: tuple[str, dict[str, Any]]) -> list[dict[str, Any]]:
    from sqlalchemy.ext.asyncio import create_async_engine

    async def get(key: str) -> str | None:
        return "2027-01-04T09:00:00Z" if "heartbeat" in key else json.dumps({"problems": [{"text": p} for p in problems]}) if problems is not None else None

    async def go() -> list[dict[str, Any]]:
        engine = create_async_engine(db)
        try:
            async with engine.begin() as c:
                for sql, args in fill:
                    await c.execute(text(sql), args)
            req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine, redis=SimpleNamespace(get=get))))
            return [await TOOLS[n].run(req, a) for n, a in asks]
        finally:
            await engine.dispose()

    return asyncio.run(go())


LOG = "INSERT INTO app_log (level, process, module, logger, message, exc, repeats, at) VALUES (:l, 'api', :m, 'wa.x', :t, :e, :r, now() - make_interval(hours => :h))"


def _line(level: str, module: str, said: str, exc: str | None = None, repeats: int = 1, hours: int = 0) -> tuple[str, dict[str, Any]]:
    return LOG, {"l": level, "m": module, "t": said, "e": exc, "r": repeats, "h": hours}


def test_a_refused_update_is_explained_in_one_answer(db: str) -> None:
    setting = "INSERT INTO app_setting (key, value) VALUES (:k, CAST(:v AS jsonb))"
    job = "INSERT INTO job_run (job, status, error, started_at) VALUES (:j, :s, :e, now() - make_interval(mins => :m))"
    fill = [
        (setting, {"k": "auto_deploy_last", "v": json.dumps({"result": "rolled_back", "message": "0.9.0 failed its checks", "to_version": "0.9.0", "reported": "2027-01-04T04:20:00+00:00"})}),
        (setting, {"k": "auto_deploy_progress", "v": json.dumps({"steps": [{"label": "Take a backup", "state": "done"}, {"label": "Start the new version", "state": "failed", "note": "the new api failed: GET /v1/x"}]})}),
        (job, {"j": "nest_sync", "s": "error", "e": "NestError: refresh_token=abc123 rejected", "m": 1}),
        (job, {"j": "mended", "s": "error", "e": "x", "m": 9}), (job, {"j": "mended", "s": "ok", "e": None, "m": 2}),
        _line("ERROR", "example", "GET /v1/x failed", TRACE, 2), _line("ERROR", "example", "GET /v1/x failed", TRACE, 1, hours=3),
        _line("WARNING", "example", "slow"), _line("ERROR", "old", "long ago", hours=50),
    ]  # fmt: skip
    got = _ask(db, fill, ["The newest backup is from 1 January"], ("whats_wrong", {}))[0]
    said, data = got["text"], got["data"]
    assert "Last update: rolled_back" in said and "Update step failed: Start the new version: the new api failed: GET /v1/x" in said
    assert "Self-check: The newest backup is from 1 January" in said and [j["job"] for j in data["failing_jobs"]] == ["nest_sync"] and "abc123" not in said
    assert [(e["module"], e["times"]) for e in data["errors"]] == [("example", 3)] and "(at app/modules/example/api.py:54, _setting)" in said
    assert data["could_not_read"] == []


def test_nothing_wrong_is_said_plainly_and_a_part_that_cannot_be_read_is_named(db: str) -> None:
    assert "Nothing wrong found in the last 24 hours" in _ask(db, [], [], ("whats_wrong", {}))[0]["text"]
    got = _ask(db, [("DROP TABLE job_run", {})], [], ("whats_wrong", {"hours": "many"}))[0]
    assert "Could not be read: failing_jobs" in got["text"] and "Nothing wrong" not in got["text"]


def test_the_logs_can_be_searched(db: str) -> None:
    fill = [_line("ERROR", "example", "GET /v1/x failed", TRACE), _line("WARNING", "nest", "100% of a_b refused"), _line("INFO", "core", "started"), _line("WARNING", "nest", "older", hours=30)]
    every, info, words, module, full, wild, none = _ask(db, fill, [], ("read_logs", {}), ("read_logs", {"level": "info"}), ("read_logs", {"words": "extra data"}),
        ("read_logs", {"module": "nest", "hours": 48}), ("read_logs", {"level": "error", "full": True}), ("read_logs", {"words": "0% of a_b"}), ("read_logs", {"words": "a%b"}))  # fmt: skip
    n = lambda r: len(r["data"]["lines"])
    assert (n(every), n(info), n(words), n(module), n(full), n(wild), n(none)) == (2, 3, 1, 2, 1, 1, 0)
    assert "traceback" not in every["data"]["lines"][0] and "Traceback (most recent" in full["text"] and none["text"].startswith("No log lines")
    with pytest.raises(ToolError, match="level is"):
        _ask(db, [], [], ("read_logs", {"level": "loud"}))


def test_an_update_is_started_only_when_confirmed_and_only_once(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import autodeploy

    held = {"held": True, "why": "the car is charging"}

    async def hold(_r: Any, wait: bool) -> dict[str, Any]:
        return dict(held)

    monkeypatch.setattr(autodeploy, "hold", hold)
    t = TOOLS["start_update"]
    assert t.kind == "action" and not t.siri_safe and TOOLS["update_status"].kind == "query"

    async def go() -> None:
        engine = create_async_engine(db)
        req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine)))
        asked = lambda: autodeploy.state(req)
        try:
            for args, why in (({}, "confirm"), ({"confirm": "yes"}, "confirm"), ({"confirm": True}, "charging")):
                with pytest.raises(ToolError, match=why):
                    await t.run(req, args)
            assert (await asked())["request"] is None
            assert "Looking for a newer release" in (await t.run(req, {"only_check": True}))["text"] and (await asked())["request"]["kind"] == "check"
            await autodeploy._put(req, autodeploy.ASK, {})
            held["held"] = False
            assert "Update started" in (await t.run(req, {"confirm": True}))["text"]
            first = (await asked())["request"]
            assert first["kind"] == "update" and "picks it up within a minute" in (await t.run(req, {"confirm": True}))["text"]
            assert (await asked())["request"]["asked"] == first["asked"]  # asked twice, started once
            await autodeploy.claim(req)
            await autodeploy._put(req, autodeploy.PROGRESS, {"kind": "update", "steps": [{"id": "pull", "label": "Look for it", "state": "done"}, {"id": "deploy", "label": "Start the new version", "state": "running"}]})
            await autodeploy._put(req, autodeploy.LAST, {"result": "rolled_back", "message": "Why: the new api failed: GET /v1/x", "reported": "2027-01-04T04:20:00"})
            said = (await TOOLS["update_status"].run(req, {}))["text"]
            assert "under way: start the new version" in said and "rolled back (2027-01-04T04:20). Why: the new api failed: GET /v1/x" in said
        finally:
            await engine.dispose()

    asyncio.run(go())


def test_a_client_that_may_only_read_cannot_start_one(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import assistant

    async def on(_r: Any) -> set[str]:
        return set(TOOLS)

    monkeypatch.setattr(assistant, "_available", on)
    req: Any = SimpleNamespace(state=SimpleNamespace(client_access="read"))
    with pytest.raises(ToolError, match="may only read"):
        asyncio.run(assistant.run_tool(req, "start_update", {"confirm": True}))
    assert assistant.tool_hints(TOOLS["start_update"])["destructiveHint"]  # so an assistant asks the person first


@pytest.mark.asyncio
async def test_the_newest_release_is_judged_against_the_version_running_now(monkeypatch: pytest.MonkeyPatch) -> None:
    """An old look must not be told as the newest release, and 0.9 is older than 0.172."""
    from app import autodeploy, diagnose

    async def yes(request: Any) -> None:
        return None

    monkeypatch.setattr(diagnose, "_admins_only", yes)

    async def said(newest: str) -> str:
        async def state(request: Any) -> dict[str, Any]:
            return {"running": {"version": "0.172.1"}, "request": None, "progress": None, "last_run": None, "update_takes": {"minutes": 25},
                    "available": {"version": newest, "newer": True, "notes": [], "at": "2027-01-01T04:00:00"}}  # fmt: skip

        monkeypatch.setattr(autodeploy, "state", state)
        return str((await diagnose.update_status_tool(None, {}))["text"])  # type: ignore[arg-type]

    assert await said("0.172.2") == "Running 0.172.1. 0.172.2 is out (looked 2027-01-01T04:00)."
    assert "That is the newest release" in await said("0.172.1")
    for old in ("0.155.1", "0.9.0"):
        assert await said(old) == "Running 0.172.1."
