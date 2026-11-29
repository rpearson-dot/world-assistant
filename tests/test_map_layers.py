from __future__ import annotations

import importlib.util
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app import map_layers
from app.config import get_settings
from app.main import app

URL = os.environ.get("WA_TEST_DATABASE_URL")
VERSIONS = Path(__file__).parent.parent / "migrations" / "versions"
MIGRATIONS = ["0003_nh_storage", "0006_places_trips", "0007_fuel", "0015_pollen_grid", "0016_ha_location",
              "0017_ha_origin", "0018_geography", "0020_naptan", "0021_flood", "0034_ev"]  # fmt: skip
TABLES = ["ev_site_log", "ev_tariff", "ev_evse", "ev_site", "flood_warning", "flood_area", "naptan_stop", "pollen_grid", "ha_location", "fuel_price_change", "fuel_price", "fuel_station", "trip", "place",
          "nh_sign_message", "nh_sign", "nh_event_corridor", "nh_event", "nh_corridor"]  # fmt: skip

HOME = (51.5074, -0.1278)  # the centre every test measures from
NEAR = (51.5100, -0.1300)  # about 0.4 km away
FAR = (52.4862, -1.8904)  # Birmingham: far outside any radius used here


def test_a_line_is_in_range_if_any_point_is() -> None:
    assert map_layers.line_within(HOME, 5.0, [FAR, NEAR])  # drawn whole, not cut in half
    assert not map_layers.line_within(HOME, 5.0, [FAR])
    assert not map_layers.line_within(HOME, 5.0, [])


def test_pollen_level_reads_the_stored_forecast() -> None:
    assert map_layers.pollen_level({"allergy_risk_label": ["high", "low"]}) == ("high", 3)
    assert map_layers.pollen_level({"label": ["none"]}) == ("none", 0)
    assert map_layers.pollen_level({"allergy_risk_label": []}) == (None, None)
    assert map_layers.pollen_level({"allergy_risk_label": ["nonsense"]}) == (None, None)
    assert map_layers.pollen_level(None) == (None, None)


def test_geojson_coordinates_are_lon_then_lat() -> None:
    """GeoJSON wants [lon, lat]; everything else in the project stores (lat, lon)."""
    assert map_layers._point(51.5, -0.1, {"a": 1})["geometry"]["coordinates"] == [-0.1, 51.5]
    assert map_layers._line([(51.5, -0.1), (51.6, -0.2)], {})["geometry"]["coordinates"] == [
        [-0.1, 51.5], [-0.2, 51.6]]  # fmt: skip


@pytest.fixture
def schema() -> Iterator[None]:
    sync = sa.create_engine(URL)  # type: ignore[arg-type]
    with sync.begin() as conn:
        for t in TABLES:
            conn.execute(text(f"DROP TABLE IF EXISTS {t} CASCADE"))
        with Operations.context(MigrationContext.configure(conn)):
            for name in MIGRATIONS:
                spec = importlib.util.spec_from_file_location(name, VERSIONS / f"{name}.py")
                assert spec and spec.loader
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                module.upgrade()
        conn.execute(text("INSERT INTO place (id, name, kind, lat, lon) "
                          "VALUES ('home', 'Home', 'home', :la, :lo), ('away', 'Away', 'other', :fa, :fo)"),
                     {"la": HOME[0], "lo": HOME[1], "fa": FAR[0], "fo": FAR[1]})  # fmt: skip
        conn.execute(text("INSERT INTO ha_location (id, name, lat, lon) VALUES ('phone', 'Phone', :la, :lo)"),
                     {"la": NEAR[0], "lo": NEAR[1]})  # fmt: skip
        conn.execute(text("INSERT INTO nh_corridor (id, name, centreline, roads) "
                          "VALUES ('m1', 'The long way', CAST(:c AS jsonb), '{M1}')"),
                     {"c": f"[[{FAR[0]}, {FAR[1]}], [{NEAR[0]}, {NEAR[1]}]]"})  # fmt: skip
        conn.execute(text("INSERT INTO nh_event (record_id, scope, kind, segments) VALUES "
                          "('e1', 'unplanned', 'closure', CAST(:s AS jsonb)), "
                          "('e2', 'unplanned', 'closure', CAST(:f AS jsonb))"),
                     {"s": f'[{{"road": "A3", "points": [[{NEAR[0]}, {NEAR[1]}]]}}]',
                      "f": f'[{{"road": "M6", "points": [[{FAR[0]}, {FAR[1]}]]}}]'})  # fmt: skip
        conn.execute(text("INSERT INTO nh_sign (sign_id, road, lat, lon, working) "
                          "VALUES ('s1', 'A3', :la, :lo, true)"), {"la": NEAR[0], "lo": NEAR[1]})  # fmt: skip
        conn.execute(text("INSERT INTO fuel_station (node_id, trading_name, lat, lon, coords_ok) VALUES "
                          "('f1', 'Near garage', :la, :lo, true), ('f2', 'Far garage', :fa, :fo, true), "
                          "('f3', 'No coordinates', NULL, NULL, false)"),
                     {"la": NEAR[0], "lo": NEAR[1], "fa": FAR[0], "fo": FAR[1]})  # fmt: skip
        conn.execute(
            text("INSERT INTO fuel_price (node_id, fuel_type, pence) VALUES ('f1', 'E10', 139.9)")
        )
        conn.execute(text("INSERT INTO naptan_stop (atco, name, stop_type, kind, lat, lon, seen) VALUES "
                          "('bus-near', 'Near stop', 'BCT', 'bus_stop', :la, :lo, now()), "
                          "('rail-far', 'Far station', 'RLY', 'rail', :fa, :fo, now()), "
                          "('bus-far', 'Far stop', 'BCT', 'bus_stop', :fa, :fo, now())"),
                     {"la": NEAR[0], "lo": NEAR[1], "fa": FAR[0], "fo": FAR[1]})  # fmt: skip
        conn.execute(text("INSERT INTO flood_area (notation, label, county, geom) VALUES "
                          "('near', 'Near area', 'London', ST_GeogFromText(:n)), "
                          "('far', 'Far area', 'West Midlands', ST_GeogFromText(:f)), "
                          "('over', 'Over area', 'London', ST_GeogFromText(:n))"),
                     {"n": "POLYGON((-0.14 51.50, -0.11 51.50, -0.11 51.52, -0.14 51.52, -0.14 51.50))",
                      "f": "POLYGON((-1.91 52.47, -1.88 52.47, -1.88 52.50, -1.91 52.50, -1.91 52.47))"})  # fmt: skip
        conn.execute(
            text(
                "INSERT INTO flood_warning (id, area, severity_level, severity, seen) VALUES "
                "('near', 'near', 2, 'Flood Warning', now()), ('far', 'far', 3, 'Flood Alert', now()), "
                "('over', 'over', 4, 'Gone', now())"
            )
        )
        conn.execute(text("INSERT INTO ev_site (id, operator, name, lat, lon, seen) VALUES "
                          "('gridserve:near', 'gridserve', 'Near hub', :la, :lo, now()), "
                          "('gridserve:far', 'gridserve', 'Far hub', :fa, :fo, now())"),
                     {"la": NEAR[0], "lo": NEAR[1], "fa": FAR[0], "fo": FAR[1]})  # fmt: skip
        conn.execute(text("INSERT INTO ev_evse (id, site_id, status, connectors, max_kw, seen) VALUES "
                          "('gridserve:X-1', 'gridserve:near', 'AVAILABLE', CAST(:ccs AS jsonb), 350, now()), "
                          "('gridserve:X-2', 'gridserve:near', 'AVAILABLE', CAST(:cha AS jsonb), 50, now()), "
                          "('gridserve:Y-1', 'gridserve:near', 'OUT_OF_ORDER', CAST(:ccs AS jsonb), 350, now())"),
                     {"ccs": '[{"type": "CCS", "kw": 350, "tariffs": []}]',
                      "cha": '[{"type": "CHAdeMO", "kw": 50, "tariffs": []}]'})  # fmt: skip
        conn.execute(text("INSERT INTO pollen_grid (lat, lon, forecast, fingerprint) "
                          "VALUES (:la, :lo, CAST(:f AS jsonb), 'x')"),
                     {"la": NEAR[0], "lo": NEAR[1], "f": '{"allergy_risk_label": ["low"]}'})  # fmt: skip
    yield
    with sync.begin() as conn:
        for t in TABLES:
            conn.execute(text(f"DROP TABLE IF EXISTS {t} CASCADE"))
    sync.dispose()


ALL = "places,locations,roads,road_events,signs,fuel,ev,stops,floods,pollen"  # buses are live, tested below


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
async def test_every_layer_is_served_and_cut_to_the_radius(
    schema: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("API_TOKEN", "tok")
    engine = create_async_engine(URL)  # type: ignore[arg-type]
    try:
        app.state.engine = engine
        c = TestClient(app)
        h = {"Authorization": "Bearer tok"}
        assert c.get(f"/v1/map/geojson?layers={ALL}").status_code == 401  # a token is needed

        cat = c.get("/v1/map/layers", headers=h).json()["layers"]
        assert {x["id"] for x in cat} == set(map_layers.LAYERS)
        assert (
            next(x for x in cat if x["id"] == "fuel")["features"] == 2
        )  # the one without coordinates is out

        r = c.get(f"/v1/map/geojson?layers={ALL}&radius_km=5", headers=h)
        assert r.status_code == 200
        body = r.json()
        assert body["centre"] == {"name": "Home", "lat": HOME[0], "lon": HOME[1], "radius_km": 5.0}
        lay = body["layers"]
        assert all(v["type"] == "FeatureCollection" for v in lay.values())
        names = [f["properties"]["name"] for f in lay["places"]["features"]]
        assert names == ["Home"]  # 'Away' is out of range
        assert [f["properties"]["name"] for f in lay["locations"]["features"]] == ["Phone"]
        assert [f["properties"]["road"] for f in lay["road_events"]["features"]] == ["A3"]
        assert [f["properties"]["id"] for f in lay["signs"]["features"]] == ["s1"]
        assert [f["properties"]["pence"] for f in lay["fuel"]["features"]] == [139.9]
        assert [f["properties"]["id"] for f in lay["stops"]["features"]] == ["bus-near"]
        flood = lay["floods"]["features"]
        assert [f["properties"]["id"] for f in flood] == [
            "near"
        ]  # in range, live; the ended one is out
        assert (
            flood[0]["geometry"]["type"] in ("Polygon", "MultiPolygon")
            and flood[0]["properties"]["level"] == 2
        )
        assert [f["properties"]["label"] for f in lay["pollen"]["features"]] == ["low"]
        ev = lay["ev"]["features"]  # two boxes: one free (CCS and CHAdeMO leads), one out of order
        assert [(f["properties"]["name"], f["properties"]["total"], f["properties"]["working"], f["properties"]["free"],
                 f["properties"]["chademo"]) for f in ev] == [("Near hub", 2, 1, 1, True)]  # fmt: skip
        # the corridor runs from far away to nearby: in range, and drawn in full
        roads = lay["roads"]["features"]
        assert len(roads) == 1 and len(roads[0]["geometry"]["coordinates"]) == 2
        assert roads[0]["properties"]["roads"] == ["M1"]

        wide = c.get(f"/v1/map/geojson?layers={ALL}&everywhere=true", headers=h).json()
        assert wide["centre"] is None
        assert len(wide["layers"]["places"]["features"]) == 2
        assert len(wide["layers"]["fuel"]["features"]) == 2
        assert {f["properties"]["id"] for f in wide["layers"]["floods"]["features"]} == {
            "near",
            "far",
        }
        # across the country only stations are drawn: 400,000 bus stops would be a smear
        assert [f["properties"]["id"] for f in wide["layers"]["stops"]["features"]] == ["rail-far"]

        spot = c.get(
            "/v1/map/geojson?layers=places&lat=52.4862&lon=-1.8904&radius_km=3", headers=h
        ).json()
        assert [f["properties"]["name"] for f in spot["layers"]["places"]["features"]] == ["Away"]

        assert c.get("/v1/map/geojson?layers=nope", headers=h).status_code == 422
        assert c.get("/v1/map/geojson?layers=fuel&fuel=sunflower+oil", headers=h).status_code == 422
    finally:
        await engine.dispose()


# --- the page -----------------------------------------------------------------------------------


def test_map_page_is_served_without_a_token_and_builds_no_html_from_data() -> None:
    r = TestClient(app).get("/map")
    assert r.status_code == 200
    assert "Map" in r.text and "leaflet.js" in r.text
    assert "innerHTML" not in r.text  # popups are built as DOM nodes
    assert "/*MAP_CONFIG*/" not in r.text  # the placeholder was filled


def test_the_page_loads_no_third_party_script() -> None:
    """Leaflet is served from this app. A CDN would put the pages at someone else's mercy."""
    text = TestClient(app).get("/map").text
    for tag in ("<script", "<link"):
        for part in text.split(tag)[1:]:
            head = part[: part.index(">")]
            for attr in ("src=", "href="):
                if attr in head:
                    url = head.split(attr)[1].strip("\"' ").split('"')[0].split("'")[0]
                    assert url.startswith("/"), f"{attr}{url} is not served by this app"


def test_leaflet_is_vendored_with_its_provenance() -> None:
    root = Path(__file__).resolve().parent.parent / "app" / "static" / "vendor" / "leaflet"
    assert (root / "leaflet.js").stat().st_size > 100_000
    assert (root / "leaflet.css").exists() and (root / "images" / "marker-icon.png").exists()
    note = (root / "VERSION.txt").read_text(encoding="utf-8")
    assert "1.9.4" in note and "sha256" in note  # the version and hash, so an upgrade is deliberate


def test_leaflet_is_served_and_the_mount_refuses_to_climb_out() -> None:
    c = TestClient(app)
    assert c.get("/static/vendor/leaflet/leaflet.js").status_code == 200
    assert c.get("/static/vendor/leaflet/leaflet.css").status_code == 200
    for climb in (
        "/static/../config.py",
        "/static/vendor/../../config.py",
        "/static/../../etc/passwd",
    ):
        assert c.get(climb).status_code == 404


def test_the_tile_server_is_configurable() -> None:
    """Whoever serves the tiles sees which bits of the map are looked at, so it must be changeable."""
    from app.config import Settings

    s = Settings(map_tile_url="https://tiles.example/{z}/{x}/{y}.png", map_tile_attribution="mine")
    assert "{z}" in s.map_tile_url and s.map_tile_attribution == "mine"
    text = TestClient(app).get("/map").text
    assert get_settings().map_tile_url in text and get_settings().map_tile_attribution in text


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
async def test_live_buses_are_drawn_around_a_place_and_explain_themselves_when_absent(
    schema: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("API_TOKEN", "tok")
    engine = create_async_engine(URL)  # type: ignore[arg-type]
    try:
        app.state.engine = engine
        c, h = TestClient(app), {"Authorization": "Bearer tok"}
        monkeypatch.delenv("BODS_API_KEY", raising=False)
        monkeypatch.setattr("app.config.SECRETS_DIR", Path("/nonexistent"))
        r = c.get("/v1/map/geojson?layers=buses,places&radius_km=5", headers=h).json()
        assert r["layers"]["buses"]["features"] == []  # no key, so no buses, and no error
        assert "bods_api_key" in r["notes"]["buses"]
        assert len(r["layers"]["places"]["features"]) == 1  # the rest of the map is unaffected

        monkeypatch.setenv("BODS_API_KEY", "KEY")

        async def fake(
            redis: object, lat: float, lon: float, radius_km: float, line: str | None = None
        ) -> list[dict]:
            return [{"vehicle": "B1", "line": "213", "operator": "X", "destination": "Kingston",
                     "direction": "out", "bearing": 90.0, "lat": NEAR[0], "lon": NEAR[1],
                     "recorded_at": "2026-10-22T09:00:00+00:00"}]  # fmt: skip

        monkeypatch.setattr("app.modules.bods.bods.vehicles_near", fake)
        r = c.get("/v1/map/geojson?layers=buses&radius_km=5", headers=h).json()
        assert [f["properties"]["line"] for f in r["layers"]["buses"]["features"]] == [
            "213"
        ] and not r["notes"]

        wide = c.get("/v1/map/geojson?layers=buses&everywhere=true", headers=h).json()
        assert (
            wide["layers"]["buses"]["features"] == [] and "around a place" in wide["notes"]["buses"]
        )

        async def broken(*a: object, **k: object) -> list[dict]:
            raise __import__(
                "app.modules.bods.sources.bods.client", fromlist=["BodsError"]
            ).BodsError("the bus feed answered HTTP 500")

        monkeypatch.setattr("app.modules.bods.bods.vehicles_near", broken)
        r = c.get("/v1/map/geojson?layers=buses,places&radius_km=5", headers=h)
        assert (
            r.status_code == 200 and "HTTP 500" in r.json()["notes"]["buses"]
        )  # a BODS outage is a note
    finally:
        await engine.dispose()
