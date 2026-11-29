from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app import ha, ha_publish, mqtt
from app.ha import Device, Sensor


def test_slug_is_topic_safe() -> None:
    assert ha.slug("Birch Tree/Pollen!") == "birch_tree_pollen"
    assert ha.slug("!!!") == "x"


def test_discovery_has_expiry_unique_ids_and_only_set_fields() -> None:
    dev = Device("pollen", "Pollen", [Sensor("a", "A", 1, unit="min"), Sensor("b", "B", "x")])
    msgs = ha.discovery("wa", "homeassistant", dev, 900)
    assert [m[0] for m in msgs] == [
        "homeassistant/sensor/wa_pollen_a/config",
        "homeassistant/sensor/wa_pollen_b/config",
    ]
    a, b = (json.loads(m[1]) for m in msgs)
    assert all(m[2] for m in msgs) and a["expire_after"] == 900
    assert a["unit_of_measurement"] == "min" and "unit_of_measurement" not in b
    assert (
        a["state_topic"] == "wa/pollen/a" and a["json_attributes_topic"] == "wa/pollen/a/attributes"
    )
    assert a["default_entity_id"] == "sensor.wa_pollen_a" and a["object_id"] == "wa_pollen_a"
    assert a["device"]["identifiers"] == ["world_assistant_pollen"]


def test_timestamp_sensors_render_a_blank_to_unknown() -> None:
    # An empty payload is "Invalid state message" for a timestamp/date sensor; a value_template turns blank into
    # unknown so "nothing scheduled" is quiet. Other sensors get no template.
    dev = Device(
        "energy", "Energy", [Sensor("t", "T", None, device_class="timestamp"), Sensor("n", "N", 5)]
    )
    t, n = (json.loads(m[1]) for m in ha.discovery("wa", "homeassistant", dev, 900))
    assert t["value_template"] == "{{ value if value else none }}"
    assert "value_template" not in n


def test_states_are_retained_and_none_is_empty() -> None:
    dev = Device("d", "D", [Sensor("a", "A", None, attributes={"k": 1})])
    msgs = ha.states("wa", dev)
    assert msgs == [("wa/d/a", "", True), ("wa/d/a/attributes", '{"k": 1}', True)]


def test_removals_clear_the_config() -> None:
    assert ha.removals("homeassistant", "d", ["a"]) == [
        ("homeassistant/sensor/wa_d_a/config", "", True)
    ]


def _st(i: str, lat: float, lon: float, pence: float) -> dict[str, Any]:
    return {
        "id": i,
        "name": f"S{i}",
        "brand": "B",
        "postcode": "AB1",
        "lat": lat,
        "lon": lon,
        "pence": pence,
    }


def test_fuel_device_is_nationwide_tiles_without_a_home() -> None:
    stations = [
        _st("1", 51.51, -0.12, 140.0),
        _st("2", 51.52, -0.11, 132.9),
        _st("3", 55.95, -3.19, 138.0),
    ]
    d = ha_publish.fuel_device({"E10": stations, "B7_STANDARD": []})
    by = {s.key: s for s in d.sensors}
    nat = by["national_e10"]
    assert (
        nat.state == 138.0
        and nat.attributes["cheapest_pence"] == 132.9
        and nat.attributes["stations"] == 3
    )
    tiles = [s for s in d.sensors if s.key.startswith("tile_e10_")]
    assert sorted(t.state for t in tiles) == [
        1,
        2,
    ]  # London pair share a tile; Edinburgh has its own
    london = next(t for t in tiles if t.state == 2)
    assert [r["pence"] for r in london.attributes["stations"]] == [132.9, 140.0]  # cheapest first
    assert "-" not in london.key and london.attributes["size_deg"] == 0.5
    assert by["national_b7_standard"].state is None  # no stations: unknown, not a crash


def test_trains_device_counts_disruption() -> None:
    board = {"id": "home-am", "name": "Morning train"}
    answer = {"stale": False, "as_of": "t", "departures": [
        {"destination": "A", "minutes": 4, "status": "OnTime", "delay_minutes": 0},
        {"destination": "B", "minutes": 9, "status": "Delayed", "delay_minutes": 7},
        {"destination": "C", "minutes": 15, "status": "Cancelled", "delay_minutes": None}]}  # fmt: skip
    d = ha_publish.trains_device([(board, answer), ({"id": "empty", "name": "Empty"}, {})])
    by = {s.key: s for s in d.sensors}
    assert by["home_am_next"].state == 4 and by["home_am_next"].attributes["destination"] == "A"
    assert by["home_am_disrupted"].state == 2
    assert by["empty_next"].state is None and by["empty_disrupted"].state == 0


def test_roads_device_skips_disabled_corridors() -> None:
    status = {"corridors": [{"id": "m1", "name": "M1", "enabled": True, "live_events": 3, "active_events": 1},
                            {"id": "old", "name": "Old", "enabled": False}],
              "events_live": [{"n": 2}, {"n": 3}]}  # fmt: skip
    d = ha_publish.roads_device(status)
    assert [s.key for s in d.sensors] == ["corridor_m1", "live_events"]
    assert d.sensors[0].state == 1 and d.sensors[1].state == 5


def _client(routes: dict[str, Any]) -> httpx.AsyncClient:
    def handler(req: httpx.Request) -> httpx.Response:
        body = routes.get(req.url.path)
        if body is None:
            return httpx.Response(503, json={"detail": "not set up"})
        return httpx.Response(200, json=body)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://api")


@pytest.mark.asyncio
async def test_collect_asks_for_nothing_location_specific_and_skips_failures() -> None:
    seen: list[tuple[str, dict[str, str]]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append((req.url.path, dict(req.url.params)))
        bodies = {"/v1/status": {"corridors": [], "events_live": []},
                  "/v1/tfl/boards": [{"id": "b", "name": "B"}]}  # fmt: skip
        body = bodies.get(req.url.path)
        return httpx.Response(200, json=body) if body is not None else httpx.Response(503)

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="http://api"
    ) as c:
        devices = await ha_publish.collect(c)
    assert [d.id for d in devices] == [
        "trains",
        "roads",
    ]  # fuel 503s; the dead board and map are skipped
    paths = {p for p, _ in seen}
    assert not paths & {
        "/v1/places",
        "/v1/pollen/near",
        "/v1/events/near",
    }  # HA fetches those itself
    assert not any(
        {"lat", "lon", "place"} & set(q) for _, q in seen
    )  # and we never send a location


@pytest.mark.asyncio
async def test_ha_sync_publishes_discovery_once_then_state_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sent: list[list[mqtt.Message]] = []

    async def fake_publish(msgs: list[mqtt.Message], conf: object = None) -> bool:
        sent.append(msgs)
        return True

    real = httpx.AsyncClient
    monkeypatch.setattr(mqtt, "publish", fake_publish)
    monkeypatch.setenv("WA_MQTT_HOST", "broker.lan")
    from app.config import get_settings

    get_settings.cache_clear()

    def handler(r: httpx.Request) -> httpx.Response:
        if r.url.path == "/v1/status":
            return httpx.Response(200, json={"corridors": [], "events_live": []})
        return httpx.Response(503)

    monkeypatch.setattr(
        ha_publish.httpx,
        "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(handler), base_url="http://api"),
    )
    notes: dict[str, str] = {}

    class FakeRedis:
        async def set(self, key: str, value: str, ex: int) -> None:
            notes[key] = value

    ctx: dict[str, Any] = {"redis": FakeRedis()}
    try:
        assert await ha_publish.ha_sync(ctx) > 0
        assert await ha_publish.ha_sync(ctx) > 0
    finally:
        get_settings.cache_clear()
    first, second = sent
    last = json.loads(notes[ha_publish.HA_LAST_KEY])  # what the status page shows
    assert last["ok"] is True and last["sensors"] > 0 and last["error"] == ""
    assert any(t.endswith("/config") for t, _, _ in first)
    assert not any(t.endswith("/config") for t, _, _ in second)
    assert all(r for _, _, r in first + second)


@pytest.mark.asyncio
async def test_no_broker_means_home_assistant_is_simply_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Home Assistant is optional: with no WA_MQTT_HOST nothing is attempted and nothing is logged as failing."""
    monkeypatch.delenv("WA_MQTT_HOST", raising=False)
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        assert get_settings().mqtt_active is False
        assert await ha_publish.ha_sync({}) == 0
        assert await mqtt.publish([("t", "p", True)]) is False and "no broker" in mqtt.last_error
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_ha_sync_off_when_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WA_HA_PUBLISH", "false")
    from app.config import get_settings

    get_settings.cache_clear()
    try:
        assert await ha_publish.ha_sync({}) == 0
    finally:
        get_settings.cache_clear()


def test_roads_device_publishes_event_tiles() -> None:
    ev = [{"id": "a", "kind": "closure", "lat": 51.5, "lon": -0.1, "pts": [[51.5, -0.1]]},
          {"id": "b", "kind": "speed", "lat": 51.51, "lon": -0.11, "pts": [[51.51, -0.11]]},
          {"id": "c", "kind": "closure", "lat": 55.9, "lon": -3.2, "pts": [[55.9, -3.2]]}]  # fmt: skip
    d = ha_publish.roads_device({"corridors": [], "events_live": [{"n": 3}]}, ev)
    tiles = [s for s in d.sensors if s.key.startswith("tile_")]
    assert sorted(t.state for t in tiles) == [1, 2]
    assert all("-" not in t.key for t in tiles)
    assert {e["id"] for t in tiles for e in t.attributes["events"]} == {"a", "b", "c"}
    assert [s.key for s in d.sensors if not s.key.startswith("tile_")] == ["live_events"]


def test_image_entity_discovery_and_base64_state() -> None:
    dev = Device("pollen", "Pollen", [], [ha.Image("map", "Pollen map", b"<svg/>")])
    ((topic, payload, retain),) = ha.image_discovery("wa", "homeassistant", dev)
    cfg = json.loads(payload)
    assert topic == "homeassistant/image/wa_pollen_map/config" and retain
    assert cfg["image_topic"] == "wa/pollen/map" and cfg["image_encoding"] == "b64"
    assert (
        cfg["default_entity_id"] == "image.wa_pollen_map" and cfg["content_type"] == "image/svg+xml"
    )
    assert ha.image_states("wa", dev) == [("wa/pollen/map", "PHN2Zy8+", True)]  # base64 of "<svg/>"


def test_a_picture_is_sent_once_until_it_changes() -> None:
    sent: dict[str, str] = {}
    pts = [{"lat": 52.0, "lon": -1.0, "allergy_risk_label": ["low"], "dates": ["d"], "allergy_risk": [2],
            "allergens": []}]  # fmt: skip

    def run(points: list[dict[str, Any]]) -> list[mqtt.Message]:
        return ha_publish.messages(
            [ha_publish.pollen_device(points)],
            with_discovery=False,
            expire_after=900,
            sent_images=sent,
        )

    def images(msgs: list[mqtt.Message]) -> list[mqtt.Message]:
        return [m for m in msgs if m[0].endswith("/map")]

    assert len(images(run(pts))) == 1
    assert images(run(pts)) == []  # unchanged: not re-sent
    assert (
        len(images(run([{**pts[0], "allergy_risk_label": ["high"]}]))) == 1
    )  # changed: sent again
    assert any(
        m[0].startswith("world_assistant/pollen/tile_") for m in run(pts)
    )  # the tile sensors still go every time


def test_pollen_points_keep_their_position_off_the_map() -> None:
    pt = {"lat": 52.25, "lon": -1.75, "dates": ["2026-10-21", "2026-10-22"], "allergy_risk": [4, 5],
          "allergy_risk_label": ["moderate", "high"], "changed_at": None,
          "allergens": [{"name": "Birch", "levels": [1, 2], "labels": ["low", "moderate"]},
                        {"name": "Grasses", "levels": [3, 3], "labels": ["high", "high"]}]}  # fmt: skip
    d = ha_publish.pollen_device([pt])
    s = next(x for x in d.sensors if x.key == "point_52p25_m1p75")
    assert s.state == 4 and s.attributes["lat"] == 52.25 and s.attributes["lon"] == -1.75
    assert "latitude" not in s.attributes  # with one, Home Assistant's Map page shows every point
    assert s.attributes["Grasses"] == "high, high" and s.attributes["Birch"] == "low, moderate"
    assert list(s.attributes).index("Grasses") < list(s.attributes).index("Birch")  # worst first


def test_an_oversized_tile_is_split_so_attributes_stay_under_the_recorder_limit() -> None:
    import json

    events = [
        {
            "id": str(i),
            "kind": "roadworks",
            "detail": "x" * 400,
            "roads": ["M6"],
            "lat": 54.6,
            "lon": -3.2,
            "pts": [[54.6, -3.2]] * 6,
        }
        for i in range(80)
    ]
    d = ha_publish.roads_device({"corridors": []}, events)
    tiles = [s for s in d.sensors if s.key.startswith("tile_")]
    assert len(tiles) > 1 and "_p" not in tiles[0].key and tiles[1].key.endswith("_p2")
    assert sum(t.state for t in tiles) == 80
    assert all(len(json.dumps(t.attributes)) < 16384 for t in tiles)
    stations = [
        {
            "lat": 51.5,
            "lon": -0.1,
            "pence": 140 + i % 9,
            "name": "S" * 40,
            "brand": "B" * 20,
            "postcode": "SW1A 1AA",
        }
        for i in range(400)
    ]
    fuel = [
        s
        for s in ha_publish.fuel_device({"e10": stations}).sensors
        if s.key.startswith("tile_e10_")
    ]
    assert len(fuel) > 1 and sum(s.state for s in fuel) == 400
    assert all(len(json.dumps(s.attributes)) < 16384 for s in fuel)


def test_old_prices_are_listed_with_their_age_but_do_not_move_the_national_median() -> None:
    old = {**_st("old", 51.51, -0.12, 100.0), "age_h": 200.0}
    new = {**_st("new", 51.52, -0.11, 150.0), "age_h": 3.0}
    d = ha_publish.fuel_device({"E10": [old, new]})
    nat = next(s for s in d.sensors if s.key == "national_e10")
    assert nat.state == 150.0 and nat.attributes["stations"] == 1 and nat.attributes["listed"] == 2
    tile = next(s for s in d.sensors if s.key.startswith("tile_e10_"))
    assert [r["age_h"] for r in tile.attributes["stations"]] == [200.0, 3.0]
    assert all(
        set(r) == set(ha_publish.STATION_KEYS) for r in tile.attributes["stations"]
    )  # no ids or flags


def test_bus_tracker_publishes_the_days_answer_even_outside_the_polling_window() -> None:
    target = {"day": "2026-10-21", "earliest": "07:00", "deadline": "09:00", "tracking_now": False,
              "scheduled": ["07:10", "07:40", "08:10"], "pending": ["08:10"],
              "hits": [{"slot": "07:10", "arrive_at": "2026-10-21T06:20:00+00:00"},
                       {"slot": "07:40", "arrive_at": "2026-10-21T06:52:00+00:00"}],
              "last_bus": {"slot": "07:40", "arrive_at": "2026-10-21T06:52:00+00:00"},
              "summary": "The last bus got there at 07:52."}  # fmt: skip
    d = ha_publish.bus_device("main", [{"key": "home", "label": "Home stop"}], target, None)
    by = {s.key: s for s in d.sensors}
    assert (
        d.id == "bus_main" and ha.unique_id(d.id, "last_bus") == "wa_bus_main_last_bus"
    )  # same ids as before
    assert (
        by["last_bus"].state == "07:52"
        and by["hits_today"].state == 2
        and by["pending_slots"].state == 1
    )
    assert by["summary"].state.startswith("The last bus") and by["active_buses"].state == 0
    assert by["next_home"].state is None  # nothing live outside the window


def test_bus_tracker_without_a_target_still_shows_live_buses() -> None:
    live = {"active": [{"vehicle": "X1"}], "next": {"home": [{"minutes": 4}, {"minutes": 11}]}}
    d = ha_publish.bus_device("main", [{"key": "home", "label": "Home stop"}], None, live)
    by = {s.key: s for s in d.sensors}
    assert "last_bus" not in by and by["active_buses"].state == 1 and by["next_home"].state == 4


def test_bus_chance_follows_the_bus_that_is_actually_next_and_goes_quiet_after_the_cutoff() -> None:
    slots = [{"slot": "07:23", "chance": 90, "days": 10, "basis": "this departure"},
             {"slot": "07:46", "chance": 50, "days": 10, "basis": "this departure"}]  # fmt: skip
    target = {"day": "2026-10-21", "deadline": "08:10", "board": "board", "hits": [], "pending": ["07:23", "07:46"],
              "scheduled": ["07:23", "07:46"], "summary": "No bus yet.",
              "outlook": {"relevant": True, "slots": slots, "days_recorded": 10}}  # fmt: skip
    live = {
        "active": [],
        "next": {"board": [{"minutes": 20, "expected": "2026-10-21T06:45:00Z"}]},
    }  # 07:45 local
    d = ha_publish.bus_device("main", [{"key": "board", "label": "Worcester Park"}], target, live)
    by = {s.key: s for s in d.sensors}
    assert (
        by["chance"].state == 50 and by["chance"].attributes["bus"] == "07:46"
    )  # the 07:46, not the earlier one
    assert by["next_board"].state == 20
    quiet = {**target, "outlook": {"relevant": False, "reason": "after 08:00", "slots": []}}
    by = {s.key: s for s in ha_publish.bus_device("main", [], quiet, None).sensors}
    assert by["chance"].state is None and by["chance"].attributes["reason"] == "after 08:00"


def test_bus_record_sensor_carries_the_success_rate_and_recent_days() -> None:
    log = {"success": 8, "failure": 2, "success_rate": 80, "window_days": 30,
           "days": [{"date": "2026-10-21", "buses": [{"slot": "07:11", "result": "success", "arrived": "07:25"},
                                                    {"slot": "07:46", "result": "failure"}]}]}  # fmt: skip
    d = ha_publish.bus_device("main", [], None, None, log)
    rec = next(s for s in d.sensors if s.key == "record")
    assert rec.state == 80 and rec.attributes["failure"] == 2
    assert rec.attributes["recent_days"][0]["buses"] == ["07:11 success (07:25)", "07:46 failure"]


def test_bus_ended_early_sensor_lists_today_with_place_and_time() -> None:
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from app.config import get_settings

    today = datetime.now(ZoneInfo(get_settings().local_tz)).date().isoformat()
    bus = {"time": "07:41", "kind": "turned back", "stop": "Malden Road", "stops_before_end": 4,
           "resumed_at_stop": "Worcester Park", "resumed_at_time": "07:55"}  # fmt: skip
    ended = {"days": [{"date": today, "count": 1, "in_target_window": 1, "buses": [bus]},
                      {"date": "2026-01-01", "count": 0, "buses": []}]}  # fmt: skip
    by = {s.key: s for s in ha_publish.bus_device("main", [], None, None, None, ended).sensors}
    sensor = by["ended_early"]
    assert sensor.state == 1
    assert sensor.attributes["today"] == [
        "07:41 turned back at Malden Road (4 stops short), next seen at Worcester Park 07:55"
    ]
    assert ha_publish.bus_device("main", [], None, None, None, {"days": []}).sensors[0].state == 0


@pytest.mark.asyncio
async def test_collecting_a_bus_tracker_end_to_end_survives_a_failing_log() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if path == "/v1/bus/trackers":
            return httpx.Response(200, json=[{"id": "main", "enabled": True}])
        if path == "/v1/bus/trackers/main":
            return httpx.Response(
                200,
                json={
                    "config": {
                        "stops": [{"key": "board", "label": "Worcester Park"}],
                        "target": {"board": "board"},
                    }
                },
            )
        if path.endswith("/target"):
            return httpx.Response(
                200,
                json={
                    "day": "2026-10-21",
                    "deadline": "08:10",
                    "board": "board",
                    "hits": [],
                    "pending": [],
                    "scheduled": [],
                    "summary": "x",
                    "outlook": {"relevant": False, "reason": "weekend", "slots": []},
                },
            )
        if path.endswith("/live"):
            return httpx.Response(
                200, json={"active": [], "next": {"board": [{"minutes": 5, "towards": "Kingston"}]}}
            )
        if path.endswith("/log"):
            return httpx.Response(500)
        if path.endswith("/terminations"):
            return httpx.Response(200, json={"days": []})
        return httpx.Response(404)

    async with httpx.AsyncClient(
        base_url="http://api", transport=httpx.MockTransport(handler)
    ) as c:
        devices = await ha_publish.collect(c)
    bus = next(d for d in devices if d.id == "bus_main")
    keys = {s.key for s in bus.sensors}
    assert {
        "chance",
        "ended_early",
        "next_board",
        "active_buses",
    } <= keys  # the log failing only drops the record
    assert "record" not in keys


def test_tls_to_the_broker_is_verified() -> None:
    import ssl

    from app.mqtt_config import tls_context

    assert tls_context(False) is None
    ctx = tls_context(True)
    assert ctx is not None and ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname
    assert ctx.minimum_version == ssl.TLSVersion.TLSv1_2
