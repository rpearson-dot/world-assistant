"""How old outside data is (X-Data-As-Of), ?fresh=1, and the environment cache sharing nearby points."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import freshness
from app.modules.environment.sources.environment import clients as C
from app.ttlcache import TTLCache


def _app(cache: TTLCache) -> FastAPI:
    app = FastAPI()
    calls: list[int] = []

    @app.get("/x")
    async def x() -> dict[str, Any]:
        got = cache.get("k")
        if got is None:
            calls.append(1)
            got = len(calls)
            cache.put("k", got)
        return {"n": got}

    app.add_middleware(freshness.Freshness)
    return app


def test_a_kept_answer_says_when_it_was_fetched_and_fresh_asks_again() -> None:
    c = TestClient(_app(TTLCache(3600)))
    a = c.get("/x")
    assert a.json() == {"n": 1} and a.headers["X-Data-As-Of"]
    b = c.get("/x")
    assert b.json() == {"n": 1} and b.headers["X-Data-As-Of"] == a.headers["X-Data-As-Of"]
    assert c.get("/x?fresh=1").json() == {"n": 2}
    assert c.get("/x", headers={"Cache-Control": "no-cache"}).json() == {"n": 3}


def test_no_header_without_outside_data() -> None:
    app = FastAPI()

    @app.get("/y")
    async def y() -> dict[str, Any]:
        return {}

    app.add_middleware(freshness.Freshness)
    assert "X-Data-As-Of" not in TestClient(app).get("/y").headers


def _ea(seen: list[str]) -> httpx.MockTransport:
    def answer(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        if req.url.path.endswith("/id/stations"):
            return httpx.Response(200, json={"items": [
                {"stationReference": "A", "label": "Near", "lat": 51.40, "long": -0.30},
                {"stationReference": "B", "label": "Further", "lat": 51.47, "long": -0.30}]})  # fmt: skip
        return httpx.Response(404)

    return httpx.MockTransport(answer)


async def test_points_a_few_metres_apart_and_different_distances_share_one_search() -> None:
    C.forget()
    seen: list[str] = []
    async with httpx.AsyncClient(transport=_ea(seen)) as c:
        near = await C._stations(c, 51.40001, -0.30002, 5, parameter="level")  # the Here page
        wider = await C._stations(
            c, 51.40004, -0.29998, 8.5, parameter="level"
        )  # the Environment page, a new fix
    assert len(seen) == 1
    assert [s["stationReference"] for s in near] == ["A"]  # B is 7.8 km away
    assert [s["stationReference"] for s in wider] == ["A", "B"]


def test_readings_are_asked_from_the_quarter_hour() -> None:
    t = datetime(2026, 12, 12, 18, 59, 41, tzinfo=UTC)
    assert C._floor(t, C.QUARTER) == datetime(2026, 12, 12, 18, 45, tzinfo=UTC)
    assert C._floor(t, timedelta(hours=1)) == datetime(2026, 12, 12, 18, tzinfo=UTC)
