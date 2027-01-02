# Architecture

World Assistant is a small Docker Compose stack on one server. A **worker** collects the outside world on a
schedule and keeps it in **Postgres**. An **API** answers from Postgres, and serves the web app. A **front door**
takes every request, so the API can be swapped for a new version without a gap. Everything else is optional and
added with a compose file.

## The stack

```mermaid
flowchart LR
  phone["Phone and browser<br/>(the web app)"]
  siri["Siri Shortcuts, scripts,<br/>AI assistants (MCP)"]
  subgraph stack["Docker stack on your server"]
    ts["wa-tailscale<br/>HTTPS on your tailnet"]
    door["wa-proxy (Caddy)<br/>front door, port 8010"]
    api["api (FastAPI)<br/>web app and /v1"]
    next["api, new version<br/>(only during an update)"]
    worker["worker (arq)<br/>scheduled jobs"]
    db[("wa-db<br/>Postgres + PostGIS")]
    redis[("wa-redis<br/>limits, caches, queue")]
    ntfy["ntfy<br/>phone notifications"]
    updater["wa-updater<br/>runs updates through Docker"]
    opt["Optional: Neo4j graph, Valhalla routing,<br/>supermarket pricing, KitchenOwl, OpenBao"]
  end
  outside["Public data services"]
  ha["Home Assistant<br/>(MQTT)"]

  phone -->|home network| door
  phone -->|anywhere| ts
  siri --> ts
  ts --> door
  ts -->|port 8443| ntfy
  door --> api
  door -.->|trial, then all| next
  api --> db
  api --> redis
  api --> opt
  api -.->|live, cached| outside
  outside --> worker
  worker --> db
  worker --> redis
  worker --> ha
  worker --> ntfy
```

| Container | What it does |
|---|---|
| `wa-proxy` | The front door (Caddy) and the only way in to the web app and API (port 8010). Tailscale and Traefik point at it too. It passes each request to the api and says who connected (`X-WA-Peer`), which the api believes only from this container. During an update it moves requests to the new version ([staged updates](runbook.md#staged-updates-no-gap)). |
| `api` | FastAPI. Serves the web pages and `/v1/*`, the assistant (`/v1/ask`, `/mcp`), settings, backups and updates, and the charger's built-in OCPP server. Answers from the database; asks a few live services (train boards, events, Here) when needed, with short caches. |
| `wa-listeners` | The long-lived connections: the car (OVMS over MQTT), the charger's MQTT bridge (ocpp2mqtt) and the Home Assistant command topics for the air conditioners and the Nest ([app/listeners.py](../app/listeners.py)). On an event loop of its own, so page traffic cannot hold them up. Each listener takes a Redis lease; if this container is missing or stopped, the api listens itself after 90 seconds. The charger's built-in OCPP server stays in the api, because the charger connects to the api's port. |
| `wa-logs` | The provided syslog server ([app/logstore.py](../app/logstore.py)): keeps the logs World Assistant sends it, when the Logs page says so, in daily files under the data folder, with a retention period ([runbook](runbook.md#sending-the-logs-to-a-syslog-server)). Idle otherwise. |
| `worker` | arq. Runs every scheduled job: polls the feeds that are stored, syncs Garmin rides, publishes Home Assistant sensors, sends notifications. The only writer of feed data. Records a heartbeat shown in Settings. |
| `migrate` | One-shot Alembic job before the api and worker start. Migrations only add ([migrations](migrations.md)). |
| `wa-db` | PostGIS Postgres, private to the stack. Anything with a position has an indexed geography column ([ADR 0007](adr/0007-postgis.md)). |
| `wa-redis` | Private, password protected, nothing saved to disk: the shared rate limiter, short caches, the job queue and heartbeat. Keys start `wa:`. |
| `wa-updater` | Runs updates: nightly when automatic updates are on, and within a minute of Update now. It drives Docker through the server's socket, publishes no port, and installs only signed releases ([runbook](runbook.md#the-updater-container)). |
| `wa-tailscale`, `ntfy` | Optional (`docker-compose.tailscale.yml`). World Assistant as its own device on your tailnet with HTTPS, and the ntfy server for phone notifications on port 8443 of the same device ([Tailscale](tailscale.md), [notifications](notifications.md)). |
| `wa-mqtt` | Optional broker, if Home Assistant has none ([Home Assistant](home-assistant.md)). |
| `wa-graph` | Optional Neo4j, rebuilt from Postgres, so it owns no data and is left out of backups ([graph](graph.md)). |
| `valhalla` | Optional routing engine: turns a trip into a road line ([ADR 0005](adr/0005-routing-engine.md)). |
| `kitchenowl`, `wa-supermarket` | Optional: the family shopping list (on its own tailnet address), and pricing at Sainsbury's and Ocado ([shopping](shopping.md)). |
| `openbao` | Optional key vault for the secrets ([OpenBao](openbao.md)). |
| `wa-syslog` | Takes the UniFi gateway's log on port 5514, from home-network addresses only ([network](network.md)). |
| `wa-modgate` | The module gate: the only thing a third-party module can reach ([outside modules](outside-modules.md)). |
| `scan-listener` | Optional: puts World Assistant on the printer's own panel, on port 6390 ([records](records.md)). |
| `paperless` (with `gotenberg`, `tika` and a broker) | Optional: the archive for filed letters and emails ([records](records.md)). |
| `ollama` | Optional: a model on this server that reads emails' wording ([inbox](inbox.md)). |
| `pocket-id` | Optional, on trial: passkey sign-in ([Pocket ID](pocket-id.md)). |
| `offsite` | Optional: copies the backups somewhere else ([backups](backup.md)). |

Published ports: 8010 (`wa-proxy`) and 5514 (`wa-syslog`) in the base file, and `wa-logs` on 127.0.0.1 only. The optional
broker (1883, 8883), ocpp2mqtt (3000) and scan listener (6390) publish theirs when added.

## Where the data comes from

```mermaid
flowchart LR
  subgraph stored["Collected on a schedule and kept (worker)"]
    roads["Roads: National Highways,<br/>TfL road works"]
    fuel["Fuel and charging:<br/>Fuel Finder, GRIDSERVE"]
    transport["Transport: TfL, National Rail,<br/>bus tracker, NaPTAN, BODS"]
    env["Environment: floods, rivers,<br/>air, pollen, tides, overflows"]
    home["Home: Octopus, UK Power Networks"]
    garage["Garage: Garmin rides,<br/>DVLA and DVSA, recalls"]
    shops["Shops: KitchenOwl, Aldi, Lidl,<br/>GO Outdoors, Decathlon, FSA alerts"]
    ref["Reference: postcodes, boundaries,<br/>streets, bank holidays"]
  end
  subgraph live["Asked when needed, cached briefly (api)"]
    boards["Train boards"]
    events["Events: Skiddle,<br/>Ticketmaster, Data Thistle"]
    crime["Crime and police,<br/>borough populations"]
    misc["what3words, postcodes.io,<br/>food hygiene"]
  end
  stored --> pg[("Postgres")]
  pg --> answers["Pages, API, assistant,<br/>Home Assistant, notifications"]
  live --> answers
```

Each source, with its key, limits and licence: [data sources](data-sources.md).

## How a request is answered

1. **In.** A request reaches the front door: from the home network on port 8010, or from anywhere through
   Tailscale's HTTPS address.
2. **Who is asking.** The api decides whether a token is needed from who connected: no token on the home network
   or for the web app on your tailnet, a token for everything else ([security](security.md#access)).
3. **Answer.** Endpoints read from Postgres, so a question never waits on a rate-limited service and still works
   when one is down. The few live services are cached for seconds to hours, and say so when unavailable.
4. **Pages.** A web page holds no data. It is a static page whose script calls the same `/v1` endpoints anyone
   can ([API reference](api.md)).

## How the data is kept

1. **Poll politely.** The worker fetches a feed through the shared rate limiter, normalises it, and upserts.
2. **Replace only on complete data.** A fetch that failed part-way never clears what is stored. Road events
   missing from a complete fetch are marked cleared, not deleted; fuel prices are applied only when the fetch
   covers at least 90% of stations ([ADR 0002](adr/0002-polling-and-completeness.md)).
3. **Tag.** Road events are matched to your routes (corridors) by road number and distance
   ([ADR 0003](adr/0003-corridor-matching.md)). Things with a position are queried by distance with PostGIS.
4. **Keep the history.** Price changes, sign messages, bus timings, pollen, rides and services are kept, so
   trends can be shown.

## How an update runs

```mermaid
sequenceDiagram
  participant U as wa-updater
  participant D as Database
  participant F as Front door
  participant O as Running version
  participant N as New version
  U->>U: newest release, check its signature, back up
  U->>D: migrations (they only add)
  Note over O: still answering every request
  U->>N: start beside the running one
  U->>N: health and every page and endpoint
  U->>F: one request in five to the new version (2 min)
  U->>F: every request to the new version
  Note over O: stands by for 10 min, ready to take them back
  U->>N: new worker starts, old one finishes its jobs
  U->>F: requests back to the api service, now the new version
  U->>U: old images removed, result shown in Settings
```

If the new version fails any check before the last step, the front door sends everything back to the running
version, which has answered throughout. The update reports "rolled back" and nothing needs restoring. Releases are
built once by CI, signed and deployed by digest ([ADR 0004](adr/0004-immutable-releases.md)).

## Code layout

The core is `app/`; every module (an area such as fuel, buses or the bike garage) is a folder of its own under
`app/modules/`, with its API, pages, jobs, assistant tools and the outside services it reads. The core never imports
a module: modules plug in at declared extension points, and a test holds both sides to the
[module SDK](module-sdk.md).

```
app/
  main.py, worker.py, config.py              the api, the worker and settings
  auth.py, localnet.py                       who needs a token
  places.py, geo.py, geoquery.py, corridor.py   places, postcodes, distance queries, route corridors
  pagestyle.py, themes.py, look.py, whereami.py the page shell, menu, themes, the place picker
  assistant.py, assistant_base.py            /v1/ask and /mcp: the core's tools, and the tools' building blocks
  ha*.py, mqtt*.py                           Home Assistant: publishing, setup, locations and routes
  notify.py, notify_jobs.py                  phone notifications through ntfy
  map_layers.py, map_page.py                 the map, and its core layers
  backup*.py, autodeploy.py, status.py       backups, updates, status
  jobs.py, ratelimit.py                      job records and the shared rate limiter
  modules/                                   the registry (model, registry, sdk, builtin declarations) and:
    <id>/                                    one folder per module: README.md, API, pages, tools.py, notify.py,
      sources/<name>/                        and each outside service: client, normalise, store, sync, probe
migrations/versions/                         Alembic revisions
deploy/                                      the front door, updater image, Tailscale and Unraid files
scripts/                                     setup, deploy, staged rollout, updates, backups, CI checks
services/supermarket/                        the supermarket pricing service
```

Each outside service has the same shape: a **client** (HTTP, auth, paging, retries, rate limit), a **normalise**
module (pure functions from raw JSON to dataclasses), usually a **store** (SQL), and jobs for the worker. The
parsers are pure so they can be tested against small fixtures. Most have a **probe** that shows the real response:
`python -m app.modules.<id>.sources.<name>.probe`.

## The database

| Area | Tables |
|---|---|
| Your data | `place`, `trip`, `vehicle`, `ha_location` |
| Roads | `nh_event`, `nh_event_corridor`, `nh_sign`, `nh_sign_message`, `nh_corridor`, `tfl_road_disruption` |
| Fuel and charging | `fuel_station`, `fuel_price`, `fuel_price_change`, `ev_site`, `ev_evse`, `ev_tariff`, `ev_site_log` |
| People and access | `person`, `person_*` (email addresses, passkeys, codes, Pocket ID links, profiles), `household_school`, `api_client`, `audit_log`, `break_glass` |
| Buses and trains | `bus_tracker`, `bus_stop`, `bus_segment_obs`, `bus_anomaly`, `bus_target_day`, `bus_target_hit`, `bus_timetable`, `bus_position`, `bus_disruption`, `bus_disruption_point`, `buslog_*` (the route log), `tfl_board`, `tfl_station`, `tfl_station_part`, `tfl_station_alert`, `naptan_stop` |
| Environment | `flood_warning`, `flood_area`, `pollen_grid`, `pollen_reading` |
| Energy and power | `energy_rate`, `energy_session`, `ukpn_fault`, `ukpn_fault_history`, `ukpn_works`, `ukpn_place_area` |
| Events | `local_event`, `event_venue` |
| Bikes | `bike_rider`, `bike`, `bike_part`, `bike_set`, `bike_fit`, `bike_ride`, `bike_service` |
| Shopping | `shopping_match`, `shopping_search`, `wishlist_seen`, `outdoors_product`, `outdoors_price` |
| In the home | `ocpp_*`, `ovms_*`, `airstage_reading`, `nest_*`, `ecodan_*`, `sunsynk_*`, `room*`, `valve_change`, `house_sensor_reading`, `weather_hour`, `energy_usage`, `energy_hour`, `planner_*`, `solar_*` |
| Network | `net_*` |
| Home and life | `household_job`, `household_done`, `household_room`, `inbox_*`, `record`, `recipe_book`, `recipe_draft`, `menu`, `menu_course`, `menu_dish`, `property`, `property_doc` |
| Cards | `card` (a design and its picture), `card_occasion` (days coming up) |
| Nutrition | `nutrition_food` (the UK's food tables), `nutrition_choice` |
| Big events | `big_venue`, `fixture` |
| Looking things up | `enrich_*`, `buzz_*`, `gazette_*`, `web_fact`, `school`, `school_cache` |
| Reference | `postcode`, `boundary`, `usrn`, `rail_station` |
| Running it | `app_setting` (switches, mutes, update requests), `action_log` (what it did and why, kept 400 days), `app_logo` (your other apps' logos), `job_run` (kept 14 days), `notify_log` (each notification sent once), `adapter_state`, `raw_capture`, `app_log`, `xmod*` (third-party modules) |

## Design rules worth knowing

- **Upstream limits drive the design.** National Highways allows 10 calls a minute per key, shared by everything,
  so polling is slow and rate-limited in Redis. Other sources are treated the same way.
- **One writer per feed.** Only the worker writes feed data; the api is read-mostly.
- **Pages hold no data.** Every page calls the public API, so anything the web app shows, a script can ask for.
- **Pages use theme tokens, never colours.** A test enforces it, so every theme works in light and dark
  ([themes](themes.md)).
- **Migrations only add.** Removing or renaming takes two releases, so the running version keeps working during
  an update ([migrations](migrations.md)).
- **Releases are immutable and signed.** The server installs only a release whose signature verifies.
- **Checks at every layer.** Unit tests; a CI job that runs the whole stack and requests every page and endpoint;
  a CI job that updates the previous release in stages with requests running; and on the server, the same checks
  and a trial before a new version takes over.
- **Decisions are written down** in [docs/adr](adr/).

## Event loops

The api, the worker and the listeners each run on one asyncio event loop. While any piece of code runs without
pausing, nothing else in that process moves, so the rule is: wait on the network and the database, never compute
for long on the loop. Large files are read in a thread (`asyncio.to_thread`), imports hand control back between
batches, and answers are written to JSON by pydantic's compiled serialiser (every endpoint declares its return type,
which is what selects it).

`app/loopwatch.py` checks this in each process: a loop held up for more than 100 ms is logged as `the event loop was
blocked for … ms; running: …`, naming the requests or jobs in progress, and counted under `event_loop` in
`GET /v1/status/memory` (the api's own count). Each container sets `MALLOC_ARENA_MAX=2`, so the thread pool does not
hold far more memory than it uses.

Python suits this work: it waits on about sixty services and a database, and the heavy parts already run in compiled
code (PostGIS, Postgres, pydantic-core, the csv module). See the efficiency review in the project docs for the areas
considered for Rust and why none were moved.

