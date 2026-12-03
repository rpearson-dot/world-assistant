"""The World Assistant log: warnings and errors collected into app_log, job progress, interrupted runs, and the Logs API
(needs the test database)."""

from __future__ import annotations

import importlib.util
import logging
import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import op as real_op  # noqa: F401
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app import applog, jobs

URL = os.environ.get("WA_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
VERSIONS = Path(__file__).parent.parent / "migrations" / "versions"


@pytest.fixture
def schema() -> Iterator[None]:
    engine = sa.create_engine(URL)  # type: ignore[arg-type]
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS app_log, job_run CASCADE"))
        conn.execute(text("CREATE TABLE job_run (id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, job text NOT NULL, "
                          "started_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz, status text NOT NULL DEFAULT 'running', "
                          "result jsonb, error text)"))  # fmt: skip
        with Operations.context(MigrationContext.configure(conn)):
            spec = importlib.util.spec_from_file_location("m0086", VERSIONS / "0086_app_log.py")
            assert spec and spec.loader
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            m.upgrade()
    yield
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS app_log, job_run CASCADE"))
    engine.dispose()


@pytest.fixture
async def engine(schema: None) -> AsyncIterator[AsyncEngine]:
    e = create_async_engine(URL)  # type: ignore[arg-type]
    applog._PENDING.clear()
    applog._RECENT.clear()
    yield e
    await e.dispose()


def test_a_logger_name_gives_its_module() -> None:
    assert applog.module_of("wa.nh.capture") == "nh"
    assert applog.module_of("wa.enrich") == "enrich"
    assert applog.module_of("arq.worker") == "core"


def test_only_warnings_and_worse_are_collected_and_never_the_noisy_libraries() -> None:
    applog._PENDING.clear()
    h = applog.DbHandler()
    for name, level in (("wa.enrich", logging.INFO), ("wa.enrich", logging.WARNING), ("httpx", logging.ERROR), ("wa.applog", logging.ERROR)):
        rec = logging.LogRecord(name, level, "x.py", 1, "msg %s", ("a",), None)
        if rec.levelno >= h.level:  # what logging itself checks before it hands a record to a handler
            h.handle(rec)
    # INFO is below the handler's level; httpx and our own logger are skipped by name
    assert [(i["module"], i["level"], i["message"]) for i in applog._PENDING] == [("enrich", "WARNING", "msg a")]


@needs_db
async def test_collected_lines_are_written_and_a_repeat_is_counted_not_duplicated(engine: AsyncEngine) -> None:
    applog.install("worker")
    log = logging.getLogger("wa.enrich")
    for _ in range(3):
        log.warning("land registry ccod: the service lists no full file for it")
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        log.exception("land registry fetch")
    applog.event("worker started")
    assert await applog.flush(engine) == 5
    async with engine.connect() as conn:
        rows = (await conn.execute(text("SELECT level, process, module, message, repeats, exc FROM app_log ORDER BY id"))).all()
    assert len(rows) == 3  # the three identical warnings are one row with repeats = 3
    assert rows[0][:3] == ("WARNING", "worker", "enrich") and rows[0][4] == 3
    assert rows[1][0] == "ERROR" and "RuntimeError: boom" in rows[1][5]
    assert rows[2][:2] == ("INFO", "worker")
    prob = await applog.latest_problems(engine)
    assert prob["enrich"]["level"] == "ERROR" and "land registry fetch" in prob["enrich"]["message"]
    assert "core" not in prob  # a process event is not a problem


@needs_db
async def test_old_lines_are_pruned(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("INSERT INTO app_log (at, level, process, module, logger, message) VALUES (now() - interval '40 days', 'ERROR', 'api', 'x', 'wa.x', 'old'), (now(), 'ERROR', 'api', 'x', 'wa.x', 'new')"))
    assert await applog.prune(engine) == 1


@needs_db
async def test_a_running_job_can_say_what_it_is_doing_and_a_failure_is_logged(engine: AsyncEngine) -> None:
    jobs.PROCESS = "worker"
    seen: list[str] = []

    async def work() -> str:
        await jobs.say(engine, "ccod: 50,000 rows read")
        async with engine.connect() as conn:
            seen.append((await conn.execute(text("SELECT progress FROM job_run WHERE finished_at IS NULL"))).scalar())
        return "done"

    assert await jobs.tracked(engine, "demo", work) == "done"
    assert seen == ["ccod: 50,000 rows read"]

    async def bad() -> None:
        raise ValueError("no")

    applog.install("worker")
    with pytest.raises(ValueError):
        await jobs.tracked(engine, "demo2", bad)
    assert any("job demo2 failed" in i["message"] for i in applog._PENDING)
    jobs.PROCESS = "api"
    await jobs.say(engine, "outside a job")  # a no-op, not an error


@needs_db
async def test_a_restart_marks_its_own_unfinished_runs_interrupted_and_leaves_the_other_processs(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("INSERT INTO job_run (job, process, started_at) VALUES ('land_registry_sync', 'api', now() - interval '1 hour'), "
                                "('poll_bus', 'worker', now() - interval '1 hour'), ('fresh', 'api', now())"))  # fmt: skip
    jobs.PROCESS = "api"
    assert await jobs.mark_interrupted(engine) == 1
    async with engine.connect() as conn:
        got = dict((await conn.execute(text("SELECT job, status FROM job_run"))).all())
    assert got == {"land_registry_sync": "interrupted", "poll_bus": "running", "fresh": "running"}


def test_a_job_that_carries_on_past_its_failures_still_says_so() -> None:
    assert jobs._trouble({"read": 3, "problems": ["12345678: refused"]}).startswith("problems: ")
    assert "recall_errors" in jobs._trouble({"recalls": {}, "recall_errors": ["r1: boom"]})
    assert "ccod (problem: the service lists no full file" in jobs._trouble({"ccod": {"problem": "the service lists no full file for it"}})
    assert jobs._trouble({"read": 3, "failed": 0}) == ""  # a count of none is not a problem
    assert jobs._trouble("disabled") == "" and jobs._trouble({"loaded": "x"}) == ""


def test_an_api_fault_is_filed_under_the_module_its_path_names() -> None:
    from app.main import _api_logger

    assert _api_logger({"path": "/v1/enrich/titles/sync"}) == "wa.enrich.api"
    assert applog.module_of(_api_logger({"path": "/v1/bus/trackers"})) == "bus"
    assert _api_logger({"path": "/healthz"}) == "wa.healthz.api"


def test_a_job_is_filed_under_the_module_that_lists_it() -> None:
    assert jobs.module_of_job("enrich_refresh") == "enrich"
    assert jobs.module_of_job("land_registry_sync") == "enrich"
    assert jobs.module_of_job("price_paid_sync") == "enrich"
    assert jobs.module_of_job("not_a_job") == "core"


def test_every_problem_a_job_lists_is_in_the_line_not_just_the_first() -> None:
    got = jobs._trouble({"read": 4, "problems": ["1: Companies House answered HTTP 502", "2: Companies House answered HTTP 502"]})
    assert "1: Companies House answered HTTP 502; 2: Companies House answered HTTP 502" in got


@needs_db
async def test_a_long_jobs_progress_and_its_end_are_in_the_log_and_a_quick_job_is_not(engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    applog._PENDING.clear()
    jobs.PROCESS = "worker"

    async def slow() -> dict[str, int]:
        await jobs.say(engine, "res_cov: 50,000 rows read, 12 s")
        await jobs.say(engine, "res_cov: 100,000 rows read, 24 s")  # inside five minutes of the last: not another line
        return {"read": 2}

    monkeypatch.setattr(jobs, "LONG_SECONDS", 0)
    await jobs.tracked(engine, "land_registry_sync", slow)
    lines = [(i["module"], i["level"], i["message"]) for i in applog._PENDING]
    assert lines[0] == ("enrich", "INFO", "land_registry_sync: res_cov: 50,000 rows read, 12 s")
    assert len(lines) == 2 and lines[1][2].startswith("job land_registry_sync finished in") and "read: 2" in lines[1][2]

    applog._PENDING.clear()
    monkeypatch.setattr(jobs, "LONG_SECONDS", 20)

    async def quick() -> dict[str, int]:
        return {"lookups": 116}

    await jobs.tracked(engine, "network_pihole", quick)
    assert not applog._PENDING  # the jobs that run every minute are not a line each
    jobs.PROCESS = "api"
