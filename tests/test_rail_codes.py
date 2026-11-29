"""National Rail stations by name: the codes list, nearest first, and asking which when it is not clear."""

from __future__ import annotations

import contextlib
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from app import nearest as R
from app.modules.naptan.sources.railcodes import sync as S
from app.modules.tflstations import tools as T

STATIONS = [
    {"crs": "SNL", "name": "Stoneleigh", "lat": 51.3637, "lon": -0.2475},
    {
        "crs": "STO",
        "name": "Stoneleigh (Warwickshire)",
        "lat": 52.35,
        "lon": -1.50,
    },  # an invented second one
    {"crs": "WCP", "name": "Worcester Park", "lat": 51.3816, "lon": -0.2454},
    {"crs": "WOP", "name": "Worcestershire Parkway", "lat": 52.1562, "lon": -2.1597},
    {"crs": "SPL", "name": "St. Pancras International", "lat": 51.5320, "lon": -0.1260},
]
HOME = (51.37, -0.23)  # Worcester Park


def test_names_are_compared_without_punctuation_or_a_station_ending() -> None:
    assert R.norm("St. Pancras Station") == "st pancras"
    assert R.norm("Barnes Bridge Rail Station") == "barnes bridge"


def test_the_exact_name_beats_names_that_only_contain_the_words() -> None:
    ranked = R.rank(STATIONS, "Worcester Park", HOME)
    assert [r["crs"] for r in ranked] == ["WCP"]  # "Worcestershire Parkway" is not "Worcester Park"


def test_a_shared_name_ranks_the_nearer_first_and_a_clear_winner_is_taken() -> None:
    ranked = R.rank(STATIONS, "Stoneleigh", HOME)
    assert [r["crs"] for r in ranked] == ["SNL", "STO"] or ranked[0]["crs"] == "SNL"
    group = R.best_group(ranked)
    winner = R.clear_winner(group)
    assert winner is not None and winner["crs"] == "SNL" and winner["km"] < 3


def test_two_equally_far_stations_of_one_name_are_asked_about() -> None:
    twins = [
        {"crs": "AAA", "name": "Newton", "lat": 51.4, "lon": -0.2},
        {"crs": "BBB", "name": "Newton", "lat": 51.4, "lon": -0.1},
    ]
    group = R.best_group(R.rank(twins, "Newton", HOME))
    assert len(group) == 2 and R.clear_winner(group) is None


def test_with_nowhere_to_measure_from_a_shared_name_is_asked_about() -> None:
    twins = [
        {"crs": "AAA", "name": "Newton", "lat": 51.4, "lon": -0.2},
        {"crs": "BBB", "name": "Newton", "lat": 55.0, "lon": -3.0},
    ]
    group = R.best_group(R.rank(twins, "Newton", None))
    assert R.clear_winner(group) is None
    assert (
        R.clear_winner(R.best_group(R.rank(twins, "Newton", HOME))) is not None
    )  # given a place, the near one wins


def test_a_station_far_from_everywhere_given_is_still_asked_about_not_guessed() -> None:
    twins = [
        {"crs": "AAA", "name": "Newton", "lat": 57.0, "lon": -4.0},
        {"crs": "BBB", "name": "Newton", "lat": 58.0, "lon": -3.0},
    ]
    assert (
        R.clear_winner(R.best_group(R.rank(twins, "Newton", HOME))) is None
    )  # both hundreds of km away


# --- the load ------------------------------------------------------------------------------------------------------
CSV = (
    "stationName,lat,long,crsCode,iataAirportCode,constituentCountry\n"
    + "".join(
        f"Stn{i},{51 + i / 10000:.5f},-0.2,{chr(65 + i // 676 % 26)}{chr(65 + i // 26 % 26)}{chr(65 + i % 26)},,england\n"
        for i in range(2100)
    )
    + "Bad,notanumber,-0.2,ZZZ,,england\nAbroad,10.0,10.0,YYY,,england\nShort,51.0,-0.2,AB,,england\n"
)


def test_the_csv_is_read_and_bad_rows_are_dropped() -> None:
    rows = S.parse(CSV)
    assert len(rows) == 2100
    assert {r["crs"] for r in rows}.isdisjoint({"ZZZ", "YYY", "AB"})


async def test_a_short_file_is_refused_so_nothing_is_removed() -> None:
    with pytest.raises(ValueError, match="removed nothing"):
        await S.load(
            SimpleNamespace(),
            "stationName,lat,long,crsCode,iataAirportCode,constituentCountry\nA,51,-0.2,AAA,,england\n",
        )  # type: ignore[arg-type]


async def test_the_download_is_a_plain_get() -> None:
    seen: list[str] = []

    class Engine:
        @contextlib.asynccontextmanager
        async def begin(self) -> Any:
            async def execute(sql: Any, *a: Any) -> Any:
                seen.append(str(sql)[:6])
                return SimpleNamespace(rowcount=0)

            yield SimpleNamespace(execute=execute)

    out = await S.sync(
        Engine(),
        "https://example.test/s.csv",  # type: ignore[arg-type]
        transport=httpx.MockTransport(lambda r: httpx.Response(200, text=CSV)),
    )
    assert out == {"stations": 2100, "removed": 0}
    assert seen == ["INSERT", "DELETE"]


# --- the tool asks -------------------------------------------------------------------------------------------------
def _request() -> Any:
    @contextlib.asynccontextmanager
    async def connect() -> Any:
        async def execute(*_a: Any, **_k: Any) -> Any:
            return SimpleNamespace(first=lambda: None, all=list)

        yield SimpleNamespace(execute=execute)

    return SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(engine=SimpleNamespace(connect=connect)))
    )


async def test_the_station_tool_asks_which_when_two_share_a_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def no_tfl(request: Any, q: str, limit: int) -> dict[str, Any]:
        return {"count": 0, "stations": [], "loaded": 400}

    async def named(request: Any, query: str, ref: Any = None) -> list[dict[str, Any]]:
        return [
            {"crs": "AAA", "name": "Newton", "tier": 0, "km": 40.0},
            {"crs": "BBB", "name": "Newton", "tier": 0, "km": 55.0},
        ]

    monkeypatch.setattr("app.modules.tflstations.stations.search", no_tfl)
    monkeypatch.setattr("app.modules.tfl.tfl.rail_stations_named", named)
    out = await T.station_tool(_request(), {"name": "Newton"})
    assert out["data"]["needs_choice"] is True
    assert (
        "Which did you mean? 1) Newton (AAA), 40 km away. 2) Newton (BBB), 55 km away."
        in out["text"]
    )


# --- search_place: nearest first, and asks when it is not clear ------------------------------------------------------
async def _search(
    monkeypatch: pytest.MonkeyPatch, hits: list[Any], args: dict[str, Any], home: Any = HOME
) -> dict[str, Any]:
    from app import assistant_more as M
    from app.geo import PlaceHit

    async def search(query: str, **kw: Any) -> list[Any]:
        return [PlaceHit(**h) for h in hits]

    async def saved(request: Any, query: str) -> list[Any]:
        return []

    async def ref(request: Any) -> Any:
        return home

    monkeypatch.setattr("app.geo.search_places", search)
    monkeypatch.setattr(M, "_saved_matches", saved)
    monkeypatch.setattr("app.assistant_base.default_ref", ref)
    return await M.search_place_tool(SimpleNamespace(), {"query": "Springfield", **args})


async def test_search_place_takes_the_clearly_nearest_and_says_how_far(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out = await _search(
        monkeypatch,
        [
            {"label": "Springfield, Leeds", "lat": 53.8, "lon": -1.6},
            {"label": "Springfield, Epsom", "lat": 51.35, "lon": -0.25},
        ],
        {},
    )
    assert out["text"].startswith("Found Springfield, Epsom")
    assert "km away" in out["text"] and out["data"]["needs_choice"] is False
    assert (
        out["data"]["candidates"][0]["label"] == "Springfield, Epsom"
    )  # nearest first, whatever the search's order


async def test_search_place_asks_which_when_it_is_not_clear(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out = await _search(
        monkeypatch,
        [
            {"label": "Springfield, Leeds", "lat": 53.8, "lon": -1.6},
            {"label": "Springfield, York", "lat": 53.95, "lon": -1.08},
        ],
        {},
    )
    assert out["data"]["needs_choice"] is True
    assert (
        "Which did you mean? 1) Springfield, Leeds, 285.6 km away. 2) Springfield, York"
        in out["text"]
    )


async def test_search_place_with_no_home_and_no_position_asks_and_says_what_would_help(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out = await _search(
        monkeypatch,
        [
            {"label": "Springfield, Leeds", "lat": 53.8, "lon": -1.6},
            {"label": "Springfield, York", "lat": 53.95, "lon": -1.08},
        ],
        {},
        home=None,
    )
    assert out["data"]["needs_choice"] is True
    assert "roughly where you are" in out["text"]


async def test_search_place_uses_the_position_it_is_given(monkeypatch: pytest.MonkeyPatch) -> None:
    out = await _search(
        monkeypatch,
        [
            {"label": "Springfield, Leeds", "lat": 53.8, "lon": -1.6},
            {"label": "Springfield, York", "lat": 53.95, "lon": -1.08},
        ],
        {"near_lat": 53.79, "near_lon": -1.55},
    )
    assert out["text"].startswith("Found Springfield, Leeds")


def test_a_near_partial_match_joins_a_far_exact_one_so_london_waterloo_is_offered() -> None:
    stations = [
        {"crs": "WLO", "name": "Waterloo", "lat": 53.47, "lon": -3.03},  # Merseyside
        {"crs": "WAT", "name": "London Waterloo", "lat": 51.503, "lon": -0.113},
    ]
    group = R.best_group(R.rank(stations, "Waterloo", HOME))
    assert [g["crs"] for g in group] == ["WAT", "WLO"]
    assert (
        R.clear_winner(group) is not None and R.clear_winner(group)["crs"] == "WAT"
    )  # 15 km vs ~300 km


def test_the_describe_leaves_out_what_only_repeats_the_name() -> None:
    assert (
        R.describe_where("Stoneleigh", "Stoneleigh", "Epsom and Ewell", "Surrey")
        == "Epsom and Ewell, Surrey"
    )
    assert R.describe_where("Newton", None, None, None) == ""


async def test_search_place_keeps_relevance_between_different_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out = await _search(
        monkeypatch,
        [
            {"label": "The O2 Arena, Greenwich", "lat": 51.503, "lon": 0.003},
            {"label": "O2, Furzedown", "lat": 51.42, "lon": -0.15},
        ],
        {},
    )
    assert out["data"]["needs_choice"] is True
    assert (
        out["data"]["candidates"][0]["label"] == "The O2 Arena, Greenwich"
    )  # the search's order, not nearest-first
