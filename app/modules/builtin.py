"""The modules that ship in the image. One declaration each; the core wires them (see model.py).

Adding a feature means adding an entry here (or shipping it as an outside package, see registry.discover) and
nothing else in the core: its routes, jobs, tools and Setup row come from the entry.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from app.modules.flows import FLOWS
from app.modules.model import Job, Module


def _every(minutes: int, offset: int = 0) -> set[int]:
    return set(range(offset % max(1, minutes), 60, max(1, minutes)))


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _live(s: Any) -> dict[str, Any]:
    m = _clamp(s.nh_live_interval_min, 1, 60)
    return {"minute": set(range(2, 60, m)), "timeout": 280, "max_tries": 1}


def _planned(s: Any) -> dict[str, Any]:
    h = _clamp(s.nh_planned_interval_hours, 1, 24)
    return {"hour": set(range(0, 24, h)), "minute": {50}, "timeout": 1500, "max_tries": 1}


def _fuel_prices(s: Any) -> dict[str, Any]:
    m = _clamp(s.fuel_price_interval_min, 5, 60)
    return {"minute": set(range(14, 60, m)), "timeout": 900, "max_tries": 1}


def _gridserve(s: Any) -> dict[str, Any]:
    m = _clamp(s.gridserve_interval_min, 5, 60)
    return {"minute": set(range(6, 60, m)), "timeout": 240, "max_tries": 1}


def _ha(s: Any) -> dict[str, Any]:
    m = _clamp(s.ha_interval_min, 1, 60)
    return {"minute": set(range(1, 60, m)), "timeout": 120, "max_tries": 1}


# The core: always on. Status, setup, keys, places, the assistant, Home Assistant, backups, updates, the pages
# that hold it together.
CORE = Module(
    "core",
    "Core",
    "Status, Setup, places, keys, backups, updates, Home Assistant and the assistant",
    category="service",
    core=True,
    listed=False,
    routers=(
        "app.status:router",
        "app.setup_checklist:router",
        "app.keys:router",
        "app.look:router",
        "app.ha_smb:router",
        "app.ha_setup:router",
        "app.ha_setup:page_router",
        "app.ha_discover:router",
        "app.autodeploy:router",
        "app.backups:router",
        "app.ha_locations:router",
        "app.ha_routes:router",
        "app.icons:router",
        "app.places:router",
        "app.map_layers:router",
        "app.map_page:page_router",
        "app.assistant:router",
        "app.places:page_router",
        "app.settings_page:page_router",
        "app.webapp:router",
        "app.modules.routes:router",
        "app.modules.routes:page_router",
        "app.watchdog:router",
        "app.clients:router",
        "app.capabilities:router",
        "app.home_page:page_router",
        "app.home_today:router",
        "app.actions:router",
        "app.actions:page_router",
        "app.apps:router",
        "app.apps:page_router",
        "app.climate_page:page_router",
        "app.networking_page:page_router",
        "app.outside.api:router",
        "app.outside.pages:page_router",
    ),
    worker=(
        Job("app.ha_publish:ha_sync", _ha),
        # the newest backup restored into a scratch schema and checked, early on Sunday
        Job(
            "app.watchdog:restore_check",
            {"weekday": {6}, "hour": {5}, "minute": {17}, "timeout": 3600, "max_tries": 1},
        ),
        Job(
            "app.clients:audit_housekeep",
            {"hour": {4}, "minute": {13}, "timeout": 300, "max_tries": 1},
        ),
        # 3rd party modules: new releases checked (and installed unless held) each day; usage and limits each hour
        Job(
            "app.outside.api:outside_daily",
            {"hour": {5}, "minute": {23}, "timeout": 900, "max_tries": 1},
        ),
        Job("app.outside.api:outside_usage", {"minute": {27}, "timeout": 120, "max_tries": 1}),
        # the off-site copies (OneDrive, the PC): a word when one failed or has stopped
        Job("app.offsite:watch", {"hour": {9}, "minute": {7}, "timeout": 60, "max_tries": 1}),
    ),
    tools=("list_options", "search_place", "add_place", "add_trip", "what_it_did", "whats_wrong", "read_logs", "update_status", "start_update"),
)

BUILTIN: tuple[Module, ...] = (
    CORE,
    Module(
        "nh",
        "National Highways",
        "Closures, speed limits and signs on motorways and major A roads",
        category="transport",
        keys=("nh_subscription_key",),
        more_keys=("nh_subscription_key_secondary",),
        jobs=("nh_poll_live",),
        switch="nh_poll_enabled",
        link="https://developer.data.nationalhighways.co.uk/",
        coverage=("england",),
        worker=(
            Job(
                "app.modules.nh.sources.nationalhighways.capture:capture_job",
                {"minute": {0, 20, 40}, "timeout": 1500, "max_tries": 1},
            ),
            Job("app.modules.nh.sources.nationalhighways.poller:poll_live", _live),
            Job("app.modules.nh.sources.nationalhighways.poller:poll_planned", _planned),
        ),
        provides={
            "corridors.save": "app.modules.nh.sources.nationalhighways.store:upsert_corridor",
            "corridors.rematch": "app.modules.nh.sources.nationalhighways.store:rematch_all",
            "corridors.list": "app.modules.nh.sources.nationalhighways.store:corridors_of",
            "corridors.delete": "app.modules.nh.sources.nationalhighways.store:delete_corridor",
        },
    ),
    Module(
        "fuel",
        "Fuel Finder (GOV.UK)",
        "Prices at every UK fuel station, cheapest near you or on the way",
        category="car",
        keys=("fuel_finder_client_id", "fuel_finder_client_secret"),
        jobs=("fuel_prices", "fuel_stations"),
        switch="fuel_poll_enabled",
        link="https://www.gov.uk/guidance/access-the-latest-fuel-prices-and-forecourt-data-via-api-or-email",
        note="The API only answers UK addresses.",
        routers=("app.modules.fuel.fuel:router", "app.modules.fuel.fuel:page_router"),
        prefixes=("/v1/fuel", "/fuel"),
        tools=("fuel_cheapest",),
        worker=(
            Job("app.modules.fuel.sources.fuelfinder.sync:fuel_sync_prices", _fuel_prices),
            Job(
                "app.modules.fuel.sources.fuelfinder.sync:fuel_sync_stations",
                {"hour": {3}, "minute": {20}, "timeout": 900, "max_tries": 1},
            ),
        ),
        provides={
            "assistant.tools": "app.modules.fuel.tools:TOOLS",
            "fuel.canonical": "app.modules.fuel.sources.fuelfinder.normalise:canonical_fuel",
        },
        uses=("nh", "vehicles"),
    ),
    Module(
        "tfl",
        "Transport for London",
        "London bus times and the bus tracker, train boards, London road works",
        category="transport",
        keys=("tfl_app_key",),
        key_optional=True,
        jobs=("tflroads", "bus_poll"),
        link="https://api-portal.tfl.gov.uk/",
        note="Works without a key at a low rate.",
        routers=("app.modules.tfl.tfl:router", "app.modules.tfl.tfl:page_router"),
        prefixes=("/v1/tfl", "/trains"),
        tools=("trains", "train_stops", "trains_home"),
        coverage=("london",),
        area=(51.28, -0.52, 51.70, 0.34),
        provides={
            "assistant.tools": "app.modules.tfl.tools:TOOLS",
            "key.test": "app.modules.tfl.keytest:test_key",
        },
        uses=("nr", "tflstations", "naptan"),
        settings="/trains",
    ),
    Module(
        "nr",
        "National Rail",
        "Live departures from any station in Great Britain",
        category="transport",
        keys=("nr_access_token",),
        link="https://raildata.org.uk/",
    ),
    Module(
        "bods",
        "Bus Open Data Service",
        "Live bus positions anywhere in Britain; GPS for the bus tracker",
        category="transport",
        keys=("bods_api_key",),
        link="https://data.bus-data.dft.gov.uk/",
        routers=("app.modules.bods.bods:router",),
        prefixes=("/v1/live-buses",),
        tools=("live_buses_near",),
        provides={
            "assistant.tools": "app.modules.bods.tools:TOOLS",
            "map.live_buses": "app.modules.bods.bods:vehicles_near",
            "key.test": "app.modules.bods.keytest:test_key",
        },
        uses=("bus", "naptan", "tfl"),
    ),
    Module(
        "tfwm",
        "Transport for West Midlands",
        "The region's own predicted bus and tram times (West Midlands only)",
        category="transport",
        keys=("tfwm_app_id", "tfwm_app_key"),
        link="https://api-portal.tfwm.org.uk/",
        note="Not used by the bus tracker yet: run the probe first.",
        coverage=("west midlands",),
        area=(52.30, -2.25, 52.75, -1.40),
        provides={"key.test": "app.modules.tfwm.keytest:test_key"},
        uses=("bods", "bus"),
    ),
    Module(
        "events",
        "Skiddle, Ticketmaster and Data Thistle",
        "What is on near a place: gigs, comedy, theatre, sport, exhibitions",
        category="place",
        keys=("skiddle_api_key", "ticketmaster_api_key", "datathistle_token"),
        any_key=True,
        more_keys=("datathistle_refresh_token",),
        link="https://developer.ticketmaster.com/",
        note="Any one key is enough; Skiddle's is at skiddle.com/api, Data Thistle's at api.datathistle.com (save its "
        "refresh token too: World Assistant renews the 30-day access token with it).",
        routers=("app.modules.events.events:router", "app.modules.events.events:page_router"),
        prefixes=("/v1/events", "/events"),
        tools=("events_near",),
        worker=(
            Job(
                "app.modules.events.sources.localevents.sync:events_sync",
                {"hour": {0, 6, 12, 18}, "minute": {12}, "timeout": 900, "max_tries": 1},
            ),
            Job(
                "app.modules.events.sources.datathistle.client:datathistle_renew",
                {"hour": {4}, "minute": {17}, "timeout": 120, "max_tries": 1},
            ),
        ),
        provides={
            "assistant.tools": "app.modules.events.tools:TOOLS",
            "events.search": "app.modules.events.events:search",
        },
        uses=("enrich", "codepoint"),
        settings="/events",
    ),
    Module(
        "bigevents",
        "Big events and parking",
        "Matches, concerts and race days at the big venues near you and your own teams' games (from the calendars clubs "
        "and venues publish), TfL's special-event road warnings, and car parks near a place with how to pay",
        category="place",
        link="https://wiki.openstreetmap.org/wiki/Overpass_API",
        note="No key. Venues and car parks from OpenStreetMap (© OpenStreetMap contributors, ODbL) through the Overpass API: "
        "venues around home weekly, car parks kept a week per spot. Fixtures from the calendar addresses added on the page, "
        "read once a day. TfL's special events when the TfL roads module is on.",
        routers=("app.modules.bigevents.api:router", "app.modules.bigevents.page:page_router"),
        prefixes=("/v1/bigevents", "/bigevents"),
        jobs=("bigevents_sync",),
        worker=(
            Job(
                "app.modules.bigevents.api:bigevents_sync",
                {"hour": {5}, "minute": {23}, "timeout": 600, "max_tries": 1},
            ),
        ),
        tools=("big_events", "parking_near"),
        provides={
            "assistant.tools": "app.modules.bigevents.tools:TOOLS",
            "here.parts": "app.modules.bigevents.herepart:PARTS",
        },
        uses=("tflroads",),
        sdk=14,
    ),
    Module(
        "pollen",
        "Polleninformation",
        "Pollen by allergen, today and three days ahead",
        category="place",
        keys=("pollen_api_key",),
        jobs=("pollen_grid_sync", "pollen_sync"),
        link="https://www.polleninformation.at/en/data-interface",
        note="Free for personal use; 40 requests a day.",
        routers=("app.modules.pollen.pollen:router", "app.modules.pollen.pollen:page_router"),
        prefixes=("/v1/pollen", "/pollen"),
        tools=("pollen",),
        worker=(
            Job(
                "app.modules.pollen.pollen_history:pollen_sync",
                {"hour": {4}, "minute": {25}, "timeout": 300, "max_tries": 1},
            ),
            Job(
                "app.modules.pollen.pollen_grid:pollen_grid_sync",
                {"hour": {3, 15}, "minute": {40}, "timeout": 3000, "max_tries": 1},
            ),
        ),
        provides={
            "assistant.tools": "app.modules.pollen.tools:TOOLS",
            "ha.pollen_map": "app.modules.pollen.pollen_map:render_svg",
        },
    ),
    Module(
        "octopus",
        "Octopus Energy",
        "Your electricity rates, cheap windows and Saving Sessions",
        category="energy",
        keys=("octopus_api_key", "octopus_account"),
        jobs=("energy", "energy_usage"),
        switch="energy_poll_enabled",
        link="https://octopus.energy/dashboard/new/accounts/personal-details/api-access",
        note="Rates also work with just a tariff code (WA_OCTOPUS_TARIFF).",
        extra_ready=("octopus_tariff",),
        routers=("app.modules.octopus.routes:router", "app.modules.octopus.page:page_router"),
        prefixes=("/v1/energy", "/energy"),
        tools=("electricity",),
        worker=(
            Job(
                "app.modules.octopus.sync:energy_sync",
                {"minute": {3, 33}, "timeout": 120, "max_tries": 1},
            ),
            # the meter's half-hours: Octopus has the day before by mid-morning
            Job(
                "app.modules.octopus.usage:energy_usage",
                {"hour": {10, 16}, "minute": {23}, "timeout": 300, "max_tries": 1},
            ),
        ),
        provides={
            "assistant.tools": "app.modules.octopus.tools:TOOLS",
            "ha.energy_device": "app.modules.octopus.ha:energy_device",
            "ha.energy_retired": "app.modules.octopus.ha:RETIRED",
        },
        uses=("ukpn",),
    ),
    Module(
        "floods",
        "Environment Agency",
        "Flood alerts and warnings in England, on the map and on your routes",
        category="place",
        jobs=("flood",),
        switch="flood_poll_enabled",
        coverage=("england",),
        routers=("app.modules.floods.floods:router",),
        prefixes=("/v1/floods",),
        worker=(
            Job(
                "app.modules.floods.sources.flood.sync:flood_poll",
                {"minute": {5, 20, 35, 50}, "timeout": 240, "max_tries": 1},
            ),
        ),
        tools=("floods_near",),
        provides={"assistant.tools": "app.modules.floods.tools:TOOLS"},
    ),
    Module(
        "environment",
        "Air and water",
        "Air quality (Defra's 1-10 index), river levels, rainfall and tide gauges near your places",
        category="place",
        link="https://uk-air.defra.gov.uk/data/about_sos",
        note="Live from Defra UK-AIR and the Environment Agency; no key. Rivers, rain and tides: England only.",
        routers=(
            "app.modules.environment.environment:router",
            "app.modules.environment.environment_page:page_router",
        ),
        prefixes=("/v1/environment", "/environment"),
        worker=(
            Job(
                "app.modules.environment.notify:environment_alerts",
                {"minute": {9, 39}, "timeout": 300, "max_tries": 1},
            ),
        ),
        tools=("air_quality", "river_levels", "tides", "storm_overflows", "watch_rivers"),
        provides={"assistant.tools": "app.modules.environment.tools:TOOLS"},
        uses=("pollen", "floods"),
    ),
    Module(
        "tflroads",
        "TfL road disruptions",
        "London works, closures and incidents near your routes",
        category="transport",
        jobs=("tflroads",),
        switch="tflroads_poll_enabled",
        coverage=("london",),
        area=(51.28, -0.52, 51.70, 0.34),
        routers=("app.modules.tflroads.tflroads:router",),
        prefixes=("/v1/roads/tfl",),
        worker=(
            Job(
                "app.modules.tflroads.sources.tflroads.sync:tflroads_poll",
                {"minute": {7, 22, 37, 52}, "timeout": 120, "max_tries": 1},
            ),
        ),
        tools=("road_disruptions_near",),
        provides={"assistant.tools": "app.modules.tflroads.tools:TOOLS"},
        uses=("tfl",),
    ),
    Module(
        "tflstations",
        "TfL stations: layout, facilities and lifts",
        "Entrances, platforms, lines, toilets and step-free access at every TfL station, and lifts out of service now",
        category="transport",
        keys=("tfl_app_key",),
        key_optional=True,
        jobs=("tfl_stations", "tfl_station_alerts"),
        link="https://api-portal.tfl.gov.uk/",
        switch="tfl_stations_poll_enabled",
        coverage=("london",),
        area=(51.28, -0.52, 51.70, 0.34),
        note="Underground, Overground, DLR, Elizabeth line and tram; National Rail-only stations are not in TfL's data.",
        routers=("app.modules.tflstations.stations:router",),
        prefixes=("/v1/stations",),
        tools=("station",),
        worker=(
            Job(
                "app.modules.tflstations.sources.tflstations.sync:tfl_stations_sync",
                {"hour": {3}, "minute": {40}, "timeout": 600, "max_tries": 2},
            ),
            Job(
                "app.modules.tflstations.sources.tflstations.sync:tfl_station_alerts",
                {"minute": {4, 14, 24, 34, 44, 54}, "timeout": 120, "max_tries": 1},
            ),
        ),
        provides={"assistant.tools": "app.modules.tflstations.tools:TOOLS"},
        uses=("tfl", "naptan"),
    ),
    Module(
        "ukpn",
        "UK Power Networks",
        "Power cuts and electricity street works near your places, and the substations feeding them "
        "(London, South East and East of England)",
        category="energy",
        keys=("ukpn_api_key",),
        key_optional=True,
        switch="ukpn_poll_enabled",
        jobs=("ukpn_places", "ukpn_faults", "ukpn_works", "ukpn_proposed"),
        link="https://ukpowernetworks.opendatasoft.com/",
        note="Reads nothing unless a saved place is on their network. CC BY 4.0.",
        coverage=("london", "south east", "east of england"),
        area=(50.75, -1.30, 53.05, 1.80),
        routers=("app.modules.ukpn.power:router",),
        prefixes=("/v1/power",),
        tools=("power",),
        worker=(
            Job(
                "app.modules.ukpn.sources.ukpn.sync:ukpn_places",
                {"hour": {4}, "minute": {35}, "timeout": 900, "max_tries": 2},
            ),
            Job(
                "app.modules.ukpn.sources.ukpn.sync:ukpn_faults",
                {"minute": {2, 17, 32, 47}, "timeout": 120, "max_tries": 1},
            ),
            Job(
                "app.modules.ukpn.sources.ukpn.sync:ukpn_works_open",
                {"hour": set(range(0, 24, 2)), "minute": {12}, "timeout": 600, "max_tries": 1},
            ),
            Job(
                "app.modules.ukpn.sources.ukpn.sync:ukpn_works_proposed",
                {"hour": {4}, "minute": {50}, "timeout": 900, "max_tries": 2},
            ),
        ),
        provides={"assistant.tools": "app.modules.ukpn.tools:TOOLS"},
    ),
    Module(
        "gridserve",
        "GRIDSERVE EV chargers",
        "GRIDSERVE's chargers near your places and along your trips: how many "
        "work and are free now, by connector, and the price",
        category="car",
        keys=("gridserve_api_key",),
        jobs=("gridserve",),
        switch="gridserve_poll_enabled",
        link="https://www.gridserve.com/open-data/",
        note="Open data under the Public Charge Point Regulations 2023.",
        routers=("app.modules.gridserve.ev:router",),
        prefixes=("/v1/ev",),
        tools=("ev_chargers",),
        worker=(Job("app.modules.gridserve.sources.gridserve.sync:gridserve_sync", _gridserve),),
        provides={
            "assistant.tools": "app.modules.gridserve.tools:TOOLS",
            "map.ev": "app.modules.gridserve.map_layer:ev_features",
        },
        uses=("conditions", "vehicles"),
    ),
    Module(
        "busdisruptions",
        "Bus disruptions (BODS)",
        "Bus, tram and ferry diversions and closures near your places, where the local authority publishes them",
        category="transport",
        keys=("bods_api_key",),
        jobs=("bus_disruptions",),
        switch="bus_disruptions_poll_enabled",
        needs=("bods",),
        link="https://data.bus-data.dft.gov.uk/",
        note="Only some authorities publish (none in London or the Midlands yet); off unless WA_BUS_DISRUPTIONS_POLL_ENABLED=true.",
        # the publishers seen in October 2026; where you live decides whether it is suggested
        coverage=(
            "north west",
            "south west",
            "yorkshire",
            "hampshire",
            "telford",
            "bedford",
            "luton",
            "cheshire east",
            "north lincolnshire",
        ),
        routers=("app.modules.busdisruptions.bus_disruptions:router",),
        prefixes=("/v1/bus-disruptions",),
        worker=(
            Job(
                "app.modules.busdisruptions.disruptions_sync:bus_disruptions_poll",
                {"minute": {1, 11, 21, 31, 41, 51}, "timeout": 180, "max_tries": 1},
            ),
        ),
        tools=("bus_disruptions",),
        provides={"assistant.tools": "app.modules.busdisruptions.tools:TOOLS"},
        uses=("bus",),
    ),
    Module(
        "naptan",
        "Bus stops and stations (NaPTAN)",
        "Every stop and station in Great Britain",
        category="transport",
        jobs=("naptan", "railcodes"),
        switch="naptan_poll_enabled",
        note="About 100 MB, loaded on first start.",
        routers=("app.modules.naptan.stops:router",),
        prefixes=("/v1/stops",),
        worker=(
            Job(
                "app.modules.naptan.sources.naptan.sync:naptan_sync",
                {"hour": {2}, "minute": {50}, "timeout": 1800, "max_tries": 1},
            ),
            Job(
                "app.modules.naptan.sources.railcodes.sync:railcodes_sync",
                {"hour": {3}, "minute": {5}, "timeout": 300, "max_tries": 1},
            ),
        ),
        tools=("stops_near",),
        provides={
            "assistant.tools": "app.modules.naptan.tools:TOOLS",
            "rail.stations": "app.modules.naptan.railcodes:find",
            "rail.stations_near": "app.modules.naptan.railcodes:near",
            "naptan.station_types": "app.modules.naptan.sources.naptan.normalise:STATION_TYPES",
        },
        uses=("boundary",),
    ),
    Module(
        "boundary",
        "Council and region boundaries (OS Boundary-Line)",
        "Which council, county and region a place, stop or roadwork is in",
        category="place",
        jobs=("boundary",),
        switch="boundary_poll_enabled",
        note="A large download, loaded on first start.",
        worker=(
            Job(
                "app.modules.boundary.sources.boundaryline.sync:boundary_sync",
                {"hour": {3}, "minute": {30}, "timeout": 3600, "max_tries": 1},
            ),
        ),
    ),
    Module(
        "usrn",
        "Street numbers (OS Open USRN)",
        "The number roadworks are reported against, with each street's line",
        category="place",
        jobs=("usrn",),
        switch="usrn_poll_enabled",
        note="Large (a million and more streets), so opt in.",
        worker=(
            Job(
                "app.modules.usrn.sources.usrn.sync:usrn_sync",
                {"hour": {4}, "minute": {5}, "timeout": 7200, "max_tries": 1},
            ),
        ),
        uses=("boundary",),
    ),
    Module(
        "codepoint",
        "Postcodes (OS Code-Point Open)",
        "Places by postcode without an outside service",
        category="place",
        jobs=("codepoint",),
        switch="codepoint_poll_enabled",
        note="About 25 MB, loaded on first start.",
        routers=("app.modules.codepoint.postcodes:router",),
        prefixes=("/v1/postcodes",),
        tools=("postcode",),
        worker=(
            Job(
                "app.modules.codepoint.sources.codepoint.sync:codepoint_sync",
                {"hour": {3}, "minute": {10}, "timeout": 1800, "max_tries": 1},
            ),
        ),
        provides={
            "assistant.tools": "app.modules.codepoint.tools:TOOLS",
            "postcodes.local": "app.modules.codepoint.postcodes:local_postcode",
        },
    ),
    # Features that are not a data source of their own: not on the Setup list of keys, but switchable here.
    Module(
        "bus",
        "Bus tracker",
        "Has my bus made it, and the next buses at your stops",
        category="transport",
        listed=False,
        jobs=("bus_poll",),
        routers=("app.modules.bus.bus:router", "app.modules.bus.bus_page:page_router"),
        prefixes=("/v1/bus", "/bus"),
        tools=("bus", "bus_setup"),
        worker=(
            Job(
                "app.modules.bus.sources.bus.poller:poll_bus",
                {
                    "hour": {*range(5, 11), *range(14, 19)},
                    "second": {0, 30},
                    "timeout": 25,
                    "max_tries": 1,
                },
            ),
        ),
        provides={
            "assistant.tools": "app.modules.bus.tools:TOOLS",
        },
        uses=("bods", "tfl", "naptan"),
        settings="/bus",
    ),
    Module(
        "buslog",
        "Bus route log",
        "Every bus on one route (the 213) in the school-run window, recorded from TfL and "
        "BODS several times a minute, with every failed or empty request kept too",
        category="transport",
        keys=("bods_api_key", "tfl_app_key"),
        any_key=True,
        jobs=("buslog", "buslog_capacity_check"),
        occasional=("buslog", "buslog_capacity_check"),
        tabs=(("bus", "buslog", "/buslog", "Route log"),),
        sdk=2,
        link="https://data.bus-data.dft.gov.uk",
        note="Positions need a BODS key; TfL's predictions work without a key, faster with one. Records 07:00 to "
        "09:00 on school days (the school and its term dates are on the People page); a test switch records every day",
        people="aware",
        routers=(
            "app.modules.buslog.api:router",
            "app.modules.buslog.schoolrun:router",
            "app.modules.buslog.page:page_router",
        ),
        prefixes=("/v1/buslog", "/buslog"),
        worker=(
            Job(
                "app.modules.buslog.collect:buslog_minute",
                {
                    "minute": set(range(60)),
                    "second": {0},
                    "timeout": 75,
                    "max_tries": 1,
                    "unique": True,
                },
            ),
            Job(
                "app.modules.buslog.collect:buslog_housekeep",
                {"hour": {2}, "minute": {41}, "timeout": 300, "max_tries": 1},
            ),
            Job(
                "app.modules.buslog.schoolrun:buslog_capacity_check",
                {"weekday": {0}, "hour": {10}, "minute": {13}, "timeout": 300, "max_tries": 1},
            ),
        ),
        tools=("bus_log",),
        provides={"assistant.tools": "app.modules.buslog.tools:TOOLS"},
        uses=("naptan",),
    ),
    Module(
        "ocpp",
        "Car charger (OCPP)",
        "World Assistant as your charger's OCPP server: start and stop, every restart, "
        "drop and fault recorded, and the charger in Home Assistant",
        category="car",
        jobs=("ocpp_watch",),
        tabs=(("energy", "charger", "/charger", "Charger"),),
        uses=("ovms", "vehicles"),
        sdk=8,
        note="Point the charger's OCPP 1.6J central system at ws://<this server>:8010/ocpp/<charge point ID> on your home "
        "network. It replaces Home Assistant's OCPP integration (a charger talks to one central system)",
        routers=(
            "app.modules.ocpp.api:router",
            "app.modules.ocpp.page:page_router",
            "app.modules.ocpp.server:ws_router",
        ),
        prefixes=("/v1/ocpp", "/charger", "/ocpp"),
        worker=(
            Job(
                "app.modules.ocpp.api:ocpp_watch",
                {"minute": _every(5), "timeout": 120, "max_tries": 1},
            ),
            Job(
                "app.modules.ocpp.api:ocpp_housekeep",
                {"hour": {3}, "minute": {33}, "timeout": 300, "max_tries": 1},
            ),
        ),
        tools=("charger", "charge_now"),
        provides={
            "assistant.tools": "app.modules.ocpp.tools:TOOLS",
            "ocpp.energy_hours": "app.modules.ocpp.energy:hours",
            "device.describe": "app.modules.ocpp.devices:describe",
            "startup": "app.modules.ocpp.lifecycle:startup",
            "shutdown": "app.modules.ocpp.lifecycle:shutdown",
            "listen": "app.modules.ocpp.lifecycle:listen",
            "mqtt.needed": "app.modules.ocpp.store:mqtt_needed",
            "unlisten": "app.modules.ocpp.lifecycle:unlisten",
        },
        settings="/charger",
    ),
    Module(
        "ovms",
        "Car (OVMS)",
        "Your car's own module (OVMS): on the Vehicles page each car shows every metric it "
        "reports — battery, charging, cabin, tyres, position and more — with charge, climate and lock controls over MQTT",
        category="car",
        jobs=("ovms_watch",),
        sdk=2,
        note="Reads the broker set in Admin → Modules → System → Home Assistant, where the OVMS module publishes (Server V3). "
        "Controls (charge, climate, lock) need the broker on TLS and World Assistant's login allowed to write ovms/#",
        routers=("app.modules.ovms.api:router",),
        prefixes=("/v1/ovms",),
        worker=(
            Job(
                "app.modules.ovms.api:ovms_watch",
                {"minute": _every(15), "timeout": 120, "max_tries": 1},
            ),
            Job(
                "app.modules.ovms.api:ovms_housekeep",
                {"hour": {3}, "minute": {37}, "timeout": 300, "max_tries": 1},
            ),
        ),
        tools=("car_status",),
        provides={
            "assistant.tools": "app.modules.ovms.tools:TOOLS",
            "listen": "app.modules.ovms.listener:startup",
            "mqtt.needed": "app.modules.ovms.store:mqtt_needed",
            "unlisten": "app.modules.ovms.listener:shutdown",
        },
    ),
    Module(
        "airstage",
        "Air conditioning (Fujitsu Airstage)",
        "Fujitsu Airstage air conditioners on your home network: "
        "temperatures, on and off, mode, target and fan, from the page, the assistant and Home Assistant",
        category="climate",
        jobs=("airstage_poll",),
        sdk=8,
        note="Talks to each unit directly on your network (its address and device id), never through Fujitsu's cloud",
        routers=("app.modules.airstage.api:router", "app.modules.airstage.page:page_router"),
        prefixes=("/v1/airstage", "/aircon"),
        worker=(
            Job(
                "app.modules.airstage.api:airstage_poll",
                {"minute": _every(2), "timeout": 110, "max_tries": 1},
            ),
            Job(
                "app.modules.airstage.api:airstage_housekeep",
                {"hour": {3}, "minute": {41}, "timeout": 300, "max_tries": 1},
            ),
        ),
        tools=("aircon", "aircon_set"),
        provides={
            "assistant.tools": "app.modules.airstage.tools:TOOLS",
            "listen": "app.modules.airstage.ha:startup",
            "unlisten": "app.modules.airstage.ha:shutdown",
            "planner.loads": "app.modules.airstage.loads:provider",
            "house.temps": "app.modules.airstage.loads:house_temps",
            "ha.entities": "app.modules.airstage.ha:entities",
            "ha.resend": "app.modules.airstage.ha:resend",
            "ha.devices": "app.modules.airstage.ha:devices",
            "device.describe": "app.modules.airstage.devices:describe",
            "device.control": "app.modules.airstage.devices:control",
        },
        settings="/aircon",
    ),
    Module(
        "rooms",
        "Rooms",
        "Home Assistant's floors and rooms, copied in, with quiet hours and a target temperature per room, "
        "the radiator valves in them (battery alerts, and control when you switch it on), and a plan of each floor "
        "coloured by heating or household jobs",
        category="climate",
        sdk=8,
        note="Home Assistant stays the source of truth for the rooms; needs its address and token on the Home Assistant page",
        routers=("app.modules.rooms.plan:router", "app.modules.rooms.api:router", "app.modules.rooms.page:page_router",
                 "app.modules.rooms.plan_page:page_router"),
        tabs=(("rooms", "roomplan", "/rooms/plan", "Plan"),),
        prefixes=("/v1/rooms", "/rooms"),
        jobs=("rooms_step", "rooms_preheat"),
        worker=(
            Job(
                "app.modules.rooms.api:rooms_step",
                {"minute": _every(10), "timeout": 120, "max_tries": 1},
            ),
            Job(
                "app.modules.rooms.preheat:rooms_preheat",
                {"minute": _every(10), "timeout": 120, "max_tries": 1},
            ),
        ),
        acts=(
            ("Start air conditioners ahead of a comfortable range", "Rooms page: Let it start the units", "off"),
            ("Nudge a room's radiator valves", "Rooms page: each room's valves Automation", "off"),
        ),
        uses=("airstage", "ecodan", "household", "nest"),
    ),
    Module(
        "nest",
        "Nest thermostat",
        "Your Nest's room temperature, humidity, target and whether it is calling for "
        "heat, read through Google's Smart Device Management API and kept; and its mode, heat target and Eco, which you can "
        "change here and from Home Assistant",
        category="climate",
        keys=("nest_project_id", "nest_client_id", "nest_client_secret", "nest_refresh_token"),
        jobs=("nest_sync",),
        sdk=8,
        link="https://developers.google.com/nest/device-access",
        note="A one-time Google Device Access setup ($5) mints the four keys for the Modules page. Changes go straight to the thermostat",
        routers=("app.modules.nest.api:router", "app.modules.nest.page:page_router"),
        prefixes=("/v1/nest", "/nest"),
        worker=(
            Job(
                "app.modules.nest.api:nest_sync",
                {"minute": _every(5), "timeout": 120, "max_tries": 1},
            ),
        ),
        tools=("nest_status",),
        provides={
            "assistant.tools": "app.modules.nest.tools:TOOLS",
            "listen": "app.modules.nest.ha:startup",
            "unlisten": "app.modules.nest.ha:shutdown",
            "ha.entities": "app.modules.nest.ha:entities",
            "ha.resend": "app.modules.nest.ha:resend",
            "ha.devices": "app.modules.nest.ha:devices",
            "device.describe": "app.modules.nest.devices:describe",
            "device.control": "app.modules.nest.devices:control",
            "heating.controller": "app.modules.nest.api:controller",
        },
    ),
    Module(
        "ecodan",
        "Heat pump (Ecodan)",
        "Your Mitsubishi Ecodan read through MELCloud: hot-water tank temperature "
        "and target, the boost, flow/return and outdoor temperatures, the heating zone, power and daily energy — "
        "and hot water on spare solar and in cheap windows (shadow only until you switch it on)",
        category="climate",
        keys=("melcloud_email", "melcloud_password"),
        jobs=("ecodan_sync", "ecodan_control", "ecodan_sensor_health"),
        sdk=8,
        link="https://app.melcloud.com",
        note="MELCloud throttles hard, so it is read every 10 minutes",
        routers=("app.modules.ecodan.api:router", "app.modules.ecodan.page:page_router"),
        prefixes=("/v1/ecodan", "/ecodan"),
        worker=(
            Job(
                "app.modules.ecodan.api:ecodan_sync",
                {"minute": _every(10), "timeout": 120, "max_tries": 1},
            ),
            Job(
                "app.modules.ecodan.api:ecodan_control",
                {"minute": _every(10, 4), "timeout": 120, "max_tries": 1},
            ),
            Job(
                "app.modules.ecodan.health:ecodan_sensor_health",
                {"minute": _every(15, 2), "timeout": 120, "max_tries": 1},
            ),
        ),
        tools=("ecodan_status",),
        acts=(("Boost the hot water on spare solar or in a cheap window", "Heat pump page: mode and behaviours", "shadow"),),
        provides={
            "assistant.tools": "app.modules.ecodan.tools:TOOLS",
            "planner.loads": "app.modules.ecodan.control:provider",
            "device.describe": "app.modules.ecodan.devices:describe",
            "ecodan.energy_hours": "app.modules.ecodan.energy:hours",
        },
        uses=("planner",),
        settings="/ecodan",
    ),
    Module(
        "weather",
        "Weather (Open-Meteo)",
        "The weather at home: now, hour by hour for a week, each day's heating "
        "degree-hours, and the past as it turned out, for heating and solar planning",
        category="place",
        jobs=("weather_sync",),
        link="https://open-meteo.com/",
        sdk=22,
        note="No key. Free for non-commercial use; data CC BY 4.0",
        tabs=(("environment", "weather", "/weather", "Weather"),),
        routers=("app.modules.weather.api:router", "app.modules.weather.page:page_router"),
        prefixes=("/v1/weather", "/weather"),
        worker=(
            Job(
                "app.modules.weather.api:weather_sync",
                {"minute": {7}, "timeout": 180, "max_tries": 1},
            ),
        ),
        tools=("weather",),
        provides={"home.today": "app.modules.weather.api:home_today", "assistant.tools": "app.modules.weather.tools:TOOLS"},
    ),
    Module(
        "solar",
        "Solar forecast (forecast.solar)",
        "How much your solar panels should make today and tomorrow, hour "
        "by hour, refreshed every hour, and how far off it has been against what they really made",
        category="energy",
        jobs=("solar_sync",),
        link="https://forecast.solar/",
        sdk=3,
        note="No key: 12 requests an hour from one address, one for each array. The accuracy check reads your panels' "
        "output from Home Assistant",
        tabs=(("energy", "solar", "/solar", "Solar"),),
        routers=("app.modules.solar.api:router", "app.modules.solar.page:page_router"),
        prefixes=("/v1/solar", "/solar"),
        worker=(
            Job(
                "app.modules.solar.api:solar_sync",
                {"hour": set(range(4, 22)), "minute": {11}, "timeout": 180, "max_tries": 1},
            ),
        ),
        tools=("solar_forecast",),
        provides={"assistant.tools": "app.modules.solar.tools:TOOLS"},
        settings="/solar",
    ),
    Module(
        "sunsynk",
        "Inverter (Sunsynk / Deye)",
        "Your Sunsynk or Deye hybrid inverter read through the Sunsynk (or "
        "Inteless) cloud: solar, house use, grid and battery power and today's energy, kept and sent to Home Assistant; reads its charge and discharge windows and can move them when you allow it",
        category="energy",
        keys=("sunsynk_email", "sunsynk_password", "sunsynk_serial"),
        jobs=("sunsynk_sync",),
        sdk=8,
        tabs=(("energy", "sunsynk", "/sunsynk", "Inverter"),),
        link="https://www.sunsynk.net",
        note="Through the cloud, read about every five minutes; the inverter must be connected to it by its Wi-Fi stick. Window changes are shadow (recorded, not sent) until the mode is set to Act",
        routers=("app.modules.sunsynk.api:router", "app.modules.sunsynk.page:page_router"),
        prefixes=("/v1/sunsynk", "/sunsynk"),
        worker=(
            Job(
                "app.modules.sunsynk.api:sunsynk_sync",
                {"minute": _every(5, 2), "timeout": 120, "max_tries": 1},
            ),
        ),
        tools=("solar_battery",),
        acts=(("Move the inverter's charge and discharge windows", "Inverter page: mode", "shadow"),),
        provides={
            "assistant.tools": "app.modules.sunsynk.tools:TOOLS",
            "inverter.now": "app.modules.sunsynk.provide:now",
            "device.describe": "app.modules.sunsynk.devices:describe",
            "inverter.daily": "app.modules.sunsynk.provide:daily",
            "inverter.energy_hours": "app.modules.sunsynk.provide:energy_hours",
        },
        settings="/sunsynk",
    ),
    Module(
        "energyflow",
        "Energy flow",
        "Where the house's energy came from (solar, battery, grid) and where it went (house, "
        "car, heat pump, battery, export), drawn as a flow, from the data sources you pick (Home Assistant statistics, the charger, the Ecodan); the hourly "
        "figures are kept for the tariff comparison",
        category="energy",
        jobs=("energyflow_sync",),
        sdk=3,
        note="Pick the data sources on the page; nothing is read until you do",
        tabs=(("energy", "energyflow", "/energyflow", "Energy flow"),),
        routers=("app.modules.energyflow.api:router", "app.modules.energyflow.page:page_router"),
        prefixes=("/v1/energyflow", "/energyflow"),
        worker=(
            Job(
                "app.modules.energyflow.api:energyflow_sync",
                {"minute": {23}, "timeout": 180, "max_tries": 1},
            ),
        ),
        tools=("energy_flow",),
        provides={
            "assistant.tools": "app.modules.energyflow.tools:TOOLS",
            "energy.hours": "app.modules.energyflow.api:hours_by_target",
        },
        uses=("planner", "ocpp", "ecodan"),
        settings="/energyflow",
    ),
    Module(
        "network",
        "Network devices",
        "Every device on your network and what it does, from the UniFi gateway log and "
        "Pi-hole (whichever you use): the page and the record they share",
        category="network",
        listed=False,
        jobs=("network_housekeep",),
        occasional=("network_housekeep",),
        sdk=3,
        tools=("network_devices",),
        provides={"assistant.tools": "app.modules.network.tools:TOOLS"},
        note="Turned on with the UniFi gateway log, Pi-hole or Discovery. Nothing goes to Home Assistant",
        uses=("ocpp", "pihole"),  # the syslog listener routes the charger's own log lines to the charger's log
        tabs=(("networking", "network", "/network", "Devices"),),
        routers=("app.modules.network.api:router", "app.modules.network.page:page_router"),
        prefixes=("/v1/network", "/network"),
        worker=(
            Job(
                "app.modules.network.api:network_housekeep",
                {"hour": {2}, "minute": {41}, "timeout": 900, "max_tries": 1},
            ),
        ),
    ),
    Module(
        "unifi",
        "UniFi gateway log",
        "Devices joining and leaving the network and the gateway's firewall decisions, from "
        "the UniFi gateway's own log (syslog): the Ubiquiti page ranks what each device reaches and suggests firewall blocks "
        "for chatty devices (advisory — World Assistant never changes your firewall)",
        category="network",
        needs=("network",),
        sdk=3,
        tabs=(("networking", "unifi", "/unifi", "Ubiquiti"),),
        link="/unifi",
        routers=("app.modules.unifi.page:page_router",),
        prefixes=("/unifi",),
        tools=("chatty_devices",),
        provides={"assistant.tools": "app.modules.unifi.tools:TOOLS"},
        note="The UniFi gateway sends its log to this server (UDP 5514 unless WA_SYSLOG_PORT says otherwise): "
        "Settings → CyberSecure → Traffic Logging → Activity Logging, SIEM server. Nothing goes to Home Assistant",
    ),
    Module(
        "pihole",
        "Pi-hole",
        "Every DNS lookup each device makes, your Pi-hole groups, and suggested blocks for what gets past "
        "your Pi-hole lists that does not serve you (added only when you press Add to Pi-hole, with Undo)",
        category="network",
        needs=("network",),
        keys=("pihole_app_password",),
        sdk=3,
        link="https://docs.pi-hole.net/api/",
        jobs=("network_pihole",),
        occasional=("network_lists",),
        tabs=(("networking", "pihole", "/pihole", "Pi-hole"),),
        note="Pi-hole v6: its address on the Devices page, its app password (Settings → Web interface / API → Configure "
        "app password) here. Your groups are never changed. Nothing goes to Home Assistant",
        routers=("app.modules.pihole.api:router", "app.modules.pihole.page:page_router"),
        prefixes=("/v1/pihole", "/pihole"),
        tools=("pihole_groups",),
        provides={
            "assistant.tools": "app.modules.pihole.tools:TOOLS",
            "shutdown": "app.modules.pihole.api:close_kept",
            "apps": "app.modules.pihole.api:apps",
        },
        worker=(
            Job(
                "app.modules.pihole.api:network_pihole",
                {"minute": set(range(60)), "timeout": 55, "max_tries": 1},
            ),
            Job(
                "app.modules.pihole.api:network_lists",
                {"weekday": {0}, "hour": {3}, "minute": {51}, "timeout": 600, "max_tries": 1},
            ),
        ),
    ),
    Module(
        "discovery",
        "Discovery",
        "What each device on your network probably is (its adapter's maker, its name, what it "
        "looks up) and the module that would suit it",
        category="network",
        needs=("network",),
        occasional=("discovery_oui",),
        jobs=("discovery_oui",),
        sdk=8,
        link="https://standards.ieee.org/products-programs/regauth/",
        note="Reads what the UniFi gateway log and Pi-hole have seen and the IEEE register of adapter makers. Changes nothing",
        tabs=(("networking", "discovery", "/discovery", "Discovery"),),
        routers=("app.modules.discovery.api:router", "app.modules.discovery.page:page_router"),
        prefixes=("/v1/discovery", "/discovery"),
        worker=(
            Job(
                "app.modules.discovery.api:discovery_oui",
                {"weekday": {1}, "hour": {3}, "minute": {57}, "timeout": 600, "max_tries": 1},
            ),
        ),
        tools=("what_is_on_the_network",),
        provides={
            "assistant.tools": "app.modules.discovery.tools:TOOLS",
            "device.describe": "app.modules.discovery.devices:describe",
        },
        uses=("ocpp", "ovms"),
    ),
    Module(
        "planner",
        "Home energy planner",
        "When to charge the car (cheap rate, free hours, solar to spare), decided "
        "every five minutes beside Home Assistant's plan, and how predictable evening demand is from the weather",
        category="energy",
        jobs=("planner_tick", "planner_outlook", "planner_demand"),
        sdk=2,
        note='In shadow until you turn on "act": it decides and keeps each decision, and only starts or stops the '
        "charger when told to (Auto, with the charger on World Assistant's OCPP). Reads Home Assistant",
        tabs=(("energy", "planner", "/planner", "Planner"),),
        routers=(
            "app.modules.planner.api:router",
            "app.modules.planner.outlook_api:router",
            "app.modules.planner.page:page_router",
        ),
        prefixes=("/v1/planner", "/planner"),
        worker=(
            Job(
                "app.modules.planner.api:planner_tick",
                {"minute": _every(5), "timeout": 120, "max_tries": 1},
            ),
            Job(
                "app.modules.planner.outlook_api:outlook_job",
                {"minute": {7, 37}, "timeout": 120, "max_tries": 1},
            ),
            Job(
                "app.modules.planner.api:demand_job",
                {"hour": {6}, "minute": {43}, "timeout": 300, "max_tries": 1},
            ),
            Job(
                "app.modules.planner.review:planner_review",
                {"day": {1}, "hour": {8}, "minute": {17}, "timeout": 300, "max_tries": 1},
            ),
        ),
        tools=("charging_plan", "evening_demand"),
        provides={
            "assistant.tools": "app.modules.planner.tools:TOOLS",
            "listen": "app.modules.planner.ha:startup",
            "unlisten": "app.modules.planner.ha:shutdown",
        },
        uses=("octopus", "weather", "ocpp", "ovms", "solar", "vehicles", "ecodan", "energyflow"),
        settings="/planner",
    ),
    Module(
        "tariffs",
        "Tariff comparison",
        "Your real half-hourly use priced at every tariff offered through a provider's API (today Octopus Energy; "
        "any other provider with one is added the same way) and any you add from a quote, as used and with your house battery moving use into each "
        "tariff's cheap windows, ranked, with the best import and export to move to",
        category="energy",
        jobs=(),
        sdk=2,
        note="Worked out only when you press Work it out again on Energy → Tariffs. Needs the Octopus module's meter "
        "readings (the account number and API key). Tariffs come from every provider with a public API (today Octopus "
        "Energy); other suppliers' are typed in by hand, or kept in Tariff Compare (give its address and token here "
        "and they are read each time a comparison is run, never on a timer)",
        keys=("tariffcompare_url", "tariffcompare_token"),
        link="https://github.com/rpearson-dot/tariffCompare",
        key_optional=True,
        tabs=(("energy", "tariffs", "/tariffs", "Tariffs"),),
        routers=("app.modules.tariffs.api:router", "app.modules.tariffs.page:page_router"),
        prefixes=("/v1/tariffs", "/tariffs"),
        tools=("best_tariff", "tariff_verdict", "bill_tariffs"),
        provides={"assistant.tools": "app.modules.tariffs.tools:TOOLS", "apps": "app.modules.tariffs.api:apps"},
        uses=("octopus", "energyflow", "inbox"),
        settings="/tariffs",
    ),
    Module(
        "conditions",
        "Trip conditions",
        "Road works, closures and floods on a saved trip's route",
        category="transport",
        listed=False,
        routers=("app.modules.conditions.conditions:router",),
        prefixes=("/v1/conditions", "re:/v1/trips/[^/]+/conditions"),
        tools=("road_conditions",),
        provides={"assistant.tools": "app.modules.conditions.tools:TOOLS"},
        uses=("tflroads", "nh", "floods", "ukpn"),
    ),
    Module(
        "vehicles",
        "Vehicles and trip cost",
        "What a trip costs in fuel or electricity for a saved vehicle",
        category="car",
        listed=False,
        routers=(
            "app.modules.vehicles.vehicles:router",
            "app.modules.vehicles.vehicles_page:page_router",
        ),
        prefixes=("/v1/vehicles", "/vehicles", "re:/v1/trips/[^/]+/cost"),
        tools=("trip_cost",),
        provides={"assistant.tools": "app.modules.vehicles.tools:TOOLS"},
        uses=("fuel", "gridserve", "nh", "octopus", "ovms", "vehiclechecks"),
        sdk=19,
        settings="/vehicles",
    ),
    Module(
        "vehiclechecks",
        "Tax and MOT",
        "Each vehicle's tax and MOT status and due dates, its MOT history with "
        "advisories, and outstanding safety recalls (DVLA and DVSA), with reminders",
        category="car",
        keys=("dvla_api_key", "dvsa_mot_api_key"),
        any_key=True,
        more_keys=(
            "dvsa_mot_client_id",
            "dvsa_mot_client_secret",
            "dvsa_mot_scope_url",
            "dvsa_mot_token_url",
        ),
        jobs=("vehicle_check",),
        link="https://developer-portal.driver-vehicle-licensing.api.gov.uk/",
        note="DVLA: apply for a Vehicle Enquiry Service key. DVSA: register at documentation.history.mot.api.gov.uk; "
        "its email gives the API key, client id and secret, and the token URL. Either works alone. Give each "
        "vehicle its registration in the Vehicles page's settings.",
        routers=("app.modules.vehiclechecks.vehiclecheck:router",),
        prefixes=("/v1/vehicle-checks",),
        worker=(
            Job(
                "app.modules.vehiclechecks.vehiclecheck:vehicle_check",
                {"weekday": {0}, "hour": {7}, "minute": {5}, "timeout": 300, "max_tries": 1},
            ),
        ),
        tools=("vehicle_checks",),
        provides={
            "assistant.tools": "app.modules.vehiclechecks.tools:TOOLS",
            "household.due": "app.modules.vehiclechecks.vehiclecheck:household_due",
        },
        sdk=14,
    ),
    Module(
        "shopping",
        "Shopping",
        "The family's KitchenOwl list, priced at Sainsbury's and Ocado",
        category="meals",
        keys=("kitchenowl_token",),
        link="https://github.com/TomBursch/kitchenowl",
        note="Needs docker-compose.kitchenowl.yml, and docker-compose.supermarket.yml for prices (docs/shopping.md)",
        services=("docker-compose.kitchenowl.yml", "docker-compose.supermarket.yml"),
        routers=(
            "app.modules.shopping.shopping:router",
            "app.modules.shopping.menu:router",
            "app.modules.shopping.shopping_page:page_router",
        ),
        prefixes=("/v1/shopping", "/shopping"),
        tools=(
            "shopping",
            "add_to_list",
            "price_list",
            "send_to_basket",
            "orders",
            "tick_off_order",
            "clear_list",
        ),
        provides={
            "home.today": "app.modules.shopping.menu:home_today",
            "assistant.tools": "app.modules.shopping.tools:TOOLS",
            "household.checks": "app.modules.shopping.menu:CHECKS",
            "apps": "app.modules.shopping.shopping:apps",
        },
        sdk=22,
        settings="/shopping",
    ),
    Module(
        "bankholidays",
        "Bank holidays",
        "GOV.UK's bank holidays: weekday-only bus trackers rest on them",
        category="service",
        core=True,
        listed=False,
        link="https://www.gov.uk/bank-holidays",
        routers=("app.bankholidays:router",),
        prefixes=("/v1/bank-holidays",),
        tools=("bank_holidays",),
    ),
    Module(
        "here",
        "Here",
        "Everything World Assistant knows about where you are now, without saving a place",
        category="place",
        keys=("what3words_api_key",),
        key_optional=True,
        link="https://accounts.what3words.com/select-plan",
        note="Works without a key; with what3words' (free plan) it shows the three words for a place and takes "
        "three words instead of a postcode.",
        note_feed="what3words_api_key",
        routers=("app.modules.here.here:router", "app.modules.here.here_page:page_router"),
        prefixes=("/v1/here", "/here"),
        tools=("here",),
        provides={"assistant.tools": "app.modules.here.tools:TOOLS"},
        uses=("codepoint", "bods", "busdisruptions", "crime", "environment", "events", "floods", "food", "fuel", "gridserve", "pollen", "tflroads", "tflstations", "ukpn"),
    ),
    Module(
        "crime",
        "Crime and police",
        "Street-level crime within a mile of a place and its neighbourhood police team "
        "(data.police.uk), looked up when asked",
        category="place",
        link="https://data.police.uk/",
        note="England, Wales and Northern Ireland; the figures are about two months behind.",
        routers=("app.modules.crime.crime:router",),
        prefixes=("/v1/crime",),
        tools=("crime",),
        provides={"assistant.tools": "app.modules.crime.tools:TOOLS"},
        uses=("codepoint", "boundary"),
    ),
    Module(
        "homemap",
        "Home map in the graph",
        "Your trips, vehicles and the places Home Assistant watches in the knowledge graph, with the road corridors and their "
        "events, fuel and charging, stations and stops, floods, power cuts and works, local events and the areas around them",
        category="who",
        provides={
            "graph.rows": "app.modules.homemap.rows:rows",
            "graph.tables": "app.modules.homemap.rows:tables",
        },
        uses=("graph", "nh", "fuel", "tflstations", "bus", "ukpn", "gridserve", "floods", "events", "boundary", "naptan", "vehicles", "tflroads"),
        sdk=4,
    ),
    Module(
        "buzz",
        "Social chatter",
        "Whether Bluesky is unusually busy with talk of an incident in an area (police, fire, road closed...), and roughly how "
        "people sound about it: a rough, unverified flag on Here, kept as counts only",
        category="who",
        keys=("bluesky_handle", "bluesky_app_password"),
        feeds=("gdelt",),
        jobs=("buzz_poll",),
        link="https://bsky.app/settings/app-passwords",
        note="Needs a Bluesky account and an app password (Settings > Privacy and security > App passwords). Only counts are kept: no post "
        "text and no author. A flag is a hint to look, never a report.",
        routers=("app.modules.buzz.buzz:router",),
        prefixes=("/v1/buzz",),
        worker=(
            Job(
                "app.modules.buzz.jobs:buzz_poll",
                {"minute": {2, 17, 32, 47}, "timeout": 600, "max_tries": 1},
            ),
        ),
        tools=("area_chatter", "watch_trip", "chatter_alerts"),
        provides={
            "assistant.tools": "app.modules.buzz.tools:TOOLS",
            "key.test": "app.modules.buzz.keytest:test_key",
            "here.parts": "app.modules.buzz.herepart:PARTS",
        },
        uses=("boundary", "here"),
        sdk=4,
    ),
    Module(
        "subject",
        "Tell me about",
        "Pick a place, an organisation, a public figure, a website or a book, film or game and see what is known about it as a small graph: "
        "the registers, official feeds, social chatter; for a company where its shares trade, its group and a delayed share price; for a "
        "website whether it is the official one, its registration, email and hosting and the sites tied to it; each finding with how far "
        "to trust it, and a summary report to print or copy. A pasted email can be checked for whether it really came from who it says. Public figures only from Wikipedia and Wikidata (and, for Members of "
        "Parliament, UK Parliament); no private individuals",
        category="who",
        link="https://www.wikidata.org/",
        note="Needs no key of its own. Companies and charities need the Companies House and Charity Commission keys (Who is behind a place). "
        "Films and TV need a free TMDB key (non-commercial; data credited to TMDB); books (Open Library) and music (MusicBrainz) need none. "
        "Share prices need a free Alpha Vantage key (covers London) or Twelve Data key (free covers US only); listings and groups (Wikidata, "
        "GLEIF) need none.",
        more_keys=("tmdb_api_key", "alpha_vantage_api_key", "twelve_data_api_key"),
        routers=("app.modules.subject.subject:router", "app.modules.subject.report_page:page_router"),
        prefixes=("/v1/subject", "/subject"),
        tools=("tell_me_about", "check_email"),
        provides={"assistant.tools": "app.modules.subject.tools:TOOLS"},
        uses=("enrich", "buzz", "here", "graph"),
        sdk=4,
    ),
    Module(
        "enrich",
        "Who is behind a place",
        "Who owns and runs the businesses and land around a place, from Companies House, HM Land Registry, the Charity "
        "Commission, planning.data.gov.uk and the press, and what has changed lately: on Here, in the graph and in the Events page",
        category="who",
        keys=("companies_house_api_key", "land_registry_api_key", "charity_commission_api_key", "guardian_api_key"),
        any_key=True,
        feeds=("gdelt",),
        actions=(
            ("Fetch the Land Registry files now", "/v1/enrich/titles/sync"),
            ("Fetch the Price Paid sales now", "/v1/enrich/sales/fetch"),
        ),
        jobs=("enrich_refresh", "land_registry_sync", "price_paid_sync"),
        link="https://developer.company-information.service.gov.uk/",
        note="Free keys: Companies House (who controls a company), the Charity Commission, the Guardian (non-commercial). "
        "Planning constraints and GDELT need none. Land Registry ownership: add its API key and the monthly files are fetched for you, "
        "or load them by hand (docs/enrich.md). "
        "A match is from names and postcodes and can be wrong.",
        routers=("app.modules.enrich.enrich:router",),
        prefixes=("/v1/enrich",),
        worker=(
            Job(
                "app.modules.enrich.jobs:enrich_refresh",
                {"hour": {5}, "minute": {40}, "timeout": 1800, "max_tries": 1},
            ),
            Job(
                "app.modules.enrich.jobs:land_registry_sync",
                {"hour": {6}, "minute": {25}, "timeout": 14400, "max_tries": 1},
            ),
            Job(
                "app.modules.enrich.jobs:price_paid_sync",
                {"weekday": {6}, "hour": {5}, "minute": {50}, "timeout": 14400, "max_tries": 1},
            ),
        ),
        tools=("who_is_behind", "ownership_changes", "place_profile"),
        provides={
            "assistant.tools": "app.modules.enrich.tools:TOOLS",
            "key.test": "app.modules.enrich.keytest:test_key",
            "graph.contribute": "app.modules.enrich.graphpart:contribute",
            "here.parts": "app.modules.enrich.herepart:PARTS",
        },
        uses=("food", "codepoint", "events"),
        sdk=4,
    ),
    Module(
        "household",
        "Home and life",
        "The household's recurring jobs in one place: daily, weekly, monthly and yearly, from vacuuming and the bed "
        "linen to the tax return and a car's MOT, each assigned to someone, reminded on their own phone, and ticked off "
        "with who did it",
        category="household",
        jobs=("household_remind",),
        note="People are the ones on the People page (add children or others there, without a login). Reminders go "
        "through Notifications (Household jobs), each to the assigned person's own topic.",
        routers=("app.modules.household.api:router", "app.modules.household.page:page_router"),
        prefixes=("/v1/household", "/household"),
        worker=(
            Job(
                "app.modules.household.api:household_remind",
                {"minute": {7}, "timeout": 300, "max_tries": 1},
            ),
        ),
        tools=("household_due", "household_done", "household_add"),
        provides={"home.today": "app.modules.household.api:home_today", "assistant.tools": "app.modules.household.tools:TOOLS"},
        uses=("vehiclechecks", "shopping", "inbox"),
        people="aware",
        sdk=22,
    ),
    Module(
        "inbox",
        "Shared inbox",
        "School, club and shopping emails forwarded to one shared address, read for you: who first sent each, its PDFs "
        "(scanned letters too), calendar files and trusted links, then events, things to do and shopping suggested on "
        "Home and life. Accepted events go to each person's own calendar as invitations; things to do are reminded like "
        "any household job. Only people allowed to (People page) can send to it; anyone else's email is set aside unread. "
        "Scanned post and the archive are modules of their own",
        category="household",
        keys=("inbox_app_password",),
        link="https://myaccount.google.com/apppasswords",
        more_keys=("inbox_ical_url", "inbox_llm_api_key"),
        jobs=("inbox_collect", "inbox_read", "inbox_daily", "inbox_look"),
        note="Needs the shared mailbox's app password (Gmail: 2-Step Verification, then an app password). A model to read "
        "the wording is optional: the bundled Ollama (offered by setup, used by itself once running), one you run (Ollama or OpenAI-compatible) "
        "or Claude's API. Nothing is added until it is accepted, unless a kind of sender is set to act by itself.",
        routers=("app.modules.inbox.api:router", "app.modules.inbox.page:page_router"),
        prefixes=("/v1/inbox", "/inbox"),
        worker=(
            Job("app.modules.inbox.api:inbox_collect", {"minute": {2, 17, 32, 47}, "timeout": 840, "max_tries": 1}),
            Job("app.modules.inbox.api:inbox_read", {"minute": set(range(4, 60, 5)), "timeout": 290, "max_tries": 1}),
            Job("app.modules.inbox.api:inbox_daily", {"hour": {7}, "minute": {53}, "timeout": 300, "max_tries": 1}),
            Job("app.modules.inbox.api:inbox_look", {"minute": set(range(1, 60, 5)), "timeout": 1700, "max_tries": 1}),
        ),
        tools=("inbox_coming_up", "inbox_to_review"),
        provides={"home.today": "app.modules.inbox.api:home_today", "assistant.tools": "app.modules.inbox.tools:TOOLS", "household.due": "app.modules.inbox.pipeline:household_due"},
        uses=("shopping", "archive", "scans", "recipes", "tariffs", "properties"),
        services=("docker-compose.ollama.yml",),
        acts=(("Accepts events and things to do from chosen kinds of sender, and sends their invitations", "The Inbox's settings: Acting by itself", "off"),),
        people="aware",
        sdk=22,
        settings="/inbox",
    ),
    Module(
        "scans",
        "Scanned post",
        "World Assistant on your printer's own panel (Scan, then Computer (WSD)): post you scan is read like an email, with "
        "events, things to do and where to file it suggested on the Scans tab. Pages scanned close together are one "
        "letter, and can be turned, reordered, split or joined",
        category="household",
        extra_ready=("scans_dir",),
        note="Needs docker-compose.scanner.yml (setup offers it: the printer's address, and this server's) and a printer "
        "that scans to Computer (WSD). Give the printer a fixed address on your router (docs/records.md).",
        jobs=("inbox_scans",),
        routers=("app.modules.scans.api:router", "app.modules.scans.api:page_router"),
        prefixes=("/v1/scans", "/scans"),
        worker=(Job("app.modules.scans.api:scans_take", {"minute": set(range(60)), "timeout": 280, "max_tries": 1}),),
        tools=("scanner_status",),
        provides={"home.today": "app.modules.scans.api:home_today", "assistant.tools": "app.modules.scans.tools:TOOLS"},
        services=("docker-compose.scanner.yml",),
        needs=("inbox",),
        uses=("archive",),
        people="aware",
        sdk=22,
        settings="/scans",
    ),
    Module(
        "menus",
        "Menus",
        "A meal of courses for a number of guests, made of your KitchenOwl recipes (any of them a side at a smaller "
        "portion): a menu card and a cooking schedule to print, worked back from when the first course is served, with "
        "preparation done ahead and time to eat each course; and its dishes on KitchenOwl's planner and shopping list",
        category="meals",
        note="Needs KitchenOwl set up on the Shopping page.",
        routers=("app.modules.menus.api:router", "app.modules.menus.api:page_router"),
        prefixes=("/v1/menus", "/menus"),
        tools=("menu",),
        provides={"assistant.tools": "app.modules.menus.tools:TOOLS"},
        needs=("shopping",),
        sdk=15,
    ),
    Module(
        "nutrition",
        "Nutrition",
        "Energy, fat, saturates, carbohydrate, sugars, fibre, protein and salt for a serving of each KitchenOwl recipe, and for "
        "the meals planned over the coming week, from the UK's food tables (McCance and Widdowson's), kept and worked out here",
        category="meals",
        note="Needs KitchenOwl set up on the Shopping page. The food tables are fetched from GOV.UK within a few minutes of turning it on.",
        jobs=("nutrition_foods",),
        routers=("app.modules.nutrition.api:router", "app.modules.nutrition.api:page_router"),
        prefixes=("/v1/nutrition", "/nutrition"),
        worker=(Job("app.modules.nutrition.api:nutrition_foods", {"minute": set(range(3, 60, 5)), "timeout": 300, "max_tries": 1}),),
        tools=("nutrition_week", "recipe_nutrition"),
        provides={"assistant.tools": "app.modules.nutrition.tools:TOOLS"},
        needs=("shopping",),
        uses=("recipes",),
        sdk=20,
    ),
    Module(
        "cards",
        "Cards",
        "Greetings cards from your own picture and words, offered when a birthday, an anniversary or a wedding is coming up (from "
        "dates of birth, the shared calendar and events accepted from emails and scans): printed on A4 with lines to cut and fold "
        "on, the inside left blank, printed on the back or on a plain-paper insert, as a PDF or straight to your printer",
        category="household",
        note="Cards fit a C6 envelope. Photos can come from your own PhotoPrism, with that module on. To print from here it uses the Scans page's printer, or the address in its settings.",
        jobs=("cards_occasions",),
        routers=("app.modules.cards.api:router", "app.modules.cards.api:page_router"),
        prefixes=("/v1/cards", "/cards"),
        worker=(Job("app.modules.cards.api:cards_occasions", {"minute": {13, 43}, "timeout": 120, "max_tries": 1}),),
        tools=("cards_coming",),
        provides={"home.today": "app.modules.cards.api:home_today", "assistant.tools": "app.modules.cards.tools:TOOLS"},
        uses=("inbox", "scans", "photoprism"),
        people="aware",
        sdk=22,
        settings="/cards",
    ),
    Module(
        "photoprism",
        "PhotoPrism",
        "Your own PhotoPrism photo library, looked through for the parts of World Assistant that want a picture: photos found by the "
        "people named in them or by words. Cards opens on photos of whoever's birthday it is. It only reads, and leaves out private photos and videos",
        category="household",
        keys=("photoprism_url", "photoprism_token"),
        link="https://docs.photoprism.app/user-guide/users/client-credentials/",
        note="Give its address, and an app password made in PhotoPrism (Settings, Account, Apps and Devices).",
        routers=("app.modules.photoprism.api:router",),
        prefixes=("/v1/photoprism",),
        provides={"key.test": "app.modules.photoprism.library:test"},
        sdk=22,
    ),
    Module(
        "properties",
        "Properties",
        "The houses whose post and energy World Assistant looks after, this one and any other: each with its address, "
        "postcode and meter numbers, the emailed and scanned documents that are its (tied by its postcode or meter "
        "numbers, never by anyone's name, or by hand), and its bills compared in Tariff Compare apart from this house's",
        category="household",
        note="Add one from one of its bills (Add a property from this bill on the Inbox or Scans page) or by hand.",
        jobs=("properties_match",),
        routers=("app.modules.properties.api:router", "app.modules.properties.api:page_router"),
        prefixes=("/v1/properties", "/properties"),
        worker=(Job("app.modules.properties.api:properties_match", {"minute": set(range(2, 60, 5)), "timeout": 120}),),
        tools=("property_documents",),
        provides={"assistant.tools": "app.modules.properties.tools:TOOLS"},
        needs=("inbox",),
        uses=("tariffs",),
        sdk=15,
    ),
    Module(
        "recipes",
        "Recipes from scans",
        "A recipe scanned from a book or a handwritten card read into a KitchenOwl recipe: every amount in grams (liquids "
        "too, by the book's UK, US or metric measures) so it scales, oven temperatures in °C, kept as a draft with its book "
        "and pages to check beside the scan before you send it",
        category="meals",
        note="Scan to World Assistant (recipe) at the printer, or set What is this? to A recipe on the Scans page. Needs a model chosen in the Inbox's settings (one that reads "
        "pictures for handwriting) and KitchenOwl set up on the Shopping page.",
        jobs=("recipes_read",),
        routers=("app.modules.recipes.api:router", "app.modules.recipes.api:page_router"),
        prefixes=("/v1/recipes", "/recipes"),
        worker=(Job("app.modules.recipes.api:recipes_read", {"minute": set(range(60)), "timeout": 1800, "max_tries": 1}),),
        tools=("recipes_to_check",),
        provides={"home.today": "app.modules.recipes.api:home_today", "assistant.tools": "app.modules.recipes.tools:TOOLS"},
        needs=("inbox", "shopping"),
        uses=("scans",),
        sdk=22,
        settings="/recipes",
    ),
    Module(
        "archive",
        "Archive",
        "Letters and emails you file, kept in Paperless-ngx (searchable, on your tailnet) with who sent them, who they are "
        "for and a review date by UK guidance; the Archive tab lists what is due for review: keep, keep longer, hold or destroy",
        category="household",
        extra_ready=("paperless_url",),
        link="https://docs.paperless-ngx.com",
        note="Needs docker-compose.paperless.yml (setup offers it: its own Tailscale device and where the documents live). "
        "Sign in to Paperless as admin with paperless_admin_password from the secrets folder (docs/records.md).",
        jobs=("inbox_file",),
        routers=("app.modules.archive.api:router", "app.modules.archive.api:page_router"),
        prefixes=("/v1/records", "/archive"),
        worker=(Job("app.modules.archive.api:archive_file", {"minute": set(range(1, 60, 2)), "timeout": 290, "max_tries": 1}),),
        tabs=(("scans", "archive", "/archive", "Archive"),),
        tools=("records_search", "records_due"),
        provides={"assistant.tools": "app.modules.archive.tools:TOOLS", "apps": "app.modules.archive.api:apps"},
        services=("docker-compose.paperless.yml",),
        needs=("inbox",),
        uses=("scans",),
        people="aware",
        sdk=19,
        settings="/archive",
    ),
    Module(
        "epaper",
        "E-paper screen",
        "A picture of what matters now for an e-paper screen that wakes, fetches it and sleeps: 800 by 480, black and "
        "white, with the day and time and up to six panels on each of up to five pages (the weather, trains home, jobs "
        "due, the battery, anything the assistant answers). The screen's buttons change page or run a Home Assistant "
        "scene, and its own sensors (indoors, its outdoor sensor, its battery) come back to World Assistant and Home "
        "Assistant. Speaks TRMNL's own-server protocol; a SwitchBot Weather Station can use it once open firmware for it "
        "is published",
        category="household",
        note="On the home network a screen needs no token. Pick the panels and see the picture on the E-paper page.",
        routers=("app.modules.epaper.api:router", "app.modules.epaper.api:device_router", "app.modules.epaper.page:page_router"),
        prefixes=("/v1/epaper", "/epaper", "/api/display", "/api/setup"),
        people="ignore",
        sdk=14,
    ),
    Module(
        "schools",
        "Schools",
        "Every school and college in the UK from each nation's own list: England's register (Get Information about "
        "Schools: phase, ages, type, trust, size, religious character, last Ofsted inspection) with each school's latest "
        "results and pupils from Explore Education Statistics (all pupils and disadvantaged pupils) and its pupil premium; "
        "Wales', Scotland's and Northern Ireland's governments' lists (Wales with its Pupil Development Grant); and, when "
        "asked, which exam boards a school says on its own website that it uses, and its term dates",
        category="place",
        jobs=("schools_sync",),
        link="https://get-information-schools.service.gov.uk/",
        note="No key. Open Government Licence v3.0. Each nation's list is fetched weekly; an English school's results are "
        "asked for when it is first looked at and kept 30 days (no other nation publishes them openly). No headteacher's "
        "or anyone else's name is kept.",
        routers=("app.modules.schools.api:router",),
        prefixes=("/v1/schools",),
        worker=(
            Job(
                "app.modules.schools.api:schools_sync",
                {"hour": {4}, "minute": {41}, "timeout": 1800, "max_tries": 1},
            ),
        ),
        tools=("schools_near", "school", "school_exam_boards", "school_calendar"),
        provides={
            "assistant.tools": "app.modules.schools.tools:TOOLS",
            "here.parts": "app.modules.schools.herepart:PARTS",
            "subject.sections": "app.modules.schools.api:subject_sections",
        },
        sdk=14,
        uses=("codepoint", "inbox"),
        people="aware",
    ),
    Module(
        "gazette",
        "The Gazette",
        "Notices from the UK's official public record: planning, road traffic orders, environment, water and energy "
        "around your places, and companies' insolvency and register notices (never notices about private individuals)",
        category="who",
        jobs=("gazette_sync",),
        link="https://www.thegazette.co.uk/data",
        note="No key. Open Government Licence v3.0, which does not cover personal data, so notices about people "
        "(bankruptcies, deceased estates, partnerships) are never read in. Following The Gazette's fair use policy, "
        "the nightly search runs between 21:00 and 07:00 and asks at most once every 10 seconds.",
        routers=("app.modules.gazette.api:router",),
        prefixes=("/v1/gazette",),
        worker=(
            Job(
                "app.modules.gazette.api:gazette_sync",
                {"hour": {2}, "minute": {23}, "timeout": 3000, "max_tries": 1},
            ),
        ),
        tools=("gazette_notices",),
        provides={
            "assistant.tools": "app.modules.gazette.tools:TOOLS",
            "here.parts": "app.modules.gazette.herepart:PARTS",
            "subject.sections": "app.modules.gazette.api:subject_sections",
        },
        uses=("enrich", "codepoint"),
        sdk=13,
    ),
    Module(
        "food",
        "Food standards",
        "Food hygiene ratings near a place, and the FSA's allergy alerts and product recalls "
        "checked against your shopping list and usual products",
        category="place",
        jobs=("food_alerts_check",),
        link="https://ratings.food.gov.uk/",
        note="No key. Alerts are matched against the KitchenOwl list and usual products when shopping is set up.",
        routers=("app.modules.food.food:router",),
        prefixes=("/v1/food",),
        worker=(
            Job(
                "app.modules.food.food:food_alerts_check",
                {"hour": {7}, "minute": {15}, "timeout": 300, "max_tries": 1},
            ),
        ),
        tools=("food_hygiene", "food_alerts"),
        provides={"assistant.tools": "app.modules.food.tools:TOOLS"},
        uses=("crime", "shopping", "wishlist"),
    ),
    Module(
        "wishlist",
        "Wishlist",
        "A KitchenOwl list of things to look out for in Aldi's Specialbuys and the Middle of Lidl, and their prices "
        "at other shops",
        category="meals",
        keys=("kitchenowl_token",),
        needs=("shopping",),
        jobs=("wishlist_check", "wishlist_prices", "shop_lists"),
        link="https://www.aldi.co.uk/specialbuys",
        note="Add a KitchenOwl list called \"Wishlist\". Reads Aldi's and Lidl's own website searches (unofficial, "
        "so they may need fixing when they change), once a day the price on product pages you link, and weekly the "
        "shops' product sitemaps, for suggestions",
        routers=(
            "app.modules.wishlist.wishlist:router",
            "app.modules.wishlist.wishlist_page:page_router",
        ),
        prefixes=("/v1/wishlist", "/wishlist"),
        worker=(
            Job(
                "app.modules.wishlist.wishlist:wishlist_check",
                {"weekday": {2, 5}, "hour": {18}, "minute": {40}, "timeout": 600, "max_tries": 1},
            ),
            Job(
                "app.modules.wishlist.wishlist:wishlist_prices",
                {"hour": {8}, "minute": {13}, "timeout": 900, "max_tries": 1},
            ),
            Job(
                "app.modules.wishlist.wishlist:shop_lists",
                {"weekday": {6}, "hour": {5}, "minute": {37}, "timeout": 900, "max_tries": 1},
            ),
        ),
        tools=("wishlist", "wish_add", "wish_remove", "wishlist_check"),
        provides={"assistant.tools": "app.modules.wishlist.tools:TOOLS"},
    ),
    Module(
        "bikes",
        "Bike garage",
        "Every bike's parts and how worn they are, from your rides: what is due, tyre pressures, "
        "batteries, spares and running cost",
        category="bikes",
        jobs=("bikes_check", "garmin_sync"),
        note="Add yourself as a rider on the Bikes page, then your bikes. Rides come from Garmin Connect: save "
        "your Garmin Personal API key on the Bikes page (or import its activities CSV). Due parts go onto the "
        "Outdoors list when that is set up",
        routers=(
            "app.modules.bikes.api:router",
            "app.modules.bikes.garmin:router",
            "app.modules.bikes.page:page_router",
        ),
        prefixes=("/v1/bikes", "/bikes"),
        worker=(
            Job(
                "app.modules.bikes.garmin:garmin_sync",
                {"hour": {6}, "minute": {50}, "timeout": 900, "max_tries": 1},
            ),
            Job(
                "app.modules.bikes.api:bikes_check",
                {"hour": {7}, "minute": {40}, "timeout": 300, "max_tries": 1},
            ),
        ),
        tools=("bikes", "bike_due", "bike_service", "bike_ride", "tyre_pressure"),
        provides={"assistant.tools": "app.modules.bikes.tools:TOOLS"},
        uses=("environment", "outdoors", "shopping", "wishlist"),
        settings="/bikes",
    ),
    Module(
        "outdoors",
        "Outdoors",
        "A KitchenOwl list of outdoor gear, priced every day at GO Outdoors and Decathlon, with price drops",
        category="meals",
        keys=("kitchenowl_token",),
        needs=("shopping",),
        jobs=("outdoors_check",),
        link="https://www.gooutdoors.co.uk",
        note='Add a KitchenOwl list called "Outdoors". GO Outdoors is searched by name; Decathlon only by a pasted link',
        routers=(
            "app.modules.outdoors.outdoors:router",
            "app.modules.outdoors.outdoors_page:page_router",
        ),
        prefixes=("/v1/outdoors", "/outdoors"),
        worker=(
            Job(
                "app.modules.outdoors.outdoors:outdoors_check",
                {"hour": {7}, "minute": {25}, "timeout": 900, "max_tries": 1},
            ),
        ),
        tools=("outdoors", "outdoors_add", "outdoors_check"),
        provides={"assistant.tools": "app.modules.outdoors.tools:TOOLS"},
        uses=("wishlist",),
    ),
    Module(
        "graph",
        "Knowledge graph (Neo4j)",
        "The Graph page: how your places, trips, roads and stations connect",
        category="who",
        listed=False,
        switch="graph_enabled",
        services=("docker-compose.graph.yml",),
        routers=(
            "app.modules.graph.graph_routes:router",
            "app.modules.graph.graph_routes:page_router",
        ),
        prefixes=("/v1/graph", "/graph"),
        worker=(
            Job(
                "app.modules.graph.build:graph_build",
                {"minute": {8, 38}, "timeout": 300, "max_tries": 1},
            ),
        ),
        tools=("connections",),
        provides={
            "assistant.tools": "app.modules.graph.tools:TOOLS",
            "shutdown": "app.modules.graph.store:close",
            "setup.check": "app.modules.graph.checks:graph",
        },
        uses=("events", "gridserve", "subject"),
    ),
    Module(
        "routing",
        "Routing (Valhalla)",
        "Real road routes for trips, so road events, fuel and conditions follow them",
        category="transport",
        listed=False,
        services=("docker-compose.routing.yml",),
    ),
    Module(
        "mqtt",
        "MQTT",
        "The broker World Assistant sends its sensors to, for Home Assistant, and that the car and the air conditioners use",
        category="service",
        core=True,
        sdk=7,
        listed=False,
        routers=("app.mqtt_config:router", "app.mqtt_page:page_router"),
        prefixes=("/v1/settings/mqtt", "/mqtt"),
    ),
    Module(
        "people",
        "People and access",
        "Who is acting, how an admin confirms it is them (an authenticator app or a passkey), and admin mode: elevated rights for a short time",
        category="service",
        core=True,
        listed=False,
        routers=("app.people.me_routes:router", "app.people.oidc_routes:router", "app.people.page:page_router", "app.people.oidc_routes:page_router",
                 "app.menu_page:router", "app.menu_page:rights_router", "app.menu_page:page_router"),
        prefixes=("/v1/me", "/v1/elevate", "/people", "/menu", "/signin"),
    ),
    Module(
        "notifications",
        "Notifications",
        "Alerts on your phone through World Assistant's own ntfy server: which kinds, quiet hours and what was sent",
        category="service",
        core=True,
        listed=False,
        routers=("app.notify:router", "app.notify_page:page_router"),
        prefixes=("/v1/notify", "/notifications"),
    ),
    Module(
        "secrets",
        "Secrets (keys)",
        "Where the keys and passwords modules use are kept: the secrets folder, a vault such as OpenBao, or a command of "
        "your own. Every module reads its keys through it",
        category="service",
        core=True,
        listed=False,
    ),
    Module(
        "logs",
        "Logging",
        "Every log in one list, filtered by where it came from and how serious it is: what modules report, changes made, the "
        "charger's own lines and messages, and network events. Always available, so a module's logs can be read even after it has "
        "been switched off over a fault.",
        category="service",
        core=True,
        listed=False,
        uses=("ocpp", "network"),
        people="aware",  # says who made a change
        routers=("app.modules.logs.api:router", "app.modules.logs.page:page_router"),
        prefixes=("/v1/logs", "/logs"),
    ),
)

# What each does with data (role, reads, gives, controls): kept as one table in flows.py, set on the declarations here.
BUILTIN = tuple(replace(m, **FLOWS.get(m.id, {})) for m in BUILTIN)
