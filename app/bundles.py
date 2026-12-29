"""The setup wizard's choices: a few bundles instead of a tick box for each module.

Every module that can be switched is in exactly one bundle (tests/test_bundles.py). A bundle is only a shortcut for
switching its modules on or off together; the choice is still kept per module, and the Modules page changes them one by one.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Bundle:
    id: str
    name: str
    about: str
    modules: tuple[str, ...]


BUNDLES: tuple[Bundle, ...] = (
    Bundle("around", "Around you", "Weather, floods, air, pollen, crime, schools and what is on near a place",
           ("here", "weather", "floods", "environment", "pollen", "crime", "food", "events", "bigevents", "schools",
            "codepoint", "boundary", "usrn")),
    Bundle("heating", "Heating and cooling", "Rooms, the thermostat, a heat pump, air conditioning",
           ("rooms", "nest", "ecodan", "airstage")),
    Bundle("energy", "Energy and solar", "Prices, your supplier, solar, a battery, and when to use power",
           ("octopus", "ukpn", "solar", "sunsynk", "energyflow", "planner", "tariffs")),
    Bundle("car", "Car and charging", "Your cars, their tax and MOT, fuel prices, a charger at home",
           ("vehicles", "vehiclechecks", "ovms", "ocpp", "fuel", "gridserve")),
    Bundle("travel", "Travel", "Roads, trains and buses, and what is wrong on your trips",
           ("nh", "tflroads", "conditions", "routing", "tfl", "tflstations", "nr", "bus", "bods", "tfwm", "busdisruptions",
            "buslog", "naptan")),
    Bundle("meals", "Shopping and meals", "The shopping list, menus, recipes and the wishlist",
           ("shopping", "menus", "recipes", "wishlist", "outdoors")),
    Bundle("household", "Household and post", "Recurring jobs, the shared inbox, scanned post and the archive",
           ("household", "inbox", "scans", "archive", "properties", "epaper")),
    Bundle("network", "Your network", "The devices on your network and what they do",
           ("network", "unifi", "pihole", "discovery")),
    Bundle("who", "Who is behind it", "Who runs a company, website or place, and how it all connects",
           ("subject", "enrich", "graph", "buzz", "gazette", "homemap")),
    Bundle("bikes", "Bikes", "Your bikes' parts, their wear and what is due", ("bikes",)),
)  # fmt: skip


def view(available: set[str]) -> list[dict[str, object]]:
    """The bundles with only the modules this install can switch on; a bundle with none is left out."""
    out = []
    for b in BUNDLES:
        mods = [m for m in b.modules if m in available]
        if mods:
            out.append({"id": b.id, "name": b.name, "about": b.about, "modules": mods})
    return out
