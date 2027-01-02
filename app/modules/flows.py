"""What each built-in module does with data: its role, what it reads, what it gives, and what it changes in the world.

- **role:** "source" (fetches from outside), "processor" (works from what other modules and Home Assistant hold),
  or "output" (gets things to you: pages, Home Assistant, notifications). Most do a little of each; the role is the
  main one.
- **reads:** outside services, devices on the home network, and Home Assistant (the modules it uses are added from
  `needs` and `uses`, so they are not repeated here).
- **gives:** Home Assistant entities, notifications and anything else that leaves World Assistant (its pages and
  assistant tools are added from `tabs`, `prefixes` and `tools`).
- **controls:** what it changes in the real world. Most modules change nothing; the few that do say exactly what.

Kept here, beside the declarations in builtin.py, so the list reads as one table; a module from outside sets the same
fields on its own Module. tests/test_module_flows.py checks them against the code (a module that publishes to Home
Assistant, sends notifications, reads Home Assistant or commands a device must say so).
"""

from __future__ import annotations

from typing import Any

HA = "Home Assistant"

FLOWS: dict[str, dict[str, Any]] = {
    "secrets": {"role": "processor", "reads": ("the secrets folder, or the vault or command you chose",)},
    "logs": {
        "role": "output",
        "reads": (),
        "gives": ("a syslog server, when chosen: every World Assistant process's log (the bundled wa-logs or yours)",),
    },
    "nh": {
        "role": "source",
        "reads": ("National Highways road events and signs (API)",),
        "gives": (f"{HA}: road events",),
    },
    "fuel": {
        "role": "source",
        "reads": ("Fuel Finder (GOV.UK): every station's prices",),
        "gives": (f"{HA}: fuel prices",),
    },
    "tfl": {
        "role": "source",
        "reads": ("TfL Unified API: arrivals, boards, road works",),
        "gives": (f"{HA}: train boards",),
    },
    "nr": {
        "role": "source",
        "reads": ("National Rail Darwin (Rail Data Marketplace): departures",),
        "gives": ("departures for the Trains page and Here",),
    },
    "bods": {"role": "source", "reads": ("Bus Open Data Service: live bus positions",)},
    "tfwm": {
        "role": "source",
        "reads": ("Transport for West Midlands: predicted bus and tram times",),
        "gives": ("predicted times for the bus tracker",),
    },
    "events": {
        "role": "source",
        "reads": ("Skiddle", "Ticketmaster", "Data Thistle"),
        "gives": (f"{HA}: events near home",),
    },
    "pollen": {
        "role": "source",
        "reads": ("Polleninformation: pollen by allergen",),
        "gives": (f"{HA}: pollen",),
    },
    "octopus": {
        "role": "source",
        "reads": ("Octopus Energy: rates, Saving Sessions, meter readings",),
        "gives": (f"{HA}: rates, cheap windows, sessions",),
    },
    "floods": {
        "role": "source",
        "reads": ("Environment Agency flood warnings",),
        "gives": (f"{HA}: flood warnings",),
    },
    "environment": {
        "role": "source",
        "reads": (
            "Defra air quality",
            "Environment Agency river, rain and tide gauges",
            "NRFA river flows",
            "storm overflows (Thames Water)",
        ),
        "gives": (f"{HA}: air, rivers and tides", "notifications: environment warnings"),
    },
    "tflroads": {
        "role": "source",
        "reads": ("TfL road disruptions",),
        "gives": (f"{HA}: London road disruptions",),
    },
    "tflstations": {
        "role": "source",
        "reads": ("TfL station layouts, facilities and lift status",),
    },
    "ukpn": {
        "role": "source",
        "reads": ("UK Power Networks open data: power cuts and street works",),
        "gives": (f"{HA}: power cuts and works",),
    },
    "gridserve": {
        "role": "source",
        "reads": ("GRIDSERVE chargers and their status",),
        "gives": (f"{HA}: EV chargers",),
    },
    "busdisruptions": {"role": "source", "reads": ("Bus Open Data Service disruptions",)},
    "naptan": {"role": "source", "reads": ("NaPTAN: every stop and station (a download)",)},
    "boundary": {
        "role": "source",
        "reads": ("OS Boundary-Line (a download)",),
        "gives": (
            "which council and region places, stops and road works are in, for other modules",
        ),
    },
    "usrn": {
        "role": "source",
        "reads": ("OS Open USRN (a download)",),
        "gives": ("street lines for road works",),
    },
    "codepoint": {"role": "source", "reads": ("OS Code-Point Open (a download)",)},
    "bus": {"role": "processor", "reads": (), "gives": ()},
    "buslog": {
        "role": "source",
        "reads": ("TfL arrivals", "Bus Open Data Service positions"),
        "gives": (
            "the school run and its reliability over time",
            "notifications: when BODS starts saying how full buses are",
        ),
    },
    "ocpp": {
        "role": "source",
        "reads": ("the car charger (OCPP 1.6J, on the home network)",),
        "gives": (
            f"{HA}: charger sensors and switch",
            "notifications: charger restarts, faults and drops",
        ),
        "controls": ("the car charger: start and stop charging, Off/On/Auto, availability",),
    },
    "ovms": {
        "role": "source",
        "reads": ("the car's OVMS module (through the MQTT broker)",),
        "gives": ("notifications: car warnings, car gone quiet",),
    },
    "airstage": {
        "role": "source",
        "reads": ("the air conditioners (Fujitsu Airstage, on the home network)",),
        "gives": (
            f"{HA}: a climate entity for each unit",
            "notifications: error codes, filters, units not answering",
        ),
        "controls": (
            "the air conditioners: on and off, mode, target, fan, swing and extras (from the page, the assistant or Home Assistant)",
            "offers each unit to the planner as a flexible load: comfort floor, quiet hours, pre-heat and pre-cool (shadow only)",
        ),
    },
    "nest": {
        "role": "source",
        "reads": ("the Nest thermostat (Google Smart Device Management API)",),
        "gives": (
            f"{HA}: the thermostat as a climate entity, with room temperature, humidity, target and a heating binary sensor",
        ),
        "controls": (
            "the Nest thermostat: its mode, heat target and Eco (from the page or Home Assistant)",
        ),
    },
    "rooms": {
        "role": "processor",
        "reads": (f"{HA}: floors, rooms, devices, room temperature sensors and radiator valves",),
        "gives": ("notifications: radiator valve batteries",),
        "controls": (
            "the radiator valves in Home Assistant: their target temperature, a couple of degrees at a time and at most hourly (an on/off switch on the Rooms page)",
        ),
    },
    "ecodan": {
        "role": "source",
        "reads": (
            "the Mitsubishi Ecodan heat pump (MELCloud)",
            f"{HA}: room temperature sensors you tag toward the whole-house temperature",
        ),
        "gives": (
            f"{HA}: tank temperature and target, flow/return and outdoor temperatures, and a hot-water-boost sensor",
            "notifications: a low battery or an offline sensor among those toward the whole-house temperature",
        ),
        "controls": (
            "the heat pump's hot-water boost, on spare solar and in cheap windows (shadow only until switched on)",
        ),
    },
    "sunsynk": {
        "role": "source",
        "reads": ("the Sunsynk / Deye inverter (through the Sunsynk or Inteless cloud)",),
        "gives": (
            f"{HA}: solar, grid, battery and house power, battery charge and today's energy",
        ),
        "controls": (
            "the inverter's charge and discharge windows (shadow by default: recorded, not sent, until the mode is set to Act; every change is kept)",
        ),
    },
    "weather": {
        "role": "source",
        "reads": ("Open-Meteo forecast and archive",),
        "gives": (f"{HA}: temperature and heating degree-hours",),
    },
    "solar": {
        "role": "source",
        "reads": (
            "forecast.solar",
            f"{HA}: the panels' output statistic (accuracy check)",
            f"{HA}: Forecast.Solar arrays (copying, through the share)",
        ),
        "gives": (f"{HA}: solar expected today, still to come, tomorrow, power now",),
    },
    "network": {
        "role": "processor",
        "reads": ("what the UniFi gateway log and Pi-hole see",),
        "gives": ("notifications: a new device on the network",),
    },
    "unifi": {
        "role": "source",
        "reads": ("the UniFi gateway's syslog (UDP, from the home network)",),
        "gives": (
            "devices joining and leaving, firewall decisions, and advisory firewall-block suggestions on the Ubiquiti page",
        ),
    },
    "pihole": {
        "role": "source",
        "reads": (
            "Pi-hole's query log, network table and groups (its v6 API, on the home network)",
            "HaGeZi's manufacturer tracker lists (to recognise what gets past Pi-hole)",
        ),
        "gives": ("each device's lookups, suggested blocks",),
        "controls": (
            "Pi-hole: blocks the domains you tick, for one device or one of your groups, only when you press Add to Pi-hole (Undo takes them back)",
        ),
    },
    "discovery": {
        "role": "processor",
        "reads": ("the IEEE register of MAC address prefixes (weekly)",),
        "gives": ("what each device probably is, and the module that would suit it",),
    },
    "energyflow": {
        "role": "processor",
        "reads": (
            f"{HA}: the long-term energy statistics you pick (solar, grid, battery, house, car, heat pump)",
        ),
        "gives": ("a flow drawing and hourly figures for the tariff comparison",),
    },
    "planner": {
        "role": "processor",
        "reads": (
            f"{HA}: the house's use statistic, the plan, the charger and car sensors, the battery and grid entities",
        ),
        "gives": (
            "notifications: the planner's month",
            f"{HA}: the Car charging device (the decision and why, the car's battery, and its charge target, boost and low level, which Home Assistant can change)",
        ),
        "controls": (
            'the car charger: start and stop, only with "act" ticked and the switch on Auto',
        ),
    },
    "tariffs": {"role": "processor", "reads": ("Octopus Energy's public tariffs",)},
    "conditions": {"role": "processor", "reads": (), "gives": (f"{HA}: trip conditions",)},
    "vehicles": {"role": "processor", "reads": ()},
    "vehiclechecks": {
        "role": "source",
        "reads": ("DVLA Vehicle Enquiry Service", "DVSA MOT history"),
        "gives": (f"{HA}: tax and MOT",),
    },
    "shopping": {
        "role": "processor",
        "reads": (
            "KitchenOwl (your list)",
            "Sainsbury's and Ocado prices (the supermarket service)",
        ),
    },
    "here": {"role": "output", "reads": ()},
    "homemap": {"role": "output", "reads": ("Places, trips and vehicles", "Road corridors and events", "Fuel, charging, stations and stops", "Floods, power cuts and works", "Local events and areas"),
                "gives": ("the knowledge graph: World Assistant's home map",)},
    "buzz": {"role": "source", "reads": ("Bluesky (public post search)", "GDELT and the Guardian (news coverage counts)", "Here (transport, roads, flood and power)"),
             "gives": ("notifications: an area has read its history; an alert for areas and trips you switch on",)},
    "subject": {"role": "output", "reads": ("Wikidata and Wikipedia (public figures, organisations, places)", "Who is behind a place", "Social chatter", "Here")},
    "enrich": {"role": "source", "reads": ("Companies House (API)", "Charity Commission (API)", "planning.data.gov.uk", "The Guardian Open Platform", "GDELT")},
    "crime": {"role": "source", "reads": ("data.police.uk", "Nomis (populations)")},
    "epaper": {
        "role": "output",
        "reads": ("the assistant's answers (each panel is a tool)", "a screen's own sensors and buttons, as it sends them",
                  f"{HA}: its address and token, to run what a button is set to"),
        "gives": ("a picture for an e-paper screen (800 by 480, black and white), and TRMNL's own-server calls",
                  f"{HA}: each screen's temperature, humidity, outdoor sensor, battery and signal (MQTT discovery)"),
        "controls": (f"{HA}: the scene, script or button a screen's button is set to run, or the switch or light it toggles",),
    },
    "household": {
        "role": "processor",
        "reads": ("the dates other modules know (a car's MOT and tax)", "who is acting (app.people)"),
        "gives": ("notifications: household jobs due, to each person's own topic",),
    },
    "inbox": {
        "role": "processor",
        "reads": ("the shared mailbox (IMAP, read-only), with emails forwarded by the people allowed to",
                  "their attachments and the links on trusted sites", "a model, if one is chosen (yours, the bundled Ollama, or an API)"),
        "gives": ("events as calendar invitations, things to do on Home and life, items on the shopping list",
                  "notifications: an email received, things to review, the week ahead"),
    },
    "scans": {
        "role": "source",
        "reads": ("the printer: the pages scanned to World Assistant on its panel (WS-Scan)",),
        "gives": ("letters for the shared inbox to read: events, things to do and filing suggested on the Scans tab",
                  "notifications: post scanned, and post waiting more than a week to be filed"),
    },
    "properties": {
        "role": "processor",
        "reads": ("the inbox: emailed, pasted and scanned documents' words (postcodes and meter numbers)",),
        "gives": ("the houses looked after, each with its documents and its bills compared",),
    },
    "menus": {
        "role": "processor",
        "reads": ("KitchenOwl: your recipes",),
        "gives": ("menus of courses for a number of guests, a menu card and a cooking schedule to print",),
        "controls": ("KitchenOwl: the meal planner and shopping list, when you put a menu there",),
    },
    "cards": {
        "role": "processor",
        "reads": ("dates of birth on the People page", "the shared calendar, and events accepted from emails and scans (Inbox)", "pictures you upload, or choose from PhotoPrism",
                  "your printer: its papers and trays (IPP)"),
        "gives": ("an offer on Home to make a card for a day coming up", "greetings cards to print on A4, as a PDF with lines to cut and fold on"),
        "controls": ("your printer, when you press Print (on your own network)",),
    },
    "photoprism": {
        "role": "source",
        "reads": ("your own PhotoPrism: its photos, and the names given to faces (when you look for one)",),
        "gives": ("photos to choose from, by person or by words (Cards)",),
    },
    "nutrition": {
        "role": "processor",
        "reads": ("GOV.UK: McCance and Widdowson's food tables (CoFID)", "KitchenOwl: your recipes and meal planner"),
        "gives": ("the nutrition of a serving of each recipe, and of the coming week's planned meals",),
    },
    "recipes": {
        "role": "processor",
        "reads": ("scanned pages you mark as a recipe", "a model, the one chosen on the Inbox page"),
        "gives": ("recipe drafts in grams and °C, with their book and pages, to check on the Recipes page",
                  "notifications: a recipe ready to check, or not read"),
        "controls": ("KitchenOwl: recipes you send (private to your household)",),
    },
    "archive": {
        "role": "output",
        "reads": ("the letters and emails accepted for filing",),
        "gives": ("documents in Paperless-ngx with their sender, kind, date, people and review date",
                  "notifications: records due for review (admins, monthly)"),
        "controls": ("Paperless-ngx: documents filed, and deleted when you destroy a record",),
    },
    "schools": {
        "role": "source",
        "reads": ("Get Information about Schools (the Department for Education's register)",
                  "Explore Education Statistics (school results and pupils)"),
        "gives": ("schools near a place, and one school's results and pupils, on Here, Tell me about and the assistant",),
    },
    "bigevents": {
        "role": "source",
        "reads": ("OpenStreetMap (Overpass): big venues around home and car parks near a point",
                  "the club, league and venue fixture calendars you add", "TfL roads: special-event warnings"),
    },
    "gazette": {
        "role": "source",
        "reads": ("The Gazette: company and place notices (Open Government Licence; never notices about people)",),
    },
    "food": {
        "role": "source",
        "reads": ("Food Standards Agency: hygiene ratings, allergy alerts and recalls",),
        "gives": (f"{HA}: food alerts",),
    },
    "wishlist": {
        "role": "source",
        "reads": ("Aldi and Lidl special offers", "Shops' product pages you link: prices", "Shops' product sitemaps: suggestions"),
        "gives": (f"{HA}: wishlist matches", "notifications: a wish at your price or its lowest yet"),
    },
    "bikes": {
        "role": "processor",
        "reads": (
            "Garmin Connect (your rides, Personal API)",
            "GOV.UK product recalls",
            "BikeRegister",
        ),
        "gives": ("notifications: bike batteries, parts due, firmware",),
    },
    "outdoors": {
        "role": "source",
        "reads": ("GO Outdoors, Decathlon and other shops' prices",),
        "gives": (f"{HA}: outdoor gear prices",),
    },
    "graph": {"role": "output", "reads": ("Neo4j (the optional graph container)",)},
    "routing": {
        "role": "processor",
        "reads": ("Valhalla (the optional routing container, OpenStreetMap)",),
        "gives": ("road routes for trips, so conditions and fuel follow them",),
    },
}


def flow(m: Any) -> dict[str, Any]:
    """A module's role, inputs, outputs and controls in full: what it declares, plus what its declaration already
    says (the modules it uses, its pages, its assistant tools)."""
    inputs = list(m.reads) + [f"module: {x}" for x in (*m.needs, *m.uses)]
    pages = [label for _sec, _pid, _path, label in m.tabs] or [
        p for p in m.prefixes if not p.startswith("/v1")
    ]
    outputs = [f"page: {p}" for p in pages] + list(m.gives)
    if m.tools:
        outputs.append("assistant: " + ", ".join(m.tools))
    if any(p.startswith("/v1") for p in m.prefixes):
        outputs.append("API: " + ", ".join(p for p in m.prefixes if p.startswith("/v1")))
    return {"role": m.role, "inputs": inputs, "outputs": outputs, "controls": list(m.controls)}
