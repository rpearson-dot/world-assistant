"""Putting World Assistant's devices in the closest-named Home Assistant room."""

from app import ha_areas

AREAS = [{"area_id": "mb", "name": "Master Bedroom"}, {"area_id": "sb", "name": "Sam's Bedroom"},
         {"area_id": "lb", "name": "Lottie's Bedroom"}, {"area_id": "tb", "name": "Little Bedroom"},
         {"area_id": "lr", "name": "Living Room"}, {"area_id": "k", "name": "Kitchen"}]  # fmt: skip


def test_misspelling_and_apostrophes_still_match():
    assert ha_areas.closest_area("Master Bedrom", AREAS)[0]["area_id"] == "mb"
    assert ha_areas.closest_area("Sams Bedroom", AREAS)[0]["area_id"] == "sb"
    assert ha_areas.closest_area("Lotties Bedroom", AREAS)[0]["area_id"] == "lb"
    assert ha_areas.closest_area("Little Bedroom", AREAS)[0]["area_id"] == "tb"
    assert ha_areas.closest_area("Living Room", AREAS)[0]["area_id"] == "lr"


def test_weak_or_tied_matches_are_left():
    assert ha_areas.closest_area("Garage", AREAS)[0] is None
    tied = [{"area_id": "a", "name": "Bedroom 1"}, {"area_id": "b", "name": "Bedroom 2"}]
    area, _, why = ha_areas.closest_area("Bedroom", tied)
    assert area is None and "equally" in why


def test_plan_never_moves_a_device_that_has_a_room():
    devices = [{"id": "d1", "identifiers": [["mqtt", "world_assistant_aircon_1"]], "area_id": None},
               {"id": "d2", "identifiers": [["mqtt", "world_assistant_aircon_2"]], "area_id": "k"}]  # fmt: skip
    wanted = [{"identifier": "world_assistant_aircon_1", "name": "Master Bedrom"},
              {"identifier": "world_assistant_aircon_2", "name": "Sams Bedroom"},
              {"identifier": "world_assistant_aircon_3", "name": "Little Bedroom"}]  # fmt: skip
    out = ha_areas.plan(wanted, AREAS, devices)
    assert out[0]["status"] == "set" and out[0]["area_id"] == "mb" and out[0]["device_id"] == "d1"
    assert out[1]["status"] == "has area"
    assert out[2]["status"] == "not in Home Assistant yet"
