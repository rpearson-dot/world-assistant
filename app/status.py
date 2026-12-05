"""Read-only status API (the Settings page shows it).

Everything here reports what the application itself knows (job runs, stored data,
worker heartbeat). It cannot see other containers or Unraid, and it never writes.
"""

from __future__ import annotations

import gc
import logging
import os
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.auth import require_token
from app.ttlcache import TTLCache
from app.version import COMMIT, VERSION

log = logging.getLogger("wa.status")

router = APIRouter(prefix="/v1/status", tags=["status"], dependencies=[Depends(require_token)])


def _rows(result: Any) -> list[dict[str, Any]]:
    return [dict(r._mapping) for r in result]


JOBS_KEEP_S = 60.0
_jobs = TTLCache(JOBS_KEEP_S, 1)


async def _job_summary(conn: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    out["jobs_latest"] = _rows(
        await conn.execute(
            text(
                """
                SELECT DISTINCT ON (job) job, started_at, finished_at, status, result, error,
                       round(extract(epoch FROM finished_at - started_at)::numeric, 1) AS seconds
                FROM job_run ORDER BY job, started_at DESC
                """
            )
        )
    )
    out["jobs_last_24h"] = _rows(
        await conn.execute(
            text(
                """
                SELECT job, status, count(*) AS runs FROM job_run
                WHERE started_at > now() - interval '24 hours' GROUP BY job, status
                ORDER BY job, status
                """
            )
        )
    )
    return out


@router.get("")
async def status(request: Request) -> dict[str, Any]:
    out: dict[str, Any] = {"time": datetime.now(UTC).isoformat(),
                           "version": VERSION, "commit": COMMIT}  # fmt: skip
    async with request.app.state.engine.connect() as conn:
        jobs = _jobs.get("jobs")
        if jobs is None:  # the two job summaries read the whole job history: kept for a minute
            jobs = await _job_summary(conn)
            _jobs.put("jobs", jobs)
        out.update(jobs)
        out["events_live"] = _rows(
            await conn.execute(
                text(
                    """
                    SELECT scope, kind, status, count(*) AS n FROM nh_event
                    WHERE cleared_at IS NULL GROUP BY 1, 2, 3 ORDER BY 1, 2, 3
                    """
                )
            )
        )
        out["events_total"] = (  # the planner's estimate once it has one (a full count each visit added up)
            await conn.execute(
                text(
                    "SELECT CASE WHEN reltuples > 0 THEN reltuples::bigint ELSE (SELECT count(*) FROM nh_event) END "
                    "FROM pg_class WHERE oid = 'nh_event'::regclass"
                )
            )
        ).scalar_one()
        out["corridors"] = _rows(
            await conn.execute(
                text(
                    """
                    SELECT c.id, c.name, c.enabled, c.source, jsonb_array_length(c.centreline) AS points,
                           count(e.record_id) FILTER (WHERE ev.cleared_at IS NULL) AS live_events,
                           count(e.record_id) FILTER (WHERE ev.cleared_at IS NULL
                                                      AND ev.status = 'active') AS active_events
                    FROM nh_corridor c
                    LEFT JOIN nh_event_corridor e ON e.corridor_id = c.id
                    LEFT JOIN nh_event ev ON ev.record_id = e.record_id
                    GROUP BY c.id ORDER BY c.id
                    """
                )
            )
        )
        out["signs"] = _rows(
            await conn.execute(
                text(
                    """
                    SELECT count(*) AS total,
                           count(*) FILTER (WHERE jsonb_array_length(lines) > 0) AS showing_text,
                           max(last_seen) AS last_seen,
                           (SELECT count(*) FROM nh_sign_message) AS messages_logged
                    FROM nh_sign
                    """
                )
            )
        )[0]
        out["fuel"] = _rows(
            await conn.execute(
                text(
                    """
                    SELECT (SELECT count(*) FROM fuel_station) AS stations,
                           (SELECT count(*) FROM fuel_price) AS prices,
                           (SELECT count(*) FROM fuel_price WHERE fuel_type = 'E10') AS e10_prices,
                           (SELECT max(observed_at) FROM fuel_price) AS prices_observed_at
                    """
                )
            )
        )[0]
        out["raw_capture"] = _rows(
            await conn.execute(
                text("SELECT count(*) AS rows, max(captured_at) AS latest FROM raw_capture")
            )
        )[0]
    try:
        out["worker_heartbeat"] = await request.app.state.redis.get("wa:worker:heartbeat")
    except Exception as exc:  # noqa: BLE001 - report, don't fail the page
        log.warning("status: could not read the worker heartbeat: %s", exc)
        out["worker_heartbeat"] = f"error: {type(exc).__name__}"
    return out


@router.get("/jobs")
async def jobs(
    request: Request,
    job: str | None = None,
    limit: int = Query(20, ge=1, le=200),
) -> list[dict[str, Any]]:
    async with request.app.state.engine.connect() as conn:
        return _rows(
            await conn.execute(
                text(
                    """
                    SELECT id, job, started_at, finished_at, status, result, error
                    FROM job_run WHERE (CAST(:job AS text) IS NULL OR job = :job)
                    ORDER BY started_at DESC LIMIT :limit
                    """
                ),
                {"job": job, "limit": limit},
            )
        )


@router.get("/events")
async def events(
    request: Request,
    corridor: str | None = None,
    status: str | None = Query(None, description="e.g. active, planned, suspended"),
    kind: str | None = Query(None, description="closure or speed"),
    limit: int = Query(50, ge=1, le=500),
) -> list[dict[str, Any]]:
    """Live stored events, optionally only those tagged to a corridor."""
    async with request.app.state.engine.connect() as conn:
        return _rows(
            await conn.execute(
                text(
                    """
                    SELECT e.record_id, e.scope, e.kind, e.status, e.start_time, e.end_time,
                           e.limit_mph, e.detail, e.roads,
                           e.segments -> 0 ->> 'description' AS description,
                           e.segments -> 0 ->> 'direction' AS direction
                    FROM nh_event e
                    WHERE e.cleared_at IS NULL
                      AND (CAST(:status AS text) IS NULL OR e.status = :status)
                      AND (CAST(:kind AS text) IS NULL OR e.kind = :kind)
                      AND (CAST(:corridor AS text) IS NULL OR EXISTS (
                            SELECT 1 FROM nh_event_corridor x
                            WHERE x.record_id = e.record_id AND x.corridor_id = :corridor))
                    ORDER BY e.start_time DESC NULLS LAST LIMIT :limit
                    """
                ),
                {"status": status, "kind": kind, "corridor": corridor, "limit": limit},
            )
        )


def _sample(points: list[list[float]], n: int = 6) -> list[list[float]]:
    """At most n points spread along a line, always including both ends."""
    if len(points) <= n:
        return points
    step = (len(points) - 1) / (n - 1)
    return [points[round(i * step)] for i in range(n)]


@router.get("/events/map")
async def events_map(
    request: Request,
    planned_days: int = Query(
        7, ge=0, le=60, description="planned works starting within this many days"
    ),
) -> dict[str, Any]:
    """Every live road event nationwide with where it is, for a client that filters by its own
    location (Home Assistant). Unplanned events always; planned only if they start soon."""
    async with request.app.state.engine.connect() as conn:
        rows = _rows(
            await conn.execute(
                text(
                    """
                    SELECT record_id, scope, kind, status, start_time, end_time, limit_mph, detail,
                           cause, roads, segments
                    FROM nh_event
                    WHERE cleared_at IS NULL
                      AND (end_time IS NULL OR end_time > now())
                      AND (scope = 'unplanned'
                           OR start_time IS NULL
                           OR start_time < now() + make_interval(days => :days))
                    ORDER BY start_time DESC NULLS LAST
                    """
                ),
                {"days": planned_days},
            )
        )
    out: list[dict[str, Any]] = []
    for r in rows:
        segs = r.pop("segments") or []
        pts = [p for sg in segs for p in (sg.get("points") or [])]
        if not pts:
            continue
        first = segs[0]
        out.append({
            "id": r["record_id"], "scope": r["scope"], "kind": r["kind"], "status": r["status"],
            "start": r["start_time"], "end": r["end_time"], "limit_mph": r["limit_mph"],
            "detail": r["detail"], "cause": r["cause"], "roads": r["roads"],
            "description": first.get("description"), "direction": first.get("direction"),
            "lat": round(pts[0][0], 5), "lon": round(pts[0][1], 5),
            "pts": [[round(a, 4), round(b, 4)] for a, b in _sample(pts)],
        })  # fmt: skip
    return {"count": len(out), "events": out}


# --- where the memory and the database time go ---------------------------------------------------------


def _rss_mb() -> float | None:
    """This process's resident memory, from /proc (Linux), in MB."""
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        pass
    return None


_CACHES = {
    "tfl": ("app.modules.tfl.tfl", "_cache"),
    "crime": ("app.modules.crime.crime", "_cache"),
    "food": ("app.modules.food.food", "_cache"),
    "environment": ("app.modules.environment.sources.environment.clients", "_cache"),
    "shopping slots": ("app.modules.shopping.shopping", "_slots_cache"),
    "graph answers": ("app.modules.graph.graph_routes", "_answers"),
}


@router.get("/memory")
async def memory() -> dict[str, Any]:
    """What this process holds in memory: its size, how many Python objects of each kind, and the cache sizes.

    Open it twice, a day apart: whatever type has grown is what is filling the process. It walks every live object,
    so it takes a second or two and is for diagnosing, not for polling.
    """
    import importlib

    counts = Counter(type(o).__name__ for o in gc.get_objects())
    caches: dict[str, int | str] = {}
    for name, (mod, attr) in _CACHES.items():
        try:
            caches[name] = len(getattr(importlib.import_module(mod), attr))
        except (ImportError, AttributeError, TypeError) as exc:  # a module that is switched off or renamed
            caches[name] = f"unavailable: {type(exc).__name__}"
    return {
        "process_id": os.getpid(),
        "rss_mb": _rss_mb(),
        "objects": sum(counts.values()),
        "top_object_types": [{"type": k, "count": v} for k, v in counts.most_common(15)],
        "caches": caches,
        "gc_counts": list(gc.get_count()),
        "event_loop": _loop_stats(),
    }


def _loop_stats() -> dict[str, Any]:
    """How often this process's event loop has been held up since it started (app/loopwatch.py)."""
    from app import loopwatch

    return {**loopwatch.stats, "stall_ms": round(loopwatch.STALL * 1000)}


@router.get("/database")
async def database(request: Request) -> dict[str, Any]:
    """Postgres from the inside: connections by program and state, the cache hit rate, the biggest tables and, when
    the statistics extension is loaded, the statements that took the most time."""
    out: dict[str, Any] = {}
    async with request.app.state.engine.connect() as conn:
        out["connections"] = _rows(
            await conn.execute(
                text(
                    "SELECT coalesce(nullif(application_name, ''), '(none)') AS program, state, count(*) AS n "
                    "FROM pg_stat_activity WHERE datname = current_database() GROUP BY 1, 2 ORDER BY n DESC"
                )
            )
        )
        out["settings"] = {
            r["name"]: r["setting"] + (r["unit"] or "")
            for r in _rows(
                await conn.execute(
                    text(
                        "SELECT name, setting, unit FROM pg_settings WHERE name IN "
                        "('max_connections', 'shared_buffers', 'effective_cache_size', 'work_mem', "
                        "'maintenance_work_mem', 'max_wal_size', 'random_page_cost')"
                    )
                )
            )
        }
        row = (
            await conn.execute(
                text(
                    "SELECT pg_database_size(current_database()) AS bytes, blks_hit, blks_read, "
                    "xact_commit, xact_rollback, deadlocks, temp_files "
                    "FROM pg_stat_database WHERE datname = current_database()"
                )
            )
        ).mappings().first()
        if row:
            reads = (row["blks_hit"] or 0) + (row["blks_read"] or 0)
            out["size_gb"] = round(row["bytes"] / 1e9, 2)
            out["cache_hit_percent"] = round(100 * (row["blks_hit"] or 0) / reads, 2) if reads else None
            out["deadlocks"] = row["deadlocks"]
            out["temp_files"] = row["temp_files"]  # sorts or joins that spilled to disk: raise work_mem if this climbs
        out["biggest_tables"] = _rows(
            await conn.execute(
                text(
                    "SELECT relname AS table, round(pg_total_relation_size(c.oid) / 1e6) AS mb, "
                    "c.reltuples::bigint AS rows_estimate FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE c.relkind = 'r' AND n.nspname = 'public' ORDER BY pg_total_relation_size(c.oid) DESC LIMIT 10"
                )
            )
        )
    try:
        async with request.app.state.engine.connect() as conn:
            out["slowest_statements"] = _rows(
                await conn.execute(
                    text(
                        "SELECT left(regexp_replace(query, '\\s+', ' ', 'g'), 160) AS statement, calls, "
                        "round(total_exec_time::numeric) AS total_ms, round(mean_exec_time::numeric, 1) AS mean_ms, "
                        "rows FROM pg_stat_statements WHERE dbid = (SELECT oid FROM pg_database "
                        "WHERE datname = current_database()) ORDER BY total_exec_time DESC LIMIT 10"
                    )
                )
            )
    except SQLAlchemyError:  # the extension is not loaded: say so, do not fail the page
        out["slowest_statements"] = "not available (Postgres was not started with pg_stat_statements)"
    return out
