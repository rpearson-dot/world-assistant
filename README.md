# World Assistant

[![CI](https://github.com/rpearson-dot/World-assistant/actions/workflows/ci.yml/badge.svg)](https://github.com/rpearson-dot/World-assistant/actions/workflows/ci.yml)

**The thinking half of a smart home.** World Assistant started with what happens outside the house: the roads, buses
and trains, fuel and energy prices, floods, air and pollen, what is on nearby, the shopping, and the bikes and cars
in the garage. It now does the deciding inside the house too: when to charge the car, how the house's energy is
used and what it would cost on another tariff, the solar forecast, the charger, the car and the air conditioning.

**Home Assistant becomes the screen.** It shows what World Assistant works out, and keeps the switches people
reach for, such as the charger's Off/On/Auto. The planning, history and decisions live in World Assistant, where
they can be checked, tested and kept.

It runs on your own server, keeps its own history, and answers in one place: a web app on your phone, Home
Assistant sensors, Siri Shortcuts, an AI assistant, or a script. **Other people can add to it**: modules from their
own GitHub repositories run sealed off, with only what you agree to share.

## Why it exists

What happens outside the house is spread across dozens of public services. Each has its own key, limits, format and
quirks, and almost none keeps a history, so you can never ask *"is this normal?"*.

World Assistant sits in the middle:

- **It asks each service once, politely.** It keeps to every provider's limits, so ten questions do not mean ten calls.
- **It keeps what is worth keeping.** Road events, fuel prices, bus timings, pollen and bike rides are stored, so you
  get trends ("how often is the 7:42 late?"), not only "right now".
- **It answers about your places and journeys, not the whole country.** Is the M25 clear towards Brighton? Where is
  the cheapest E10 on the way? Is the river near home high? What is on this Saturday? Is the Reiver ready to ride?
- **It stays yours.** No account, no cloud service, no telemetry. Your places, trips and vehicles never leave your
  server, except what a feature you switch on needs to ask its service (a postcode for fuel prices, or an email's wording
  if you choose a cloud model to read it).

It is **UK-focused**, since most of its sources are British. It started on a home Unraid server, but nothing in it
needs Unraid.

## What it does

The web app (installable on a phone) has a page for each area. Everything is also available to Home Assistant,
the assistant and the API.

**Getting about**
- **Buses:** live bus tracking with on-time statistics, and live bus positions across Great Britain ([bus](docs/bus.md), [live buses](docs/live-buses.md)).
- **Trains:** departure boards from TfL and National Rail, and TfL station status, including closed lifts ([trains](docs/trains.md), [stations](docs/stations.md)).
- **Roads:** National Highways closures, speed limits and message signs, and TfL road works, with history. Each is tagged with the routes you use ([trip conditions](docs/trip-conditions.md), [TfL roads](docs/tfl-roads.md)).
- **Fuel and charging:** every UK forecourt's prices, cheapest near you or along a route, and GRIDSERVE chargers that are free now ([EV](docs/ev.md)).
- **Places, trips and the map:** your places and routes, everything with a position on one map, and **Here**: what is around you right now ([map](docs/map.md), [here](docs/here.md)).

**In the home**
- **Car charging:** World Assistant as the charger's own server (OCPP), with Off/On/Auto, every restart and fault recorded ([charger](docs/ocpp.md)); the car's own module (OVMS) for its battery and warnings ([car](docs/ovms.md)).
- **The planner:** when to charge the car (cheap rate, free hours, solar to spare, never from the house battery), decided every five minutes beside Home Assistant's plan until you let it act, with a monthly check in pounds; and how predictable your evenings are from the weather ([planner](docs/planner.md)).
- **Tariffs, solar and weather:** your real half-hourly use priced at every tariff today, with your battery moving use into each one's cheap hours ([tariffs](docs/tariffs.md)); the solar forecast and how far off it has been ([solar](docs/solar.md)); the weather and heating degree-hours ([weather](docs/weather.md)).
- **Air conditioning:** Fujitsu Airstage units controlled directly on your network, on the **In the home** page ([air conditioning](docs/airstage.md)).
- **Heating, inverter and energy flow:** a Nest thermostat, a Mitsubishi Ecodan heat pump, a Sunsynk or Deye inverter, and where the house's energy came from and went ([heating and energy](docs/heating-and-energy.md)).
- **Your network:** what each device does, from the UniFi gateway's log and Pi-hole ([network](docs/network.md)).

**Home and surroundings**
- **Energy:** your Octopus tariff's cheap and peak times, and Saving Sessions, for Home Assistant to run the battery from ([energy](docs/energy.md)).
- **Environment:** air quality, pollen, flood warnings, river levels and flows compared with normal, tides and storm overflows ([environment](docs/environment.md), [floods](docs/floods.md)).
- **Power:** UK Power Networks cuts and works near your places ([power](docs/power.md)).
- **Events:** what is on nearby from Skiddle, Ticketmaster and Data Thistle. You can mute events or words you never want to see.
- **Big events and parking:** matches and race days at the big venues near you from the calendars clubs publish, and car parks near a place ([big events](docs/big-events.md)).
- **Safety:** crime near a place compared with the neighbouring boroughs, and your local police team.

**Shopping**
- **Shopping list:** the family's KitchenOwl list priced at Sainsbury's and Ocado, ready to send to either basket. Nothing is ever ordered or paid for ([shopping](docs/shopping.md)).
- **Recipes and menus:** recipes from scans, emails and links into KitchenOwl, and menus with a timed plan ([recipes](docs/recipes.md), [menus](docs/menus.md)).
- **Nutrition:** energy, fat, sugars, fibre, protein and salt for a serving of each recipe, and for the week's planned meals, from the UK's food tables ([nutrition](docs/nutrition.md)).
- **Wishlist and outdoors:** Aldi and Lidl special buys, and outdoor gear prices at GO Outdoors and Decathlon ([wishlist](docs/wishlist.md), [outdoors](docs/outdoors.md)).
- **Food alerts:** allergy alerts and recalls checked against your shopping, and hygiene ratings nearby.

**Home and life**
- **Household:** the jobs the household keeps doing, daily to yearly, plus dates World Assistant already knows (a car's MOT and tax). Each can be assigned, reminds that person on their phone, and records who did it ([household](docs/household.md), [people](docs/people.md)).
- **Shared inbox:** school, club and shopping emails forwarded to one address, read for you. It suggests events (sent as calendar invitations), things to do and shopping, keeps each shop order as one card with what was substituted, and asks when a request is optional. Nothing is added until it is accepted. A model reads the wording if you choose one: bundled, your own, or Claude's ([inbox](docs/inbox.md)).
- **Scanned post:** World Assistant on the printer's own panel. Letters you scan are read like emails, and pages that are hard to read are shown, and can go to a vision model ([records](docs/records.md)).
- **Archive:** letters and emails you file, kept in Paperless-ngx with who sent them, who they are for and a review date by UK guidance. When the date comes: keep, keep longer or destroy ([records](docs/records.md)).
- **People:** a short profile for each person, and each school's term dates, for planning meals and school runs ([people](docs/people.md)).
- **Properties:** another home you look after, with its bills and letters tied to it ([properties](docs/properties.md)).
- **Schools:** every UK school and college from each nation's open list, with results for England ([schools](docs/schools.md)).

**Vehicles and bikes**
- **Vehicles:** cars and vans with tax and MOT from DVLA and DVSA, trip costs and range, and the car's own readings through OVMS ([car](docs/ovms.md)).
- **Bikes:** rides from Garmin, wear on every part, service lists, spares, and a battery summary for each bike, all in a game-style Garage ([bikes](docs/bikes.md)).

**Telling you and answering you**
- **Home Assistant:** sensors appear by themselves over MQTT, with ready-made dashboards ([Home Assistant](docs/home-assistant.md)).
- **Notifications:** alerts on your phone through World Assistant's own ntfy server: low batteries, parts due, flood warnings ([notifications](docs/notifications.md)).
- **Activity and apps:** what World Assistant did in the house and why, and a page of your other apps ([the menu](docs/menu.md)).
- **Assistant:** spoken-style answers for Siri Shortcuts (`/v1/ask`) and AI assistants over MCP (`/mcp`) ([assistant](docs/assistant.md)).
- **Knowledge graph:** an optional graph of how it all joins up, to explore on the Graph page ([graph](docs/graph.md)).

## Modules, including other people's

Everything World Assistant does is a **module**: fuel prices, the bus tracker, the planner. Each says what it is,
in plain words, on Admin → Modules → Setup: its role (a source, a processor or an output), what it reads, what it gives,
and what it controls in the real world. Each can be turned off on its own.

**Developers can write their own** in their own GitHub repository, and anyone can add one from Admin → Modules → 3rd party
modules by its address. A third-party module runs in its own sealed container:

- it reaches only World Assistant's module gate, so it has what its owner ticked (their home's location at the
  precision they choose, their places, chosen Home Assistant entities) and nothing more;
- its image must be signed by its own repository, carry proof of where it was built and a bill of materials, and
  pass a vulnerability scan;
- its updates install by themselves unless one asks for more or fails a check;
- removing it takes every trace and says so.

Start with the [guide for developers](docs/outside-modules.md) and the [example module](examples/outside-module/).

## How it fits together

```mermaid
flowchart LR
  you["You: phone, browser,<br/>Siri, AI assistant"] -->|home network or Tailscale| door["Front door<br/>(Caddy)"]
  door --> api["API and web app<br/>(FastAPI)"]
  api --> db[("Postgres + PostGIS<br/>your data and history")]
  worker["Worker<br/>(scheduled jobs)"] --> db
  sources["Public data services<br/>roads, fuel, transport, environment,<br/>energy, events, shops, Garmin"] --> worker
  api -->|asked live, cached| sources
  worker --> ha["Home Assistant<br/>(MQTT): the screen"]
  worker --> ntfy["Your phone<br/>(ntfy)"]
  home["In the home: charger (OCPP),<br/>car (OVMS), air conditioning"] <--> worker
  outside["Third-party modules<br/>(their own sealed containers)"] --> gate["Module gate<br/>(only what you agreed)"]
  gate --> db
```

A **worker** collects the feeds worth storing, on a schedule, and writes them to Postgres. The **API** answers from
the database, so a question never waits on a slow or rate-limited service, and still works when one is down.
Things that are only useful live (train boards, events) are asked for when needed and cached briefly. Every
request comes through a small **front door**, so an update can start the new version beside the old one and switch
over with no gap.

A **third-party module** reaches only the **module gate**, never the API, the database or your keys.

More: [architecture](docs/architecture.md).

## Getting started

You need a server with Docker and Compose. API keys are free and each is optional: a feature without its key says
it is not set up. Home Assistant is optional too.

```bash
git clone https://github.com/rpearson-dot/World-assistant.git && cd World-assistant
bash scripts/setup.sh
```

`setup.sh` asks where to keep the data, whether you use Home Assistant, and for each key (what it unlocks and where
to get it). It then starts everything and prints the address. Run it again any time to change an answer.

Then open `http://<server>:8010`. No token is needed on your home network while you set it up. **Settings** has a short setup wizard
and a list of what is working. Add your home on **Places** first, since it is the default place everywhere.

**Away from home:** never open the port to the internet. Add the Tailscale container instead (`setup.sh` asks). It
gives World Assistant its own `https://world-assistant.<tailnet>.ts.net` address for your phone, Siri and AI
assistants ([Tailscale](docs/tailscale.md)).

Is it for you? It suits you if you run a home server, live in the UK, and like owning your data. It is a personal
project, not a hosted service, not a navigation or safety system, and not affiliated with any data provider. Do
not rely on it where a wrong or late answer could hurt anyone.

## Keeping it up to date

- **Updates have no gap.** The new version starts beside the running one and is checked. It is then tried on one
  request in five, and takes over while the old one stands by. If anything fails, the old one carries on as if
  nothing happened.
- **Update now, or every night.** Admin → Modules → System → Updates has an **Update now** button and an **Update
  this server automatically** box (04:00). The updater container does the work. It installs only releases signed
  by this repository's release workflow, and takes a backup first.
- **By hand:** `bash scripts/deploy.sh`.

Details: [runbook](docs/runbook.md).

## Security in brief

- **Tokens:** from outside the home network every request needs a token. At home, and in a browser on your
  tailnet, the web app needs none ([what counts as home](docs/security.md#access)).
- **Secrets:** kept as files or in an optional key vault, never in the code or environment.
- **Containers:** the app runs as a non-root user, and there is an optional read-only, hardened profile.
- **Supply chain:** dependencies are pinned by hash, releases are signed with SBOMs, and every change is scanned.

More: [security](docs/security.md) and [SECURITY.md](SECURITY.md).

## Documentation

Start with the [documentation index](docs/README.md). The most used pages are:

- [Architecture](docs/architecture.md): how it is built, with diagrams
- [Runbook](docs/runbook.md): install, update, back up, troubleshoot
- [API reference](docs/api.md): every endpoint (and the live reference at `/docs` on your server)
- [Data sources](docs/data-sources.md): each feed, its key, limits, licence and credit
- [Changelog](CHANGELOG.md): what changed in each release

## Data and credits

The data comes from National Highways, GOV.UK Fuel Finder, Transport for London, National Rail, the Bus Open Data
Service, NaPTAN, the Environment Agency, Defra, the National River Flow Archive, Ordnance Survey, what3words,
data.police.uk, the ONS, the Food Standards Agency, UK Power Networks, Octopus Energy, GRIDSERVE, DVLA, DVSA,
Skiddle, Ticketmaster, Data Thistle, the Austrian Pollen Information Service, Garmin, and OpenStreetMap
contributors. Each stays under its own licence and terms ([data sources](docs/data-sources.md)). Raw feed data is
never committed to this repository.

## Development

```bash
pip install --require-hashes --no-deps -r requirements-dev.lock
ruff check . && pytest
```

Tests that need Postgres or Redis are skipped unless `WA_TEST_DATABASE_URL` and `WA_TEST_REDIS_URL` are set. CI
also runs the whole stack, requests every page and endpoint, and updates the previous release to the new code in
stages with requests running. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Licence

[MIT](LICENSE). No warranty. Third-party data stays under its own licence.
