# The module SDK

A **module** is one area of World Assistant: fuel, the bus tracker, the bike garage. Every module lives in its own
folder, `app/modules/<id>/`, and talks to the rest only through a small, written interface: this page. The
interface is kept in code in `app/modules/sdk.py`, and `tests/test_module_boundaries.py` holds every module to it.
To add a module, read [contributing a module](contributing-a-module.md) first.

## Versions

The SDK has a version, `SDK_VERSION` in `app/modules/sdk.py`. A module says which version it was written for
(`Module(sdk=2)`); a module written for a newer SDK than the running World Assistant offers is not loaded, and the
log says to update World Assistant. Additions raise the version; nothing is taken away without a version that says so.

| Version | Release | What it added |
|---|---|---|
| 1 | 0.52.0 | the first: the rules, the published interface and the extension points below |
| 2 | 0.53.0 | the `startup` extension point; `Module.tabs` (its pages as tabs of a menu section); `Module.occasional` (jobs that run only at times); `app.localnet`, `app.mqtt`, `app.mqtt_config`, `app.ha_discover` and `app.modules.gate` in the published interface |
| 3 | 0.54.0 | `Module.role`, `reads`, `gives` and `controls` (what a module does with data, shown on the Setup page and in its README); `app.ha_stats` (Home Assistant's states and long-term statistics) and `app.ha_smb.read_config_file` (a file from Home Assistant's config folder) in the published interface |
| 4 | 0.83.0 | Two new extension points: `graph.contribute` (a module adds nodes and relationships to the knowledge graph) and `here.parts` (a module adds a part to the Here page); parts may carry expandable `sections` |
| 5 | 0.86.0 | `app.people` (`Person`, `current_person`) in the published interface and `Module.people` (`"ignore"` or `"aware"`): who is acting, from the core, never kept by a module |
| 6 | 0.88.0 | `app.clock` (now in UTC; today and zone from the one WA_LOCAL_TZ setting), `app.feeds` (`Pause`, `rate_limited`, `blocked`) in the published interface and `Module.feeds` (keyless outside sources that can be switched off or paused): a key or source switched off reads as not set; one that refuses us for asking too often is paused with the reason shown and comes back by itself, unless you switched it off |
| 7 | 0.95.0 | `Module.required`: whether a working install needs the module set up. Setup folds away the optional ones once the required are ready, and the command-line walk stops there |
| 8 | 0.96.0 | Devices and who may do what. `app.devices` (`Device`, `Range`, `describe_all`, `control`) and the `device.describe` and `device.control` points: a module describes its devices (kind, capabilities with the range of every level or target, warnings, what it serves) and the core checks a request and passes it to the owner, honouring a device's Automation switch and quiet hours for automatic callers. `app.house` (house settings several modules read, `Module.house`). `app.access` and `Module.access`: who may view and who may change each tool, page, key and act (declared only, not enforced yet). `Module.acts`: what a module does on its own, with its switch and whether it starts in shadow or off |
| 9 | 0.101.0 | `app.db` (`make_engine`: a module's own database engine with small, capped connection pools) and `app.ttlcache` (`BoundedDict`, `TTLCache`: caches that drop their oldest entries instead of growing for ever) in the published interface |
| 10 | 0.102.0 | `app.changes` (`mark`, `version`): a job that stored new data marks its topic, and a cache keyed on the topic's version drops its old copy at once instead of waiting for its time limit. The `bus.nearest_slot` point is gone: bus trackers are no longer sent to Home Assistant |
| 11 | 0.103.0 | The `listen` and `unlisten` points: long-lived connections run in their own process (`wa-listeners`), not in the api. `startup` is now for work that must be in the api |
| 12 | 0.104.0 | `app.logship` (`load`, `save`, `clean`, `send_test`): where the logs are sent, a syslog server of your own or the bundled one |
| 14 | 0.109.0 | The `household.due` point (a module offers dates something must be done by, for Home and life) and the `household.checks` point (a way a job ticks itself off, such as the menu being planned in KitchenOwl); `app.people.everyone` (the household's people: id, name, role) and `app.notify.send(person=...)` (to that person's own topic) |
| 16 | 0.160.0 | The `mqtt.needed` point: a module says when it cannot work without the MQTT broker, and Setup then counts the broker as required |
| 17 | 0.161.0 | More groups for `category` (`GROUPS` in `app/modules/model.py`: the wizard, Setup and Modules all use the one set). Reading a declared module's tables is allowed, with the rule on its off switch below; `tests/test_module_tables.py` checks the declaration |
| 18 | 0.164.0 | The `apps` point: a module that brings a web app of its own puts it on the Apps page |
| 19 | 0.165.0 | `app.actions.did(engine, module, what, why, ...)`: a module that changes something in the house notes what and why where it sends the command, and it shows on Activity. `?settings` on a page shows only its `data-setup` blocks |
| 21 | 0.169.0 | The `apps` point may give `inner`: the address the server itself reaches the app at (its container's name), for finding its logo. It is never shown |
| 22 | 0.171.0 | The `home.today` point: what a module puts on Home, as something that needs somebody or as part of a day |
| 20 | 0.168.0 | `app.xlsx`: reading a small published spreadsheet (.xlsx), moved from the schools module |
| 13 | 0.108.0 | The `subject.sections` point: a module adds what it knows about a "Tell me about" subject (a company by its Companies House number, or a place by its position) as sections, shown as findings with their items under them |

## What a module does with data

Every module says what it does with data, on its declaration:

- `role`: **source** (fetches from outside), **processor** (works from what other modules and Home Assistant hold)
  or **output** (gets things to you). Most do a little of each; the role is the main one.
- `reads`: outside services, devices on the home network and Home Assistant. The modules it uses come from `needs`
  and `uses` and are not repeated.
- `gives`: Home Assistant entities, notifications and anything else that leaves World Assistant. Its pages and
  assistant tools come from `tabs`, `prefixes` and `tools`.
- `controls`: what it changes in the real world (a charger, an air conditioner). Empty for most.

The Setup page shows them under each module, and its README lists them. `tests/test_module_flows.py` checks them
against the code: a module that sends notifications, publishes to Home Assistant, reads Home Assistant or commands a
device must say so. The built-in modules' entries are one table in `app/modules/flows.py`.

## The rules

1. **The core never imports a module.** When the core needs something a module has (an assistant tool, a map layer,
   a key test), the module **provides** it at an extension point, and the core asks the registry
   (`registry.provided(point)`, `registry.provider(point)`). A missing or switched-off module simply provides
   nothing.
2. **A module imports only:**
   - the core's published interface (below);
   - its own folder;
   - the modules it declares: in `needs` (it cannot work without them, and they are switched on with it) or `uses`
     (it uses them when they are there, and must cope when they are not).
3. **A module may ask who is acting, or not care, and never keeps user details.** The core alone knows the people who use
   World Assistant (`app.people`). A module that wants to know who is acting declares `Module(people="aware")` and
   calls `current_person(request)`; one that does not care declares nothing. Either way it does not store names, logins,
   credentials or anything that identifies a person: at most the opaque `Person.id`, as a reference. It never reads
   the person table. `tests/test_module_boundaries.py` enforces all three.
4. **Everything a module adds is declared** in its `Module(...)` (`app/modules/builtin.py`): routes, jobs, keys,
   tools, what it needs and uses, and what it provides. A module never edits a core list.

## The core's published interface

| Core module | What a module uses it for |
|---|---|
| `app.config` | settings (`get_settings`) and their defaults |
| `app.auth` | `require_token`, the dependency every `/v1` router uses |
| `app.places` | saved places: `place_or_default`, the default place |
| `app.geo` | postcode lookup (postcodes.io, or a module's local table) |
| `app.geoquery` | distance SQL for PostGIS (`POINT`, `within_sql`, `distance_km`) and `haversine_km` |
| `app.corridor` | a route's corridor (centreline and buffer) |
| `app.ratelimit` | the shared rate limiter for outside services |
| `app.jobs` | recording a worker job's run, so Settings shows when it last worked |
| `app.secretstore`, `app.keys` | reading a secret, and the Modules page's view of one |
| `app.notify`, `app.notify_jobs` | phone notifications: `send`, `sent`, `settings`; `send_many` and `page_link` |
| `app.ha` | Home Assistant shapes (`Device`, `Sensor`, `Image`) |
| `app.assistant_base` | `Tool` and its helpers, for assistant tools |
| `app.pagestyle`, `app.themes`, `app.whereami` | the page shell (`themed`), theme tokens, the shared place picker |
| `app.map_layers` | `near_rows` and `point_feature`, for a map layer of the module's own |
| `app.setup_checklist` | the Setup page's states, for a setup check |
| `app.bankholidays` | UK bank holidays |
| `app.integrations` | shared clients: what3words, Ordnance Survey GeoPackage reading |
| `app.logging`, `app.version` | log formatting, the running version |
| `app.modules.model`, `app.modules.registry` | `Module` and `Job` to declare a module; what other modules provide |
| `app.localnet` | `private_peer`, `proxied`: who connected, for an endpoint only the home network may use |
| `app.mqtt`, `app.mqtt_config` | publishing to the MQTT broker Home Assistant reads; the broker's settings and a client, to listen |
| `app.ha_discover` | `ha_api` (Home Assistant's address and token, when set) and `live_states`, to read its states |
| `app.modules.gate` | `is_enabled`: whether a module is switched on (a websocket, which the gate does not cover) |

Anything else in the core is its own business and may change between releases.

## Extension points

A module plugs in with `provides={"<point>": "app.modules.<id>.<file>:<name>"}`.

| Point | What the module gives |
|---|---|
| `assistant.tools` | a list of `Tool`: its assistant tools (MCP and Siri) |
| `key.test` | `async (settings) -> (ok, message)`: a live check that its key works |
| `setup.check` | `async (settings) -> dict`: a line on the Setup page's "Your setup" list |
| `mqtt.needed` | `async (engine) -> str`: what the module needs the MQTT broker for, or `""` when it works without one as set up now |
| `apps` | `async (engine) -> list` of `{id, name, url, about, who}`: web apps the module brings, for the [Apps page](menu.md#apps). `url` is what a browser opens, `who` is `"everyone"` or `"admins"`; an empty list when not set up |
| `home.today` | `async (engine, who, start, days) -> list` of `{day, what, note, time, link, page}`: what the module puts on [Home](menu.md#home). `day` is `YYYY-MM-DD`, or `None` for something that needs somebody now; `page` is the optional menu page it lives on. Asked each time Home opens and given five seconds, so answer from what is stored; raise if it cannot be read (Home then says so) |
| `startup` | `async (app) -> None`: start work that must run in the api once it is up (a server the device connects to on the api's port). Two api processes run during an update, so take a Redis lease if only one may run it. A listener goes at `listen` instead |
| `listen` | `async (app) -> None`: start a long-lived connection (an MQTT subscription and the like) in the `wa-listeners` process (`app.state.engine`, `app.state.redis`). Take a Redis lease so only one copy listens: the api starts the same listeners when that process is not running. State another process needs (whether it is connected) goes in Redis, and a settings change reaches it through `app.changes` |
| `unlisten` | `async () -> None`: stop what `listen` started |
| `shutdown` | `async () -> None`: close its own connections when the api or worker stops |
| `ha.energy_device`, `ha.energy_retired` | the Home Assistant energy device, and the sensors it no longer publishes |
| `ha.pollen_map` | `(points) -> svg`: the pollen map image for Home Assistant |
| `map.ev`, `map.live_buses` | the map's EV charger and live bus layers |
| `fuel.canonical` | `(text) -> fuel code or None`, for the map's fuel names |
| `naptan.station_types` | the stop types that count as stations on the national map |
| `postcodes.local` | `async (engine, postcode) -> Located or None`: a local postcode table |
| `corridors.save`, `corridors.rematch` | keep a routed trip's corridor, and match stored events to every corridor |
| `corridors.list`, `corridors.delete` | the corridors a module saved under its own source word, and forgetting one of them (only its own) |
| `events.search` | `async (request, name, lat, lon, ...) -> events`: what is on near a point |

A new point is added to `POINTS` in `app/modules/sdk.py`, with the core code that asks for it, in the same change.

## Another module's API, and switching off
A module may call another module's API (from its code or its page) only when it declares that module: `needs` for one it
cannot work without, `uses` for one it copes without. `tests/test_module_cross_calls.py` holds every module to it. Every
page is told which modules are on: `window.WA_ON` (the ids) and `WA.has("enrich")`, true when that module is on (or when
it cannot be told). A control that needs a module you only `use` hides when it is off, rather than failing when pressed.
Prefer an extension point to reading another module's tables. Reading them is allowed only when that module is declared in
`needs` or `uses` (`tests/test_module_tables.py`), never writing them, and with the off switch respected: reference data
(postcodes, areas, stops) stays true while its module is off, but anything only its module keeps current (warnings,
closures, prices) must be left out while it is off (`app.modules.gate.enabled`).

## More of what a module declares

- **Menu tabs** (`tabs=(("bus", "buslog", "/buslog", "Route log"),)`): its pages as tabs of a menu section. The
  section is a menu page's id; that page stays the first tab.
- **Occasional jobs** (`occasional=("buslog",)`): of its `jobs`, the ones that run only at times (a morning window, a
  season). World Assistant watches every other job and tells you when one goes quiet for longer than it ever has;
  these it leaves alone.
- **Keys:** never a new secret file in `docker-compose.yml` (an update cannot create one, and a missing secret file
  stops the containers starting). A module's keys are saved on the Modules page; `tests/test_secrets_compose.py`
  enforces it.

## A module's folder

```
app/modules/<id>/
  README.md        written by scripts/module-readmes.py: what it does, needs, uses, provides; its files
  <id>.py          its API (an APIRouter under /v1/<id>), and the rules
  page.py          its pages, if it has any
  tools.py         its assistant tools (provides "assistant.tools")
  notify.py        its phone notifications
  sources/<name>/  each outside service it reads: client, normalise, store, sync, probe
```

## New installs

A new install starts from the essentials: the always-on core and the products' starting modules
(`app/products.py`, `start_modules`). The setup wizard asks what to add in bundles (`app/bundles.py`: every module is in
exactly one), and Settings → Modules switches any module on or off later. An install that was already in use
keeps every module it had on.
