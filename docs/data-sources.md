# Data sources

Check each provider's current terms before relying on this; the notes below are a summary,
not legal advice.

| Source | Used for | Access | Limits and notes |
|--------|----------|--------|------------------|
| **National Highways** (DATEX II v3.4 JSON, `api.data.nationalhighways.co.uk`) | Closures, speed managed areas, message signs | Subscription key, header `Ocp-Apim-Subscription-Key` | 10 calls a minute per key (the app uses 8). Closures and speed have no area filter, so they are fetched network-wide and filtered locally. Signs accept a bounding box. Speeds are in km/h. Check the provider's terms for reuse. |
| **Fuel Finder** (GOV.UK, `fuel-finder.service.gov.uk`) | Station details and fuel prices | OAuth client credentials | UK IP addresses only. 100 requests a minute, one at a time. Repeated failed logins cause a 5 minute lockout. Open Government Licence v3.0. The guidelines ask that the raw feed is not passed on, so this project stores it privately and exposes only derived answers. |
| **GRIDSERVE** (`api.gridserve.com/ocpi/v1`) | EV charging sites, each charger's live status, connectors and power, prices | Key in an `ec-subscription-key` header | Open data under the Public Charge Point Regulations 2023. Read hourly (about 2 MB each time). OCPI objects in a bare list. |
| **Transport for London** (Unified API, `api.tfl.gov.uk`) | Departures at a station or stop (`StopPoint/{id}/ArrivalDepartures`), line status | Optional free app key (`app_key`) | Works without a key at a low rate. Departures are cached for 30 seconds. Times with no zone are read as UK local time (`WA_TFL_NAIVE_TZ`). Check TfL's terms for reuse. |
| **Skiddle** (`skiddle.com/api/v1`) | Events near a place: gigs, club nights, comedy, theatre, sport and more | Free API key (secret `skiddle_api_key`), sent as `api_key` | Not stored: results are cached for 10 minutes. No numeric rate limit is published, so calls are limited to 30 a minute. Skiddle publishes no terms of use for the API that we found; read them when you apply for the key and keep the "Source: Skiddle" credit and the link to each event. Their web-api notes were archived in April 2024. `python -m app.modules.events.sources.skiddle.probe LAT LON` shows the real response. |
| **Data Thistle** (`api.datathistle.com/v1/events`) | The UK's live-events listings: theatre, comedy, gigs, exhibitions, family days out, festivals | Free tier: register at [api.datathistle.com](https://api.datathistle.com/) and request a token (secret `datathistle_token`, sent as a Bearer token). **The token lasts 30 days**: save the refresh token too (`datathistle_refresh_token`), and World Assistant renews both every 25 days (`auth.datathistle.com/v1/refresh`), and at once if the access token is refused; a failed renewal shows on the Events page | 1,000 requests a month on the free tier, so World Assistant stops at `WA_DATATHISTLE_MONTHLY_LIMIT` (900), asks once per area per 12 hours for the next fortnight and filters that for every search there, and leaves Data Thistle out of Home Assistant's repeating location refreshes. Its terms: kept at most 24 hours (12 here), never stored; Data Thistle is credited with a link, with its add-an-event page. `python -m app.modules.events.sources.datathistle.client LAT LON` shows the real response. |
| **what3words** (`api.what3words.com/v3`) | The three words for a 3 m square, and the square for three words: shown on Here and in its data, and typed into Here's box instead of a postcode | Free plan: register at [accounts.what3words.com](https://accounts.what3words.com/select-plan) (secret `what3words_api_key`, sent in the `X-Api-Key` header) | Words for a place: unlimited (fair use), so asked for every Here look-up. Words to a place: 100 a month on the free plan, so counted per month and refused at `WA_WHAT3WORDS_MONTHLY_LIMIT` (90). what3words suggests a paid plan once a project is live. `python -m app.integrations.what3words.client LAT LON` or `... a.b.c` (that one uses one of the 100) shows the real answer. |
| **Polleninformation** (`polleninformation.at/api/forecast/public`) | Pollen by allergen (birch, grasses and so on) and allergy risk, today plus three days, for any saved place; set `WA_POLLEN_COUNTRY` (default `GB`) | Free personal API key (secret `pollen_api_key`), requested through the contact form on polleninformation.at/en/data-interface; sent as `apikey` | **The key allows only 40 requests a day** (`Too many requests. Maximum 40 requests per day`), so every call draws from one daily budget of 36 (`WA_POLLEN_DAILY_LIMIT`, counted per UTC day). A fetch returns four days, so results are cached per location for the day and stored lattice points are read by date for up to four days. A worker job refreshes the stalest points of a lattice of about 51 across Britain, 12 per run, twice a day (10 s apart; table `pollen_grid`), keeping 6 requests back for other uses, for Home Assistant's pollen map and nearest-point lookups. A worker job fetches for every saved place once a day and keeps one value per place, day and pollen for 90 days (table `pollen_reading`, included in backups) for the graphs on `/pollen`. **Non-commercial use only**, and public apps must credit "Austrian Pollen Information Service, www.polleninformation.at" (shown on `/pollen`). `python -m app.modules.pollen.sources.pollen.probe LAT LON` shows the real response. Each probe uses one of the day's 40 requests. |
| **Ticketmaster** (Discovery API v2, `app.ticketmaster.com/discovery/v2`) | Concerts, sport, theatre and shows near a place | Free consumer key (secret `ticketmaster_api_key`; the consumer secret is not needed), sent as `apikey` | Default quota 5,000 calls a day and 5 a second; we allow 240 a minute and cache results for 10 minutes. Not stored. Read their API terms of use and keep the link to each event. Types with no Ticketmaster equivalent (club nights, pubs) are not searched there. `python -m app.modules.events.sources.ticketmaster.probe LAT LON` shows the real response. |
| **National Rail** (Darwin, via the Rail Data Marketplace Live Departure Board) | Live departures for any station in Great Britain, by three-letter code (e.g. `SNL`) | Marketplace consumer key (secret `nr_access_token`), sent as `x-apikey` | Cached for 30 seconds. No station-name search on the marketplace. `WA_NR_BASE_URL` overrides the endpoint. |
| **Code-Point Open** (Ordnance Survey, `api.os.uk/downloads`) | Every UK postcode with a position (about 1.7 million), held locally | None expected for this open product; `WA_CODEPOINT_URL` can carry a key if OS asks for one | About 25 MB, published quarterly. Checked daily, downloaded when the table is empty or a month old. Open Government Licence with OS and Royal Mail attribution (below). Not verified against the live service from where this was written: see [docs/postcodes.md](postcodes.md). |
| **Boundary-Line** (Ordnance Survey, `api.os.uk/downloads`) | Regions, counties and districts or boroughs (wards, parishes and constituencies if asked for), simplified, held locally | None expected for this open product | A large download, published in May and October, checked daily and reloaded only when missing or about five months old. Open Government Licence v3.0. `WA_BOUNDARY_KINDS` chooses the kinds; see [docs/boundaries.md](boundaries.md). Not yet verified against the live download. |
| **Open USRN** (Ordnance Survey, `api.os.uk/downloads`) | Every street's reference number (USRN) and line, held locally, **off unless `WA_USRN_POLL_ENABLED=true`** | None expected | A million and more streets. Reloaded when missing or a year old. Open Government Licence v3.0. Not yet verified against the live download. |
| **Bus Open Data Service** (DfT, `data.bus-data.dft.gov.uk`) | Live bus positions (SIRI-VM) in a box around a place | Free key (secret `bods_api_key`), sent as `api_key`; register on the BODS site | Not stored; cached 10 seconds per area. Open Government Licence. Not verified against the live service from where this was written: see [docs/live-buses.md](live-buses.md). |
| **Transport for West Midlands** (`api.tfwm.org.uk`) | GTFS-Realtime trip updates: predicted times for every vehicle in the region | Free key from api-portal.tfwm.org.uk: `tfwm_app_id` and `tfwm_app_key`, sent as query parameters, over HTTPS | Not stored. Open Government Licence. Probe only so far (`python -m app.modules.tfwm.sources.tfwm.probe`); not verified against the live service. |
| **postcodes.io** | Postcode to coordinates when you add a place, for any postcode the local table does not know | None | Public service; only asked for a postcode Code-Point Open lacks (new ones appear between quarterly releases) or before the table has loaded. Give coordinates instead if you would rather not. |
| **Rail station codes** (`raw.githubusercontent.com`, davwheat/uk-railway-stations) | Every National Rail station's name, three-letter code and position | None | About 120 KB CSV, refreshed weekly. Open Database Licence (ODbL), credit in the list below. See [docs/naptan.md](naptan.md#rail-station-codes). |
| **NaPTAN** (DfT, `naptan.api.dft.gov.uk`) | Every bus stop, station and ferry terminal in Great Britain, with position | None | About 100 MB CSV, refreshed weekly (checked daily). Open Government Licence v3.0. See [docs/naptan.md](naptan.md). |
| **Octopus Energy REST API** (`api.octopus.energy`) | Unit rates for your electricity tariff; the account endpoint to find the tariff | Rates: none. Account: your API key (`octopus_api_key`) | Rates update through the day; tomorrow's appear mid-afternoon. See [docs/energy.md](energy.md). |
| **Octopus GraphQL API** (`api.backend.octopus.energy`) | Saving Sessions and whether you joined | Your API key (`octopus_api_key`) | Unofficial interface taken from the BottlecapDave Home Assistant integration; see [docs/energy.md](energy.md). |
| **TfL Unified API: road disruptions** (`api.tfl.gov.uk/Road/all/Disruption`) | Current and planned works, closures and incidents on London roads, with their position | Optional app key (`tfl_app_key`) | Fetched every 15 minutes. Powered by TfL Open Data. See [docs/tfl-roads.md](tfl-roads.md). |
| **Environment Agency flood monitoring** (`environment.data.gov.uk/flood-monitoring`) | Current flood alerts and warnings (England) and the boundary of each warned area | None | List updated every 15 minutes. Open Government Licence v3.0. No service guarantee; not a substitute for official warnings. See [docs/floods.md](floods.md). |
| **data.police.uk** (`data.police.uk/api`) | Street-level crime within a mile of a point (12 months, added up when asked), outcomes, the neighbourhood police team, its priorities and events: on Here and the `crime` tool | None | 15 requests a second on average (bursts of 30). Monthly, about two months behind. England, Wales and Northern Ireland (Scotland: British Transport Police only). Not stored: kept in memory for a day. Open Government Licence v3.0, credited where shown. `python -m app.modules.crime.crime LAT LON` |
| **data.police.uk, by borough** (`POST /crimes-street/all-crime` with a borough's outline) | The point's borough and its neighbours (Boundary-Line districts): crimes in the latest published month, for a year's rate | None | One request a borough a month, kept in memory once published. A month of more than 10,000 crimes is refused by the API (then per km² is not given for it). `python -m app.modules.crime.crime_areas LAT LON` |
| **ONS mid-year population estimates** (Nomis, `nomisweb.co.uk/api/v01/dataset/NM_2002_1`) | Each borough's population, for crimes per 1,000 residents | None | One request for the boroughs compared, kept a year. Open Government Licence v3.0 |
| **National River Flow Archive** (UKCEH, `nrfaapps.ceh.ac.uk/nrfa/ws/station-info`) | Each gauging station's usual flows (mean, Q95 to Q05), to say whether a river's flow now is low or high for there | None | One request for every station, kept a week. With the EA's live flow estimates (`parameter=flow`) |
| **GOV.UK search** (`www.gov.uk/api/search.json`, product safety alerts, reports and recalls) | Recalls naming the makers of your bikes and parts, for the bike garage | None | Weekly, one search per maker. Notices from the Office for Product Safety and Standards; Open Government Licence v3.0 |
| **FSA food hygiene ratings** (`api.ratings.food.gov.uk`, header `x-api-version: 2`) | Ratings of food businesses near a point: on Here and the `food_hygiene` tool | None | Looked up when asked, kept in memory six hours. Open Government Licence v3.0 |
| **The Gazette** (`thegazette.co.uk/all-notices/notice/data.json`) | Company notices (insolvency, struck off or restored) and place notices (planning, road traffic orders, environment, water, energy); never notices about people ([gazette](gazette.md)) | None (Open Government Licence v3.0) | One search per saved place and per known company each night, 21:00–07:00, one request every 10 seconds; 400 days kept |
| **FSA food alerts** (`data.food.gov.uk/food-alerts`) | Allergy alerts and product recalls, read each morning and matched against the KitchenOwl list and usual products (`/v1/food/alerts`, the Home Assistant sensor "Food alerts to check") | None | A handful a week; the last 60 days kept. A match by name says "check this". `python -m app.modules.food.food LAT LON` |
| **DVLA Vehicle Enquiry Service** (`driver-vehicle-licensing.api.gov.uk/vehicle-enquiry/v1/vehicles`) | Each vehicle's tax status and due date, MOT status and expiry | Key (secret `dvla_api_key`, header `x-api-key`), applied for on DVLA's developer portal | Checked each Monday and with Check now; the answer is kept with the vehicle |
| **DVSA MOT History API** (`history.mot.api.gov.uk`) | Each vehicle's MOT tests: result, mileage, advisories and defects; first MOT due; outstanding recalls | From DVSA's registration email, on the Modules page under its names there: API Key (`dvsa_mot_api_key`), Client ID (`dvsa_mot_client_id`), Client Secret (`dvsa_mot_client_secret`), TokenURL (`dvsa_mot_token_url`) and, if it is not `https://tapi.dvsa.gov.uk/.default`, ScopeURL (`dvsa_mot_scope_url`) | 15 requests a second, 500,000 a day; the client secret lasts two years, and an API key unused for 90 days is revoked (the weekly check keeps it alive). `python -m app.modules.vehiclechecks.vehiclecheck REG` |
| **Defra UK-AIR** (Sensor Observation Service REST API) | Air quality near each place, as Defra's Daily Air Quality Index (1 to 10), with the readings behind it | None | Read live and kept ten minutes. Open Government Licence v3.0. See [environment.md](environment.md). |
| **Environment Agency: rivers, rain and tides** (`environment.data.gov.uk/flood-monitoring`) | River levels and flows, rainfall and tide gauges near a place, with trends | None | Read live and kept ten minutes. Open Government Licence v3.0. |
| **UK Power Networks open data** (Opendatasoft API v2.1) | Power cuts and planned works near your places, and which areas they supply | Key optional for some datasets (`ukpn_api_key`, header `Authorization: Apikey`) | Faults every hour (15 minutes for alerts); datasets found by title. See [power.md](power.md). |
| **Garmin Connect Personal API** | Each rider's rides, their files (route, sensors and batteries) and weight, for the bikes | Each rider's own Personal API key, saved on the Bikes page | Daily sync, nothing written to Garmin. See [bikes.md](bikes.md). |
| **KitchenOwl** (your own, in the stack) | The family's shopping, wishlist and outdoors lists | Token (secret `kitchenowl_token`) | On your tailnet only. See [shopping.md](shopping.md). |
| **Sainsbury's and Ocado** (through the supermarket service) | Prices of the shopping list, delivery slots, filling a basket | Your own retailer logins | Unofficial and may break; personal use only. Never orders or pays. See [shopping.md](shopping.md). |
| **Aldi and Lidl product search** | Specialbuys and Middle of Lidl for the wishlist | None | Unofficial JSON searches their websites use; read gently, twice a week. See [wishlist.md](wishlist.md). |
| **GO Outdoors, Decathlon and Bikesy** | Outdoor gear and bike part prices | None | GO Outdoors' public Shopify JSON; a Decathlon page only when pasted in; Bikesy tag pages its robots.txt allows. See [outdoors.md](outdoors.md). |
| **GOV.UK bank holidays** (`www.gov.uk/bank-holidays.json`) | Days a weekday bus tracker rests and weekday timetables do not apply | None | Read daily. Open Government Licence v3.0. |
| **OpenStreetMap** via Geofabrik extract | Map data for Valhalla | Download | Open Database Licence: credit "© OpenStreetMap contributors" wherever routes are shown to others. |

## Credits and licences

This project only uses these services through their public or registered-consumer interfaces and is not
affiliated with, or endorsed by, any of them. Where a provider asks for a credit, the pages show it.

- **Polleninformation:** "Austrian Pollen Information Service, www.polleninformation.at". Non-commercial use
  only, and a hard limit of 40 requests a day.
- **Skiddle and Ticketmaster:** events link back to their pages; Skiddle results show "Source: Skiddle".
- **Transport for London:** powered by TfL Open Data (Open Government Licence v3.0 and TfL's terms).
- **Fuel Finder and National Highways:** public-sector data under the Open Government Licence where stated
  by the provider; the raw Fuel Finder feed is not redistributed.
- **Environment Agency:** "This uses Environment Agency flood and river level data from the real-time data
  API (Beta)." Shown in the flood popups on the map.
- **Ordnance Survey (Boundary-Line, Open USRN):** "Contains OS data © Crown copyright and database right 2026." Open Government Licence v3.0; the licence file inside each download is the authority.
- **Ordnance Survey (Code-Point Open):** "Contains OS data © Crown copyright and database right 2026.
  Contains Royal Mail data © Royal Mail copyright and database right 2026. Contains National Statistics
  data © Crown copyright and database right 2026." The licence file inside the download is the authority;
  use its wording if it differs.
- **Bus Open Data Service:** contains public sector information licensed under the Open Government Licence v3.0.
- **NaPTAN:** Department for Transport, Open Government Licence v3.0.
- **Rail station codes:** davwheat/uk-railway-stations, from Trainline EU's station list and its sources; Open Database Licence (ODbL). Credit to davwheat and Trainline EU. Downloaded, not redistributed.
- **OpenStreetMap:** © OpenStreetMap contributors (Open Database Licence), via Geofabrik extracts.
- **National Rail:** Darwin data through the Rail Data Marketplace, under its consumer terms.
- **Defra, the Environment Agency, the ONS, data.police.uk, the FSA, DVLA, DVSA, GOV.UK and the NRFA:** Open
  Government Licence v3.0 (the NRFA under its own open terms), credited where the data is shown.

If you run this yourself you agree to each provider's terms with your own key. Do not use it commercially
with a personal or non-commercial key, and keep within each provider's rate limits (the defaults do).

## Fuel Finder specifics

- Price units are pence per litre; values under 10 are treated as pounds and converted.
- Fuel codes: `E10` (standard petrol), `E5` (super), `B7_STANDARD` (diesel), `B7_PREMIUM`,
  `B10`, `HVO`.
- A response is a bare JSON list of up to 500 records per batch; a 404 on a batch number ends
  the pull; an empty 200 is a transient failure and is retried.
- A few stations have wrong coordinates. Anything outside a UK bounding box is flagged
  (`coords_ok = false`) and left out of queries.

## Your own network (the Network module)

- **The UniFi gateway's syslog:** sent by your own router to this server; nothing is fetched. Kept 30 days by default.
- **Pi-hole v6:** your own Pi-hole's API on your network, signed in with an app password you make. Read every minute;
  changed only when you press Add to Pi-hole.
- **HaGeZi's native tracker lists** ([github.com/hagezi/dns-blocklists](https://github.com/hagezi/dns-blocklists),
  GPL-3.0, by Gerd Hagezi): the manufacturers' tracker domains, fetched weekly from GitHub and used only to recognise
  a domain in the suggestions.

- **The IEEE MA-L register** ([standards-oui.ieee.org/oui/oui.csv](https://standards-oui.ieee.org/oui/oui.csv),
  public): which company each MAC address prefix belongs to, fetched weekly (about 4 MB) for Discovery.

## Not used yet (candidates)

- Live-traffic journey times from a routing provider (terms for personal use unchecked).
- Event calendars (race meetings, concerts) to predict heavy traffic.
- National Highways WebTRIS traffic counts.
