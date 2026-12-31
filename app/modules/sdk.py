"""The module SDK: what a module may use from the core, and where it can plug in. docs/module-sdk.md explains each;
tests/test_module_boundaries.py holds every module to it.

A module (app/modules/<id>/) may import:
  - the core modules listed in CORE below, and nothing else from the core;
  - its own folder;
  - the modules it declares in `needs` (cannot work without) or `uses` (uses when there, copes without).
The core never imports a module: it asks the registry for what modules provide at the points in POINTS.
"""

from __future__ import annotations

# The SDK's version. A module says which it was written for (Module(sdk=...)); one written for a newer SDK than this
# core offers is not loaded. Additions (a new extension point, a new Module field) raise it; nothing is taken away
# without a version that says so. 1: the first (0.52.0). 2: startup, Module.tabs, Module.occasional, app.ha_discover (0.53.0).
# 3: app.ha_stats, app.ha_smb.read_config_file (0.54.0).
# 4: the graph.contribute and here.parts extension points (0.83.0).
# 5: app.people and Module.people (a module says whether it asks who is acting).
# 6 (and app.gdelt, added in 0.90.0): app.clock (UTC now, the household's today and zone), app.feeds and Module.feeds (switch a key or a keyless source off; pause it when it says we ask too often).
# 7: Module.required (does a working install need it set up, or is it optional).
# 8: app.devices (Device, Range) and the device.describe and device.control points; app.house (house settings), app.access (view and change levels),
# Module.access, Module.acts and Module.house.
# 9: app.db (make_engine: the one way a module makes its own database engine, with capped pools) and app.ttlcache
# (BoundedDict, TTLCache: caches that cannot grow without limit).
# 13: the subject.sections extension point (a module adds what it knows to "Tell me about").
# 14: the household.due and household.checks points; app.people.everyone (the household's people); app.notify.send(person=...).
# 15: app.people.mail_senders and addresses_of (who may email Home and life, and where to send a person an invitation).
# 16: the mqtt.needed point (a module says when it cannot work without the MQTT broker).
# 17: more groups for Module.category (app/modules/model.py GROUPS), and a module may read a declared module's tables.
# 18: the apps point (a module with a web app of its own puts it on the Apps page).
# 19: app.actions.did (note what was done and why, for the Activity page).
# 20: app.xlsx (reading a published spreadsheet).
# 21: the apps point may give `inner`, the address the server itself reaches the app at.
# 22: the home.today point (what a module puts on Home).
SDK_VERSION = 22

# The core's published interface, by module. Anything not listed is the core's own business and may change.
CORE: dict[str, str] = {
    "app.config": "settings (get_settings) and their defaults",
    "app.localnet": "private_peer, proxied: who connected (for endpoints only the home network may use)",
    "app.auth": "require_token, the dependency every /v1 router uses",
    "app.places": "saved places: place_or_default, the default place",
    "app.geo": "postcode lookup (postcodes.io, or a module's local table)",
    "app.geoquery": "distance SQL for PostGIS (POINT, within_sql, distance_km) and haversine_km",
    "app.nearest": "choosing between places that share a name: rank, best_group, clear_winner (nearest, or ask which)",
    "app.loads": "flexible loads: Load, allocate (sharing power by floors then weights), quiet_now, car_weight, window_kw",
    "app.sensorhealth": "whether Home Assistant sensors can be trusted: battery, offline, and their usual reading at an hour",
    "app.housetemp": "the whole-house temperature: Sample, combine (many room sensors weighted into one reading)",
    "app.corridor": "a route's corridor (centreline and buffer)",
    "app.ratelimit": "the shared rate limiter for outside services",
    "app.freshness": "note (when kept outside data was fetched, for the X-Data-As-Of header) and wanted_fresh (?fresh=1: skip the cache)",
    "app.clock": "now (UTC), today and local_now (the household's zone, WA_LOCAL_TZ): the one place a module asks what time it is",
    "app.gdelt": "get: ask GDELT, retrying a refusal that clears seconds later before anything is paused",
    "app.feeds": "Pause, rate_limited, blocked: switch a key or keyless source off, and pause it for a while when it refuses us for asking too often",
    "app.jobs": "recording a worker job's run (Settings shows when it last worked)",
    "app.secretstore": "reading a secret (keys)",
    "app.keys": "the Modules page's view of a secret",
    "app.people": "Person, current_person and everyone: who is acting, and the household's people (an opaque id, a name, admin or user); mail_senders and addresses_of: who may email Home and life, and a person's addresses. A module may ask or not care, and never keeps its own user details",
    "app.confidence": "rate, at_least, from_match: low/medium/high with the reasons, the same shape for every module",
    "app.notify": "phone notifications: send (to the household's topic, or with person= to that person's own), sent, settings",
    "app.notify_jobs": "send_many and page_link, for several notifications in one message",
    "app.mqtt": "publish (and Message): send to the MQTT broker Home Assistant reads",
    "app.mqtt_config": "the MQTT broker as set in Settings (load) and a client for it (client), for a module that listens",
    "app.ha": "Home Assistant device and sensor shapes (Device, Sensor, Image)",
    "app.ha_discover": "ha_api (Home Assistant's address and token, when set) and live_states, to read its states",
    "app.counters": "hourly: hourly kWh from a counter that counts up through the day and restarts (a 'used today' reading)",
    "app.devices": "Device, Range: what a device is and can do (kind, capabilities, ranges, warnings, serves); describe_all and control, to ask for a capability without knowing which module owns the device",
    "app.house": "get, HOUSE: house settings several modules read (electric only, currency), declared once; a module lists the ones it reads in Module(house=...)",
    "app.access": "who may view and who may change each tool, page, key and act, as a module declares it (Module.access); declared only, not enforced yet",
    "app.rooms": "Home Assistant's rooms as World Assistant keeps them: sync, listing, quiet_by_device (each device's room quiet hours)",
    "app.radiators": "radiator valves: valves_from (Home Assistant's climate entities with room and battery), room_temp, desired (how far to move a valve), lagging",
    "app.ha_areas": "place: put the modules' Home Assistant devices in the rooms their names match",
    "app.ha_stats": "Home Assistant's states and long-term statistics: states, energy_statistics, hourly_kwh, temperature_sensors (with room and floor) (HassError)",
    "app.ha_smb": "read_config_file: read a file from Home Assistant's config folder over the share set on its page",
    "app.assistant_base": "Tool and its helpers, for assistant tools",
    "app.assistant": "TOOLS, run_tool and _available: ask any assistant tool for its answer, for a module that shows the answers (the e-paper screen)",
    "app.pagestyle": "the page shell (themed), menu and sub-tabs",
    "app.themes": "theme tokens",
    "app.whereami": "the shared place picker for pages (Where I am, then home)",
    "app.map_layers": "near_rows and point_feature, for a map layer of a module's own",
    "app.setup_checklist": "the Setup page's states (READY, WAITING, OFF...), for a setup check",
    "app.setup_states": "the setup states alone (READY, WAITING, OFF...), without the checklist and its Home Assistant parts",
    "app.bankholidays": "UK bank holidays",
    "app.integrations": "shared clients: what3words, Ordnance Survey GeoPackage reading",
    "app.logging": "log formatting",
    "app.version": "the running version",
    "app.xlsx": "sheets, table and pick: reading a small published spreadsheet (.xlsx) with the standard library alone",
    "app.actions": "did: note something the module did in the house and why, for the Activity page; ITSELF: World Assistant decided it",
    "app.db": "make_engine: a module's own database engine with small, capped connection pools; rows_if_present and union_if_present: queries that give no rows when a table (another module) is not installed",
    "app.logship": "load, save, clean, send_test: where World Assistant's logs are sent (a syslog server), for the Logs module",
    "app.changes": "mark and version: tell other processes that a topic's data changed, so their caches drop old copies",
    "app.ttlcache": "BoundedDict and TTLCache: a cache that drops its oldest entries instead of growing for ever",
    "app.modules.model": "Module and Job, to declare a module",
    "app.modules.gate": "is_enabled: whether a module is switched on (for a websocket, which the gate does not cover)",
    "app.modules.registry": "import_string, and what other modules provide",
}

# Where a module can plug into the core: Module(provides={point: "app.modules.x.y:name"}).
POINTS: dict[str, str] = {
    "assistant.tools": "a list of Tool: the module's assistant tools (MCP and Siri)",
    "key.test": "async (settings) -> (ok, message): a live check that the module's key works",
    "setup.check": "async (settings) -> dict: a line on the Setup page's 'Your setup' list",
    "mqtt.needed": "async (engine) -> str: what the module needs the MQTT broker for, in a few words (\"your car (OVMS)\"), or \"\" when it works without one as it is set up now; Setup then counts the broker as required",
    "apps": "async (engine) -> list of {id, name, url, about, who, and inner if the server reaches it at another address}: web apps this module brings, for the Apps page; url is the address a browser opens, who is \"everyone\" or \"admins\"; an empty list when not set up",
    "home.today": "async (engine, who, start, days) -> list of {day, what, note, time, link, page}: what Home shows from this module. day is YYYY-MM-DD, or None for something that needs somebody now; time is HH:MM; page is the optional menu page it lives on (left out for whoever does not have it); weather: true for the day's weather. who is a person's id or None; asked each time Home opens, so answer from what is stored",
    "shutdown": "async () -> None: close the module's own connections when the api or worker stops",
    "startup": "async (app) -> None: start the module's long-lived work in the api (a charger's connection), once it is up",
    "listen": "async (app) -> None: start a long-lived connection (MQTT subscriptions and the like) in the listeners process; take a Redis lease so only one copy listens",
    "unlisten": "async () -> None: stop what listen started",
    "ha.entities": "async (engine) -> list of {entity_id, group, note}: entities the module publishes to Home Assistant itself, so Find my setup can check they arrived",
    "ha.devices": "async (engine) -> list of {identifier, name}: the module's Home Assistant devices (the MQTT device identifier and its name), so each can be put in the closest-named room",
    "device.describe": "async (engine) -> list of Device: the module's devices, each with its kind, capabilities (and the range of every level or target), warnings and what it serves (app.devices)",
    "device.control": "async (engine, identifier, capability, value, who) -> dict: do what the core has already checked (the device exists, the capability and the value are allowed); who is the caller's name for the log",
    "ha.resend": "async (engine) -> None: send the module's entities to Home Assistant again now",
    "ha.energy_device": "the Home Assistant energy device (the energy module)",
    "ha.energy_retired": "sensor ids the energy device no longer publishes",
    "ha.pollen_map": "(points) -> svg: the pollen map image for Home Assistant",
    "map.ev": "async (conn, centre, radius_km) -> features: the map's EV charger layer",
    "map.live_buses": "async (redis, lat, lon, radius_km) -> vehicles: the map's live buses layer",
    "fuel.canonical": "(text) -> fuel code or None: the map's fuel names",
    "naptan.station_types": "the stop types that count as stations on the national map",
    "postcodes.local": "async (engine, postcode) -> Located or None: a local postcode table",
    "corridors.save": "async (engine, corridor, source) -> None: keep a routed trip's corridor",
    "corridors.rematch": "async (engine) -> None: match stored events to every corridor again",
    "corridors.list": "async (engine, source) -> [(id, centreline)]: the enabled corridors a module saved under its source word",
    "corridors.delete": "async (engine, id, source) -> bool: forget a corridor the module saved (only its own)",
    "planner.loads": "async (engine, ctx) -> list of Load: the flexible loads a module offers the planner (need, floor, draw, quiet hours)",
    "energy.hours": "async (engine, days) -> list of {hour, car, heat_pump, house, solar_to_battery, grid_import, grid_export}: each hour's non-solar demand by target, in kWh (the energy flow's split)",
    "ecodan.energy_hours": "async (engine, start, end) -> list of (hour start, kWh): the heat pump's own electricity use by the hour, from its consumption counters (MELCloud), [] when it has none",
    "ocpp.energy_hours": "async (engine, start, end) -> list of (hour start, kWh): the car's charging electricity by the hour, from the charger's own sessions, [] when there are none",
    "inverter.energy_hours": "async (engine, start, end) -> {part: list of (hour start, kWh)} for solar, load, grid_import, grid_export, battery_charge and battery_discharge, from the inverter's own daily counters",
    "inverter.now": "async (engine) -> dict | None: the newest inverter reading (pv_w, grid_w positive for import, battery_w positive for discharge, load_w, soc, age_min), None when there is none or it is stale",
    "inverter.daily": "async (engine, start, end, tz) -> {iso day: kWh the panels made}: from the inverter's own counter, for the days from start up to end",
    "heating.controller": "async (engine) -> dict or None: the thermostat that controls the whole house ({device, name, ambient_c, setpoint_c, mode, eco, hvac, online}), as flagged on the Heating page",
    "house.temps": "async (engine) -> list of Sample: room temperature readings a module offers toward the whole-house temperature",
    "rail.stations": "async (engine, name, ref) -> stations: National Rail stations by name, nearest to ref first",
    "rail.stations_near": "async (engine, lat, lon, limit, max_km) -> stations: the National Rail stations nearest a point, nearest first, each with km",
    "graph.rows": "async (engine, ctx) -> {kind: rows}: rows for the graph's own builder by kind (the keyword arguments of app.modules.graph.model.build; ctx has near_km, along_km, area_kinds)",
    "graph.tables": "() -> [table]: the tables those rows come from, so a change to them rebuilds the graph",
    "graph.contribute": "async (engine, ctx) -> {nodes, rels}: nodes and relationships a module adds to the knowledge graph (ctx has near_m); each node {label, id, props}, each relationship {type, start: (label, id), end: (label, id), props}, joined only to what the graph holds",
    "household.checks": "dict of name -> (words, async (engine, start, end) -> {done, words, link}): a way a Home and life job can tick itself off, such as \"the menu is planned in KitchenOwl\" for the days from start to end",
    "household.due": "async (engine) -> list of {key, title, area, due (YYYY-MM-DD), lead_days, link}: dates a module knows something must be done by (a car's MOT), shown on Home and life to assign, remind and tick off",
    "subject.sections": "async (request, kind, about) -> list of sections {title, text, items: [{label, text, url}], conf}: what a module knows about a Tell me about subject; about has name, and ch_number for a company, or lat, lon (and postcode) for a place",
    "here.parts": "a list of (part, title, path, extra query): parts a module adds to Here, each answered by an endpoint that returns {text, blank, sections}",
    "events.search": "async (request, name, lat, lon, ...) -> events: what is on near a point",
}
