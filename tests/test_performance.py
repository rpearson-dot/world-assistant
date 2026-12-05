"""The caps and caches that keep a long-running process from growing, and the graph answers that are remembered."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import db
from app.main import app
from app.modules.graph import explore, graph_routes
from app.ttlcache import BoundedDict, TTLCache


def test_a_bounded_dict_drops_its_oldest_entries() -> None:
    d = BoundedDict(3)
    for i in range(5):
        d[i] = i
    assert list(d) == [2, 3, 4]


def test_a_refreshed_key_is_the_newest() -> None:
    d = BoundedDict(3)
    d["a"], d["b"], d["c"] = 1, 2, 3
    d["a"] = 9  # touched again, so it outlives "b"
    d["d"] = 4
    assert "a" in d and "b" not in d


def test_a_ttl_cache_expires_and_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [100.0]
    monkeypatch.setattr("app.ttlcache.time.monotonic", lambda: now[0])
    c = TTLCache(ttl=10, limit=2)
    c.put("a", 1)
    assert c.get("a") == 1
    now[0] += 11
    assert c.get("a") is None and len(c) == 0
    c.put("x", 1), c.put("y", 2), c.put("z", 3)
    assert len(c) == 2 and c.get("x") is None


def test_engines_have_small_capped_pools() -> None:
    short = db.make_engine("postgresql+psycopg://u:p@localhost/x")
    long = db.make_engine("postgresql+psycopg://u:p@localhost/x", long_lived=True)
    assert (short.pool.size(), short.pool._max_overflow) == (2, 3)  # type: ignore[attr-defined]
    assert (long.pool.size(), long.pool._max_overflow) == (10, 10)  # type: ignore[attr-defined]


def test_no_module_builds_an_engine_with_the_defaults() -> None:
    import pathlib

    offenders = [
        str(p)
        for p in pathlib.Path("app").rglob("*.py")
        if str(p) not in {"app/db.py", "app/modules/network/listener.py", "app/outside/gate.py"}
        and "create_async_engine" in p.read_text()
    ]
    assert not offenders, f"use app.db.make_engine: {offenders}"


def test_graph_answers_are_remembered_until_a_rebuild(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_TOKEN", "tok")
    h = {"Authorization": "Bearer tok"}
    graph_routes._answers.clear()
    calls: list[str] = []

    async def fake_read(cypher: str, **params: object) -> dict[str, object]:
        calls.append(cypher)
        return {"nodes": [], "edges": [], "columns": [], "rows": [], "truncated": False}

    monkeypatch.setattr(explore, "read", fake_read)
    c = TestClient(app)
    for _ in range(3):
        assert c.post("/v1/graph/query", json={"preset": "around-home"}, headers=h).status_code == 200
    assert len(calls) == 1  # asked once, answered three times
    for _ in range(2):  # your own Cypher is never remembered
        assert c.post("/v1/graph/query", json={"cypher": "MATCH (n) RETURN n"}, headers=h).status_code == 200
    assert len(calls) == 3
    graph_routes._answers.clear()


def test_the_memory_page_reports_size_and_caches(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_TOKEN", "tok")
    r = TestClient(app).get("/v1/status/memory", headers={"Authorization": "Bearer tok"})
    assert r.status_code == 200
    body = r.json()
    assert body["objects"] > 0 and body["top_object_types"]
    assert set(body["caches"]) >= {"tfl", "crime", "food", "graph answers"}
    assert all(isinstance(v, int) for v in body["caches"].values())


# --- the 0.101.3 query changes ---------------------------------------------------------------------


class _Res:
    def __init__(self, v):
        self.v = v

    def scalar(self):
        return self.v

    def scalar_one(self):
        return self.v


class _Conn:
    """Stands in for a connection: records each statement and answers from `answers` (matched on a word in the SQL)."""

    def __init__(self, answers):
        self.answers, self.sql = answers, []

    async def execute(self, stmt, params=None):
        text_ = str(stmt)
        self.sql.append(text_)
        for key, val in self.answers.items():
            if key in text_:
                return _Res(val(text_) if callable(val) else val)
        return _Res(None)


@pytest.mark.asyncio
async def test_a_corridor_line_is_built_once_in_the_right_order_and_remembered() -> None:
    from app.modules.conditions import conditions as c

    c._routes.clear()
    conn = _Conn({"nh_corridor": [[51.5, -0.13], [51.51, -0.11]]})
    wkt = await c.route_wkt(conn, "trip-1")
    assert wkt == "SRID=4326;LINESTRING(-0.13 51.5,-0.11 51.51)"  # [lat, lon] in; x (lon) first out
    assert await c.route_wkt(conn, "trip-1") == wkt and len(conn.sql) == 1


@pytest.mark.asyncio
async def test_a_corridor_with_under_two_points_has_no_line() -> None:
    from app.modules.conditions import conditions as c

    c._routes.clear()
    assert await c.route_wkt(_Conn({"nh_corridor": [[51.5, -0.13]]}), "a") == ""
    assert await c.route_wkt(_Conn({"nh_corridor": None}), "b") == ""


@pytest.mark.asyncio
async def test_old_job_rows_are_cleared_at_most_once_an_hour(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import jobs

    deletes = []

    class _Engine:
        def begin(self):
            engine = self

            class Ctx:
                async def __aenter__(self):
                    return engine

                async def __aexit__(self, *a):
                    return False

            return Ctx()

        async def execute(self, stmt, params=None):
            if str(stmt).startswith("DELETE"):
                deletes.append(1)
            return _Res(7)

    async def work():
        return {"ok": 1}

    async def finish(*a, **k):
        return None

    now = [10_000.0]
    monkeypatch.setattr(jobs, "_finish", finish)
    monkeypatch.setattr(jobs.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(jobs, "_tidied", float("-inf"))
    for _ in range(5):  # five runs in five minutes
        await jobs.tracked(_Engine(), "j", work)
        now[0] += 60
    assert len(deletes) == 1
    now[0] += 3600
    await jobs.tracked(_Engine(), "j", work)
    assert len(deletes) == 2


@pytest.mark.asyncio
async def test_a_big_table_is_sized_from_its_estimate_not_counted() -> None:
    from app.modules.enrich import records

    conn = _Conn({"reltuples": 7_738_337})
    assert await records.size_of(conn, "enrich_lease") == 7_738_337
    assert not any("count(*)" in s for s in conn.sql)


@pytest.mark.asyncio
async def test_a_table_never_analysed_is_analysed_once_then_estimated() -> None:
    from app.modules.enrich import records

    seen = iter([-1, 4_628_148])
    conn = _Conn({"reltuples": lambda s: next(seen), "EXISTS": True})
    assert await records.size_of(conn, "enrich_title") == 4_628_148
    assert sum(s.startswith("ANALYZE") for s in conn.sql) == 1


@pytest.mark.asyncio
async def test_an_empty_big_table_is_zero_and_a_small_one_is_counted() -> None:
    from app.modules.enrich import records

    assert await records.size_of(_Conn({"reltuples": -1, "EXISTS": False}), "enrich_sale") == 0
    small = _Conn({"count(*)": 12})
    assert await records.size_of(small, "enrich_org") == 12


# --- the 0.102 background changes ------------------------------------------------------------------


class _JobEngine:
    """Stands in for the database under tracked(): records each statement."""

    def __init__(self):
        self.sql = []

    def begin(self):
        engine = self

        class Ctx:
            async def __aenter__(self):
                return engine

            async def __aexit__(self, *a):
                return False

        return Ctx()

    async def execute(self, stmt, params=None):
        self.sql.append((str(stmt), params))
        return _Res(1)


@pytest.mark.asyncio
async def test_a_quiet_job_writes_failures_and_a_success_at_most_every_window(monkeypatch: pytest.MonkeyPatch) -> None:
    from app import jobs

    now = [1000.0]
    monkeypatch.setattr(jobs.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(jobs, "_recorded", {})
    eng = _JobEngine()
    fail = [False]

    async def work():
        if fail[0]:
            raise RuntimeError("down")
        return {"lookups": 3}

    def written():
        return [p["status"] for s, p in eng.sql if s.startswith("INSERT INTO job_run")]

    for _ in range(10):  # ten minutes of runs: one row
        await jobs.tracked(eng, "j", work, record_every=900)
        now[0] += 60
    assert written() == ["ok"]
    fail[0] = True
    with pytest.raises(RuntimeError):
        await jobs.tracked(eng, "j", work, record_every=900)
    fail[0] = False
    await jobs.tracked(eng, "j", work, record_every=900)  # the first success after a failure is written
    await jobs.tracked(eng, "j", work, record_every=900)
    assert written() == ["ok", "error", "ok"]
    now[0] += 900
    await jobs.tracked(eng, "j", work, record_every=900)
    assert written() == ["ok", "error", "ok", "ok"]


@pytest.mark.asyncio
async def test_the_database_size_is_measured_once_an_hour(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [5000.0]
    monkeypatch.setattr("time.monotonic", lambda: now[0])
    monkeypatch.setattr(db, "_size", {"at": float("-inf"), "bytes": 0.0})
    conn = _Conn({"pg_database_size": 21_000_000_000})
    assert await db.database_size(conn) == 21_000_000_000
    now[0] += 600
    await db.database_size(conn)
    assert len(conn.sql) == 1
    now[0] += 3600
    await db.database_size(conn)
    assert len(conn.sql) == 2


@pytest.mark.asyncio
async def test_home_assistant_asks_each_domain_only_when_it_is_due(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    from app import ha_publish as hp

    asked = []

    def answer(req: httpx.Request) -> httpx.Response:
        asked.append(req.url.path)
        if req.url.path == "/v1/wishlist":
            return httpx.Response(200, json={"items": []})
        return httpx.Response(404, json={"detail": "off"})

    built = []
    monkeypatch.setattr(hp, "wishlist_device", lambda data: built.append(data) or hp.Device("wishlist", "Wishlist", []))
    now = [100.0]
    monkeypatch.setattr(hp.time, "monotonic", lambda: now[0])
    held: dict = {}
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer), base_url="http://api") as c:
        first = await hp.collect(c, held)
        now[0] += 300  # the next run, five minutes on: the wishlist (hourly) is not asked again
        second = await hp.collect(c, held)
        now[0] += 3600
        await hp.collect(c, held)
    assert asked.count("/v1/wishlist") == 2
    assert [d.id for d in first] == [d.id for d in second] == ["wishlist"]  # still published in between
    assert asked.count("/v1/pollen/grid") == 3  # off (404): asked each run, as before


@pytest.mark.asyncio
async def test_raw_captures_are_purged_whether_capture_is_on_or_not() -> None:
    from app.clients import purge_captures

    class Eng(_JobEngine):
        async def execute(self, stmt, params=None):
            self.sql.append((str(stmt), params))
            return _Res("raw_capture") if "to_regclass" in str(stmt) else type("R", (), {"rowcount": 40})()

    eng = Eng()
    assert await purge_captures(eng) == 40
    assert any(s.startswith("DELETE FROM raw_capture") and p["d"] == 3 for s, p in eng.sql)


# --- the 0.102 caches ------------------------------------------------------------------------------


class _Redis:
    def __init__(self):
        self.d = {}

    async def incr(self, k):
        self.d[k] = int(self.d.get(k, 0)) + 1

    async def get(self, k):
        return self.d.get(k)


@pytest.mark.asyncio
async def test_a_change_marker_moves_on_and_never_raises() -> None:
    from app import changes

    r = _Redis()
    assert await changes.version(r, "conditions") == "0"
    await changes.mark(r, "conditions")
    assert await changes.version(r, "conditions") == "1"
    assert await changes.version(None, "x") == "" and await changes.mark(None, "x") is None

    class Broken:
        async def get(self, k):
            raise ConnectionError

        async def incr(self, k):
            raise ConnectionError

    assert await changes.version(Broken(), "x") == ""
    await changes.mark(Broken(), "x")


@pytest.mark.asyncio
async def test_trip_conditions_are_kept_until_a_poll_brings_news(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from app import changes
    from app.modules.conditions import conditions as c

    worked = []

    async def work(request, trip_id, when, days, buffer_m):
        worked.append(trip_id)
        return {"trip": trip_id, "n": len(worked)}

    monkeypatch.setattr(c, "_trip_conditions", work)
    redis = _Redis()
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(redis=redis)))
    a = await c.trip_conditions(req, "home-work")
    assert await c.trip_conditions(req, "home-work") == a and worked == ["home-work"]
    await changes.mark(redis, "conditions")  # the road poll stored something new
    assert (await c.trip_conditions(req, "home-work"))["n"] == 2
    from datetime import UTC, datetime

    await c.trip_conditions(req, "home-work", when=datetime(2026, 12, 6, 8, tzinfo=UTC))  # a set time: never kept
    await c.trip_conditions(req, "home-work", when=datetime(2026, 12, 6, 8, tzinfo=UTC))
    assert len(worked) == 4


@pytest.mark.asyncio
async def test_rates_are_read_once_until_new_ones_are_stored(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.octopus import store

    reads = []

    async def load(engine, now):
        reads.append(1)
        return "AGILE", []

    monkeypatch.setattr(store, "_load", load)
    eng = object()
    await store.load(eng)
    await store.load(eng)
    assert len(reads) == 1
    store.forget()  # what save() does after storing
    await store.load(eng)
    assert len(reads) == 2


@pytest.mark.skipif(not __import__("os").environ.get("WA_TEST_DATABASE_URL"), reason="needs WA_TEST_DATABASE_URL")
def test_each_thermostat_and_inverter_newest_reading_is_found() -> None:
    """The unit-by-unit lookups that replaced DISTINCT ON for the Nest and inverter readings."""
    import asyncio
    import importlib
    import os

    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.nest import api as nest
    from app.modules.sunsynk import api as sunsynk

    url = os.environ["WA_TEST_DATABASE_URL"]
    sync = sa.create_engine(url)
    tables = ("nest_reading", "nest_device", "sunsynk_reading", "sunsynk_config", "sunsynk_write")
    with sync.begin() as conn:
        for t in tables:
            conn.execute(sa.text(f"DROP TABLE IF EXISTS {t} CASCADE"))
        for name in ("0062_nest", "0072_sunsynk_reading", "0091_reading_device_index"):
            mig = importlib.import_module(f"migrations.versions.{name}")
            mig.op = Operations(MigrationContext.configure(conn))  # type: ignore[attr-defined]
            mig.upgrade()
        conn.execute(sa.text(
            "INSERT INTO nest_reading (device, name, at, ambient_c) VALUES "
            "('a', 'Hall', now() - interval '2 hours', 18), ('a', 'Hall', now() - interval '1 hour', 19), "
            "('b', 'Lounge', now() - interval '3 hours', 21)"))
        conn.execute(sa.text(
            "INSERT INTO sunsynk_reading (inverter, at, soc) VALUES "
            "('x', now() - interval '10 minutes', 50), ('x', now() - interval '5 minutes', 52)"))

    async def go():
        engine = create_async_engine(url)
        try:
            async with engine.connect() as conn:
                return await nest.latest(conn), await sunsynk.latest(conn)
        finally:
            await engine.dispose()

    try:
        n, s = asyncio.run(go())
    finally:
        with sync.begin() as conn:
            for t in tables:
                conn.execute(sa.text(f"DROP TABLE IF EXISTS {t} CASCADE"))
        sync.dispose()
    assert [(r["device"], r["ambient_c"]) for r in n] == [("a", 19), ("b", 21)]
    assert [(r["inverter"], r["soc"]) for r in s] == [("x", 52)]


# --- 0.103: the listeners process ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_api_listens_only_while_no_listeners_process_is_running(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio
    from types import SimpleNamespace

    from app import listeners

    up = {"alive": False}
    calls = []

    async def alive(redis):
        return up["alive"]

    async def start_all(app):
        calls.append("start")
        return []

    async def stop_all():
        calls.append("stop")

    monkeypatch.setattr(listeners, "alive", alive)
    monkeypatch.setattr(listeners, "start_all", start_all)
    monkeypatch.setattr(listeners, "stop_all", stop_all)
    monkeypatch.setattr(listeners, "ALIVE_S", 0.02)
    monkeypatch.setattr(listeners, "FALLBACK_S", 0.05)
    task = asyncio.create_task(listeners.fallback(SimpleNamespace(state=SimpleNamespace(redis=None))))
    await asyncio.sleep(0.15)  # nobody alive for longer than FALLBACK_S: the api listens
    assert calls == ["start"]
    up["alive"] = True
    await asyncio.sleep(0.05)  # the service is back: the api stops
    assert calls == ["start", "stop"]
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_a_blocked_event_loop_is_counted_with_what_was_running(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio
    import time

    from app import loopwatch

    monkeypatch.setattr(loopwatch, "stats", {"stalls": 0, "worst_ms": 0.0, "worst_what": None, "last_at": None})
    task = asyncio.create_task(loopwatch.watch(tick=0.01, stall=0.05))
    await asyncio.sleep(0.03)
    key = loopwatch.begin("GET /v1/fuel/all")
    time.sleep(0.15)  # noqa: ASYNC251 - blocking the loop on purpose, to be measured
    await asyncio.sleep(0.03)
    loopwatch.end(key)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert loopwatch.stats["stalls"] >= 1 and loopwatch.stats["worst_ms"] >= 100
    assert "GET /v1/fuel/all" in loopwatch.stats["worst_what"]


def test_every_listener_is_offered_at_the_listen_point_not_started_in_the_api() -> None:
    from app.modules import registry

    listen = {m for m, _ in registry.provided("listen")}
    startup = {m for m, _ in registry.provided("startup")}
    assert {"ovms", "airstage", "nest", "ocpp"} <= listen
    assert startup & {"ovms", "airstage", "nest"} == set()  # only the charger's own server starts in the api


@pytest.mark.asyncio
async def test_the_graph_is_rebuilt_only_when_its_sources_changed(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from app.modules.graph import build

    written = [100]
    built = []
    now = [1000.0]

    async def sources(engine):
        return written[0]

    async def rebuild(engine):
        built.append(1)
        return {"ok": True}

    monkeypatch.setattr(build, "sources_written", sources)
    monkeypatch.setattr(build, "rebuild", rebuild)
    monkeypatch.setattr(build, "get_settings", lambda: SimpleNamespace(graph_enabled=True))
    monkeypatch.setattr(build.time, "monotonic", lambda: now[0])
    ctx = {"engine": object()}
    await build.graph_build(ctx)
    await build.graph_build(ctx)  # nothing written since: skipped
    assert len(built) == 1
    written[0] += 3  # a road event changed
    await build.graph_build(ctx)
    assert len(built) == 2
    now[0] += build.FULL_EVERY_S  # six hours on, nothing written: rebuilt anyway (other modules' parts)
    await build.graph_build(ctx)
    assert len(built) == 3


@pytest.mark.skipif(not __import__("os").environ.get("WA_TEST_DATABASE_URL"), reason="needs WA_TEST_DATABASE_URL")
def test_the_graph_source_counter_reads_postgres_statistics() -> None:
    import asyncio
    import os

    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.graph import build

    async def go():
        engine = create_async_engine(os.environ["WA_TEST_DATABASE_URL"])
        try:
            return await build.sources_written(engine)
        finally:
            await engine.dispose()

    assert isinstance(asyncio.run(go()), int)
