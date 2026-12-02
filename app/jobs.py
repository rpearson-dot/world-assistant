"""Record every scheduled job run in Postgres so the status page can show it."""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

log = logging.getLogger("wa.jobs")

PROCESS = "api"  # which process this is (the worker sets "worker"), so a restart can mark its own unfinished runs
_RUN: ContextVar[int | None] = ContextVar("job_run_id", default=None)

KEEP_DAYS = 14
_SKIPPED = {"disabled", "no key", "up to date"}


async def tracked(engine: AsyncEngine, name: str, work: Callable[[], Awaitable[Any]]) -> Any:
    """Run `work`, writing a job_run row before and after. Errors are re-raised."""
    async with engine.begin() as conn:
        await conn.execute(
            text("DELETE FROM job_run WHERE started_at < now() - make_interval(days => :d)"),
            {"d": KEEP_DAYS},
        )
        run_id = (
            await conn.execute(
                text("INSERT INTO job_run (job, process) VALUES (:job, :p) RETURNING id"),
                {"job": name, "p": PROCESS},
            )
        ).scalar_one()
    token = _RUN.set(run_id)
    try:
        result = await work()
    except Exception as exc:
        await _finish(engine, run_id, "error", None, f"{type(exc).__name__}: {exc}")
        log.exception("job %s failed", name)
        raise
    finally:
        _RUN.reset(token)
    skipped = (isinstance(result, str) and result in _SKIPPED) or (
        isinstance(result, dict) and bool(result.get("not_set_up"))
    )
    status = "skipped" if skipped else "ok"
    await _finish(engine, run_id, status, result, None)
    if (trouble := _trouble(result)) and not skipped:
        log.warning("job %s finished with problems: %s", name, trouble)
    return result


_PROBLEM_KEYS = {"error", "errors", "problem", "problems", "failed", "recall_errors", "schoolrun_error", "ha_error"}


def _trouble(result: Any, depth: int = 0) -> str:
    """The problems a job reports in its own result (a job that catches its failures and carries on, so as not to stop the
    rest, still says so in the log). Empty when it reports none."""
    if not isinstance(result, dict) or depth > 2:
        return ""
    found: list[str] = []
    for k, v in result.items():
        if k in _PROBLEM_KEYS and v and v != 0:
            found.append(f"{k}: {str(v)[:200]}")
        elif isinstance(v, dict):
            inner = _trouble(v, depth + 1)
            if inner:
                found.append(f"{k} ({inner})")
    return "; ".join(found)[:600]


async def _finish(
    engine: AsyncEngine, run_id: int, status: str, result: Any, error: str | None
) -> None:
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    """
                    UPDATE job_run SET finished_at = now(), status = :status,
                      result = CAST(:result AS jsonb), error = :error WHERE id = :id
                    """
                ),
                {"id": run_id, "status": status, "error": error,
                 "result": json.dumps(result, default=str)},
            )  # fmt: skip
    except Exception:
        log.exception("could not record job result for run %s", run_id)


async def say(engine: AsyncEngine, words: str) -> None:
    """What the running job is doing now (shown on the Modules page while it runs). A no-op outside a tracked job."""
    run_id = _RUN.get()
    if run_id is None:
        return
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text("UPDATE job_run SET progress = :w WHERE id = :id"),
                {"id": run_id, "w": words[:300]},
            )
    except Exception:
        log.debug("could not record progress", exc_info=True)


async def mark_interrupted(engine: AsyncEngine) -> int:
    """At start-up: a run of this process still marked running was cut off by the restart. Say so, instead of leaving
    it "running" for ever."""
    try:
        async with engine.begin() as conn:
            r = await conn.execute(
                text(
                    "UPDATE job_run SET finished_at = now(), status = 'interrupted', "
                    "error = 'the process restarted while it was running' "
                    "WHERE finished_at IS NULL AND process = :p AND started_at < now() - interval '30 seconds'"
                ),
                {"p": PROCESS},
            )
    except Exception:  # noqa: BLE001 - before the migration has run, there is nothing to mark
        return 0
    n = r.rowcount or 0
    if n:
        log.warning("%d job run(s) were cut off by the restart and are marked interrupted", n)
    return n
