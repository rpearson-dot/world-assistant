"""Here: every source asked about a point at once, each part in words, and a failing or switched-off part on its own."""

from __future__ import annotations

import re
import subprocess
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI, HTTPException, Request

from app.modules.here import here as H

ANSWERS: dict[str, Any] = {
    "/v1/places": [{"id": "home", "name": "Home", "kind": "home", "lat": 51.0, "lon": 0.0}],
    "/v1/food/hygiene": {"text": "Nearest rated: Corner Cafe: 5."},
    "/v1/crime": {"text": "4 crimes reported within a mile in September 2026."},
    "/v1/postcodes/near": {
        "postcodes": [{"postcode": "KT17 1AA", "district": "Epsom and Ewell", "ward": "Town"}]
    },
    "/v1/live-buses/departures": {
        "stops": [
            {
                "id": "4000EP1",
                "name": "Epsom Station",
                "indicator": "Stop C",
                "km": 0.12,
                "buses": [
                    {"line": "406", "towards": "Kingston", "minutes": 4, "live": True},
                    {"line": "293", "towards": "Morden", "at": ["17:40", "18:10"], "live": False},
                ],
            },
            {"id": "4000EP2", "name": "High Street", "indicator": None, "km": 0.3, "buses": []},
        ],
        "loading": ["E16"],
        "no_timetable": [],
    },
    "/v1/bus-disruptions": {
        "disruptions": [{"summary": "Ashley Road closed", "lines": ["406", "E10"]}]
    },
    "/v1/stations/near": {"stations": []},
    "/v1/floods/at": {"warnings": []},
    "/v1/environment/air": {"index": 3, "band": "Low", "worst": "PM2.5"},
    "/v1/environment/rivers": {
        "rivers": [{"river": "Hogsmill", "state": "normal", "trend": "steady"}]
    },
    "/v1/environment/flows": {
        "flows": [
            {
                "river": "Hogsmill",
                "station": "Ewell",
                "flow_m3s": 0.84,
                "state": "normal",
                "pct_of_mean": 92,
                "trend": "falling",
            }
        ]
    },
    "/v1/environment/rain": {
        "gauges": [{"gauge": "Epsom", "km": 2.0, "last_hour_mm": 0.2, "last_24h_mm": 4.1}]
    },
    "/v1/environment/tides": {"gauge": None},
    "/v1/environment/overflows": {"discharging": [{}], "recent": [], "count": 7},
    "/v1/pollen/near": {
        "allergy_risk_label": ["Low"],
        "allergens": [{"name": "Grass", "levels": [0], "labels": ["None"]}],
    },
    "/v1/fuel/near": {"stations": [{"brand": "Tesco", "pence": 135.9, "distance_km": 1.6}]},
    "/v1/ev/sites": {"sites": [{"summary": "MOTO Cobham: 4 of 6 free."}]},
    "/v1/events/near": {
        "events": [{"name": "Christmas market", "venue": "Market Place", "date": "Sat 7 Nov"}],
        "total": 1,
    },
    "/v1/roads/tfl/at": {"disruptions": []},
    "/v1/buzz/here": {
        "text": "Nothing unusual in what Bluesky is saying about Epsom and Ewell.",
        "blank": False,
        "sections": [{"title": "How to read this", "text": "A rough count.", "items": []}],
    },
    "/v1/schools/near": {"text": "No open schools within 1.5 km.", "blank": True, "sections": []},
    "/v1/gazette/near": {"text": "No Gazette notices within a mile in the last 90 days.", "blank": True, "sections": []},
    "/v1/bigevents/near": {"text": "No big events within 20 km in the next 3 days.", "blank": True},
    "/v1/bigevents/parking": {"text": "Station Car Park, 200 m, pay", "blank": False},
    "/v1/enrich/place": {
        "text": "Conservation area: Epsom Town Centre.",
        "blank": False,
        "sections": [{"title": "Planning constraints", "text": "x", "items": [{"label": "Conservation area", "text": "Epsom Town Centre"}]}],
    },
}


def fake_app(seen: list[tuple[str, dict[str, str]]], hang: str = "") -> FastAPI:
    app = FastAPI()

    @app.get("/{path:path}")
    async def anything(request: Request, path: str) -> Any:
        p = "/" + path
        seen.append((p, dict(request.query_params)))
        if p == hang:
            import asyncio

            await asyncio.sleep(60)
        if p == "/v1/power/cuts":
            raise HTTPException(404, "Power cuts is switched off. Turn it on at /modules.")
        if p == "/v1/environment/tides":
            raise HTTPException(502, "Environment Agency answered HTTP 503")
        return ANSWERS[p]

    return app


async def test_every_part_for_a_point(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, dict[str, str]]] = []
    req: Any = SimpleNamespace(app=fake_app(seen))
    d = await H.gather(req, 51.3343, -0.2678)
    by = {p["part"]: p for p in d["parts"]}
    assert d["area"]["postcode"] == "KT17 1AA" and len(d["parts"]) == len(H.all_parts())
    assert by["buses"]["text"] == ("Epsom Station (Stop C), 120 m: 406 to Kingston in 4 min, 293 to Morden at 17:40, 18:10 "
                                   "(timetable)\nHigh Street, 300 m: nothing due\nStill looking up the timetable for E16: "
                                   "ask again in a minute.")  # fmt: skip
    assert by["bus_disruptions"]["text"] == "Ashley Road closed (406, E10)"
    assert by["flows"]["text"] == "Hogsmill: 0.84 m³/s, normal for there (92% of its mean), falling"
    assert by["air"]["text"] == "Index 3 (low), worst PM2.5."
    assert by["rivers"]["text"] == "Hogsmill: normal, steady"
    assert by["rain"]["text"].startswith("0.2 mm in the last hour, 4.1 mm in 24 hours (Epsom")
    assert by["overflows"]["text"] == "1 discharging now (of 7 within 3 km)."
    assert by["fuel"]["text"] == "Cheapest:\nTesco, 135.9p, 1.0 mile"
    assert by["chargers"]["text"] == "MOTO Cobham: 4 of 6 free."
    assert by["events"]["text"] == "Christmas market at Market Place, Sat 7 Nov"
    assert by["enrich"]["text"] == "Conservation area: Epsom Town Centre." and by["enrich"]["data"]["sections"][0]["title"] == "Planning constraints" and not by["enrich"]["blank"]
    assert (
        by["stations"]["blank"] and by["roads"]["blank"]
    )  # London-only, away from London: left off the page
    assert (
        by["power"]["off"] and not by["power"]["ok"]
    )  # switched off says so, and the rest still came
    assert (
        not by["tides"]["ok"]
        and "503" in by["tides"]["text"]
        and by["tides"]["status"] == "no_answer"
    )  # a failing source, in words
    q = dict(seen)
    assert q["/v1/power/cuts"]["postcode"] == "KT17 1AA" and q["/v1/fuel/near"]["lat"] == "51.3343"
    assert (
        q["/v1/live-buses/departures"]["radius_m"] == "400"
        and q["/v1/bus-disruptions"]["within_km"] == "2"
    )
    assert q["/v1/environment/air"]["lon"] == "-0.2678"


async def test_the_tool_takes_a_point_or_a_postcode(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.geo import Located
    from app.modules.codepoint import postcodes
    from app.modules.here import tools as M

    async def find(engine: Any, value: str) -> Located | None:
        return Located("KT17 1AA", 51.3343, -0.2678) if value else None

    monkeypatch.setattr(postcodes, "local_postcode", find)
    seen: list[tuple[str, dict[str, str]]] = []
    req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=None)))
    req.app = fake_app(seen)
    req.app.state.engine = None
    r = await M.here_tool(req, {"postcode": "KT17 1AA", "about": "air,fuel"})
    assert (
        r["text"]
        == "Around KT17 1AA, Epsom and Ewell. Air quality: Index 3 (low), worst PM2.5. Fuel (E10): Cheapest:\nTesco, 135.9p, 1.0 mile"
    )
    from app.assistant_base import ToolError

    with pytest.raises(ToolError, match="outside Great Britain"):
        await M.here_tool(req, {"lat": 48.8, "lon": 2.3})
    with pytest.raises(ToolError, match="Give lat and lon"):
        await M.here_tool(req, {})


def test_the_page_script_compiles_and_calls_real_routes(tmp_path: Any) -> None:
    from app.main import app
    from app.modules.here.here_page import PAGE

    js = re.findall(r"<script>(.*?)</script>", PAGE, re.DOTALL)[-1]
    f = tmp_path / "here.js"
    f.write_text(js)
    subprocess.run(["node", "--check", str(f)], check=True)
    assert "lookPoint" in PAGE and "q.get('lat')" in PAGE  # /here?lat=&lon= looks at that point (a saved place from Places)
    paths = set(app.openapi()["paths"])
    for p in set(re.findall(r"'(/v1/here[^'?]*)", PAGE)):
        assert p.rstrip("/") in paths, p


async def test_a_part_that_never_answers_does_not_hold_up_the_rest(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio

    seen: list[tuple[str, dict[str, str]]] = []
    slow = fake_app(seen, hang="/v1/fuel/near")
    monkeypatch.setattr(H, "PART_S", 0.2)
    req: Any = SimpleNamespace(app=slow)
    d = await asyncio.wait_for(H.gather(req, 51.3343, -0.2678), 5)
    by = {p["part"]: p for p in d["parts"]}
    assert (
        by["fuel"]["slow"]
        and not by["fuel"]["ok"]
        and "ask again" in by["fuel"]["text"]
        and by["fuel"]["status"] == "no_answer"
    )
    assert by["air"]["ok"] and d["area"]["postcode"] == "KT17 1AA"


async def test_a_postcode_instead_of_a_point(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.geo import Located
    from app.modules.codepoint import postcodes

    async def find(engine: Any, value: str) -> Located | None:
        return (
            Located("KT17 1AA", 51.3343, -0.2678)
            if value.replace(" ", "").upper() == "KT171AA"
            else None
        )

    async def gathered(request: Any, lat: float, lon: float, *a: Any, **kw: Any) -> dict[str, Any]:
        return {"lat": lat, "lon": lon, "area": None, "parts": []}

    monkeypatch.setattr(postcodes, "local_postcode", find)
    monkeypatch.setattr(H, "gather", gathered)
    from app import geo

    async def nowhere(pc: str, **kw: Any) -> Any:
        raise geo.PostcodeError(f"{pc} was not found")

    monkeypatch.setattr(geo, "lookup_postcode", nowhere)
    req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=None)))
    d = await H.here(req, lat=None, lon=None, postcode="kt17 1aa", words=None, parts=None)
    assert (d["lat"], d["lon"]) == (51.3343, -0.2678)
    with pytest.raises(HTTPException, match="Could not find the postcode 'ZZ1 1ZZ'"):
        await H.here(req, lat=None, lon=None, postcode="zz1 1zz", words=None, parts=None)
    with pytest.raises(HTTPException) as e:
        await H.here(req, lat=None, lon=None, postcode=None, words=None, parts=None)
    assert e.value.status_code == 422


def test_a_saved_place_is_named() -> None:
    from app.modules.here.here import saved_place

    places = [{"id": "home", "name": "Home", "lat": 51.3343, "lon": -0.2678}, {"id": "work", "name": "Work", "lat": 51.5, "lon": -0.1},
              {"id": "bad", "name": "No position"}]  # fmt: skip
    assert saved_place(places, 51.3348, -0.2680)["name"] == "Home"  # type: ignore[index]  # ~60 m away
    assert saved_place(places, 51.34, -0.2678) is None  # ~600 m away


def test_what_a_failed_part_means() -> None:
    assert H.status_of(502, "data.police.uk says too many requests") == "refused"
    assert H.status_of(502, "nrfaapps.ceh.ac.uk answered HTTP 403") == "refused"
    assert H.status_of(503, "pollen is not set up: add the pollen_api_key secret") == "not_set_up"
    assert H.status_of(500, "something broke") == "error"
    assert H.status_of(502, "Environment Agency did not answer (ConnectTimeout)") == "no_answer"
    assert H.status_of(504, "") == "no_answer"


async def test_the_stream_sends_the_head_then_each_part_as_it_answers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import asyncio
    import json

    seen: list[tuple[str, dict[str, str]]] = []
    monkeypatch.setattr(H, "STREAM_PART_S", 0.3)
    req: Any = SimpleNamespace(app=fake_app(seen, hang="/v1/fuel/near"))
    lines = [json.loads(b) async for b in H.stream(req, 51.3343, -0.2678)]
    assert (
        lines[0]["type"] == "head"
        and lines[0]["area"]["postcode"] == "KT17 1AA"
        and len(lines[0]["parts"]) == len(H.all_parts())
    )
    parts = [x for x in lines if x["type"] == "part"]
    assert len(parts) == len(H.all_parts()) and lines[-1] == {"type": "done"}
    assert (
        parts[-1]["part"] == "fuel" and parts[-1]["status"] == "no_answer"
    )  # the slow one came last
    assert asyncio  # used above


def test_a_module_adds_a_part_through_the_registry_and_cannot_replace_one() -> None:
    names = [p[0] for p in H.all_parts()]
    assert names[: len(H.PARTS)] == [p[0] for p in H.PARTS] and {"enrich", "gazette"} <= set(names[len(H.PARTS):])
    assert len(names) == len(set(names))
    added = {p[0]: p for p in H.all_parts()}
    assert added["enrich"][2] == "/v1/enrich/place" and added["enrich"][3] == {"postcode": "{pc}"}
    assert added["gazette"][2] == "/v1/gazette/near" and added["gazette"][3] == {"postcode": "{pc}"}


def test_a_part_a_module_adds_says_itself_when_it_has_nothing_to_show() -> None:
    assert H._blank("enrich", {"blank": True}) and not H._blank("enrich", {"text": "x"})
    assert H.words("enrich", {"text": "Words from the endpoint."}) == "Words from the endpoint."


async def test_the_tool_names_a_part_that_did_not_answer_rather_than_leaving_it_out(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """6 Dec: "Who is behind this place" (the Land Registry) timed out and the answer simply had no land in it."""
    from app.geo import Located
    from app.modules.codepoint import postcodes
    from app.modules.here import tools as M

    async def find(engine: Any, value: str) -> Located | None:
        return Located("KT17 1AA", 51.3343, -0.2678)

    monkeypatch.setattr(postcodes, "local_postcode", find)
    monkeypatch.setattr(H, "PART_S", 0.2)
    seen: list[tuple[str, dict[str, str]]] = []
    req: Any = SimpleNamespace(app=fake_app(seen, hang="/v1/fuel/near"))
    req.app.state.engine = None
    r = await M.here_tool(req, {"postcode": "KT17 1AA", "about": "air,fuel"})
    assert r["text"].endswith("No answer in time from: Fuel (E10); ask again for those.")
    assert "Air quality: Index 3" in r["text"]
