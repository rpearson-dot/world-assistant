# Asking questions (MCP and Siri Shortcuts)

One set of tools answers short questions with a sentence that reads well aloud, plus the data
behind it. It is served two ways, with the same bearer token as the rest of the API.

A module that is switched off hides its tools. A client that may only read (Admin, Modules, System, Clients) is offered
the ones that change something but cannot use them. None of them spends money: `send_to_basket` fills a basket, topped up to
the list and never doubled, and you check out on the shop's own site or app.

**The shared inbox, scanned post and the archive** are read only, and only when "Let the assistant read what the inbox
added" is ticked in the Inbox's settings. The assistant is given what was recorded (titles, kinds, senders, dates, who it is for),
never what an email or letter says. Accepting, filing, keeping and destroying stay on the pages.

**When something is wrong with World Assistant**, ask `whats_wrong` first, then `read_logs` (`app/diagnose.py`). They read only its
own record of itself: the version, how the last update went, the self-check, jobs that fail, and warnings and errors. They change
nothing, and give no setting, key or household record. What looks like a secret, a private address or an email address is
blanked, but a log line can still quote a place or a name. Someone known not to be an administrator is refused.
`start_update` then puts a fix in: it is the **Update now** button, for the newest release only, and must be confirmed. It says no
while the car is charging unless told otherwise. `update_status` says how it is going.

Anyone with the API token can use these, through MCP or `/v1/ask`, so keep the token to people and assistants
you would let do them.

## The tools

<!-- tools: written by scripts/tools-doc.py -->
110 tools. An argument with a ? can be left out.

### Always there

| Tool | What it does | Arguments |
|---|---|---|
| `add_place` | **Changes something.** Saves a new place by postcode, coordinates or a described name, so other features can use it | `name`, `postcode`?, `lat`?, `lon`?, `query`?, `near_lat`?, `near_lon`?, `kind`?, `id`?, `replace`? |
| `add_trip` | **Changes something.** Saves and routes a trip between two saved places, for road conditions, chargers and cost | `from_place`, `to_place`, `name`?, `id`? |
| `bank_holidays` | The next UK bank holidays, and whether today is one | `count`? |
| `list_options` | Lists the saved places, vehicles, trips, train boards and bus trackers you can refer to |  |
| `read_logs` | World Assistant's own log lines, searched by words, module, how serious and how far back | `words`?, `module`?, `level`?, `hours`?, `limit`?, `full`? |
| `search_place` | Searches for a described place and returns candidates to pick from | `query`, `near_lat`?, `near_lon`? |
| `start_update` | **Changes something.** Installs World Assistant's newest release, or only looks for one | `confirm`?, `only_check`?, `while_charging`? |
| `update_status` | The version running, how an update is going, and how the last one went |  |
| `what_it_did` | What World Assistant changed in the house, when and why | `about`?, `days`?, `by_itself`? |
| `whats_wrong` | World Assistant's own faults: the last update, the self-check, failing jobs and recent errors with their cause | `hours`? |

### Around you

| Tool | What it does | Arguments |
|---|---|---|
| `air_quality` | Air quality near a saved place — the index and the pollutant readings behind it | `place`?, `km`? |
| `big_events` | Matches and concerts at big venues nearby, and your teams' games | `days`?, `km`?, `lat`?, `lon`?, `postcode`?, `place`? |
| `crime` | Street-level crime reported within a mile of a place over the last year, and the local police team | `lat`?, `lon`?, `postcode`?, `place`?, `months`? |
| `events_near` | Gigs, club nights, comedy, theatre, sport and more near a saved place | `place`?, `days`?, `type`? |
| `floods_near` | Environment Agency flood warnings and alerts covering a saved place | `place`?, `km`? |
| `food_alerts` | The FSA's latest allergy alerts and product recalls, and any matching your shopping | `check`? |
| `food_hygiene` | Food hygiene ratings of restaurants, takeaways and shops near a place; name one to look it up | `lat`?, `lon`?, `postcode`?, `place`?, `name`?, `miles`? |
| `here` | Everything about a point that isn't a saved place — stops, chargers, air, floods, events and more | `lat`?, `lon`?, `postcode`?, `words`?, `about`? |
| `parking_near` | Car parks near a place: fee, spaces, how to pay | `radius_m`?, `lat`?, `lon`?, `postcode`?, `place`? |
| `pollen` | Pollen levels and allergy risk near a saved place, today and the next three days | `place`? |
| `postcode` | Where a UK postcode is, or the nearest postcode to a saved place | `postcode`?, `place`? |
| `river_levels` | River levels and flow near a saved place, and the rain at the nearest gauge | `place`?, `km`? |
| `school_calendar` | Terms, holidays, INSET days and exam dates, from the school's own website | `id`?, `name`?, `url`? |
| `school_exam_boards` | Exam boards by subject, from the school's own website | `id`?, `name`?, `url`? |
| `school` | A school's register entry, results and pupils | `urn`?, `name`? |
| `schools_near` | Schools around a place, with their type, ages and size | `lat`?, `lon`?, `postcode`?, `place`?, `km`?, `phase`? |
| `storm_overflows` | Sewage spills near a saved place and on the watched rivers — which are discharging now or did recently | `place`?, `km`?, `rivers`? |
| `tides` | The nearest tide gauge to a saved place — the measured level and whether it's rising or falling | `place`?, `km`? |
| `watch_rivers` | **Changes something.** Sets which rivers' storm overflows to watch near home | `rivers` |
| `weather` | The weather at home now, today and the next days — temperature, rain, sun and how cold the evenings will be |  |

### Heating and cooling

| Tool | What it does | Arguments |
|---|---|---|
| `aircon_set` | **Changes something.** Turn an air conditioner on or off and set its mode, target temperature and fan | `unit`, `power`?, `mode`?, `target_c`?, `fan`? |
| `aircon` | Whether each air conditioner is on, its mode and target, and the temperature inside and out |  |
| `ecodan_status` | The Ecodan heat pump's hot-water tank temperature and target, and whether it's heating water |  |
| `nest_status` | The Nest thermostat's room temperature, target, and whether it's heating |  |

### Energy and solar

| Tool | What it does | Arguments |
|---|---|---|
| `best_tariff` | Which electricity tariff would cost least for this house's real use, and the saving |  |
| `bill_tariffs` | The cheapest tariffs for the house on the latest energy bill compared |  |
| `charging_plan` | What World Assistant would do with the car's charging now, and why |  |
| `electricity` | Electricity price now and next, the next cheap and peak times, and Saving Sessions | `hours`? |
| `energy_flow` | Where the house's energy came from and where it went | `days`? |
| `evening_demand` | How predictable the house's evening electricity use is from the weather, and tomorrow's likely use |  |
| `power` | Power cuts near a saved place, their street works, what supplies the place, or past cuts | `about`?, `days`?, `place`?, `km`? |
| `solar_battery` | Solar, house use, grid and battery now |  |
| `solar_forecast` | How much the solar panels should make today (and what's still to come) and tomorrow |  |
| `tariff_verdict` | Does moving to the recommended tariff hold up when use is re-planned for it? |  |

### Car and charging

| Tool | What it does | Arguments |
|---|---|---|
| `car_status` | The car's battery, range, charging, lock state and any warnings, from its OVMS module |  |
| `charge_now` | **Changes something.** Start charging the car straight away, ignoring the plan, until it is unplugged | `stop`? |
| `charger` | Whether the car charger is connected and charging, its power, and recent restarts, drops and faults |  |
| `ev_chargers` | GRIDSERVE EV chargers near a place, along a trip or by name: how many work and are free, how fast, and the price | `place`?, `trip`?, `name`?, `connector`?, `vehicle`?, `free_only`?, `km`? |
| `fuel_cheapest` | The cheapest fuel near a saved place | `place`?, `fuel`?, `radius_km`?, `brands`?, `supermarkets`? |
| `trip_cost` | Fuel or energy needed, and the cost, for a saved trip in a saved vehicle | `trip`, `vehicle` |
| `vehicle_checks` | Each vehicle's tax and MOT due dates, last MOT result and any safety recall | `vehicle`?, `check`? |

### Travel

| Tool | What it does | Arguments |
|---|---|---|
| `bus_disruptions` | Published bus disruptions near your places — diversions, closed stops, changes | `place`?, `line`?, `km`? |
| `bus_log` | Whether the 213 school-run recorder is running, and how today's data collection went |  |
| `bus_setup` | **Changes something.** Sets up tracking for a journey on a bus line — whether a bus gets you there in time | `line`, `board`?, `to`?, `arrive_by`?, `earliest`?, `return_earliest`?, `return_arrive_by`?, `name`?, `replace`?, `place`? |
| `bus` | The next buses at the stops near a place or postcode, or whether your tracked bus has made it | `tracker`?, `stop`?, `line`?, `radius_m`?, `place`?, `postcode`?, `lat`?, `lon`? |
| `live_buses_near` | Buses reporting their position near a place or postcode right now, anywhere in Britain | `place`?, `km`?, `line`?, `postcode`?, `lat`?, `lon`? |
| `road_conditions` | Road works, closures, incidents and flood warnings on a saved trip's route | `trip`?, `days`? |
| `road_disruptions_near` | TfL road works, closures and incidents near a saved place in London | `place`?, `km`? |
| `station` | A station's lines and facilities, what's closed there now (TfL), or stations near a postcode or place | `name`?, `postcode`?, `lat`?, `lon`?, `place`?, `km`?, `lifts_only`? |
| `stops_near` | The nearest bus stops, stations and other stops to a saved place | `place`?, `km`?, `kind`? |
| `train_stops` | The later stops of a train or London bus, with expected times | `board`, `time`?, `destination`?, `postcode`?, `lat`?, `lon`?, `place`? |
| `trains_home` | The next trains from the station nearest you to the station nearest home | `to`?, `count`?, `postcode`?, `lat`?, `lon`?, `place`? |
| `trains` | Next trains from a saved board or any National Rail, Tube, DLR, Overground or Elizabeth line station | `board`, `count`?, `postcode`?, `lat`?, `lon`?, `place`? |

### Shopping and meals

| Tool | What it does | Arguments |
|---|---|---|
| `add_to_list` | **Changes something.** Adds items to the family shopping list — several at once | `item`, `note`? |
| `clear_list` | **Changes something.** Empties the whole shopping list | `confirm` |
| `menu` | The menus you have made, or one menu's courses, guests and timing | `menu`? |
| `nutrition_week` | The coming days' planned meals with their energy, and the average day's nutrition | `days`? |
| `orders` | Recent orders at a shop, and which shopping-list items each covers | `retailer` |
| `outdoors_add` | **Changes something.** Adds something to the Outdoors list and prices it now | `name`, `link`?, `max_price`? |
| `outdoors_check` | Prices everything on the Outdoors list now and says what's got cheaper |  |
| `outdoors` | The family's Outdoors list, priced across several shops — price now, lowest seen, sales and drops | `name`? |
| `price_list` | Prices the shopping list now at Sainsbury's and Ocado and says which is cheaper | `fresh`? |
| `recipe_nutrition` | One serving of a KitchenOwl recipe: energy, protein, fat, sugars, fibre and salt | `recipe` |
| `recipes_to_check` | Scanned recipes still being read, ready to check, or not read |  |
| `send_to_basket` | **Changes something.** Puts the priced list's products into a shop's basket; nothing is ordered or paid | `retailer` |
| `shopping` | What's on the family shopping list, or what it last came to at Sainsbury's and Ocado | `about`? |
| `tick_off_order` | **Changes something.** Takes the items an order covers off the shopping list | `retailer`, `order`?, `include_name_matches`? |
| `wish_add` | **Changes something.** Adds something to the Wishlist and checks Aldi, Lidl and other shops for it straight away | `name`, `max_price`?, `must`?, `links`? |
| `wish_remove` | **Changes something.** Ticks something off the Wishlist; its history is kept | `name` |
| `wishlist_check` | Searches Aldi, Lidl and other shops now for everything on the wishlist |  |
| `wishlist` | Things to look out for in Aldi's Specialbuys, the Middle of Lidl and other shops — which are on sale now, and the best price | `name`? |

### Household and post

| Tool | What it does | Arguments |
|---|---|---|
| `cards_coming` | Birthdays and other days coming up that want a card | `days`? |
| `household_add` | **Changes something.** Put a new chore, bill or renewal on the household's list | `title`, `often`?, `date`?, `room`?, `anyone`?, `area`?, `notes`?, `lead_days`?, `for`? |
| `household_done` | **Changes something.** Mark a chore or bill as done | `job`, `room`?, `by`?, `note`? |
| `household_due` | What needs doing at home soon, and whose turn it is | `person`?, `everyone`?, `room`?, `days`? |
| `inbox_coming_up` | School and club dates and things to do, from the shared inbox | `person`?, `everyone`?, `days`? |
| `inbox_to_review` | Suggestions, choices and letters to file, waiting on the Inbox and Scans tabs |  |
| `property_documents` | The latest documents for each property |  |
| `records_due` | Filed letters whose review date has come | `days`? |
| `records_search` | Search the archive of filed letters and emails | `words` |
| `scanner_status` | Whether post can be scanned to World Assistant, and pages waiting |  |

### Your network

| Tool | What it does | Arguments |
|---|---|---|
| `chatty_devices` | Which devices talk to the most outside hosts — to spot a chatty IoT device worth blocking |  |
| `network_devices` | Which devices are on the home network now, and any that joined for the first time today |  |
| `pihole_groups` | Your Pi-hole groups, their devices, and how much got past your blocklists this week |  |
| `what_is_on_the_network` | What the devices on the home network probably are, and modules that would suit them |  |

### Who is behind it

| Tool | What it does | Arguments |
|---|---|---|
| `area_chatter` | Is something happening: unusual incident talk on Bluesky in a place or area, with how far to trust it | `where`?, `area`?, `postcode`?, `place`?, `lat`?, `lon`? |
| `chatter_alerts` | Switch alerts for unusual chatter on or off for an area | `area`, `on`? |
| `check_email` | Whether a pasted email really came from the domain it claims | `message` |
| `connections` | How a saved place joins up — trips, roads, stations — and what's disrupting trips from it | `place`? |
| `gazette_notices` | Official notices for a company or around a place: insolvency, planning, traffic orders | `company_number`?, `company_name`?, `lat`?, `lon`?, `postcode`?, `place`? |
| `ownership_changes` | Recent changes of control or management in businesses near a place | `days`?, `km`?, `signals_only`?, `lat`?, `lon`?, `postcode`?, `place`? |
| `place_profile` | Planning constraints, who owns land nearby and what has changed, from public registers | `lat`?, `lon`?, `postcode`?, `place`? |
| `tell_me_about` | Background on a place, organisation, public figure or website, with confidence on each finding | `what`?, `id`?, `report`? |
| `watch_trip` | Watch a destination until you arrive and notify if something is going on there | `where`?, `minutes`?, `postcode`?, `place`?, `lat`?, `lon`? |
| `who_is_behind` | Look up who runs or owns a business or venue from the public registers and the press | `name`, `town`?, `lat`?, `lon`?, `postcode`?, `place`? |

### Bikes

| Tool | What it does | Arguments |
|---|---|---|
| `bike_due` | Parts and services near the end of their life, with a spare from the shelf when there is one | `rider`?, `coming`? |
| `bike_ride` | **Changes something.** Adds a ride on a bike; outdoors, a wet suggestion comes from the rain | `km`, `bike`?, `hours`?, `when`?, `indoor`?, `wet`?, `rider`? |
| `bike_service` | **Changes something.** Records what was done to a bike part and restarts its wear count; a replacement takes a spare from the shelf | `action`, `part`, `bike`?, `rider`?, `level_before`?, `reading`?, `cost`?, `note`?, `brand`?, `model`?, `price`? |
| `bikes` | Each bike, what's due or coming up, and rides to confirm as wet or dry | `rider`? |
| `tyre_pressure` | Suggested tyre pressures for each bike's wheels, from width, tubeless, riding and weight | `bike`?, `rider`?, `today`? |
<!-- /tools -->

## Siri Shortcuts or any script

`POST /v1/ask/{tool}` with a JSON body of arguments and the header `Authorization: Bearer <token>`.
Add `?format=text` to get only the sentence.

In Shortcuts: *Get Contents of URL* (method POST, request body JSON, header `Authorization`), then
*Speak Text* with the result. For example `https://your-host/v1/ask/bus?format=text`. `GET /v1/ask`
lists the tools.

## MCP (for Claude and other MCP clients)

The endpoint is `POST /mcp` (MCP over HTTP, JSON responses, no sessions). Clients must be able to
send an `Authorization: Bearer` header.

* Claude Code: `claude mcp add --transport http world-assistant https://your-host/mcp --header "Authorization: Bearer <token>"`
* Other clients: use the client's remote or HTTP MCP setting, or a bridge such as `mcp-remote`, and
  supply the same header. Support for a fixed bearer header differs between clients; check yours.

## Reaching it from outside the house

Do not expose the port to the internet. Put the server on Tailscale and use its Tailscale name in
the URLs above; your phone then reaches it from anywhere while it is signed in to the same tailnet.
From the home network neither needs the token (see [security.md](security.md#access)); from anywhere else, including over Tailscale through a proxy, they do. The server itself only checks the token, so keep the token secret and rotate it if it leaks.
Remote connectors that are called from a vendor's cloud (rather than from your own device) cannot
reach a Tailscale-only address.

## Default place

Anywhere a saved place is needed (`/v1/fuel/near`, `/v1/events/near`, `/v1/pollen/near`, `/v1/pollen/history`
and the `fuel_cheapest`, `events_near` and `pollen` tools) it can be left out and your **home** is used: the
place of kind `home`, else the one with the id `home`, else the first by name. The `/fuel`, `/events` and
`/pollen` pages start on it too. Give a place to use another. `/v1/pollen/near` and `/v1/events/near` also take `lat` and `lon` (both, instead of a place) for a caller that knows its own location, such as Home Assistant; nothing is saved for those.
