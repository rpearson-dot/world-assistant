"""arq worker: scheduled and background jobs live here."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import UTC, datetime
from typing import Any, ClassVar

from arq import cron
from arq.connections import RedisSettings
from sqlalchemy import text

from app import applog, jobs, logship, loopwatch
from app.config import get_settings
from app.db import make_engine
from app.logging import configure_logging
from app.modules import registry
from app.modules.gate import gated
from app.ratelimit import SlidingWindowLimiter

log = logging.getLogger("wa.worker")


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    jobs.PROCESS = "worker"
    applog.install("worker")
    ctx["engine"] = make_engine(settings.database_url, long_lived=True)
    ctx["applog"] = asyncio.create_task(applog.run(ctx["engine"]))
    ctx["logship"] = logship.start(ctx["engine"], "wa-worker")  # to a syslog server, if chosen (app/logship.py)
    ctx["loopwatch"] = loopwatch.start()  # logs when the worker's event loop is held up, with the jobs running
    ctx["started"] = time.monotonic()
    await _how_it_ended(ctx)
    await jobs.mark_interrupted(ctx["engine"])
    # One shared budget for every National Highways call, across all processes.
    ctx["limiter"] = SlidingWindowLimiter(ctx["redis"], "nh", settings.nh_rate_limit_per_minute)
    # Fuel Finder allows 100 requests a minute and one at a time; stay well inside it.
    ctx["fuel_limiter"] = SlidingWindowLimiter(ctx["redis"], "fuel", 60)
    await heartbeat(ctx)  # alive from the first second, not after the next five-minute mark
    await first_loads(ctx)
    await resume_loads(ctx)
    log.info("world-assistant worker started (nh capture enabled=%s)", settings.nh_capture_enabled)
    applog.event("worker started")


def _rss_mb() -> int | None:
    """This process's memory in use, in MB (Linux)."""
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) // 1024
    except (OSError, ValueError):
        pass
    return None


async def _how_it_ended(ctx: dict[str, Any]) -> None:
    """On start: did the last worker stop cleanly? If not, say when it was last seen, how much memory it held and which
    jobs were running, so a worker that keeps being killed leaves its evidence."""
    r = ctx["redis"]
    try:
        last = await r.get("wa:worker:last")
        clean = await r.get("wa:worker:clean")
        running = await r.hgetall("wa:worker:running")
        await r.delete("wa:worker:clean", "wa:worker:running")
    except Exception:  # noqa: BLE001
        return
    if not last or clean:
        return
    try:
        seen = json.loads(last)
    except ValueError:
        seen = {}
    names = (
        ", ".join(
            sorted(
                (k.decode() if isinstance(k, bytes) else k).split(":")[1]
                if ":" in str(k)
                else str(k)
                for k in running
            )
        )
        or "none"
    )
    log.warning(
        "the previous worker did not stop cleanly: last seen %s, up %s min, memory %s MB, jobs running then: %s",
        seen.get("at"), seen.get("up_min"), seen.get("rss_mb"), names,
    )  # fmt: skip


async def job_start(ctx: dict[str, Any]) -> None:
    ctx["loopwatch_key"] = loopwatch.begin(str(ctx.get("job_id") or "job"))
    try:
        await ctx["redis"].hset("wa:worker:running", ctx["job_id"], int(time.time()))
    except Exception:
        log.debug("worker bookkeeping failed", exc_info=True)


async def job_end(ctx: dict[str, Any]) -> None:
    loopwatch.end(ctx.pop("loopwatch_key", 0))
    try:
        await ctx["redis"].hdel("wa:worker:running", ctx["job_id"])
    except Exception:
        log.debug("worker bookkeeping failed", exc_info=True)


# Reference data that is otherwise loaded overnight: (table, job, the setting that turns it on).
FIRST_LOADS = (
    ("fuel_station", "fuel_sync_stations", "fuel_poll_enabled"),
    ("naptan_stop", "naptan_sync", "naptan_poll_enabled"),
    ("rail_station", "railcodes_sync", "naptan_poll_enabled"),
    ("postcode", "codepoint_sync", "codepoint_poll_enabled"),
    ("boundary", "boundary_sync", "boundary_poll_enabled"),
)


async def first_loads(ctx: dict[str, Any]) -> list[str]:
    """On a new install, load what would otherwise wait for tonight's run (stations, stops, postcodes).

    Only for an empty table and a switched-on poll. The fixed job id means a restart does not queue it twice.
    Fuel stations without a Fuel Finder key just skip, as they do at night.
    """
    settings = get_settings()
    queued: list[str] = []
    for table, job, switch in FIRST_LOADS:
        if not getattr(settings, switch, False):
            continue
        try:
            async with ctx["engine"].connect() as conn:
                empty = not (
                    await conn.execute(text(f"SELECT EXISTS (SELECT 1 FROM {table})"))
                ).scalar_one()
        except Exception:  # a missing table (before migrations) must not stop the worker
            log.warning("could not check %s for a first load", table, exc_info=True)
            continue
        if empty and await ctx["redis"].enqueue_job(
            job, _job_id=f"wa:first-load:{job}", _defer_by=30
        ):
            queued.append(job)
    if queued:
        log.info("first start: loading %s now rather than tonight", ", ".join(queued))
    return queued


async def resume_loads(ctx: dict[str, Any]) -> bool:
    """A Land Registry file loaded part-way when the worker stopped? Carry on now, not at tomorrow's run (the rows already
    staged are kept, and the same month's file is skipped up to where it got)."""
    try:
        async with ctx["engine"].connect() as conn:
            row = (await conn.execute(text("SELECT value FROM app_setting WHERE key = 'enrich_load'"))).first()
    except Exception:  # noqa: BLE001 - a missing table (before migrations) must not stop the worker
        return False
    value = (json.loads(row[0]) if isinstance(row[0], str) else row[0]) if row else None
    if not value:
        return False
    # The same four hours the daily run gets: a job queued by hand does not take the cron's timeout, and the worker's
    # default (five minutes) cut every resume off part-way, over and over.
    queued = await ctx["redis"].enqueue_job("land_registry_sync", _job_id="wa:resume:land_registry_sync", _defer_by=60, _job_timeout=14400)
    if queued:
        log.info("a Land Registry load was cut off (%s): carrying on", ", ".join(sorted(value)))
    return bool(queued)


async def shutdown(ctx: dict[str, Any]) -> None:
    from app.modules import registry

    for _, close in registry.provided(
        "shutdown"
    ):  # modules' own connections (the graph's Neo4j driver)
        await close()
    await loopwatch.stop(ctx.get("loopwatch"))
    await logship.stop(ctx.get("logship"))
    log.info("world-assistant worker stopping")
    applog.event("worker stopping")
    try:
        await ctx["redis"].set("wa:worker:clean", "1", ex=3600)
    except Exception:
        log.debug("worker bookkeeping failed", exc_info=True)
    ctx["applog"].cancel()  # writes what is left before it ends
    await asyncio.gather(ctx["applog"], return_exceptions=True)
    await ctx["engine"].dispose()


async def heartbeat(ctx: dict[str, Any]) -> None:
    """Proves the worker is alive and scheduling. Adapter jobs get added beside this."""
    now = datetime.now(UTC).isoformat()
    await ctx["redis"].set("wa:worker:heartbeat", now, ex=600)
    up = round((time.monotonic() - ctx["started"]) / 60) if "started" in ctx else None
    await ctx["redis"].set(
        "wa:worker:last", json.dumps({"at": now, "up_min": up, "rss_mb": _rss_mb()}), ex=86400
    )


def _jobs() -> tuple[list[Any], list[Any]]:
    """Every module's worker jobs and their schedules, each wrapped so it stands down while its module is off."""
    settings = get_settings()
    functions: list[Any] = [heartbeat]
    crons: list[Any] = [cron(heartbeat, minute=set(range(0, 60, 5)))]
    for module_id, job in registry.worker_jobs():
        try:
            fn = gated(registry.import_string(job.func), module_id)
        except Exception:
            log.warning(
                "job %s of module %s could not be loaded", job.func, module_id, exc_info=True
            )
            continue
        functions.append(fn)
        if job.cron is not None:
            spec = job.cron(settings) if callable(job.cron) else job.cron
            crons.append(cron(fn, **spec))
    return functions, crons


_FUNCTIONS, _CRONS = _jobs()


class WorkerSettings:
    functions: ClassVar[list] = _FUNCTIONS
    cron_jobs: ClassVar[list] = _CRONS
    on_startup = startup
    on_shutdown = shutdown
    on_job_start = job_start
    on_job_end = job_end
    redis_settings = RedisSettings.from_dsn(get_settings().redis_dsn)
    # Dedicated queue name so a shared Redis never mixes our jobs with another app's.
    queue_name = "wa:arq"
    health_check_interval = 30
    health_check_key = "wa:arq:health-check"
    # An update starts the new worker before stopping this one; stopping waits up to this long for running jobs to
    # finish instead of cutting them off (compose's stop_grace_period is longer).
    job_completion_wait = 120
