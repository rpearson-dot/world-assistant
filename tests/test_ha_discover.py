"""Find my setup: names from Home Assistant's registry, and the checks, against a registry shaped like a real one."""

from __future__ import annotations

import json
from typing import Any

import pytest

from app import ha_names as N
from app.ha_discover import inventory, names_from


def _store(key: str, data: dict[str, Any]) -> str:
    return json.dumps({"version": 1, "minor_version": 1, "key": key, "data": data})


def _e(entity_id: str, platform: str, unique_id: str = "", **kw: Any) -> dict[str, Any]:
    return {
        "entity_id": entity_id,
        "platform": platform,
        "unique_id": unique_id or entity_id,
        "disabled_by": None,
        **kw,
    }


ENTITIES = [
    _e("sensor.garage_deye_battery_soc", "sunsynk"), _e("number.garage_deye_time_slot_1_capacity", "sunsynk"),
    _e("switch.wallbox_charge_control", "ocpp"), _e("sensor.wallbox_status_connector", "ocpp"),
    _e("device_tracker.ab12cde_location", "ovms"), _e("sensor.ab12cde_12v_battery_voltage", "ovms"),
    _e("sensor.energy_production_today_2", "forecast_solar", "01J_energy_production_today"),
    _e("sensor.energy_production_tomorrow_2", "forecast_solar", "01J_energy_production_tomorrow"),
    _e("sensor.energy_production_today_remaining_2", "forecast_solar", "01J_energy_production_today_remaining"),
    _e("sensor.power_production_now_2", "forecast_solar", "01J_power_production_now"),
    _e("sensor.wa_energy_rate", "mqtt", "wa_energy_rate"),
    _e("sensor.wa_energy_charge_schedule_2", "mqtt", "wa_energy_charge_schedule"),  # renamed after a clash
    _e("sensor.old_thing", "mqtt", "x", disabled_by="user"),
]  # fmt: skip
ENTRIES = [
    {
        "domain": "mqtt",
        "title": "Mosquitto",
        "data": {"broker": "10.0.2.49", "port": 1883, "password": "SECRET"},
    },
    {"domain": "ovms", "title": "OVMS", "data": {"vehicle_id": "AB12CDE", "password": "SECRET"}},
    {"domain": "ocpp", "title": "OCPP", "data": {}},
    {"domain": "forecast_solar", "title": "Roof", "data": {"api_key": "SECRET"}},
]
RAW = {
    ".HA_VERSION": "2026.10.2\n",
    "core.config": _store("core.config", {"latitude": 51.38, "longitude": -0.24, "location_name": "Home",
                                          "time_zone": "Europe/London", "country": "GB", "currency": "GBP"}),
    "core.config_entries": _store("core.config_entries", {"entries": ENTRIES}),
    "core.entity_registry": _store("core.entity_registry", {"entities": ENTITIES}),
    "core.device_registry": _store("core.device_registry", {"devices": [{"id": "d1", "manufacturer": "Sync EV"}]}),
    "zone": _store("zone", {"items": [{"name": "Work", "latitude": 51.5, "longitude": -0.1, "radius": 100}]}),
    "person": _store("person", {"items": [{"name": "Rob"}, {"name": "Suzie"}]}),
    "lovelace_dashboards": _store("lovelace_dashboards", {"items": [{"title": "Home charging", "mode": "storage"}]}),
}  # fmt: skip


def test_names_render_into_the_files() -> None:
    body = ("sensor.office_inverter_battery_soc switch.charger_charge_control sensor.charger_status_connector "
            "sensor.nissan_leaf_hv66bzd_battery_level device_tracker.hv66bzd_location sensor.energy_production_today "
            "sensor.energy_production_today_remaining # a charger named \"charger\"")  # fmt: skip
    assert set(N.uses(body)) == {
        "inverter",
        "ocpp_charger",
        "ovms_vehicle",
        "solar_today",
        "solar_remaining",
    }
    out = N.render(body, {"inverter": "garage_deye", "ocpp_charger": "wallbox", "ovms_vehicle": "ab12cde",
                          "solar_today": "sensor.energy_production_today_2",
                          "solar_remaining": "sensor.energy_production_today_remaining_2"})  # fmt: skip
    assert out == ("sensor.garage_deye_battery_soc switch.wallbox_charge_control sensor.wallbox_status_connector "
                   "sensor.nissan_leaf_ab12cde_battery_level device_tracker.ab12cde_location sensor.energy_production_today_2 "
                   "sensor.energy_production_today_remaining_2 # a charger named \"charger\"")  # fmt: skip
    assert N.render(body, {}) == body


def test_names_are_checked() -> None:
    assert N.clean("inverter", "sensor.garage_deye_battery_soc") == "garage_deye"
    assert N.clean("ocpp_charger", "switch.wallbox_charge_control") == "wallbox"
    assert (
        N.clean("solar_today", "Sensor.Energy_Production_Today_2")
        == "sensor.energy_production_today_2"
    )
    for key, bad in (
        ("inverter", "Garage Inverter"),
        ("solar_today", "energy_production_today"),
        ("nope", "x"),
    ):
        with pytest.raises(ValueError):
            N.clean(key, bad)


def test_names_are_found_in_the_registry() -> None:
    found = names_from(ENTITIES, ENTRIES, dict(N.DEFAULTS))
    assert found["inverter"]["found"] == "garage_deye"
    assert found["ocpp_charger"]["found"] == "wallbox"
    assert found["ovms_vehicle"]["found"] == "ab12cde"
    assert found["solar_today"]["found"] == "sensor.energy_production_today_2"
    assert found["solar_now"]["found"] == "sensor.power_production_now_2"
    # the one in use wins when there are several
    two = [
        *ENTITIES,
        _e("sensor.office_inverter_battery_soc", "x"),
        _e("number.office_inverter_time_slot_1_capacity", "x"),
    ]
    assert names_from(two, ENTRIES, dict(N.DEFAULTS))["inverter"] == {
        "found": "office_inverter",
        "candidates": ["garage_deye", "office_inverter"],
        "current": "office_inverter",
    }


def test_inventory_checks_everything_shared() -> None:
    wanted = {"packages/wa_energy_plan.yaml": "sensor.wa_energy_charge_schedule sensor.wa_energy_rate",
              "dashboards/fuel.yaml": "views: []", "dashboards/home-charging.yaml": "new"}  # fmt: skip
    installed = {"packages/wa_energy_plan.yaml": "sensor.wa_energy_charge_schedule sensor.wa_energy_rate",
                 "dashboards/fuel.yaml": None, "dashboards/home-charging.yaml": "old"}  # fmt: skip
    inv = inventory(
        RAW,
        dict(N.DEFAULTS),
        installed,
        wanted,
        {"host": "10.0.2.49", "port": 1883},
        (51.38, -0.24),
    )
    by = {c["what"]: c for c in inv["checks"]}
    assert by["Home Assistant version"]["level"] == "ok" and inv["version"] == "2026.10.2"
    assert by["MQTT broker"]["level"] == "ok" and inv["mqtt"] == {"host": "10.0.2.49", "port": 1883}
    assert (
        "sensor.wa_energy_charge_schedule_2 (expected sensor.wa_energy_charge_schedule)"
        in by["Renamed sensors"]["detail"]
    )
    assert by["Sensors your files need"]["detail"].endswith("sensor.wa_energy_charge_schedule")
    assert by["Home"]["level"] == "ok" and inv["home"]["time_zone"] == "Europe/London"
    assert by["Inverter"]["level"] == "change" and "found garage_deye" in by["Inverter"]["detail"]
    assert {f["path"]: f["state"] for f in inv["files"]} == {
        "dashboards/fuel.yaml": "not installed", "dashboards/home-charging.yaml": "different",
        "packages/wa_energy_plan.yaml": "current"}  # fmt: skip
    assert by["Files to copy again"]["detail"] == "dashboards/home-charging.yaml"
    assert inv["persons"] == ["Rob", "Suzie"] and inv["zones"][0]["name"] == "Work"
    assert (
        inv["ui_dashboards"] == ["Home charging"] and inv["entities"] == 12
    )  # the disabled one left out
    assert "SECRET" not in json.dumps(inv)  # no password or key from any integration is kept


def test_inventory_says_what_is_wrong() -> None:
    other = dict(RAW, **{".HA_VERSION": "2024.3.1"})
    inv = inventory(
        other, dict(N.DEFAULTS), {}, {}, {"host": "mqtt.example.com", "port": 8883}, (52.48, -1.9)
    )
    by = {c["what"]: c for c in inv["checks"]}
    assert by["Home Assistant version"]["level"] == "problem"
    assert by["MQTT broker"]["level"] == "check" and "10.0.2.49:1883" in by["MQTT broker"]["detail"]
    assert (
        by["Home"]["level"] == "check" and "km from World Assistant's home" in by["Home"]["detail"]
    )
    bare = inventory({}, dict(N.DEFAULTS), {}, {}, {}, None)
    kinds = {c["what"]: c["level"] for c in bare["checks"]}
    assert (
        kinds["Registry"] == "problem"
        and kinds["MQTT"] == "problem"
        and kinds["World Assistant sensors"] == "problem"
    )
    assert bare["names"]["ocpp_charger"] == {"found": None, "candidates": [], "current": "charger"}


# --- zones and places, live checks, dashboards pasted in the editor ------------------------------------------------


def test_zones_and_places_are_matched_both_ways() -> None:
    import yaml

    from app.ha_discover import match_zones, zones_package

    zones = [{"name": "Work", "latitude": 51.5000, "longitude": -0.1000, "radius": 100},
             {"name": "Gym", "latitude": 51.4000, "longitude": -0.3000, "radius": 50}]  # fmt: skip
    places = [{"id": "office", "name": "Office", "kind": "work", "lat": 51.5005, "lon": -0.1003},  # ~60 m from Work
              {"id": "home", "name": "Home", "kind": "home", "lat": 51.38, "lon": -0.24},  # Home Assistant's home
              {"id": "mum", "name": "Mum's", "kind": "other", "lat": 52.48, "lon": -1.9}]  # fmt: skip
    rows, rest = match_zones(zones, places, {"lat": 51.38, "lon": -0.24})
    assert [(z["name"], z["place"]) for z in rows] == [("Work", "office"), ("Gym", None)]
    assert [p["id"] for p in rest] == ["mum"]
    pkg = yaml.safe_load(zones_package(rest))
    assert pkg == {
        "zone": [
            {
                "name": "Mum's",
                "latitude": 52.48,
                "longitude": -1.9,
                "radius": 150,
                "icon": "mdi:map-marker",
            }
        ]
    }
    inv = inventory(RAW, dict(N.DEFAULTS), {}, {}, {}, None, places)
    assert inv["places_not_zones"][0]["id"] == "mum" and any(
        c["what"] == "Places" for c in inv["checks"]
    )


def test_live_checks_with_a_token() -> None:
    states = [{"entity_id": "sensor.office_inverter_battery_soc", "state": "53"},
              {"entity_id": "sensor.charger_status_connector", "state": "unavailable"},
              {"entity_id": "sensor.energy_production_today", "state": "3.3"},
              {"entity_id": "sensor.wa_energy_rate", "state": "14.27", "last_updated": "2026-10-25T08:30:00+00:00"},
              {"entity_id": "sensor.wa_power_power_cut_home", "state": "unavailable"}]  # fmt: skip
    inv = inventory(RAW, dict(N.DEFAULTS), {}, {}, {}, None, [], {"states": states})
    by = {c["what"]: c for c in inv["checks"]}
    assert by["Home Assistant API"]["level"] == "ok" and inv["live"] is True
    assert by["Entities not reporting"]["detail"] == "sensor.charger_status_connector (unavailable)"
    assert "sensor.office_inverter_battery_soc (53)" in by["Entities reporting"]["detail"]
    assert "sensor.wa_power_power_cut_home" in by["World Assistant sensors unavailable"]["detail"]
    bad = inventory(
        RAW,
        dict(N.DEFAULTS),
        {},
        {},
        {},
        None,
        [],
        {"error": "Home Assistant refused the token (401)"},
    )
    assert {c["what"]: c["level"] for c in bad["checks"]}["Home Assistant API"] == "problem"


async def test_the_api_is_asked_for_states() -> None:
    import httpx

    from app.ha_discover import live_states

    def answer(req: httpx.Request) -> httpx.Response:
        if req.headers.get("Authorization") != "Bearer good":
            return httpx.Response(401)
        return httpx.Response(200, json=[{"entity_id": "sun.sun", "state": "above_horizon"}])

    t = httpx.MockTransport(answer)
    assert (await live_states("http://ha:8123", "good", t))["states"][0]["entity_id"] == "sun.sun"
    assert "refused the token" in (await live_states("http://ha:8123", "bad", t))["error"]


def test_dashboards_pasted_in_the_editor_are_compared() -> None:
    from app.ha_discover import editor_dashboards, pasted_state

    shipped = "# notes are dropped by the editor\ntitle: Home charging\nviews:\n  - title: Home charging\n    path: x\n"
    raw = dict(RAW, **{
        "lovelace_dashboards": _store("lovelace_dashboards", {"items": [
            {"id": "dashboard_home", "title": "Home charging", "mode": "storage", "url_path": "dashboard-home"},
            {"id": "dashboard_other", "title": "Other", "mode": "storage"}]}),
        "lovelace.dashboard_home": _store("lovelace.dashboard_home", {"config": {
            "title": "Home charging", "views": [{"title": "Home charging", "path": "x"}]}}),
    })  # fmt: skip
    editor = editor_dashboards(_data_items(raw), raw)
    assert pasted_state(shipped, editor) == "pasted, current"
    assert pasted_state(shipped.replace("path: x", "path: y"), editor) == "pasted, different"
    assert pasted_state("title: Fuel\nviews: []\n", editor) is None
    inv = inventory(raw, dict(N.DEFAULTS), {"dashboards/home-charging.yaml": None},
                    {"dashboards/home-charging.yaml": shipped.replace("path: x", "path: y")}, {}, None)  # fmt: skip
    assert inv["files"] == [
        {
            "path": "dashboards/home-charging.yaml",
            "state": "pasted, different",
            "pasted": "pasted, different",
        }
    ]
    assert {c["what"]: c["detail"] for c in inv["checks"]}[
        "Files to copy again"
    ] == "dashboards/home-charging.yaml"


def _data_items(raw: dict[str, Any]) -> list[dict[str, Any]]:
    return json.loads(raw["lovelace_dashboards"])["data"]["items"]


def test_only_real_problems_are_problems() -> None:
    """From a real run: hyphenated ids, older names nothing uses, a name prefix, area tiles, a failing REST sensor."""
    ents = ENTITIES + [
        _e("sensor.wa_bus_lotties_bus_journeys_chance", "mqtt", "wa_bus_lotties-bus-journeys_chance"),  # hyphens
        _e("sensor.bus_tracker_213_last_bus_to_target", "mqtt", "wa_bus_213_last_bus"),  # an older name...
        _e("sensor.fuel_prices_petrol_e10_tile_110_7", "mqtt", "wa_fuel_tile_e10_110_m7"),  # ...nothing uses
        _e("sensor.wa_events_home_upcoming", "rest", "wa_events_home_upcoming"),
        _e("sensor.wa_fuel_tile_e10_99_m11", "mqtt", "wa_fuel_tile_e10_99_m11"),
    ]  # fmt: skip
    raw = dict(RAW, **{"core.entity_registry": _store("core.entity_registry", {"entities": ents})})
    installed = {"packages/wa_energy_plan.yaml": "sensor.wa_energy_charge_schedule sensor.wa_energy_rate",
                 "dashboards/pollen.yaml": "states.sensor | selectattr('entity_id', 'search', 'sensor.wa_pollen_tile_')",
                 "dashboards/trains-buses.yaml": "entity: sensor.wa_energy_rate"}  # fmt: skip
    live = {"states": [{"entity_id": "sensor.wa_events_home_upcoming", "state": "unavailable"},
                       {"entity_id": "sensor.wa_fuel_tile_e10_99_m11", "state": "unavailable"},
                       {"entity_id": "sensor.wa_energy_rate", "state": "14.27", "last_updated": "2026-10-25T09:00:00"}]}  # fmt: skip
    inv = inventory(raw, dict(N.DEFAULTS), installed, {}, {}, None, [], live)
    by = {c["what"]: c for c in inv["checks"]}
    assert by["Renamed sensors"]["detail"].endswith(
        "sensor.wa_energy_charge_schedule_2 (expected sensor.wa_energy_charge_schedule)"
    )
    assert (
        "lotties" not in by["Renamed sensors"]["detail"]
        and "bus_tracker" not in by["Renamed sensors"]["detail"]
    )
    assert by["Older sensor names"]["level"] == "info" and by["Older sensor names"][
        "detail"
    ].startswith("2 World")
    assert (
        "Sensors your files need" not in by
        or "wa_pollen_tile_" not in by["Sensors your files need"]["detail"]
    )
    assert by["Package sensors failing"]["detail"].startswith(
        "sensor.wa_events_home_upcoming: these ask World Assistant"
    )
    assert by["Area tiles"]["level"] == "info" and "World Assistant sensors unavailable" not in by


def test_secrets_are_checked_without_keeping_them() -> None:
    from app.ha_setup import SECRET_PATHS

    pkg = {
        "packages/world_assistant_events.yaml": "resource: !secret wa_events_url\nauth: !secret wa_authorization"
    }
    good = 'wa_events_url: "http://10.0.2.49:8010/v1/events/near"\nwa_authorization: "Bearer tok123"\nother: x\n'
    inv = inventory(
        dict(RAW, **{"secrets.yaml": good}),
        dict(N.DEFAULTS),
        pkg,
        {},
        {},
        None,
        [],
        None,
        "tok123",
        SECRET_PATHS,
    )
    assert {c["what"]: c for c in inv["checks"]}["secrets.yaml"][
        "detail"
    ] == "2 lines in place, pointing at 10.0.2.49:8010"
    old = good.replace("tok123", "OLDTOKEN")
    inv = inventory(
        dict(RAW, **{"secrets.yaml": old}),
        dict(N.DEFAULTS),
        pkg,
        {},
        {},
        None,
        [],
        None,
        "tok123",
        SECRET_PATHS,
    )
    details = [c["detail"] for c in inv["checks"] if c["what"] == "secrets.yaml"]
    assert any("not World Assistant's current API token" in d for d in details)
    assert "OLDTOKEN" not in json.dumps(inv) and "tok123" not in json.dumps(inv)
    inv = inventory(dict(RAW, **{"secrets.yaml": "wa_events_url: http://x/v1/wrong\n"}), dict(N.DEFAULTS), pkg, {}, {}, None,
                    [], None, "tok123", SECRET_PATHS)  # fmt: skip
    details = " ".join(c["detail"] for c in inv["checks"] if c["what"] == "secrets.yaml")
    assert (
        "missing wa_authorization" in details
        and "wa_events_url do not end in World Assistant's path" in details
    )


def test_pasted_dashboards_are_checked_for_missing_sensors() -> None:
    raw = dict(RAW, **{
        "lovelace_dashboards": _store("lovelace_dashboards", {"items": [{"id": "dash_home", "title": "Home charging", "mode": "storage"}]}),
        "lovelace.dash_home": _store("lovelace.dash_home", {"config": {"title": "Home charging", "views": [{"cards": [
            {"type": "tile", "entity": "sensor.wa_power_power_cut_home"}, {"type": "tile", "entity": "sensor.wa_energy_rate"}]}]}}),
    })  # fmt: skip
    inv = inventory(raw, dict(N.DEFAULTS), {}, {}, {}, None)
    assert {c["what"]: c["detail"] for c in inv["checks"]}["Sensors your files need"].endswith(
        "sensor.wa_power_power_cut_home"
    )


def test_find_my_setup_says_whether_the_dashboards_update_by_themselves() -> None:
    rendered = {"dashboards/home-charging.yaml": "title: Home charging\nviews: []\n"}
    raw = dict(RAW, **{"configuration.yaml": "default_config:\n"})
    by = {c["what"]: c for c in inventory(raw, dict(N.DEFAULTS), {}, rendered, {}, None)["checks"]}
    assert by["Dashboards"]["level"] == "info" and "sidebar" in by["Dashboards"]["detail"]
    raw["configuration.yaml"] += (
        "lovelace:\n  dashboards:\n    wa-home-charging:\n      mode: yaml\n"
    )
    by = {c["what"]: c for c in inventory(raw, dict(N.DEFAULTS), {}, rendered, {}, None)["checks"]}
    assert by["Dashboards"]["level"] == "ok"


def test_the_address_comes_from_secrets_yaml() -> None:
    from app.ha_discover import secrets_base
    from app.ha_setup import SECRET_PATHS

    good = ('wa_events_url: "http://10.0.2.49:8010/v1/events/near"\nwa_authorization: "Bearer tok123"\n'
            "wa_pollen_url: http://10.0.2.49:8010" + SECRET_PATHS.get("wa_pollen_url", "/v1/pollen") + "\n")  # fmt: skip
    assert secrets_base(good, SECRET_PATHS) == "http://10.0.2.49:8010"
    proxied = 'wa_events_url: "https://ha.example.ts.net/wa/v1/events/near"\n'
    assert secrets_base(proxied, SECRET_PATHS) == "https://ha.example.ts.net/wa"
    assert secrets_base("wa_authorization: Bearer x\nother: http://y\n", SECRET_PATHS) is None
    assert secrets_base(None, SECRET_PATHS) is None
    inv = inventory(
        dict(RAW, **{"secrets.yaml": good}),
        dict(N.DEFAULTS),
        {},
        {},
        {},
        None,
        [],
        None,
        "tok123",
        SECRET_PATHS,
    )
    assert inv["base_url"] == "http://10.0.2.49:8010" and "tok123" not in json.dumps(inv)


def test_sensors_no_longer_provided() -> None:
    gone = [_e("sensor.wa_power_carbon_intensity", "mqtt", "wa_power_carbon_intensity"),
            _e("image.wa_pollen_map", "mqtt", "wa_pollen_map")]  # fmt: skip
    raw = dict(
        RAW,
        **{"core.entity_registry": _store("core.entity_registry", {"entities": ENTITIES + gone})},
    )
    states = [{"entity_id": "sensor.wa_power_carbon_intensity", "state": "unavailable"},
              {"entity_id": "sensor.wa_energy_rate", "state": "unavailable"}]  # fmt: skip
    provided = {"wa_energy_rate", "wa_energy_charge_schedule"}
    inv = inventory(
        raw, dict(N.DEFAULTS), {}, {}, {}, None, [], {"states": states}, provided=provided
    )
    left = inv["wa_sensors"]["leftover"]
    assert [x["entity_id"] for x in left] == [
        "image.wa_pollen_map",
        "sensor.wa_power_carbon_intensity",
    ]
    assert left[0]["domain"] == "image" and left[1]["unique_id"] == "wa_power_carbon_intensity"
    by = {c["what"]: c for c in inv["checks"]}
    assert (
        by["Sensors no longer provided"]["level"] == "change"
        and "Remove leftovers" in by["Sensors no longer provided"]["detail"]
    )
    # a leftover is not also reported as a sensor that should be live
    assert by["World Assistant sensors unavailable"]["detail"].endswith("sensor.wa_energy_rate")
    unknown = inventory(raw, dict(N.DEFAULTS), {}, {}, {}, None, [], None)
    assert unknown["wa_sensors"]["leftover"] == [] and "Sensors no longer provided" not in {
        c["what"] for c in unknown["checks"]
    }


class FakeRedis:
    def __init__(self) -> None:
        self.d: dict[str, str] = {}

    async def get(self, k: str) -> str | None:
        return self.d.get(k)

    async def set(self, k: str, v: str, **kw: Any) -> None:
        self.d[k] = v


async def test_what_was_published_is_remembered() -> None:
    from app.ha import Device, Image, Sensor
    from app.ha_publish import published_keys, save_published

    r = FakeRedis()
    assert await published_keys(r) is None and await published_keys(None) is None
    await save_published(r, [Device("energy", "Energy", [Sensor("rate", "Rate")]),
                             Device("pollen", "Pollen", [Sensor("home", "Home")], [Image("map", "Map", b"<svg/>")])])  # fmt: skip
    assert await published_keys(r) == {"energy": ["rate"], "pollen": ["home", "map"]}
    assert (await published_keys(r, marked=True))["pollen"] == ["home", "image:map"]
    # pollen missing this time (its source failed): it keeps what it had
    await save_published(
        r, [Device("energy", "Energy", [Sensor("rate", "Rate"), Sensor("new", "New")])]
    )
    assert await published_keys(r) == {"energy": ["rate", "new"], "pollen": ["home", "map"]}


async def test_leftovers_are_removed_but_never_current_ones(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    import app.ha_smb as smb
    import app.mqtt_config as mc
    from app import ha_discover as D
    from app import mqtt
    from app.ha_publish import HA_KEYS_KEY

    r = FakeRedis()
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=None, redis=r)))
    inv = {"wa_sensors": {"leftover": [
        {"entity_id": "sensor.wa_power_carbon_intensity", "unique_id": "wa_power_carbon_intensity", "domain": "sensor"},
        {"entity_id": "sensor.wa_energy_rate", "unique_id": "wa_energy_rate", "domain": "sensor"},  # provided again since
        {"entity_id": "sensor.other", "unique_id": "other_thing", "domain": "sensor"}]}}  # fmt: skip
    sent: list[Any] = []

    async def get(engine: Any, key: str) -> dict[str, Any]:
        return inv

    async def load(engine: Any) -> tuple[Any, str]:
        return object(), "db"

    async def publish(msgs: list[Any], conf: Any) -> bool:
        sent.extend(msgs)
        return True

    monkeypatch.setattr(smb, "_get", get)
    monkeypatch.setattr(mc, "load", load)
    monkeypatch.setattr(mqtt, "publish", publish)
    with pytest.raises(D.HTTPException) as e:
        await D.remove_leftovers(req)  # type: ignore[arg-type]
    assert e.value.status_code == 409
    r.d[HA_KEYS_KEY] = json.dumps({"energy": ["rate"]})
    out = await D.remove_leftovers(req)  # type: ignore[arg-type]
    assert out == {"removed": ["sensor.wa_power_carbon_intensity"]}
    assert [
        m[0].endswith("/sensor/wa_power_carbon_intensity/config") and m[1] == "" and m[2]
        for m in sent
    ] == [True]


def test_entities_a_module_publishes_itself_are_checked_against_the_registry() -> None:
    raw = dict(RAW) | {
        "core.entity_registry": _store(
            "core.entity_registry", {"entities": [*ENTITIES, _e("climate.wa_aircon_a", "mqtt")]}
        )
    }
    expected = [
        {
            "entity_id": f"climate.wa_aircon_{x}",
            "group": "Air conditioners",
            "note": "Last sent 10:57.",
        }
        for x in "ab"
    ]
    inv = inventory(
        raw, dict(N.DEFAULTS), {}, {}, {"host": "h", "port": 1883}, None, expected=expected
    )
    line = next(c for c in inv["checks"] if c["what"] == "Air conditioners")
    assert (
        line["level"] == "problem"
        and line.get("resend")
        and "climate.wa_aircon_b" in line["detail"]
        and "1 of 2" in line["detail"]
    )
    ok = inventory(
        raw, dict(N.DEFAULTS), {}, {}, {"host": "h", "port": 1883}, None, expected=expected[:1]
    )
    assert next(c for c in ok["checks"] if c["what"] == "Air conditioners")["level"] == "ok"


def test_expected_entity_matches_whatever_case_and_by_unique_id() -> None:
    """A thermostat whose device id has capitals: Home Assistant lowercases the entity id (or names it another way), so
    the check must not report it missing when it is there."""
    ent = _e("climate.wa_nest_avphwetcu", "mqtt")
    ent["unique_id"] = "wa_nest_AVPHwEtCU_climate"
    raw = dict(RAW) | {
        "core.entity_registry": _store("core.entity_registry", {"entities": [*ENTITIES, ent]})
    }
    base = {"group": "Thermostat", "note": ""}
    for x in (
        {"entity_id": "climate.wa_nest_AVPHwEtCU", **base},  # case differs
        {
            "entity_id": "climate.something_else",
            "unique_id": "wa_nest_AVPHwEtCU_climate",
            **base,
        },  # found by unique id
    ):
        inv = inventory(
            raw, dict(N.DEFAULTS), {}, {}, {"host": "h", "port": 1883}, None, expected=[x]
        )
        assert next(c for c in inv["checks"] if c["what"] == "Thermostat")["level"] == "ok"


async def test_bus_tracker_sensors_are_removed_from_home_assistant_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """Bus trackers are no longer published: the first run after updating deletes their entities, and they are not
    remembered as still provided."""
    import json
    from types import SimpleNamespace

    from app import ha_publish as hp
    from app.ha import Device, Sensor

    r = FakeRedis()
    r.d[hp.HA_KEYS_KEY] = json.dumps({"bus_main": ["last_bus", "chance"], "energy": ["rate"]})
    sent: list = []

    async def publish(msgs, conf):
        sent.extend(msgs)
        return True

    async def collect(c, held=None, skip=frozenset()):
        return [Device("energy", "Energy", [Sensor("rate", "Rate", 1)])]

    async def record(ctx, ok, n):
        return None

    monkeypatch.setattr(hp, "load", None)
    monkeypatch.setattr(hp, "from_env", lambda s: SimpleNamespace(active=True))
    monkeypatch.setattr(hp, "get_settings", lambda: SimpleNamespace(
        ha_publish=True, ha_api_url="http://api", api_token="t", ha_interval_min=5,
        mqtt_topic_prefix="world_assistant", mqtt_discovery_prefix="homeassistant"))
    monkeypatch.setattr(hp.mqtt, "publish", publish)
    monkeypatch.setattr(hp, "collect", collect)
    monkeypatch.setattr(hp, "record", record)
    monkeypatch.setattr(hp.registry, "provider", lambda name: None)
    await hp.ha_sync({"redis": r})
    removed = [t for t, p, _ in sent if p == "" and "bus_main" in t and t.endswith("/config")]
    assert len(removed) == 2  # both sensors' discovery entries deleted
    assert "bus_main" not in json.loads(r.d[hp.HA_KEYS_KEY])


async def test_fuel_is_sent_only_when_chosen_and_its_sensors_go_when_switched_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    from types import SimpleNamespace

    from app import ha_options
    from app import ha_publish as hp
    from app.ha import Device, Sensor

    r = FakeRedis()
    r.d[hp.HA_KEYS_KEY] = json.dumps({"fuel": ["national_e10", "tile_e10_1_2"], "energy": ["rate"]})
    sent: list = []
    asked: list = []

    async def publish(msgs, conf):
        sent.extend(msgs)
        return True

    async def collect(c, held=None, skip=frozenset()):
        asked.append(set(skip))
        return [Device("energy", "Energy", [Sensor("rate", "Rate", 1)])]

    async def nothing(*a, **k):
        return None

    async def mqtt_load(engine):
        return SimpleNamespace(active=True), "db"

    async def options(engine):
        return {"fuel": False}

    monkeypatch.setattr(hp, "load", mqtt_load)
    monkeypatch.setattr(hp, "get_settings", lambda: SimpleNamespace(
        ha_publish=True, ha_api_url="http://api", api_token="t", ha_interval_min=5,
        mqtt_topic_prefix="world_assistant", mqtt_discovery_prefix="homeassistant"))
    monkeypatch.setattr(hp.mqtt, "publish", publish)
    monkeypatch.setattr(hp, "collect", collect)
    monkeypatch.setattr(hp, "record", nothing)
    monkeypatch.setattr(hp.registry, "provider", lambda name: None)
    monkeypatch.setattr(ha_options, "load", options)
    await hp.ha_sync({"redis": r, "engine": object()})
    assert asked == [{"fuel"}]  # not asked for
    removed = [t for t, p, _ in sent if p == "" and "/fuel/" not in t and "fuel" in t and t.endswith("/config")]
    assert len(removed) == 2
    assert "fuel" not in json.loads(r.d[hp.HA_KEYS_KEY])


def test_the_publish_options_default_to_fuel_off() -> None:
    from app import ha_options

    assert ha_options.DEFAULTS == {"fuel": False}
    assert ha_options.off_domains({"fuel": False}) == {"fuel"} and ha_options.off_domains({"fuel": True}) == set()


@pytest.mark.skipif(not __import__("os").environ.get("WA_TEST_DATABASE_URL"), reason="needs WA_TEST_DATABASE_URL")
async def test_the_publish_options_are_saved_and_read_back() -> None:
    import os

    import sqlalchemy as sa
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import ha_options

    url = os.environ["WA_TEST_DATABASE_URL"]
    sync = sa.create_engine(url)
    with sync.begin() as conn:
        conn.execute(sa.text("CREATE TABLE IF NOT EXISTS app_setting (key text PRIMARY KEY, value jsonb, updated_at timestamptz)"))
        conn.execute(sa.text("DELETE FROM app_setting WHERE key = 'ha_publish_options'"))
    engine = create_async_engine(url)
    try:
        assert await ha_options.load(engine) == {"fuel": False}
        assert await ha_options.save(engine, {"fuel": True, "unknown": True}) == {"fuel": True}
        assert await ha_options.load(engine) == {"fuel": True}
    finally:
        async with engine.begin() as conn:
            await conn.execute(sa.text("DELETE FROM app_setting WHERE key = 'ha_publish_options'"))
        await engine.dispose()
        sync.dispose()
