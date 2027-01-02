"""The products built on World Assistant's core, and which modules each is made of.

One codebase, one image, one release: a product is a named set of modules with its own front door. An install chooses its
products with WA_PRODUCTS (a comma-separated list; empty or unset means all of them, which is how every install worked
before products existed). The modules of a product that is not installed are off; the core is always on, and the shared
modules (outside data any product may use) are on wherever at least one product is.

The rules, held by tests/test_products.py:
  * every module is in exactly one of: the core, the shared modules, or one product;
  * a module may *need* (cannot work without) only the core, the shared modules, or modules of its own product. A module
    of another product it may only *use* (copes without, and hides what depends on it when that product is not there);
  * a shared module needs only the core and other shared modules.

Revision Assistant and Tariff Compare are separate apps, not products here (docs/products.md).
"""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Product:
    id: str
    name: str
    about: str
    home: str  # its front door
    modules: frozenset[str]
    start: frozenset[str] = frozenset()  # on from the first start of a new install (with SHARED_START)


# Always on: the platform every product stands on (people and sign-in, keys, settings and modules, notifications, logs).
CORE = frozenset({"core", "people", "notifications", "secrets", "logs", "mqtt", "bankholidays"})

# Outside data any product may use: places and postcodes, areas, stops, weather and the environment, what is on.
SHARED = frozenset({
    "codepoint", "boundary", "usrn", "naptan", "weather", "environment", "floods", "pollen", "crime", "food", "events",
    "routing", "here", "schools", "bigevents",
})  # fmt: skip

# On from the first start of a new install, whichever products it runs: no key, no device, useful from a home place alone.
SHARED_START = frozenset({"weather", "floods", "here"})

PRODUCTS: tuple[Product, ...] = (
    Product(
        "world-assistant", "World Assistant", "The information that supports Home Assistant: energy, the car, heating, "
        "the network, travel and the household.", "/home",
        frozenset({
            "nh", "fuel", "tfl", "nr", "bods", "tfwm", "tflroads", "tflstations", "ukpn", "gridserve", "busdisruptions",
            "bus", "buslog", "conditions", "ocpp", "ovms", "airstage", "rooms", "nest", "ecodan", "solar", "sunsynk",
            "energyflow", "network", "unifi", "pihole", "discovery", "planner", "tariffs", "octopus", "vehicles",
            "vehiclechecks", "shopping", "household", "inbox", "scans", "archive", "epaper", "wishlist", "recipes", "menus", "nutrition", "properties", "outdoors", "homemap", "cards", "photoprism",
        }),
        frozenset({"household"}),
    ),
    Product(
        "world-graph", "World Graph", "Who is behind a company, website or place, from public registers, and the graph of "
        "how it all connects.", "/graph",
        frozenset({"graph", "subject", "enrich", "buzz", "gazette"}),
        frozenset({"graph", "subject", "enrich"}),
    ),
    Product(
        "bike-assistant", "Bike Assistant", "Your bikes' parts, how worn they are from your rides, and what is due.",
        "/bikes", frozenset({"bikes"}), frozenset({"bikes"}),
    ),
)
BY_ID = {p.id: p for p in PRODUCTS}


def product_of(module_id: str) -> str:
    """"core", "shared" or the product's id; "" for a module in none (a test refuses that)."""
    if module_id in CORE:
        return "core"
    if module_id in SHARED:
        return "shared"
    return next((p.id for p in PRODUCTS if module_id in p.modules), "")


def installed(value: str | None = None) -> tuple[Product, ...]:
    """The products this install runs (WA_PRODUCTS). Unknown names are ignored; none named means all."""
    raw = os.environ.get("WA_PRODUCTS", "") if value is None else value
    wanted = [w.strip().lower() for w in raw.split(",") if w.strip()]
    chosen = tuple(BY_ID[w] for w in dict.fromkeys(wanted) if w in BY_ID)
    return chosen or PRODUCTS


def allowed_modules(value: str | None = None) -> frozenset[str] | None:
    """The modules an install may switch on, or None when every product is installed (nothing to hold back)."""
    chosen = installed(value)
    if len(chosen) == len(PRODUCTS):
        return None
    return CORE | SHARED | frozenset().union(*(p.modules for p in chosen))


def start_modules(value: str | None = None) -> frozenset[str]:
    """What a new install has on beside the core, for the products it runs: enough to be useful with only a home place."""
    return SHARED_START | frozenset().union(*(p.start for p in installed(value)))
