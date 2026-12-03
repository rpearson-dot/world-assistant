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
