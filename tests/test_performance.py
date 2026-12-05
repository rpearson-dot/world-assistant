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
