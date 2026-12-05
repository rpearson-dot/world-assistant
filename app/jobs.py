"""Record every scheduled job run in Postgres so the status page can show it."""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app import applog

log = logging.getLogger("wa.jobs")

PROCESS = "api"  # which process this is (the worker sets "worker"), so a restart can mark its own unfinished runs
_RUN: ContextVar[int | None] = ContextVar("job_run_id", default=None)

_NAME: ContextVar[str | None] = ContextVar("job_name", default=None)
_SAID: dict[int, float] = {}  # run id -> when its progress was last put in the log
LONG_SECONDS = 20  # a job that ran this long is put in the log when it ends (the quick ones run every minute: not a line each)
SAY_EVERY = 300  # a long job's progress goes in the log at most this often

KEEP_DAYS = 14
TIDY_EVERY = 3600.0  # old job rows are cleared at most this often (it ran with every job, about once a minute)
_tidied = float("-inf")  # when this process last cleared them (time.monotonic())
_SKIPPED = {"disabled", "no key", "up to date"}


QUIET = 900.0  # record_every for jobs that run every few minutes: a successful run is written at most this often
_recorded: dict[str, float] = {}  # quiet jobs: when this process last wrote a run of each (time.monotonic())


async def tracked(
    engine: AsyncEngine,
    name: str,
    work: Callable[[], Awaitable[Any]],
    *,
    record_every: float | None = None,
) -> Any:
    """Run `work`, writing a job_run row before and after. Errors are re-raised.

    record_every (seconds): for jobs that run every minute or two. The run is not written beforehand; a failure is always
    written, a success only when none has been written for this long, and always the first success after a failure (so
    "failed three times in a row" stays true). The pages and the watchdog still see the job running and failing; the
    table just isn't given 1,440 identical rows a day."""
    if record_every is not None:
        return await _quiet(engine, name, work, record_every)
    global _tidied
    async with engine.begin() as conn:
        if time.monotonic() - _tidied >= TIDY_EVERY:
            _tidied = time.monotonic()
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
    token, ntoken, t0 = _RUN.set(run_id), _NAME.set(name), time.monotonic()
    try:
        result = await work()
    except Exception as exc:
        await _finish(engine, run_id, "error", None, f"{type(exc).__name__}: {exc}")
        log.exception("job %s failed", name)
        raise
    finally:
        _RUN.reset(token)
        _NAME.reset(ntoken)
        _SAID.pop(run_id, None)
    skipped = (isinstance(result, str) and result in _SKIPPED) or (
        isinstance(result, dict) and bool(result.get("not_set_up"))
    )
    status = "skipped" if skipped else "ok"
    await _finish(engine, run_id, status, result, None)
    took = time.monotonic() - t0
    if (trouble := _trouble(result)) and not skipped:
        log.warning("job %s finished with problems after %d s: %s", name, round(took), trouble)
    elif not skipped and took >= LONG_SECONDS:
        applog.event(f"job {name} finished in {round(took)} s: {_summary(result)}", module=module_of_job(name))
    return result


async def _quiet(engine: AsyncEngine, name: str, work: Callable[[], Awaitable[Any]], every: float) -> Any:
    t0 = time.monotonic()
    token = _NAME.set(name)
    try:
        result = await work()
    except Exception as exc:
        _recorded[name] = float("-inf")  # the next success is written too
        await _record(engine, name, "error", None, f"{type(exc).__name__}: {exc}", t0)
        log.exception("job %s failed", name)
        raise
    finally:
        _NAME.reset(token)
    skipped = (isinstance(result, str) and result in _SKIPPED) or (
        isinstance(result, dict) and bool(result.get("not_set_up"))
    )
    if (trouble := _trouble(result)) and not skipped:
        log.warning("job %s finished with problems: %s", name, trouble)
    if time.monotonic() - _recorded.get(name, float("-inf")) >= every:
        _recorded[name] = time.monotonic()
        await _record(engine, name, "skipped" if skipped else "ok", result, None, t0)
    return result


async def _record(engine: AsyncEngine, name: str, status: str, result: Any, error: str | None, t0: float) -> None:
    """One finished run, written in one go (a quiet job's)."""
    try:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO job_run (job, process, started_at, finished_at, status, result, error) "
                    "VALUES (:job, :p, now() - make_interval(secs => :took), now(), :status, CAST(:result AS jsonb), :error)"
                ),
                {"job": name, "p": PROCESS, "took": time.monotonic() - t0, "status": status,
                 "result": json.dumps(result, default=str), "error": error},
            )  # fmt: skip
    except Exception:
        log.exception("could not record job %s", name)


_PROBLEM_KEYS = {"error", "errors", "problem", "problems", "failed", "recall_errors", "schoolrun_error", "ha_error"}


def _trouble(result: Any, depth: int = 0) -> str:
    """The problems a job reports in its own result (a job that catches its failures and carries on, so as not to stop the
    rest, still says so in the log). Empty when it reports none."""
    if not isinstance(result, dict) or depth > 2:
        return ""
    found: list[str] = []
    for k, v in result.items():
        if k in _PROBLEM_KEYS and v and v != 0:
            words = "; ".join(str(x) for x in v) if isinstance(v, (list, tuple)) else str(v)
            found.append(f"{k}: {words[:400]}")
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


def _summary(result: Any) -> str:
    """A job's result in a line: `read: 4; seeded: 12`."""
    if isinstance(result, dict):
        return "; ".join(f"{k}: {v}" for k, v in result.items())[:500] or "done"
    return str(result)[:500]


_MODULE_OF: dict[str, str] = {}


def module_of_job(name: str) -> str:
    """The module a job belongs to (from the modules' own lists of their jobs), so its lines sit under that module."""
    if not _MODULE_OF:
        try:
            from app.modules.builtin import BUILTIN

            for m in BUILTIN:
                for j in m.jobs:
                    _MODULE_OF.setdefault(j, m.id)
        except Exception:
            log.debug("could not map jobs to modules", exc_info=True)
    return _MODULE_OF.get(name, "core")


async def say(engine: AsyncEngine, words: str) -> None:
    """What the running job is doing now (shown on the Modules page while it runs). A no-op outside a tracked job."""
    run_id = _RUN.get()
    if run_id is None:
        return
    now = time.monotonic()
    if now - _SAID.get(run_id, -SAY_EVERY) >= SAY_EVERY:  # the first, then one every few minutes: a trail, not a flood
        _SAID[run_id] = now
        name = _NAME.get() or "job"
        applog.event(f"{name}: {words}", module=module_of_job(name))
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
