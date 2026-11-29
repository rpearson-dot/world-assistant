"""The station and place-search tools must not need a saved place: a station is found by name anywhere in Great
Britain (TfL or National Rail), or near a postcode or a point, and a described place is tried in the ways a geocoder
understands."""

from __future__ import annotations

import contextlib
import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from app import geo
from app.assistant_base import ToolError
from app.modules.tflstations import tools as T


def _request(rows_first: Any = None) -> Any:
    """A request whose database holds no saved place (``first()`` is what the default-place lookup reads)."""

    @contextlib.asynccontextmanager
    async def connect() -> Any:
        async def execute(*_a: Any, **_k: Any) -> Any:
            return SimpleNamespace(first=lambda: rows_first, all=list)

        yield SimpleNamespace(execute=execute)

    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(engine=SimpleNamespace(connect=connect)))
    )


def test_a_described_place_is_put_to_the_geocoder_in_the_ways_it_understands() -> None:
    assert geo.query_variants("the O2 in London") == [
        "the O2 in London",
        "O2 in London",
        "O2, London",
    ]
    assert geo.query_variants("  Waterloo  ") == ["Waterloo"]
    assert geo.query_variants("Marks and Spencer near Epsom") == [
        "Marks and Spencer near Epsom",
        "Marks and Spencer, Epsom",
    ]


async def test_search_places_tries_the_next_wording_only_when_the_last_found_nothing() -> None:
    asked: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        q = req.url.params["q"]
        asked.append(q)
        row = {
            "lat": "51.503",
            "lon": "0.003",
            "name": "The O2",
            "type": "attraction",
            "address": {"city": "London"},
        }
        return httpx.Response(200, content=json.dumps([row] if q == "O2, London" else []))

    tried: list[str] = []
    hits = await geo.search_places(
        "the O2 in London", transport=httpx.MockTransport(handler), tried=tried
    )
    assert [h.lat for h in hits] == [51.503]
    assert asked == tried == ["the O2 in London", "O2 in London", "O2, London"]

    asked.clear()
    assert (
        await geo.search_places(
            "Brixton", transport=httpx.MockTransport(lambda r: httpx.Response(200, content="[]"))
        )
        == []
    )


async def test_a_station_by_name_falls_back_to_national_rail_with_no_place_saved(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def no_tfl(request: Any, q: str, limit: int) -> dict[str, Any]:
        return {"count": 0, "stations": [], "loaded": 400}

    async def rail(request: Any, query: str, ref: Any = None) -> list[dict[str, str]]:
        return [{"crs": "SNL", "name": "Stoneleigh"}]

    monkeypatch.setattr("app.modules.tflstations.stations.search", no_tfl)
    monkeypatch.setattr("app.modules.tfl.tfl.rail_stations_named", rail)
    out = await T.station_tool(_request(), {"name": "Stoneleigh"})
    assert "Stoneleigh (SNL) is a National Rail station" in out["text"]
    assert out["data"]["source"] == "nr"


async def test_stations_near_a_point_list_tfl_and_railway_stations_without_a_saved_place(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    async def tfl_near(
        request: Any, place: Any, km: Any, limit: Any, lat: Any, lon: Any
    ) -> dict[str, Any]:
        seen.update(place=place, lat=lat, lon=lon)
        return {"place": "here", "count": 0, "stations": []}  # outside London: none of TfL's

    async def stops(
        request: Any, lat: Any, lon: Any, radius_km: Any, kind: Any, limit: Any
    ) -> dict[str, Any]:
        assert kind == "rail"
        return {"stops": [
            {"id": "a", "name": "Stoneleigh Rail Station", "stop_type": "RLY", "km": 0.8},
            {"id": "b", "name": "Stoneleigh Rail Station Entrance", "stop_type": "RSE", "km": 0.8},
            {"id": "c", "name": "Worcester Park Rail Station", "stop_type": "RLY", "km": 1.4},
        ]}  # fmt: skip

    monkeypatch.setattr("app.modules.tflstations.stations.near", tfl_near)
    monkeypatch.setattr("app.modules.naptan.stops.near", stops)
    out = await T.station_tool(_request(), {"lat": 51.36, "lon": -0.23})
    assert seen == {"place": None, "lat": 51.36, "lon": -0.23}
    assert "Railway stations: Stoneleigh (0.8 km), Worcester Park (1.4 km)" in out["text"]
    assert "only for TfL stations" in out["text"]


async def test_with_no_place_saved_and_nothing_to_go_on_it_says_what_to_give() -> None:
    with pytest.raises(ToolError, match="Say which station, or give a postcode"):
        await T.station_tool(_request(), {})


# --- the bus tool without a tracker ----------------------------------------------------------------------------
def _bus_request(tracker_ids: list[str]) -> Any:
    @contextlib.asynccontextmanager
    async def connect() -> Any:
        async def execute(*_a: Any, **_k: Any) -> Any:
            return [(i,) for i in tracker_ids]  # the tracker query: rows of (id,)

        yield SimpleNamespace(execute=execute)

    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(engine=SimpleNamespace(connect=connect)))
    )


async def test_bus_with_no_tracker_shows_the_next_buses_at_the_stops_near_a_point(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.bus import tools as B

    seen: dict[str, Any] = {}

    async def departures(
        request: Any, lat: Any, lon: Any, radius_m: Any, stops: Any
    ) -> dict[str, Any]:
        seen.update(lat=lat, lon=lon, radius_m=radius_m)
        return {"stops": [
            {"id": "490A", "name": "Cunliffe Road", "indicator": "SE-bound", "buses": [
                {"line": "213", "towards": "Sutton", "minutes": 4, "live": True},
                {"line": "406", "towards": "Kingston", "at": ["10:15", "10:45"], "live": False}]},
            {"id": "490B", "name": "Willow Tree", "buses": []},
        ], "loading": [], "note": ""}  # fmt: skip

    monkeypatch.setattr("app.modules.bods.bods.departures", departures)
    out = await B.bus(_bus_request([]), {"lat": 51.36, "lon": -0.23})
    assert seen == {"lat": 51.36, "lon": -0.23, "radius_m": 400.0}
    assert (
        "Cunliffe Road (SE-bound): 213 to Sutton, 4 min; 406 to Kingston, timetabled 10:15, 10:45"
        in out["text"]
    )
    assert "Willow Tree" not in out["text"]  # nothing to say about a stop with no buses
    only = await B.bus(_bus_request([]), {"lat": 51.36, "lon": -0.23, "line": "406"})
    assert "213" not in only["text"] and "406 to Kingston" in only["text"]


async def test_bus_picks_a_tracker_only_when_that_is_what_was_asked_about() -> None:
    from app.modules.bus import tools as B

    assert await B._tracker(_bus_request(["school"]), {}) == "school"  # the only one: "my bus"
    assert (
        await B._tracker(_bus_request(["school"]), {"postcode": "KT4 7EH"}) is None
    )  # a place: not a tracker
    assert await B._tracker(_bus_request([]), {}) is None  # none set up: look near home instead
    assert await B._tracker(_bus_request(["a", "b"]), {"tracker": "b"}) == "b"
    with pytest.raises(ToolError, match="Say which bus tracker"):
        await B._tracker(_bus_request(["a", "b"]), {})


async def test_the_evening_demand_answer_says_which_side_is_short(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.modules.planner import tools as P

    async def report(engine: Any, redis: Any = None) -> dict[str, Any]:
        return {"statistic": "sensor.load_energy", "fit": {"enough": False, "why": "0 days with both weather and demand: at least 10 are needed"},
                "counts": {"ha_hours": 0, "ha_evenings": 0, "weather_days": 40, "both": 0}}  # fmt: skip

    monkeypatch.setattr("app.modules.planner.api.demand_report", report)
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=None, redis=None)))
    out = await P.evening_demand(req, {})
    assert "Home Assistant gave 0 hourly readings of sensor.load_energy" in out["text"]
    assert "weather covers 40 past days" in out["text"]


# --- a National Rail name National Rail cannot search ---------------------------------------------------------
def _naptan_request(names: list[str]) -> Any:
    """A request whose NaPTAN lookup finds these railway station names and whose saved places/boards are empty."""

    @contextlib.asynccontextmanager
    async def connect() -> Any:
        async def execute(sql: Any, *_a: Any, **_k: Any) -> Any:
            rows = [(n,) for n in names] if "naptan_stop" in str(sql) else []
            return SimpleNamespace(
                first=lambda: None,
                all=lambda: rows,
                mappings=lambda: SimpleNamespace(first=lambda: None),
            )

        yield SimpleNamespace(execute=execute)

    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(engine=SimpleNamespace(connect=connect)))
    )


async def test_a_station_name_only_naptan_knows_is_confirmed_and_the_code_asked_for(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def no_tfl(request: Any, q: str, limit: int) -> dict[str, Any]:
        return {"count": 0, "stations": [], "loaded": 400}

    async def no_rail(request: Any, query: str, ref: Any = None) -> list[dict[str, str]]:
        return []  # National Rail has no name search: what the real server does

    monkeypatch.setattr("app.modules.tflstations.stations.search", no_tfl)
    monkeypatch.setattr("app.modules.tfl.tfl.rail_stations_named", no_rail)
    out = await T.station_tool(
        _naptan_request(["Worcester Park Rail Station"]), {"name": "Worcester Park"}
    )
    assert "Worcester Park: a railway station" in out["text"]
    assert "three-letter station code" in out["text"]
    assert "No station matches" not in out["text"]


async def test_a_board_by_a_name_only_naptan_knows_says_to_give_the_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastapi import HTTPException

    from app.modules.tfl import tfl

    async def no_rail(request: Any, query: str, ref: Any = None) -> list[dict[str, str]]:
        return []

    class NoTfl:
        async def __aenter__(self) -> Any:
            return self

        async def __aexit__(self, *a: object) -> None:
            return None

        async def search_stops(self, q: str, modes: str) -> list[Any]:
            return []

    monkeypatch.setattr(tfl, "rail_stations_named", no_rail)
    monkeypatch.setattr(tfl, "_client", lambda request: NoTfl())
    with pytest.raises(HTTPException) as err:
        await tfl.resolve_board(_naptan_request(["Worcester Park Rail Station"]), "Worcester Park")
    assert err.value.status_code == 404
    assert "three-letter station code" in str(err.value.detail)


async def test_search_places_prefers_the_wording_whose_results_are_what_was_named() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        q = req.url.params["q"]
        if q == "the O2 in London":  # the literal wording finds an unrelated building
            rows = [
                {
                    "lat": "51.505",
                    "lon": "-0.02",
                    "name": "University of Cumbria",
                    "type": "university",
                    "address": {},
                }
            ]
        elif q == "O2, London":
            rows = [
                {
                    "lat": "51.503",
                    "lon": "0.003",
                    "name": "The O2",
                    "type": "attraction",
                    "address": {},
                }
            ]
        else:
            rows = []
        return httpx.Response(200, content=json.dumps(rows))

    hits = await geo.search_places("the O2 in London", transport=httpx.MockTransport(handler))
    assert [h.label for h in hits] == ["The O2"]


async def test_search_places_still_answers_when_nothing_matches_the_words_asked() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        row = {"lat": "51.5", "lon": "-0.1", "name": "Somewhere Else", "type": "x", "address": {}}
        return httpx.Response(200, content=json.dumps([row]))

    hits = await geo.search_places("Quokka Hall", transport=httpx.MockTransport(handler))
    assert [h.label for h in hits] == ["Somewhere Else"]
