from __future__ import annotations

import contextlib
import importlib.util
import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Self
from zoneinfo import ZoneInfo

import httpx
import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.main import app
from app.modules.tfl import tfl
from app.modules.tfl.sources.tfl.client import TflClient, TflError
from app.modules.tfl.sources.tfl.normalise import (
    parse_arrivals,
    parse_departures,
    parse_time,
    select,
    summarise_status,
)

NOW = datetime(2026, 10, 20, 20, 0, tzinfo=UTC)  # 21:00 UK time (BST)


def rec(
    dest: str, sched: str, est: str | None = None, status: str = "OnTime", plat: str = "1"
) -> dict[str, Any]:
    return {"stationName": "Worcester Park Rail Station", "lineName": "South Western Railway",
            "destinationName": dest, "platformName": plat, "scheduledTimeOfDeparture": sched,
            "estimatedTimeOfDeparture": est or sched, "departureStatus": status}  # fmt: skip


RECORDS = [
    rec("London Waterloo", "2026-10-20T20:24:00Z"),
    rec("London Waterloo", "2026-10-20T19:50:00Z"),  # already gone
    rec("Guildford", "2026-10-20T20:22:00Z"),
    rec("London Waterloo", "2026-10-20T20:54:00Z", "2026-10-20T21:00:00Z", "Delayed"),
    rec("Dorking", "2026-10-20T20:52:00Z"),
]


def test_parse_time_zones() -> None:
    assert parse_time("2026-10-20T20:24:00Z") == datetime(2026, 10, 20, 20, 24, tzinfo=UTC)
    # no offset: read as UK local time (BST is UTC+1 in October)
    assert parse_time("2026-10-20T21:24:00") == datetime(2026, 10, 20, 20, 24, tzinfo=UTC)
    assert parse_time("0001-01-01T00:00:00") is None
    assert parse_time(None) is None and parse_time("nonsense") is None


def test_select_filters_sorts_and_drops_departed() -> None:
    deps = parse_departures(RECORDS)
    to_waterloo = select(deps, include=["waterloo"], exclude=[], now=NOW, limit=5)
    assert [d.when.strftime("%H:%M") for d in to_waterloo] == ["20:24", "21:00"]
    assert to_waterloo[1].delay_minutes == 6 and to_waterloo[1].status == "Delayed"
    away = select(deps, include=[], exclude=["Waterloo"], now=NOW, limit=5)
    assert [d.destination for d in away] == ["Guildford", "Dorking"]
    assert len(select(deps, include=[], exclude=[], now=NOW, limit=2)) == 2
    assert to_waterloo[0].as_dict(NOW)["minutes"] == 24


def test_missing_fields_become_none() -> None:
    d = parse_departures([{"destinationName": "X"}])[0]
    assert d.when is None and d.delay_minutes is None
    assert select([d], include=[], exclude=[], now=NOW, limit=5) == []  # no time: not shown


def test_status_summary() -> None:
    out = summarise_status([{"id": "tube", "name": "Tube", "modeName": "tube", "lineStatuses": [
        {"statusSeverity": 9, "statusSeverityDescription": "Minor Delays", "reason": "Signal failure"}]},
        {"id": "dlr", "lineStatuses": []}])  # fmt: skip
    assert out[0]["status"] == "Minor Delays" and out[0]["reason"] == "Signal failure"
    assert out[1]["status"] is None


async def _nosleep(_s: float) -> None:
    return None


async def test_client_key_retry_and_errors() -> None:
    seen: list[httpx.Request] = []
    responses = [httpx.Response(503), httpx.Response(200, json=[{"a": 1}])]

    def handler(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return responses.pop(0)

    c = TflClient("KEY", transport=httpx.MockTransport(handler), sleep=_nosleep)
    assert await c.arrival_departures("910GWORCSPK", ["south-western-railway"]) == [{"a": 1}]
    assert len(seen) == 2
    assert seen[0].url.params["app_key"] == "KEY"
    assert seen[0].url.params["lineIds"] == "south-western-railway"
    assert seen[0].url.path == "/StopPoint/910GWORCSPK/ArrivalDepartures"
    for code, word in ((404, "not found"), (401, "app key")):
        bad = TflClient(
            transport=httpx.MockTransport(lambda _r, c=code: httpx.Response(c)), sleep=_nosleep
        )
        with pytest.raises(TflError, match=word):
            await bad.get("/x")
    nokey = TflClient(
        transport=httpx.MockTransport(
            lambda r: (
                (_ for _ in ()).throw(AssertionError)
                if "app_key" in r.url.params
                else httpx.Response(200, json={"matches": [{"id": "1", "name": "N"}]})
            )
        )
    )
    assert await nokey.search_stops("x") == [{"id": "1", "name": "N"}]


def test_page_loads_without_token() -> None:
    r = TestClient(app).get("/trains")
    assert r.status_code == 200 and "<h1>Trains</h1>" in r.text


# ---- database + API ------------------------------------------------------------------------

URL = os.environ.get("WA_TEST_DATABASE_URL")
VERSIONS = Path(__file__).parent.parent / "migrations" / "versions"


def _load(name: str, file: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, VERSIONS / file)
    assert spec and spec.loader
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def schema() -> Iterator[None]:
    m10, m12 = _load("m0010", "0010_tfl_boards.py"), _load("m0012", "0012_board_source.py")
    eng = sa.create_engine(URL)  # type: ignore[arg-type]
    with eng.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS tfl_board"))
        with Operations.context(MigrationContext.configure(conn)):
            m10.upgrade()
            m12.upgrade()
    yield
    with eng.begin() as conn, Operations.context(MigrationContext.configure(conn)):
        m12.downgrade()
        m10.downgrade()
    eng.dispose()


class _FakeClient:
    calls = 0

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *a: object) -> None:
        return None

    async def arrival_departures(self, station: str, lines: list[str]) -> list[dict[str, Any]]:
        type(self).calls += 1
        base = datetime.now(UTC).replace(second=0, microsecond=0)
        mk = lambda dest, mins: rec(dest, (base + timedelta(minutes=mins)).isoformat())
        return [mk("London Waterloo", 10), mk("Guildford", 5), mk("London Waterloo", 40)]

    async def search_stops(self, q: str, modes: str = "", limit: int = 10) -> list[dict[str, Any]]:
        return [{"id": "910GWORCSPK", "name": "Worcester Park", "modes": ["national-rail"]}]


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
async def test_boards_and_departures_api(schema: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_TOKEN", "tok")
    monkeypatch.setattr(tfl, "_client", lambda _request: _FakeClient())
    tfl._cache.clear()
    _FakeClient.calls = 0
    engine = create_async_engine(URL)  # type: ignore[arg-type]
    try:
        app.state.engine = engine
        c = TestClient(app)
        h = {"Authorization": "Bearer tok"}
        board = {"name": "To Waterloo", "station": "910GWORCSPK", "lines": ["south-western-railway"],
                 "include": ["Waterloo"], "max_rows": 2}  # fmt: skip
        assert c.put("/v1/tfl/boards/to-waterloo", json=board, headers=h).status_code == 200
        away = {**board, "name": "From Waterloo", "include": [], "exclude": ["Waterloo"]}
        assert c.put("/v1/tfl/boards/from-waterloo", json=away, headers=h).status_code == 200
        assert (
            c.put("/v1/tfl/boards/bad", json={**board, "station": "x;y"}, headers=h).status_code
            == 422
        )
        assert (  # line ids are optional: the station's own predictions are used when none are given
            c.put("/v1/tfl/boards/no-lines", json={**board, "lines": []}, headers=h).status_code == 200
        )
        c.delete("/v1/tfl/boards/no-lines", headers=h)
        assert len(c.get("/v1/tfl/boards", headers=h).json()) == 2

        d = c.get("/v1/tfl/boards/to-waterloo/departures", headers=h).json()
        assert [x["destination"] for x in d["departures"]] == ["London Waterloo"] * 2
        assert d["departures"][0]["minutes"] in (9, 10)
        a = c.get("/v1/tfl/boards/from-waterloo/departures", headers=h).json()
        assert [x["destination"] for x in a["departures"]] == ["Guildford"]
        assert _FakeClient.calls == 1  # second board reused the cached response
        assert c.get("/v1/tfl/boards/nope/departures", headers=h).status_code == 404
        assert c.get("/v1/tfl/stations?q=worcester", headers=h).json()[0]["id"] == "910GWORCSPK"
        assert c.get("/v1/tfl/boards").status_code in (401, 503)
        assert c.delete("/v1/tfl/boards/to-waterloo", headers=h).status_code == 204
        assert c.delete("/v1/tfl/boards/to-waterloo", headers=h).status_code == 404
    finally:
        await engine.dispose()


class _FakeRail:
    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *a: object) -> None:
        return None

    async def departures(
        self, crs: str, rows: int = 15, to_crs: str | None = None
    ) -> dict[str, Any]:
        now = datetime.now(UTC)
        hhmm = lambda mins: (
            (now + timedelta(minutes=mins)).astimezone(ZoneInfo("Europe/London")).strftime("%H:%M")
        )
        return {"locationName": "Stoneleigh", "trainServices": [
            {"std": hhmm(8), "etd": "On time", "platform": "2", "destination": [{"locationName": "London Waterloo"}]},
            {"std": hhmm(20), "etd": "Cancelled", "isCancelled": True, "destination": [{"locationName": "Epsom"}]},
        ]}  # fmt: skip

    async def search_stations(self, q: str) -> list[dict[str, Any]]:
        return [{"stationName": "Stoneleigh", "crsCode": "SNL"}]


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
async def test_national_rail_board(schema: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_TOKEN", "tok")
    monkeypatch.setattr(tfl, "_rail_client", lambda _request: _FakeRail())
    tfl._cache.clear()
    engine = create_async_engine(URL)  # type: ignore[arg-type]
    try:
        app.state.engine = engine
        c = TestClient(app)
        h = {"Authorization": "Bearer tok"}
        board = {
            "name": "From Stoneleigh",
            "source": "nationalrail",
            "station": "SNL",
            "include": ["Waterloo"],
        }
        assert c.put("/v1/tfl/boards/snl", json=board, headers=h).status_code == 200
        assert (
            c.put(
                "/v1/tfl/boards/bad", json={**board, "station": "Stoneleigh"}, headers=h
            ).status_code
            == 422
        )
        assert (  # a TfL board needs no line ids any more
            c.put("/v1/tfl/boards/ok", json={**board, "source": "tfl", "station": "910GSTLEIGH"}, headers=h).status_code
            == 200
        )
        d = c.get("/v1/tfl/boards/snl/departures", headers=h).json()
        assert d["source"] == "nationalrail" and [x["destination"] for x in d["departures"]] == [
            "London Waterloo"
        ]
        assert d["departures"][0]["platform"] == "2"
        monkeypatch.setattr(tfl, "rail_stations_named", _fake_named)
        found = c.get("/v1/tfl/stations?q=stoneleigh&source=nationalrail", headers=h).json()
        assert found[0]["id"] == "SNL"
        listed = c.get("/v1/tfl/boards", headers=h).json()
        assert listed[0]["source"] == "nationalrail"
    finally:
        await engine.dispose()


async def _fake_named(_request: Any, query: str, _ref: Any = None) -> list[dict[str, Any]]:
    return [{"crs": "SNL", "name": "Stoneleigh", "km": 1.0}] if "stone" in query.lower() else []


async def test_national_rail_find_returns_codes_not_tfl_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import HTTPException

    monkeypatch.setattr(tfl, "rail_stations_named", _fake_named)

    async def no_ref(_request: Any) -> None:
        return None

    monkeypatch.setattr(tfl, "default_ref", no_ref)
    hits = await tfl.find_stations(None, q="Stoneleigh", modes="x", source="nationalrail")  # type: ignore[arg-type]
    assert hits == [{"id": "SNL", "name": "Stoneleigh (SNL)", "modes": ["national-rail"], "source": "nationalrail"}]
    assert (await tfl.find_stations(None, q="snl", modes="x", source="nationalrail"))[0]["id"] == "SNL"  # type: ignore[arg-type]
    with pytest.raises(HTTPException):
        await tfl.find_stations(None, q="nowhere", modes="x", source="nationalrail")  # type: ignore[arg-type]


async def test_cache_serves_stale_on_error_and_coalesces(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from app.modules.nr.sources.rail.rdm import RailError

    tfl._cache.clear()
    tfl._locks.clear()
    calls = 0
    fail = False

    async def fetch() -> str:
        nonlocal calls
        calls += 1
        await asyncio.sleep(0.01)
        if fail:
            raise RailError("rail request failed: HTTP 500")
        return f"v{calls}"

    # concurrent callers share one upstream call
    results = await asyncio.gather(*(tfl._cached_aged("k", 30.0, fetch) for _ in range(5)))
    assert calls == 1 and {r[0] for r in results} == {"v1"}

    # expire the entry; the provider now fails: the old answer is served, with its age
    t, v = tfl._cache["k"]
    tfl._cache["k"] = (t - 100, v)
    fail = True
    value, age = await tfl._cached_aged("k", 30.0, fetch)
    assert value == "v1" and age >= 100

    # too old to serve: the error surfaces
    tfl._cache["k"] = (t - 10_000, v)
    with pytest.raises(RailError):
        await tfl._cached_aged("k", 30.0, fetch)
    # nothing cached at all: the error surfaces
    with pytest.raises(RailError):
        await tfl._cached_aged("other", 30.0, fetch)


# ---- live station resolution (no stored list): CRS, National Rail name, Tube/TfL name, disambiguation ----


def _req_without_saved_board() -> Any:
    """A request whose board table has no match, so resolve_board falls through to the live lookups."""

    class _NoRow:
        def mappings(self) -> Any:
            return self

        def first(self) -> None:
            return None

    @contextlib.asynccontextmanager
    async def connect() -> Any:
        yield SimpleNamespace(execute=lambda *a, **k: _async(_NoRow()))

    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(engine=SimpleNamespace(connect=connect)))
    )


async def _async(v: Any) -> Any:
    return v


class _Tfl:
    def __init__(self, stops: list[dict[str, Any]]) -> None:
        self._stops = stops

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *a: object) -> None:
        return None

    async def search_stops(self, q: str, modes: str = "", limit: int = 10) -> list[dict[str, Any]]:
        return self._stops


class _Rail:
    def __init__(self, found: list[dict[str, Any]]) -> None:
        self._found = found

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *a: object) -> None:
        return None

    async def search_stations(self, q: str) -> list[dict[str, Any]]:
        return self._found


def test_parse_arrivals_uses_expected_arrival() -> None:
    recs = [
        {"lineName": "Victoria", "destinationName": "Brixton", "platformName": "Southbound",
         "expectedArrival": "2026-10-20T20:05:00Z"},
        {"lineName": "Victoria", "towards": "Walthamstow Central", "expectedArrival": "2026-10-20T20:08:00Z"},
    ]  # fmt: skip
    deps = parse_arrivals(recs)
    assert [d.destination for d in deps] == ["Brixton", "Walthamstow Central"]
    kept = select(
        deps, include=[], exclude=[], now=datetime(2026, 10, 20, 20, 0, tzinfo=UTC), limit=5
    )
    assert [d.when.strftime("%H:%M") for d in kept] == ["20:05", "20:08"]


async def test_resolve_board_crs_code(monkeypatch: pytest.MonkeyPatch) -> None:
    board = await tfl.resolve_board(_req_without_saved_board(), "snl")
    assert board == {"name": "SNL", "source": "nationalrail", "station": "SNL",
                     "lines": [], "include": [], "exclude": [], "max_rows": 10}  # fmt: skip


def _stored_rail(monkeypatch: pytest.MonkeyPatch, rows: list[dict[str, Any]]) -> None:
    """The stored station list answers (what the rail_station table holds), with no distance reference."""

    async def named(request: Any, query: str, ref: Any = None) -> list[dict[str, Any]]:
        return [{**r, "tier": 0, "km": r.get("km")} for r in rows]

    async def no_ref(request: Any) -> None:
        return None

    monkeypatch.setattr(tfl, "rail_stations_named", named)
    monkeypatch.setattr(tfl, "default_ref", no_ref)


async def test_resolve_board_national_rail_name(monkeypatch: pytest.MonkeyPatch) -> None:
    _stored_rail(monkeypatch, [{"crs": "SNL", "name": "Stoneleigh"}])
    monkeypatch.setattr(tfl, "_client", lambda _r: _Tfl([]))
    board = await tfl.resolve_board(_req_without_saved_board(), "Stoneleigh")
    assert board["source"] == "nationalrail" and board["station"] == "SNL" and "method" not in board


async def test_resolve_board_tube_name_uses_live_arrivals(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tfl, "_rail_client", lambda _r: _Rail([]))
    monkeypatch.setattr(
        tfl,
        "_client",
        lambda _r: _Tfl([{"id": "940GZZLUOXC", "name": "Oxford Circus", "modes": ["tube"]}]),
    )
    board = await tfl.resolve_board(_req_without_saved_board(), "Oxford Circus")
    assert (
        board["source"] == "tfl"
        and board["station"] == "940GZZLUOXC"
        and board["method"] == "arrivals"
    )


async def test_resolve_board_ambiguous_returns_candidates(monkeypatch: pytest.MonkeyPatch) -> None:
    _stored_rail(monkeypatch, [{"crs": "VIC", "name": "Victoria"}])
    monkeypatch.setattr(
        tfl,
        "_client",
        lambda _r: _Tfl([{"id": "940GZZLUVIC", "name": "Victoria", "modes": ["tube"]}]),
    )
    out = await tfl.resolve_board(_req_without_saved_board(), "Victoria")
    assert "candidates" in out
    assert {(c["name"], c["type"]) for c in out["candidates"]} == {
        ("Victoria", "National Rail"),
        ("Victoria", "Tube"),
    }


async def test_resolve_board_waterloo_asks_rather_than_picking_the_tube(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """National Rail calls it "London Waterloo"; the Tube stop is "Waterloo". They are the same name to a person, so
    it asks instead of silently reading the Tube stop (which has no timetable) and finding nothing."""
    _stored_rail(monkeypatch, [{"crs": "WAT", "name": "London Waterloo", "km": 1.0}])
    monkeypatch.setattr(
        tfl, "_client", lambda _r: _Tfl([{"id": "940GZZLUWLO", "name": "Waterloo", "modes": ["tube"]}])
    )
    out = await tfl.resolve_board(_req_without_saved_board(), "Waterloo")
    assert {(c["id"], c["type"]) for c in out["candidates"]} == {
        ("WAT", "National Rail"),
        ("940GZZLUWLO", "Tube"),
    }


async def test_resolve_board_underground_hint_skips_national_rail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _no(_r: Any) -> Any:
        raise AssertionError("National Rail must not be searched when 'underground' is said")

    monkeypatch.setattr(tfl, "_rail_client", _no)
    monkeypatch.setattr(
        tfl,
        "_client",
        lambda _r: _Tfl([{"id": "940GZZLUWLO", "name": "Waterloo", "modes": ["tube"]}]),
    )
    board = await tfl.resolve_board(_req_without_saved_board(), "Waterloo underground")
    assert board["source"] == "tfl" and board["method"] == "arrivals"


async def test_trains_tool_formats_and_asks_when_ambiguous(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.tfl import tools as T

    async def one(request: Any, token: str, ref: Any = None) -> dict[str, Any]:
        return tfl._adhoc_nr_board("SNL", "Stoneleigh")

    async def board_dep(request: Any, board: dict[str, Any]) -> dict[str, Any]:
        return {
            "board": "Stoneleigh",
            "departures": [{"destination": "London Waterloo", "minutes": 8, "platform": "2"}],
        }

    monkeypatch.setattr(T, "resolve_board", one)
    monkeypatch.setattr(T, "board_departures", board_dep)
    out = await T.trains(object(), {"board": "Stoneleigh"})
    assert out["text"] == "Stoneleigh: London Waterloo in 8 minutes, platform 2."

    async def many(request: Any, token: str, ref: Any = None) -> dict[str, Any]:
        return {
            "candidates": [
                {"id": "VIC", "name": "London Victoria", "type": "National Rail", "source": "nr"},
                {"id": "940GZZLUVIC", "name": "Victoria", "type": "Tube", "source": "tfl"},
            ]
        }

    monkeypatch.setattr(T, "resolve_board", many)
    out2 = await T.trains(object(), {"board": "Victoria"})
    assert "which one" in out2["text"].lower() and "London Victoria (VIC)" in out2["text"]
    assert out2["data"]["needs_choice"] is True


async def test_find_any_lists_both_sources_each_tagged(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tfl, "rail_stations_named", _fake_named)

    async def no_ref(_request: Any) -> None:
        return None

    monkeypatch.setattr(tfl, "default_ref", no_ref)
    monkeypatch.setattr(tfl, "_client", lambda _request: _FakeClient())
    hits = await tfl.find_stations(None, q="stoneleigh", modes="x", source="any")  # type: ignore[arg-type]
    assert hits[0]["source"] == "nationalrail" and hits[0]["id"] == "SNL"
    assert all(h["source"] == "tfl" for h in hits[1:])


def test_vehicle_stops_start_at_the_boarding_stop() -> None:
    from app.modules.tfl.sources.tfl.normalise import parse_vehicle_stops

    recs = [
        {"naptanId": "C", "stationName": "Carshalton", "expectedArrival": "2026-11-30T08:20:00Z"},
        {"naptanId": "A", "stationName": "Ahead", "expectedArrival": "2026-11-30T08:05:00Z"},
        {"naptanId": "B", "stationName": "Boarding", "platformName": "K", "expectedArrival": "2026-11-30T08:10:00Z"},
        {"naptanId": "Z", "stationName": "No time"},
    ]  # fmt: skip
    assert [s["name"] for s in parse_vehicle_stops(recs)] == ["Ahead", "Boarding", "Carshalton"]
    got = parse_vehicle_stops(recs, "B")
    assert [s["name"] for s in got] == ["Boarding", "Carshalton"] and got[0]["platform"] == "K"
    assert parse_vehicle_stops(recs, "unknown")[0]["name"] == "Ahead"


def test_arrivals_carry_the_vehicle_id() -> None:
    from app.modules.tfl.sources.tfl.normalise import parse_arrivals

    (d,) = parse_arrivals([{"vehicleId": "LJ63ABC", "lineName": "213", "destinationName": "Sutton",
                            "expectedArrival": "2026-11-30T08:05:00Z"}])  # fmt: skip
    assert d.service == "LJ63ABC"


@pytest.mark.asyncio
async def test_train_stops_tool_reads_calling_points(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.tfl import tools

    board = {"name": "Stoneleigh", "source": "nationalrail", "station": "SNL"}
    deps = [{"scheduled": "2026-11-30T07:58:00+00:00", "expected": "2026-11-30T07:58:00+00:00", "destination": "London Waterloo",
             "calling": [{"name": "Worcester Park", "scheduled": "2026-11-30T08:01:00+00:00", "expected": "2026-11-30T08:01:00+00:00", "status": "OnTime"},
                         {"name": "Raynes Park", "scheduled": "2026-11-30T08:06:00+00:00", "expected": "2026-11-30T08:09:00+00:00", "status": "Delayed"}]},
            {"scheduled": "2026-11-30T08:05:00+00:00", "expected": "2026-11-30T08:05:00+00:00", "destination": "Epsom", "calling": []}]  # fmt: skip

    async def fake_resolve(request: Any, token: str, ref: Any = None) -> dict[str, Any]:
        return board

    async def fake_board(request: Any, b: dict[str, Any]) -> dict[str, Any]:
        return {"board": "Stoneleigh", "departures": deps}

    monkeypatch.setattr(tools, "resolve_board", fake_resolve)
    monkeypatch.setattr(tools, "board_departures", fake_board)
    r = await tools.train_stops(SimpleNamespace(), {"board": "SNL"})  # type: ignore[arg-type]
    assert "07:58 to London Waterloo calls at Worcester Park 08:01; Raynes Park 08:09, late" in r["text"]
    assert "no later stops" in (await tools.train_stops(SimpleNamespace(), {"board": "SNL", "destination": "epsom"}))["text"]  # type: ignore[arg-type]
    assert "No matching" in (await tools.train_stops(SimpleNamespace(), {"board": "SNL", "time": "09:00"}))["text"]  # type: ignore[arg-type]
def test_include_matches_a_stop_the_service_calls_at() -> None:
    from app.modules.nr.sources.rail.model import Departure
    from app.modules.tfl.sources.tfl.normalise import select

    now = datetime(2026, 11, 30, 8, 0, tzinfo=UTC)
    when = now + timedelta(minutes=5)
    calls = ({"name": "Worcester Park", "crs": "WCP"},)
    a = Departure("Waterloo", "SWR", "Hampton Court", "2", when, when, "OnTime", None, calling=calls)
    b = Departure("Waterloo", "SWR", "Guildford", "3", when, when, "OnTime", None, calling=({"name": "Surbiton", "crs": "SUR"},))
    assert select([a, b], include=["Worcester Park"], exclude=[], now=now, limit=5) == [a]
    assert select([a, b], include=["wcp"], exclude=[], now=now, limit=5) == [a]
    assert select([a, b], include=["Hampton"], exclude=[], now=now, limit=5) == [a]
    assert select([a, b], include=["Worcester Park"], exclude=["Hampton"], now=now, limit=5) == []
    assert select([a, b], include=[], exclude=["Worcester Park"], now=now, limit=5) == [b]  # a stop it calls at
    assert select([a, b], include=[], exclude=["wcp"], now=now, limit=5) == [b]


async def test_a_single_include_becomes_a_national_rail_filter(monkeypatch: pytest.MonkeyPatch) -> None:
    async def named(_r: Any, q: str, _ref: Any = None) -> list[dict[str, Any]]:
        return [{"crs": "WCP", "name": "Worcester Park"}] if "worcester" in q.lower() else [
            {"crs": "AAA", "name": "Thing One"}, {"crs": "BBB", "name": "Thing One"}]

    async def no_ref(_r: Any) -> None:
        return None

    monkeypatch.setattr(tfl, "rail_stations_named", named)
    monkeypatch.setattr(tfl, "default_ref", no_ref)
    assert await tfl._calls_at(None, ["Worcester Park"]) == "WCP"  # type: ignore[arg-type]
    assert await tfl._calls_at(None, ["wcp"]) == "WCP"  # type: ignore[arg-type]
    assert await tfl._calls_at(None, ["Thing One"]) is None  # type: ignore[arg-type]
    assert await tfl._calls_at(None, ["Worcester Park", "Epsom"]) is None  # type: ignore[arg-type]
    assert await tfl._calls_at(None, []) is None  # type: ignore[arg-type]


def test_direct_check_says_whether_a_through_train_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_TOKEN", "tok")

    class Rail(_FakeRail):
        async def departures(self, crs: str, rows: int = 15, to_crs: str | None = None) -> dict[str, Any]:
            return {"trainServices": []} if to_crs == "ABD" else await super().departures(crs, rows, to_crs)

    monkeypatch.setattr(tfl, "_rail_client", lambda _request: Rail())
    tfl._cache.clear()
    c, h = TestClient(app), {"Authorization": "Bearer tok"}
    ok = c.get("/v1/tfl/direct?from=SNL&to=WAT", headers=h).json()
    assert ok["direct"] is True and ok["next"]
    assert c.get("/v1/tfl/direct?from=WAT&to=ABD", headers=h).json()["direct"] is False
    assert c.get("/v1/tfl/direct?from=WAT&to=Aberdeen", headers=h).status_code == 422


async def _trains_home_setup(monkeypatch: pytest.MonkeyPatch, board_deps: dict[str, list[dict[str, Any]]]) -> Any:
    from app.modules.tfl import tools

    stations = {"home": [{"crs": "SNL", "name": "Stoneleigh", "km": 0.4}],
                "here": [{"crs": "EPS", "name": "Epsom", "km": 0.8}, {"crs": "EWE", "name": "Ewell West", "km": 2.1},
                         {"crs": "SNL", "name": "Stoneleigh", "km": 3.0}]}  # fmt: skip

    async def near(_r: Any, lat: float, lon: float, limit: int = 4) -> list[dict[str, Any]]:
        return stations["home" if lat == 51.0 else "here"][:limit]

    async def home(_r: Any) -> tuple[float, float]:
        return 51.0, -0.2

    async def named(_r: Any, q: str, _ref: Any = None) -> list[dict[str, Any]]:
        return [{"crs": "WAT", "name": "London Waterloo"}] if "waterloo" in q.lower() else []

    asked: list[dict[str, Any]] = []

    async def board(_r: Any, b: dict[str, Any]) -> dict[str, Any]:
        asked.append(b)
        return {"board": b["name"], "departures": board_deps.get(b["station"], [])}

    async def locate(_r: Any, args: dict[str, Any], ask: str = "") -> tuple[str, float, float]:
        return "that point", float(args["lat"]), float(args["lon"])

    import app.assistant_base as ab

    monkeypatch.setattr(tools, "rail_stations_near", near)
    monkeypatch.setattr(tools, "default_ref", home)
    monkeypatch.setattr(tools, "rail_stations_named", named)
    monkeypatch.setattr(tools, "board_departures", board)
    monkeypatch.setattr(ab, "_locate", locate)
    return tools, asked


def _dep(sched: str, dest: str, calls: list[dict[str, Any]], minutes: int = 6) -> dict[str, Any]:
    t = f"2026-11-30T{sched}:00+00:00"
    return {"scheduled": t, "expected": t, "destination": dest, "platform": "2", "minutes": minutes, "calling": calls}


async def test_trains_home_reads_the_nearest_station_towards_the_one_nearest_home(monkeypatch: pytest.MonkeyPatch) -> None:
    deps = {"EPS": [_dep("12:05", "London Waterloo", [{"name": "Stoneleigh", "crs": "SNL", "expected": "2026-11-30T12:09:00+00:00"}])]}
    tools, asked = await _trains_home_setup(monkeypatch, deps)
    r = await tools.trains_home(SimpleNamespace(), {"lat": 51.3, "lon": -0.27})  # type: ignore[arg-type]
    assert r["text"] == "From Epsom (0.8 km away) towards Stoneleigh: the 12:05 to London Waterloo in 6 minutes, platform 2, arriving 12:09."
    assert asked[0]["include"] == ["SNL"] and asked[0]["station"] == "EPS"


async def test_trains_home_tries_the_next_nearest_station_when_the_nearest_has_none(monkeypatch: pytest.MonkeyPatch) -> None:
    deps = {"EWE": [_dep("12:10", "Epsom", [{"name": "Stoneleigh", "crs": "SNL"}], minutes=11)]}
    tools, asked = await _trains_home_setup(monkeypatch, deps)
    r = await tools.trains_home(SimpleNamespace(), {"lat": 51.3, "lon": -0.27})  # type: ignore[arg-type]
    assert r["text"].startswith("From Ewell West (2.1 km away) towards Stoneleigh") and [a["station"] for a in asked] == ["EPS", "EWE"]


async def test_trains_home_says_when_nothing_runs_or_it_does_not_know_where_you_are(monkeypatch: pytest.MonkeyPatch) -> None:
    tools, _ = await _trains_home_setup(monkeypatch, {})
    r = await tools.trains_home(SimpleNamespace(), {"lat": 51.3, "lon": -0.27})  # type: ignore[arg-type]
    assert "No trains from Epsom or Ewell West to Stoneleigh" in r["text"]
    r = await tools.trains_home(SimpleNamespace(), {})  # type: ignore[arg-type]
    assert r["data"]["needs"] == "location" and "where you are" in r["text"]
    r = await tools.trains_home(SimpleNamespace(), {"to": "Waterloo", "lat": 51.3, "lon": -0.27})  # type: ignore[arg-type]
    assert "towards London Waterloo" not in r["text"] and "to London Waterloo" in r["text"]  # no trains: names the target
    assert "can't find a station called Mars" in (await tools.trains_home(SimpleNamespace(), {"to": "Mars"}))["text"]  # type: ignore[arg-type]


async def test_trains_home_when_you_are_already_home(monkeypatch: pytest.MonkeyPatch) -> None:
    tools, _ = await _trains_home_setup(monkeypatch, {})

    async def only_home(_r: Any, lat: float, lon: float, limit: int = 4) -> list[dict[str, Any]]:
        return [{"crs": "SNL", "name": "Stoneleigh", "km": 0.2}]

    monkeypatch.setattr(tools, "rail_stations_near", only_home)
    r = await tools.trains_home(SimpleNamespace(), {"lat": 51.0, "lon": -0.2})  # type: ignore[arg-type]
    assert r["text"] == "You're nearest Stoneleigh already."
