# API reference

Every endpoint World Assistant answers, grouped by area. This page is written from the code
(`python scripts/api-doc.py`), and a test fails when it falls behind. Your server's live reference, with every
parameter and a "try it" button, is at `/docs`.

**Access.** From outside the home network, `/v1/*` needs `Authorization: Bearer <api_token>`. On the home network,
and for the web app in a browser on your tailnet, no token is needed ([security](security.md#access)). The web
pages themselves hold no data: each one calls these endpoints.


**Areas:** [access](#access) · [actions](#actions) · [airstage](#airstage) · [apps](#apps) · [ask](#ask) · [audit](#audit) · [auto-deploy](#auto-deploy) · [backups](#backups) · [bank-holidays](#bank-holidays) · [bigevents](#bigevents) · [bikes](#bikes) · [break-glass](#break-glass) · [bus](#bus) · [bus-disruptions](#bus-disruptions) · [buslog](#buslog) · [buzz](#buzz) · [capabilities](#capabilities) · [cards](#cards) · [clients](#clients) · [conditions](#conditions) · [crime](#crime) · [devices](#devices) · [discovery](#discovery) · [ecodan](#ecodan) · [elevate](#elevate) · [energy](#energy) · [energyflow](#energyflow) · [enrich](#enrich) · [environment](#environment) · [epaper](#epaper) · [ev](#ev) · [events](#events) · [floods](#floods) · [food](#food) · [fuel](#fuel) · [gazette](#gazette) · [graph](#graph) · [ha](#ha) · [health](#health) · [here](#here) · [home](#home) · [house](#house) · [household](#household) · [inbox](#inbox) · [live-buses](#live-buses) · [logs](#logs) · [map](#map) · [me](#me) · [menus](#menus) · [modules](#modules) · [nest](#nest) · [network](#network) · [notify](#notify) · [nutrition](#nutrition) · [ocpp](#ocpp) · [outdoors](#outdoors) · [outside](#outside) · [ovms](#ovms) · [people](#people) · [photoprism](#photoprism) · [pihole](#pihole) · [places](#places) · [planner](#planner) · [pollen](#pollen) · [postcodes](#postcodes) · [power](#power) · [properties](#properties) · [recipes](#recipes) · [records](#records) · [roads](#roads) · [rooms](#rooms) · [scans](#scans) · [schools](#schools) · [settings](#settings) · [setup](#setup) · [shopping](#shopping) · [solar](#solar) · [stations](#stations) · [status](#status) · [stops](#stops) · [subject](#subject) · [sunsynk](#sunsynk) · [tariffs](#tariffs) · [tfl](#tfl) · [trips](#trips) · [vehicle-checks](#vehicle-checks) · [vehicles](#vehicles) · [weather](#weather) · [wishlist](#wishlist) · [Other](#other)


## access

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/access` | Every tool, page, key, house setting and thing a module does on its own, with its view and change level and whether the module declared it (false: the default). Narrow with `module` or `declared`. |

## actions

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/actions` | What World Assistant did in the house and why, newest first: what, why, who asked (null when it decided by itself) and whether it worked. |

## airstage

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/airstage` | Every unit: on or off, mode, temperatures, fan, extras, error code, filter, and when it last answered. |
| GET | `/v1/airstage/ha` | Whether the units are being sent to Home Assistant (over MQTT) and the last result, with the entity ids to look for. |
| POST | `/v1/airstage/ha/publish` | Send every unit to Home Assistant now, from the latest readings, instead of waiting for the next poll. |
| GET | `/v1/airstage/loads` | Per-unit and per-group settings for the planner: warm-below and cool-above temperatures, quiet hours, pre-heat/pre-cool, draw. What applies to each unit is shown. |
| PUT | `/v1/airstage/loads` | Put Loads |
| POST | `/v1/airstage/set-all` | Apply the same change to every unit at once (all to one temperature, all off, all to a mode). Each unit is changed on its own: one that refuses or does not answer is reported, the rest still change. |
| POST | `/v1/airstage/units` | Add one air conditioner. It is read within two minutes. |
| PUT | `/v1/airstage/units` | The whole set of units: each with a name, the address on your home network, and the device id (the Airstage app's unit details, or the label on the unit's Wi-Fi adapter). A unit keeps its id when renamed (send it back), so its history and its Home Assistant entity stay. Only private addresses: a unit is never asked over the internet. |
| DELETE | `/v1/airstage/units/{uid}` | Remove one air conditioner. Its past readings are left and age out on their own. |
| PATCH | `/v1/airstage/units/{uid}` | Rename one air conditioner or change its address or device id. Its id does not change, so its history and its Home Assistant entity stay. |
| GET | `/v1/airstage/{uid}/history` | History |
| POST | `/v1/airstage/{uid}/set` | Change a unit: any of power, mode (auto, cool, dry, fan_only, heat), target_c (half degrees), fan (auto, quiet, low, medium_low, medium, medium_high, high), swing and the extras. Read back afterwards. |

## apps

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/apps` | Your other apps: the ones you may see. Whoever may change the list sees them all, with who each is for. |
| POST | `/v1/apps` | Add an app: a name, its address, and who sees it. |
| DELETE | `/v1/apps/{app_id}` | Take an app off the list. One you added is gone; one World Assistant knows of by itself is hidden, and can come back. |
| PUT | `/v1/apps/{app_id}` | Change an app's name, address or who sees it. Changing a hidden one shows it again. |
| DELETE | `/v1/apps/{app_id}/logo` | Go back to the app's own logo, and look for it again. |
| GET | `/v1/apps/{app_id}/logo` | An app's logo: its own, or the picture chosen for it. The first time, World Assistant looks for it on the app's page. |
| PUT | `/v1/apps/{app_id}/logo` | Choose a picture for an app: the PNG, JPEG or WebP itself as the request's body, up to 256 KB. |

## ask

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/ask` | Ask Index |
| POST | `/v1/ask/{name}` | POST the arguments as JSON. `?format=text` returns just the sentence, ready to speak. |

## audit

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/audit` | Changes made through the API, and refused tokens, newest first. |

## auto-deploy

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/auto-deploy` | Get State |
| PUT | `/v1/auto-deploy` | Set Switch |
| POST | `/v1/auto-deploy/available` | The updater's finding from a check: the newest release, and what changed since the one running. |
| POST | `/v1/auto-deploy/progress` | The updater ticks the checklist: "start" with a kind begins a fresh one; then each step goes running, then done, failed or skipped, by id; "finish" closes it (and the open ask) for a job that reports no outcome. |
| POST | `/v1/auto-deploy/report` | Report |
| DELETE | `/v1/auto-deploy/request` | Take back an "Update now" the server has not picked up yet. |
| POST | `/v1/auto-deploy/request` | Update now, Check for updates or Restore: the server's every-minute job picks it up. Asking again for the same thing while one is open changes nothing; asking for something else while one is open is refused. |
| POST | `/v1/auto-deploy/request/claim` | The server's job takes the open request (409 when there is none to take, or another job has it). |
| GET | `/v1/auto-deploy/server` | For the updater's "apply" job: which optional compose files the app's settings want switched on. Only names the updater knows to handle; it touches nothing else. |

## backups

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/backups` | List All |
| POST | `/v1/backups` | Create One |
| DELETE | `/v1/backups/{name}` | Delete One |
| GET | `/v1/backups/{name}` | Download |

## bank-holidays

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/bank-holidays` | The next bank holidays (for the chosen part of the UK), and whether today is one. |
| PUT | `/v1/bank-holidays/division` | Choose the part of the UK (england-and-wales, scotland or northern-ireland); null goes back to .env. |

## bigevents

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/bigevents/feeds` | The fixture calendars, each with when it was last read and how many fixtures it holds. |
| PUT | `/v1/bigevents/feeds` | The fixture calendars to read: a club's or venue's published calendar (its webcal:// or https:// address). `follow` marks your own teams. |
| GET | `/v1/bigevents/fixtures` | What the fixture calendars hold for the next `days`, with the venue each is at. |
| GET | `/v1/bigevents/near` | Fixtures at the big venues around a point in the next `days`, your teams' games wherever they are, and TfL's special-event road warnings, each with when to expect busy roads and trains. |
| GET | `/v1/bigevents/parking` | Car parks around a point from OpenStreetMap, nearest first: type, spaces, fee, how to pay (RingGo and its location code where mapped), longest stay, customers only. Kept a week per spot. |
| POST | `/v1/bigevents/refresh` | Read every fixture calendar now. |
| GET | `/v1/bigevents/venues` | The big venues around home (OpenStreetMap), nearest first, and when they were last checked. |
| POST | `/v1/bigevents/venues/refresh` | Ask OpenStreetMap for the big venues around home now. |

## bikes

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/bikes` | Everything for a rider: bikes with their wheels and parts (each with its wear), loose sets, the due list, batteries, the shelf, kit, rides to confirm as wet or not, tyre pressures and running cost. |
| POST | `/v1/bikes/bikes` | A bike with the parts its answers give it: the type's defaults, with any answers given changed. Its wheels are two labelled sets ("<bike> front wheel", "<bike> rear wheel"), so they can be swapped and renamed. |
| DELETE | `/v1/bikes/bikes/{bike_id}` | Delete a bike added by mistake, with the parts and wheels on it. A bike with rides is retired instead (sold, stolen, written off), which keeps its rides, parts, history and cost. |
| PATCH | `/v1/bikes/bikes/{bike_id}` | Change a bike. Changed answers (a rear shock added, the front brake changed) add the parts the new answers give and retire the ones they no longer give; the retired ones' history stays in the log. |
| DELETE | `/v1/bikes/bikes/{bike_id}/frame-photo` | Delete Frame Photo |
| GET | `/v1/bikes/bikes/{bike_id}/frame-photo` | Frame Photo |
| PUT | `/v1/bikes/bikes/{bike_id}/frame-photo` | A photo of the frame number (under the bottom bracket, usually): for insurance, BikeRegister and the police if it is stolen. |
| POST | `/v1/bikes/bikes/{bike_id}/groupset` | A groupset as the starting point for a bike: its answers set to match (shifting, rings, speeds, bars, a hydraulic brake's fluid), which adds or retires parts as any change of answers does (a front derailleur for two rings), then the make, model and details of each of its parts filled in, wheels' too (the cassette, a rotor). |
| GET | `/v1/bikes/bikes/{bike_id}/photo` | Bike Photo |
| PUT | `/v1/bikes/bikes/{bike_id}/photo` | Put Bike Photo |
| GET | `/v1/bikes/catalogue` | Bike types, the choices for each answer, each kind of part with its default life, and each type's defaults. |
| POST | `/v1/bikes/checklist` | A bike's pre-ride or service check, ticked off: logged (which items were done), and the items that are the garage's own checks (the tyre pressures, the hanger, the spokes, the timing chain) restart those parts' counts. |
| GET | `/v1/bikes/costs` | Get Costs |
| POST | `/v1/bikes/fit` | Move a part or a set, or every wheel of a group: onto a bike, into a set (a part), or off. Swapping a wheelset onto a bike takes the wheels it replaces off that bike. A past `at` re-counts the rides since then (until the next move). |
| GET | `/v1/bikes/garmin` | Get Status |
| DELETE | `/v1/bikes/garmin/key` | Forget Key |
| PUT | `/v1/bikes/garmin/key` | Check the key with Garmin, then keep it in the keys folder. A key Garmin refuses is not kept. |
| PUT | `/v1/bikes/garmin/rules` | Put Rules |
| POST | `/v1/bikes/garmin/sync` | Sync Now |
| POST | `/v1/bikes/jobs` | A service list done in one go: replacements (with a spare, or a new part, its make and model if bought), services and checks, parts binned (retired: off the bike or shelf, kept in the history and costs), and things to buy onto the Outdoors list. Each job's result; one failing does not stop the rest. |
| POST | `/v1/bikes/lookup` | A product page's name, brand and picture, from the schema.org data or Open Graph tags it publishes, to fill in a part. The picture is linked, credited to the page, not copied. |
| POST | `/v1/bikes/parts` | A part: fitted (to a bike or a set), on the shelf (a spare, with how many), or rider kit (a helmet, shoes, an AXS battery). |
| DELETE | `/v1/bikes/parts/{part_id}` | Delete a part added by mistake, with its log. A part that was used and is done with is replaced or retired instead, which keeps its history and cost. |
| PATCH | `/v1/bikes/parts/{part_id}` | Change Part |
| GET | `/v1/bikes/parts/{part_id}/options` | What could replace a part: the spares on the shelf (those that fit first, each with why not and what would not go with the rest of the bike) and things to buy (the same again, the bike's groupset's, others that fit). |
| GET | `/v1/bikes/parts/{part_id}/photo` | Part Photo |
| PUT | `/v1/bikes/parts/{part_id}/photo` | Put Part Photo |
| POST | `/v1/bikes/parts/{part_id}/remove` | Take a part off for good: the bike does not have it (a dropper listed on a bike with a fixed seatpost, say). A part with no history is deleted; one with history is retired, which keeps it in the log and costs. A part one of the bike's answers gives changes that answer (the dropper to none), so the parts that go with it go too; any other part the answers give is remembered as removed, so changing the answers later does not add it back. |
| POST | `/v1/bikes/parts/{part_id}/to-list` | Put a part (its brand and model, or its kind) on the Outdoors list in KitchenOwl. |
| POST | `/v1/bikes/recalls/check` | Look for recalls now (the worker does it weekly). |
| POST | `/v1/bikes/recalls/dismiss` | A notice read and not about your part: not shown again. |
| GET | `/v1/bikes/riders` | Riders |
| POST | `/v1/bikes/riders` | Add Rider |
| GET | `/v1/bikes/rides` | List Rides |
| POST | `/v1/bikes/rides` | A ride by hand. Outdoors, it is given a wet suggestion from the rain at the time, to confirm. |
| POST | `/v1/bikes/rides/bulk` | Answer many rides at once: every unanswered outdoor ride dry; every bike as it is; or every ride without a bike the bike its kind of ride (from Garmin, or its CSV) goes to. |
| POST | `/v1/bikes/rides/import` | Garmin Connect's activities CSV. Rides already imported are skipped; outdoor rides of the last four weeks get a wet suggestion from the rain gauges. |
| DELETE | `/v1/bikes/rides/{ride_id}` | Delete a ride (logged twice, or not a ride at all): its wear comes off the parts. An imported ride deleted here comes back if the same file is imported again. |
| PATCH | `/v1/bikes/rides/{ride_id}` | Say whether a ride was wet (the suggestion is only that), or which bike it was on (Garmin often keeps the last bike chosen): either confirms it. |
| GET | `/v1/bikes/routes` | The routes you ride again and again: rides from the last `routes_years` (5) ridden more than `routes_more_than` (5) times, each with how often, how far, when first and last, and whether it is watched for road events. |
| DELETE | `/v1/bikes/routes/{route_id}/watch` | Unwatch Route |
| POST | `/v1/bikes/routes/{route_id}/watch` | Watch a route like a trip: its corridor kept (150 m either side) so road works and closures along it are found. |
| POST | `/v1/bikes/service` | Log what was done. A replacement retires the old part and fits the new one (a spare from the shelf, taking one off it, or a new part) in the same place, with its count from now. A service, check, charge or top-up restarts the part's count. A crash puts its checks on the due list. A cost or a note is just kept. |
| DELETE | `/v1/bikes/service/{service_id}` | Undo a logged service, check, charge or cost: the part's count goes back to what it was. Undoing a replacement also puts the old part back where it was and takes the new one away (a spare goes back on the shelf). A replacement whose new part has had things logged since is refused: undo those first. |
| POST | `/v1/bikes/sets` | A labelled set: a wheel (front or rear) or any group of parts. A new wheel can come with the usual parts for a bike (from its answers: tyre, tube or sealant, tyre check, rotor, cassette, hub...), and be fitted straight away, the wheel it replaces going into storage. |
| PATCH | `/v1/bikes/sets/{set_id}` | Change Set |
| GET | `/v1/bikes/settings` | Get Settings  |
| PUT | `/v1/bikes/settings` | Put Settings |

## break-glass

| Method | Path | What it does |
|---|---|---|
| POST | `/v1/break-glass/reset` | The break-glass account's one power: clear a person's sign-in methods (their authenticator, passkeys and backup codes), so they can add new ones. Home network only; it refuses a tailnet or proxied request and any token. |

## bus

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/bus/lines/{line}/stops` | The stops on a line in each direction, for choosing a journey. London lines come from TfL (with arrival predictions); any other line in Britain comes from BODS (GPS positions and the operator's timetable). |
| POST | `/v1/bus/settings` | Change the times of a tracker without touching its route or history. Meant for Home Assistant, so it answers {"ok", "message"} rather than an error code. History already recorded keeps the deadline it was recorded under; the new one applies from the next scheduled bus. |
| POST | `/v1/bus/setup` | Create or replace a tracker from plain choices; works out everything else. With a way-back window it also creates `<name>-return`: the other side of each stop, from where you got off to where you got on. |
| GET | `/v1/bus/trackers` | Get Trackers |
| DELETE | `/v1/bus/trackers/{tid}` | Remove Tracker |
| GET | `/v1/bus/trackers/{tid}` | Get Tracker |
| PUT | `/v1/bus/trackers/{tid}` | Create or replace a tracker. Replacing restarts tracking and re-reads the route. |
| GET | `/v1/bus/trackers/{tid}/anomalies` | Recent anomalies. The bookkeeping `first_seen` entries, and the "reported at an earlier stop" entries recorded before 0.23.2 (the predictions shifting, not the bus), are left out unless asked for with `?type=`. |
| GET | `/v1/bus/trackers/{tid}/conditions` | Leg times today, last 30 minutes against the day's average. |
| GET | `/v1/bus/trackers/{tid}/live` | Buses being followed right now, and the next arrivals at each stop of interest. |
| GET | `/v1/bus/trackers/{tid}/log` | Success and failure of every scheduled bus on every recorded day: did a bus from the boarding stop reach the target (either side of the road) before the deadline? |
| GET | `/v1/bus/trackers/{tid}/positions` | GPS fixes of the buses the tracker followed inside its journey window (from BODS), oldest first. Default: today. Each bus's fixes, in order, are its track along the route. |
| POST | `/v1/bus/trackers/{tid}/refresh-route` | Forget the stored stop order and timetable so the next poll re-reads them from TfL. |
| GET | `/v1/bus/trackers/{tid}/reliability` | How often each scheduled slot actually produced a bus at the target stop. |
| GET | `/v1/bus/trackers/{tid}/summary` | Summary |
| GET | `/v1/bus/trackers/{tid}/target` | The run to the target stop: which buses made it before the deadline, and which is the last. `outlook` is the chance each remaining bus gets there by the deadline (weekday mornings only). |
| GET | `/v1/bus/trackers/{tid}/terminations` | A daily log of buses that ended a trip short of the end of the route while the tracker was watching: where they were last seen and when, whether they turned back (and where they next appeared) or just stopped appearing. Newest day first. |

## bus-disruptions

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/bus-disruptions` | Current disruptions near your places (or near a point), closest first. Empty where no authority publishes. |

## buslog

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/buslog/calendar` | The chosen school's calendar from today on, with its name (the People page keeps schools). |
| PUT | `/v1/buslog/calendar` | The chosen school's terms, holidays and INSET days (kept on the People page now; this still saves them there): {school, terms: [{name, from, to}], breaks: [...], inset: [dates], notes}. |
| GET | `/v1/buslog/export` | A day's recording as one file (gzip JSON): the route, timetable, positions, predictions, status and every request's outcome (not the raw answers). |
| GET | `/v1/buslog/polls` | Every minute of a day, per source: requests that answered with data, answered empty, or failed. A gap in the record shows here as a failed (or missing) request, never as a bus that did not come. |
| GET | `/v1/buslog/positions` | Each bus's last BODS position at a moment (default now) within `within_s` before it, and how old it was then. |
| GET | `/v1/buslog/predictions` | TfL's prediction changes on a day: new, moved (by how much) and gone, for one stop or bus if given. |
| GET | `/v1/buslog/raw/{poll_id}` | A request's response exactly as it came (kept a school year). |
| DELETE | `/v1/buslog/record-now` | Stop Now |
| POST | `/v1/buslog/record-now` | Record from the next minute for a while, whatever the day and time (the worker starts within a minute). |
| GET | `/v1/buslog/route` | The route as recorded on a day (or the newest before it): each direction's stops in order, and its line. |
| POST | `/v1/buslog/schedule-now` | Take today's route and timetable from TfL now (as the recorder does before the window), kept like any other request. Takes a few seconds. |
| GET | `/v1/buslog/school-days` | Each day from `start` (today by default): a school day or not, and why ("Spring term", "INSET day", "Christmas holidays", "weekend", "bank holiday"). For planning lunches, too. |
| GET | `/v1/buslog/schoolrun` | The morning's buses from the first stop towards Kingston: timetabled and actual departure, the school's stop (timetabled, expected, actual or probable), what happened (reached it, from the other side, turned and where, left the route and what it missed), each stop's times, and the moments to mark on the playback. |
| GET | `/v1/buslog/schoolrun/reliability` | Each recorded day's figures (buses recorded, how many made it to the school, in time, turned, skipped, not seen) and the totals, newest first. |
| GET | `/v1/buslog/schoolrun/settings` | The stops the school run looks at (by NaPTAN id) and when the school must be reached by. |
| PUT | `/v1/buslog/schoolrun/settings` | Put Settings |
| GET | `/v1/buslog/settings` | Get Settings  |
| PUT | `/v1/buslog/settings` | The route, the window, and the test switch that records every day (weekends and holidays too). |
| GET | `/v1/buslog/status` | Whether it is recording now and why, the next recording days, and how today's requests went per source. |
| GET | `/v1/buslog/stop/{stop}` | A stop's next hour: the buses the timetable has there, and the ones TfL expects (as it stood at `at`). |
| GET | `/v1/buslog/tracks` | Every bus's GPS positions over a day's window (and half an hour either side), for playback: {vehicle: [[epoch seconds, lat, lon, destination, how full (when BODS says)], ...]}. |
| GET | `/v1/buslog/vehicle/{vehicle}` | A bus's remaining stops to the end of its route, as TfL expected at `at`, against the timetable: on time, early or late at each, and by how much. |

## buzz

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/buzz/alerts` | Get Alerts |
| PUT | `/v1/buzz/area/{key}` | Put Area |
| GET | `/v1/buzz/check` | Is something going on at a place you name? Reads the place's council area now, so the answer is current. |
| GET | `/v1/buzz/flags` | Get Flags |
| GET | `/v1/buzz/here` | Get Here |
| POST | `/v1/buzz/refresh` | Post Refresh |
| GET | `/v1/buzz/status` | Get Status |
| POST | `/v1/buzz/trip` | Watch a place until you arrive: if it turns unusual before then, an alert is sent (at medium confidence or better), whether or not alerts are on for that area. Answers with the place's picture now. |
| DELETE | `/v1/buzz/trip/{key}` | Delete Trip |
| GET | `/v1/buzz/trips` | Get Trips |

## capabilities

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/capabilities` | Capabilities |

## cards

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/cards` | Overview |
| POST | `/v1/cards` | A new card. For an occasion that has one already, it is that one again. |
| POST | `/v1/cards/occasion` | Occasion |
| GET | `/v1/cards/printer` | Printer |
| GET | `/v1/cards/printing/{job}` | Printing |
| PUT | `/v1/cards/settings` | Change any of the settings; the ones left out stay as they are. |
| GET | `/v1/cards/test` | The test sheet: two sides to print on one plain sheet, to see which way up the second comes out and how far out it is. |
| POST | `/v1/cards/test` | Test Print |
| DELETE | `/v1/cards/{cid}` | Remove |
| GET | `/v1/cards/{cid}` | One |
| PUT | `/v1/cards/{cid}` | Change |
| GET | `/v1/cards/{cid}/pdf` | A4 pages at actual size. all: the outside, then whatever the inside needs, then the envelope if one is wanted. |
| POST | `/v1/cards/{cid}/photo` | Copy one photo from PhotoPrism into the card. Nothing there is changed. |
| GET | `/v1/cards/{cid}/photos` | Photos of whoever's day it is: the person chosen for that name before, else the one in PhotoPrism it can only be. `maybe` lists who it could be when that is not clear; with no name, the newest photos. |
| DELETE | `/v1/cards/{cid}/picture` | No Picture |
| POST | `/v1/cards/{cid}/picture` | The picture for the front: the file itself as the body. It is turned the right way up, made no larger than a card needs, and kept without what the camera wrote in it (where it was taken, say). |
| GET | `/v1/cards/{cid}/preview` | Preview |
| POST | `/v1/cards/{cid}/print` | Print one side, at actual size. Only ever when someone presses it. |

## clients

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/clients` | Every client: name, access, paths, the token's last four characters, made, last used, revoked. |
| POST | `/v1/clients` | A new client and its token. The token is shown this once: copy it into the client now. |
| POST | `/v1/clients/{cid}/revoke` | Stop a client's token working, now. The client stays listed, with when it was revoked. |

## conditions

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/conditions` | Conditions on every enabled trip that has a route; a trip that cannot be read is listed with the reason. |

## crime

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/crime` | Street-level crime within a mile and the local police team, for a point or a postcode; and the borough's crime rate (a year per 1,000 residents) against the boroughs next to it. |

## devices

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/devices` | The devices, from the modules that are switched on, each with its kind, capabilities (and the range of each level or target), warnings and what it serves. Narrow with `kind` or `capability` (for example the devices that can `set_target`). |
| DELETE | `/v1/devices/{identifier}/override` | Go back to the guess. |
| PUT | `/v1/devices/{identifier}/override` | Correct a guessed device (one Discovery found and no module has described): say what it really is, and optionally name it. |

## discovery

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/discovery` | Every device with what it probably is (likely or possibly, and why), its adapter's maker, and what World Assistant could do with it. |

## ecodan

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/ecodan` | Each heat pump as it stands, and whether the MELCloud login is set. |
| GET | `/v1/ecodan/capabilities` | What each unit reports: its own record (account and house details blanked), which fields it has, the zones it says it has, and which of them World Assistant knows how to write. Read from the last poll, so it costs no MELCloud call. |
| GET | `/v1/ecodan/control` | Hot-water control settings: shadow or act, which behaviours are on, targets, quiet hours. |
| PUT | `/v1/ecodan/control` | Put Control |
| GET | `/v1/ecodan/decisions` | What World Assistant decided for the hot water, and what it did about it (shadow: nothing sent). |
| GET | `/v1/ecodan/energy` | Each day's electricity used and heat made for hot water and heating, and the CoP (heat out per kWh in). MELCloud's day totals are read as the largest value seen that day. |
| GET | `/v1/ecodan/history` | A heat pump's readings over a day/week/month, for charting (tank, flow/return, outdoor, hot-water boost). |
| GET | `/v1/ecodan/house` | The whole-house temperature: the air conditioners' room sensors (counted less while a unit runs) and the Home Assistant sensors you tag, with each reading's weight and anything left out. |
| POST | `/v1/ecodan/refresh` | Read the heat pump now (uses one of MELCloud's sparse allowed calls). |
| GET | `/v1/ecodan/sensors` | The picker for the whole-house temperature: every Home Assistant temperature sensor with its room and floor, which are ticked (with their weight and correction), and the air conditioners' own sensors, so each can be given a room. |
| GET | `/v1/ecodan/sensors/health` | Each ticked sensor's battery and whether it is reporting, as last checked (every 15 minutes), and which readings the whole-house temperature is standing in for with the sensor's usual reading. |
| GET | `/v1/ecodan/settings` | Get Settings  |
| PUT | `/v1/ecodan/settings` | How many heating zones to show: Auto reads it from the unit; 1 or 2 overrides it. Optional zone names. |

## elevate

| Method | Path | What it does |
|---|---|---|
| DELETE | `/v1/elevate` | Done |
| POST | `/v1/elevate` | Elevate |
| POST | `/v1/elevate/begin` | What can be used to confirm it is you: the passkey challenge when there is a passkey for this address. |

## energy

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/energy/now` | The current rate and band, the next change, the next cheap and peak windows, and the cheapest block. |
| GET | `/v1/energy/rates` | The upcoming rates, each with its band. |
| GET | `/v1/energy/schedule` | The inverter's six daily slots for this tariff: start times, which charge from the grid, and what each charging slot must cover until the next cheap window (for the Home Assistant energy plan). |
| GET | `/v1/energy/sessions` | Saving Sessions (with whether you joined) and Octopus boost events: on now, next, upcoming. |
| GET | `/v1/energy/usage` | Each day from the meter (Octopus, half-hourly): kWh bought and sold, what was bought cost at your rates, and how much was bought 16:00 to 19:00. Octopus publishes a day's readings the next day. |
| GET | `/v1/energy/windows` | Cheapest block of `hours` in the next 24 hours, and the banded windows. |

## energyflow

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/energyflow` | Source-to-target links for the last `days` days, and which parts are set up. |
| GET | `/v1/energyflow/history` | Today hour by hour (solar, battery, grid, kWh) and each earlier day's share of the house's power by source. |
| GET | `/v1/energyflow/parts` | For each part of the flow: where it is read from, the hours recorded in the last `days`, the latest hour, and, when there are none, why (the underlying records are checked), so a missing car or heat pump says what to fix. |
| POST | `/v1/energyflow/refresh` | Refresh |
| GET | `/v1/energyflow/settings` | The choice for each part ("" is World Assistant's own record where it has one, "none" leaves it out), and what the blank choice means for each part. |
| PUT | `/v1/energyflow/settings` | Which data source is each part of the flow: a Home Assistant energy statistic, "ocpp" for the car or "melcloud" for the heat pump (blank to leave one out). |
| GET | `/v1/energyflow/statistics` | Home Assistant's energy statistics (running kWh totals) to choose from. |

## enrich

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/enrich/changes` | What has changed lately in the organisations near a point (as recorded: a filing can come weeks after the event). |
| GET | `/v1/enrich/company/{number}` | A company's card from its register entry, by its number (kept for six hours). |
| GET | `/v1/enrich/lookup` | Who is behind a named place, by name and postcode: a match says how sure it is. |
| GET | `/v1/enrich/place` | A point's profile: what constrains it, company-owned land around it, recent changes, and the businesses nearby. |
| POST | `/v1/enrich/refresh` | Read the companies not read for a day, now, a few at a time (the worker does the rest each morning). |
| PUT | `/v1/enrich/sales` | Load a Price Paid file (the request body is the CSV): a year's file or a monthly update. Adds to what is held. |
| POST | `/v1/enrich/sales/fetch` | Fetch the Price Paid yearly files (the last ten years) from the Land Registry now: those not held, and this year's and last year's when old. No key is needed. It runs in the background (the first time it is a long job: about 1.5 GB); the Modules page shows where it has got to, then its result as the last run. The worker also does it each week. |
| GET | `/v1/enrich/status` | Which sources are set up, and what is kept. |
| POST | `/v1/enrich/titles/sync` | Fetch the company-ownership files from the Land Registry service now (with land_registry_api_key). It runs in the background (a new month takes a few minutes); its result is the job's last run, shown on the Modules page. The worker does it each morning. |
| PUT | `/v1/enrich/titles/{dataset}` | Load a Land Registry FULL file (the request body is the CSV). Replaces that dataset's titles in one go. |

## environment

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/environment/air` | Air quality: the nearest recent reading of NO2, ozone, PM2.5 and PM10, and Defra's Daily Air Quality Index (1-3 low, 4-6 moderate, 7-9 high, 10 very high): the highest of the four. |
| GET | `/v1/environment/flows` | River flow near a place, where a gauge estimates it: cubic metres a second now, the trend, and how it compares with that river's usual flows there (very low below Q95 to very high above Q05, and as a share of the mean). |
| GET | `/v1/environment/overflows` | Storm overflows (Thames Water's, from the National Storm Overflow Hub) within `km`, and those on the watched rivers within `river_km`: which are discharging now, which have in the last 48 hours, and which are offline. |
| GET | `/v1/environment/overflows/rivers` | The rivers whose storm overflows are watched, upstream as well as near home (within 15 km). |
| PUT | `/v1/environment/overflows/rivers` | Set the rivers to watch, e.g. {"rivers": ["Hogsmill", "Thames"]}. An empty list watches only what is near. |
| GET | `/v1/environment/rain` | Rain gauges near a place: millimetres in the last hour and the last 24 hours. |
| GET | `/v1/environment/rivers` | River level gauges near a place: the level now, its usual range there (low, normal, high) and the trend. |
| GET | `/v1/environment/summary` | Home's air, rivers and rain; the air index for every place; a tide gauge for places within 10 km of one. Each part that fails says so in its own `error` and the rest still come back. |
| GET | `/v1/environment/tides` | The nearest tide gauge: the measured level and whether it is rising or falling. Not a prediction. |

## epaper

| Method | Path | What it does |
|---|---|---|
| POST | `/v1/epaper/button` | A button was pressed: change page, draw again, or run what Home Assistant was set to. The answer is TRMNL's display answer, so the screen shows the result straight away. |
| GET | `/v1/epaper/devices` | Get Devices |
| GET | `/v1/epaper/panels` | Get Panels |
| POST | `/v1/epaper/report` | What a screen's own sensors read: indoors, its outdoor sensor (heard over Bluetooth), its battery and signal. |
| GET | `/v1/epaper/screen.{kind}` | Get Screen |
| GET | `/v1/epaper/settings` | Get Settings  |
| PUT | `/v1/epaper/settings` | Put Settings |

## ev

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/ev/all` | Every site, briefly: position, chargers working and free (in all and by connector), open now, the fastest, the price and how often one has been out of order lately. For Home Assistant, which picks what is near whoever is looking; and the connector your electric vehicles take, if they agree. |
| GET | `/v1/ev/sites` | Charging sites nearest a saved place (home by default) or a point, or whose name matches `q`. |
| GET | `/v1/ev/sites/{site_id}` | One site, with each charger and its status, and how reliable it has been. |
| GET | `/v1/ev/trips/{trip_id}` | Charging sites along a trip's route, in the order you pass them, with how far along each is. |

## events

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/events/mutes` | The muted event names and words: left out of the Events page, Here, the assistant, Home Assistant and the graph. |
| PUT | `/v1/events/mutes` | Set the muted names and words, e.g. {"names": ["Quiz night"], "words": ["tribute", "bingo"]}. |
| GET | `/v1/events/near` | Events from every configured source (Skiddle, Ticketmaster), merged and sorted by date; muted ones left out. |

## floods

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/floods` | Every current warning at least as serious as `max_level`, most serious first. |
| GET | `/v1/floods/at` | Live warnings covering a point (or within `within_km` of it), most serious first. |

## food

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/food/alerts` | Get Alerts |
| POST | `/v1/food/alerts/check` | Check Now |
| GET | `/v1/food/hygiene` | Food hygiene ratings near a point, nearest first (search by name too). |

## fuel

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/fuel/all` | Every station with a current price, nationwide and unranked (for Home Assistant to filter). |
| GET | `/v1/fuel/along/{corridor_id}` | Along |
| GET | `/v1/fuel/near` | Near |
| GET | `/v1/fuel/summary` | What is stored, and how fresh it is. |

## gazette

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/gazette/company/{number}` | Get Company |
| GET | `/v1/gazette/near` | What The Gazette holds around a point, as Here shows it: {text, blank, sections, notices}. |

## graph

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/graph/about` | What the graph is made of, and how much of it there is. |
| GET | `/v1/graph/counts` | How many of each node and relationship the graph currently holds. |
| GET | `/v1/graph/disruption` | What is currently disrupting the trips that start or end at a place. |
| GET | `/v1/graph/expand` | One node and everything joined to it. |
| GET | `/v1/graph/neighbours` | Everything joined to one thing, in either direction. |
| GET | `/v1/graph/overview` | Your places, trips, vehicles and bus trackers, and what they connect to: up to `per` each, so every place shows, not only the busiest. |
| GET | `/v1/graph/presets` | Ready-made questions for the Graph page. |
| POST | `/v1/graph/query` | A preset, or your own read-only Cypher. Anything that would write or reach outside is refused. |
| POST | `/v1/graph/rebuild` | Rebuild the graph from Postgres now, rather than waiting for the scheduled run. |
| GET | `/v1/graph/search` | Nodes whose name or id contains the text. |

## ha

| Method | Path | What it does |
|---|---|---|
| DELETE | `/v1/ha/api` | Forget Api |
| GET | `/v1/ha/api` | Get Api |
| PUT | `/v1/ha/api` | Home Assistant's address and a long-lived token (Profile > Security), for live checks in Find my setup. The token is kept in the keys folder, readable only by World Assistant, and never shown again. |
| POST | `/v1/ha/areas` | Put the air conditioners and the thermostat in the rooms Home Assistant already has, by closest name. A device that already has a room is never moved; a weak or tied match is left and reported. |
| POST | `/v1/ha/discover` | Read Home Assistant's setup over the saved Samba share, check it, and keep the result (GET /v1/ha/inventory). |
| GET | `/v1/ha/files/{kind}/{name}` | File |
| GET | `/v1/ha/inventory` | What the last "Find my setup" found (empty until it has run). |
| PUT | `/v1/ha/inverter` | The inverter's entity name, used in every copy and download of the files that name it (the energy plan). |
| POST | `/v1/ha/leftovers/remove` | Delete from Home Assistant the World Assistant sensors that Find my setup found are no longer provided: an empty retained discovery message removes each. Checked again against what is published now, so nothing current goes. |
| GET | `/v1/ha/locations` | List Locations |
| POST | `/v1/ha/locations` | Add a place, or renew one with the same name (which also updates its position). |
| POST | `/v1/ha/locations/delete` | Delete By Name |
| GET | `/v1/ha/locations/events` | Events near each place. Each search is cached for the refresh interval, so calling this often does not cost provider requests. |
| DELETE | `/v1/ha/locations/{loc_id}` | Delete Location |
| PUT | `/v1/ha/names` | Names to write the files with (any subset; an empty value puts the default back). Used in every copy and download of the files that name them. |
| PUT | `/v1/ha/publish` | What is sent beyond the essentials (app/ha_options.py). Switching something off removes its sensors from Home Assistant at the next publish (within five minutes). |
| POST | `/v1/ha/resend` | Ask each module that publishes to Home Assistant on its own to send its entities again now. |
| GET | `/v1/ha/routes` | List Routes |
| POST | `/v1/ha/routes` | Add Route |
| POST | `/v1/ha/routes/delete` | Delete Route |
| GET | `/v1/ha/setup` | The files for this version, the secrets their packages use, and how publishing to the broker is going. |
| DELETE | `/v1/ha/smb` | Forget Smb |
| GET | `/v1/ha/smb` | The share in use (never the password) and the last copy. |
| PUT | `/v1/ha/smb` | Put Smb |
| POST | `/v1/ha/smb/copy` | Copy this version's files into Home Assistant's config folder. |
| POST | `/v1/ha/smb/test` | Connect to the share with these details (or the saved password) and look at what is there. |
| GET | `/v1/ha/token` | The API token, for Home Assistant's secrets.yaml. Only for someone who may already change everything: it would give whoever may only look the rest. |
| POST | `/v1/ha/zones/copy` | Write that package into Home Assistant's packages folder over the saved Samba share. |
| POST | `/v1/ha/zones/import` | Make World Assistant places of these Home Assistant zones (from the last "Find my setup"). |
| GET | `/v1/ha/zones/package` | World Assistant's places that are not Home Assistant zones, as a package of zones (from the last "Find my setup"; all places if it has not run). |

## health

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/health/watch` | The latest self-check: problems now (worker, jobs, disks, backups, restore check), database size, and the last restore check. Runs a check if none is recent. |

## here

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/here` | Everything World Assistant knows about a point in Great Britain (or a postcode's centre), each part with a sentence, its status (ok, off, no_answer, refused, error) and its data. |
| POST | `/v1/here/save` | Keep the point as a saved place, so the rest of World Assistant (sensors, trips, the map) uses it too. |
| GET | `/v1/here/stream` | As /v1/here, but each part as soon as it answers (newline-delimited JSON: a "head", each "part", then "done"), each waiting up to 45 seconds. The Here page uses this. |

## home

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/home` | What needs you now, and today and tomorrow: jobs due, suggestions to look at, events, meals, days off and the weather. For the person asking, when it can be told who that is. `missing` names whatever could not be read. |

## house

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/house` | The house settings with their values, labels and access levels. |
| PUT | `/v1/house/{key}` | Change one house setting. |

## household

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/household` | Get Overview |
| POST | `/v1/household/jobs` | Add Job |
| DELETE | `/v1/household/jobs/{job_id}` | Delete Job |
| PUT | `/v1/household/jobs/{job_id}` | Change Job |
| POST | `/v1/household/jobs/{job_id}/done` | Ticked off by whoever is acting; "someone" when that cannot be told. |
| GET | `/v1/household/jobs/{job_id}/history` | History |
| POST | `/v1/household/jobs/{job_id}/skip` | Skip |
| POST | `/v1/household/jobs/{job_id}/undo` | Undo |
| GET | `/v1/household/rooms` | Each room, its people and the cleaning jobs it could have (suggested ones are those that suit it by name). |
| PUT | `/v1/household/rooms/{area_id}` | Put Room |
| POST | `/v1/household/rooms/{area_id}/cleaning` | Cleaning jobs for a room, for the room's people (unless changed afterwards); one already there is left alone. |
| GET | `/v1/household/settings` | Get Settings  |
| PUT | `/v1/household/settings` | Put Settings |
| GET | `/v1/household/starters` | Starters |
| POST | `/v1/household/starters` | Add Starters |

## inbox

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/inbox` | Emails (forwarded or pasted) and what was found in them. Scanned post is on the Scans tab (/v1/scans). |
| GET | `/v1/inbox/calendar` | Calendar |
| POST | `/v1/inbox/collect` | Collect Now |
| GET | `/v1/inbox/installed` | The models the Ollama in use has, for reading something again with another. |
| DELETE | `/v1/inbox/messages/{mid}` | Forget an email and its undecided suggestions (what was accepted from it stays). |
| GET | `/v1/inbox/messages/{mid}` | Message |
| POST | `/v1/inbox/messages/{mid}/add` | Accept everything still suggested from one email, as suggested (events invited, jobs added, shopping listed). |
| POST | `/v1/inbox/messages/{mid}/again` | Read an email (again): its undecided suggestions are replaced; what it found before is kept to compare. |
| POST | `/v1/inbox/messages/{mid}/approve` | Read an email that was set aside: whoever asks vouches for it, as if they had pasted it, and it counts as theirs. |
| GET | `/v1/inbox/messages/{mid}/attachments/{n}` | Attachment |
| GET | `/v1/inbox/messages/{mid}/attachments/{n}/pages/{page}` | A page of an attachment as a picture, to see where it was hard to read. |
| POST | `/v1/inbox/messages/{mid}/ignore` | Ignore everything still suggested from one email. |
| POST | `/v1/inbox/messages/{mid}/kind` | What is this: post (read for events, things to do and filing), a recipe (to the Recipes page) or something to archive (only filed, kept for good). Post and archive are read again for it. |
| POST | `/v1/inbox/messages/{mid}/label` | Label |
| POST | `/v1/inbox/messages/{mid}/look` | Its hard-to-read pages to the vision model (again); it is read again afterwards. |
| POST | `/v1/inbox/messages/{mid}/process` | Read an email (again): its undecided suggestions are replaced; what it found before is kept to compare. |
| POST | `/v1/inbox/messages/{mid}/rate` | Thumbs up (1) or down (-1) for one step of how it was read (the "How it was read" panel); 0 or none takes it back. |
| POST | `/v1/inbox/messages/{mid}/retry` | Read it again with other models (slow is fine: it waits its turn), to compare with what was found before. |
| POST | `/v1/inbox/model/test` | Model Test |
| GET | `/v1/inbox/models` | Models State |
| POST | `/v1/inbox/models` | Download and check these models for the bundled Ollama (the updater does it within a minute or two). |
| GET | `/v1/inbox/models/runner/next` | Models Next |
| POST | `/v1/inbox/models/runner/{job_id}/done` | Models Done |
| POST | `/v1/inbox/paste` | An email pasted on the Inbox page (or an .eml file dropped there), read like a forwarded one. The person pasting it vouches for it. |
| POST | `/v1/inbox/proposals/{pid}/accept` | Accept |
| POST | `/v1/inbox/proposals/{pid}/calendar` | Put an order's collection or delivery slot in the calendar (an invitation), moving the entry if its slot changed. |
| POST | `/v1/inbox/proposals/{pid}/cancel` | Cancel |
| POST | `/v1/inbox/proposals/{pid}/decide` | Answer an optional request: taking part (with the options agreed to, each with a date becoming a reminder) or not. |
| POST | `/v1/inbox/proposals/{pid}/ignore` | Ignore |
| GET | `/v1/inbox/ratings` | How each way of getting text, each vision model and each reading model has been rated. |
| GET | `/v1/inbox/rules` | Rules |
| DELETE | `/v1/inbox/rules/{rid}` | Delete Rule |
| GET | `/v1/inbox/settings` | Get Settings  |
| PUT | `/v1/inbox/settings` | Put Settings |
| POST | `/v1/inbox/test` | Test |

## live-buses

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/live-buses` | Buses reporting a position near a place or point, nearest first. |
| GET | `/v1/live-buses/departures` | Next buses at the bus stops nearest a point, outside London as well as in it: each bus on its way, minutes worked out from where it is along its route (at a typical speed, so not seeing traffic), and failing that the timetable's next weekday times. A line whose timetable is still being fetched says so; ask again shortly. |

## logs

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/logs` | Every log in one list, newest first: what modules report, changes made and tokens refused, the charger's own lines and messages, and network events. Readable for a module that is switched off, which is often when it is needed. |
| GET | `/v1/logs/app` | The World Assistant log (app_log), newest first: warnings and errors from every module and the API, and when the api and worker started and stopped. `all` adds the process events. |
| GET | `/v1/logs/app/modules` | How many warnings and errors each module has logged lately (for the filter on the Problems page). |
| GET | `/v1/logs/charger/{cid}` | The charger's own syslog (ocpp_log), newest first. Paged by `before` (the oldest id you already have). |
| GET | `/v1/logs/chargers` | Every charger that has ever connected, newest first — for the picker on the charger and OCPP log pages. |
| GET | `/v1/logs/forwarding` | Where the logs are sent, and how sending is going in this process (lines sent, dropped and failed). |
| PUT | `/v1/logs/forwarding` | Save where the logs go. Every World Assistant process follows within a minute. |
| POST | `/v1/logs/forwarding/test` | Send one test line with these settings (saved or not) and say whether it went. |
| GET | `/v1/logs/from` | Where lines came from lately, with how many warnings and errors: the list to filter by. Most trouble first. |
| GET | `/v1/logs/network` | The network event stream (net_event) — DNS, firewall, clients joining and leaving, DHCP — newest first. |
| GET | `/v1/logs/ocpp/{cid}` | The OCPP protocol frames either way (ocpp_message), newest first, exactly as they went. |

## map

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/map/geojson` | Geojson |
| GET | `/v1/map/layers` | What can be drawn, and how much of it there is. |

## me

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/me/access` | My Access |
| POST | `/v1/me/backup-codes` | New Codes |
| DELETE | `/v1/me/credentials/{cid}` | Remove Mine |
| GET | `/v1/me/menu` | The optional pages and whether each is in your menu. |
| PUT | `/v1/me/menu` | Choose the optional pages in your menu. |
| DELETE | `/v1/me/oidc` | Unlink |
| GET | `/v1/me/oidc` | The trial's state and your own link to it. |
| POST | `/v1/me/oidc/link` | Start linking (or re-testing) your account there: the address to open. Nothing is granted by it. |
| POST | `/v1/me/passkey/begin` | Passkey Begin |
| POST | `/v1/me/passkey/finish` | Passkey Finish |
| GET | `/v1/me/rights` | Who this request is taken to be from, whether it may change things, and whether a token said so. |
| POST | `/v1/me/totp/begin` | Totp Begin |
| POST | `/v1/me/totp/confirm` | Totp Confirm |

## menus

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/menus` | Menus |
| POST | `/v1/menus` | Add Menu |
| GET | `/v1/menus/recipes` | KitchenOwl's recipes (name, servings, times), those whose name holds q first. |
| DELETE | `/v1/menus/{mid}` | Forget |
| GET | `/v1/menus/{mid}` | One |
| PUT | `/v1/menus/{mid}` | Change |
| PUT | `/v1/menus/{mid}/courses/{cid}` | Change Course |
| POST | `/v1/menus/{mid}/dishes` | A KitchenOwl recipe on the menu: its servings, times and ingredients as KitchenOwl has them now; a side at half a portion. |
| DELETE | `/v1/menus/{mid}/dishes/{did}` | Drop Dish |
| PUT | `/v1/menus/{mid}/dishes/{did}` | Change Dish |
| POST | `/v1/menus/{mid}/kitchenowl` | Each dish on KitchenOwl's planner for the menu's day, at the servings it needs for the guests, and every ingredient on the shopping list scaled (KitchenOwl adds amounts already there together). |

## modules

| Method | Path | What it does |
|---|---|---|
| DELETE | `/v1/modules` | Back to the default: every module on. |
| GET | `/v1/modules` | List Modules |
| PUT | `/v1/modules` | Save the choice: everything except `off`, or only `on` (plus what those need, plus the core; `off` then names modules that must not come on with another). |
| POST | `/v1/modules/feeds/{name}/disable` | Switch a key or a keyless source off. It stays off until you switch it on: nothing turns it on by itself. |
| POST | `/v1/modules/feeds/{name}/enable` | Switch a key or a keyless source on (this also ends any pause for asking too often). |
| POST | `/v1/modules/{module_id}/disable` | Disable |
| POST | `/v1/modules/{module_id}/enable` | Enable |
| POST | `/v1/modules/{module_id}/test` | Try the module's key with one small live call. Never returns the key. |

## nest

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/nest` | Each thermostat as it stands, and whether the Google keys are set. |
| POST | `/v1/nest/command` | Change the thermostat: its mode, the heat target (°C) or Eco. Sent now; the reason is returned if Google refuses. |
| POST | `/v1/nest/connect` | Finish the one-time setup: trade the pasted code for a refresh token, then keep the four keys. Nothing secret is returned or logged. |
| POST | `/v1/nest/connect/link` | The Google consent link for these two values (nothing is stored yet). |
| GET | `/v1/nest/history` | A thermostat's readings over a day/week/month, for charting (room temp, target, humidity, heating on/off). |
| PUT | `/v1/nest/main` | Flag this thermostat as the one that controls the whole house. |
| POST | `/v1/nest/refresh` | Read the thermostat now. |
| GET | `/v1/nest/warmup` | How long the room takes to reach `target` (°C), from this thermostat's own heating history, and when to start to be there by `by` (HH:MM today, or tomorrow if that has passed). |

## network

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/network/devices` | Every device, newest first: its name, address, when first and last seen, and today's lookups, blocks and firewall decisions (its Pi-hole groups: /v1/pihole/device-groups). |
| GET | `/v1/network/devices/{mac}` | One device's timeline (newest first) and its most looked-up and most blocked domains. |
| PUT | `/v1/network/devices/{mac}/alias` | Alias |
| GET | `/v1/network/devices/{mac}/firewall` | Advisory firewall-block suggestions for one device: what it reached, how chatty it is, and the rule to add (World Assistant never changes your firewall). Reads the gateway's firewall log and the device's DNS lookups. |
| PUT | `/v1/network/devices/{mac}/identity` | Confirm what a device is (accepting Discovery's guess or your own words), or clear it with an empty value. |
| GET | `/v1/network/events` | The newest events: kind dns, firewall, client, dhcp or system; action allow, block, join, leave, lease. |
| GET | `/v1/network/settings` | Get Settings  |
| PUT | `/v1/network/settings` | How long events are kept, and the new-device notification. |

## notify

| Method | Path | What it does |
|---|---|---|
| POST | `/v1/notify/check` | Check every step to the phone that can be checked from the server, in order, and send a test message. |
| GET | `/v1/notify/log` | Get Log |
| GET | `/v1/notify/settings` | Get Notify |
| PUT | `/v1/notify/settings` | Put Notify |
| POST | `/v1/notify/test` | A test notification now (quiet hours and the switches do not apply). |

## nutrition

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/nutrition` | Overview |
| DELETE | `/v1/nutrition/choice` | Forget |
| PUT | `/v1/nutrition/choice` | What an ingredient is, remembered for every recipe that has it. |
| GET | `/v1/nutrition/foods` | Foods Like |
| POST | `/v1/nutrition/load` | Load Now |
| GET | `/v1/nutrition/recipe/{rid}` | One |
| POST | `/v1/nutrition/recipe/{rid}/confirm` | Confirm |
| GET | `/v1/nutrition/week` | One serving of each meal KitchenOwl's planner has. Only what is planned: not breakfasts, packed lunches or snacks, and not what anyone ate. |

## ocpp

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/ocpp` | Every charger World Assistant has heard from, with its state, the last week's restarts, drops and faults, and the address to give a charger. |
| PUT | `/v1/ocpp/backend` | Switch which OCPP central system drives the charger, live and without a redeploy: "builtin" (World Assistant's own WebSocket server) or "ocpp2mqtt" (the external bridge, driven over MQTT). Both run; this chooses the one in charge. Optionally set the MQTT base path ocpp2mqtt publishes under. |
| DELETE | `/v1/ocpp/charge-now` | End Charge now: back to the mode and current limit from before. |
| POST | `/v1/ocpp/charge-now` | Charge now, whatever else is set: the charger to On (which the charging plan, Home Assistant's switch, the planner and the car's target guard leave alone), any current limit lifted, and a charge started. Until the car is unplugged (or a day passes), then back to the mode from before. The car's own charge limit still applies. |
| PUT | `/v1/ocpp/mode` | The master switch: off (the charger refuses to charge), on (charges whenever the car is plugged in) or auto (Home Assistant's charging plan decides). Kept, and applied to every connected charger now. |
| PUT | `/v1/ocpp/settings` | Which chargers may connect (by id; none listed: any on the home network), how often to ask for meter readings while charging, whether to publish the charger to Home Assistant, and whether Home Assistant may control it. |
| POST | `/v1/ocpp/{cid}/command` | Any of the commands in protocol.COMMANDS: Reset {type: Soft\|Hard}, GetConfiguration {keys}, ChangeConfiguration {key, value}, TriggerMessage {message}, UnlockConnector, ChangeAvailability {type}, ClearCache. |
| PUT | `/v1/ocpp/{cid}/current` | Set (or clear, with null) a maximum charging current, sent to the charger as an OCPP charging profile and kept. Not every charger honours it, so the result carries the charger's own answer (Accepted / Rejected / NotSupported), and the charger's log (Logs, from the car charger) shows what it then did. |
| GET | `/v1/ocpp/{cid}/events` | Events |
| GET | `/v1/ocpp/{cid}/messages` | The newest messages either way, exactly as they went. |
| GET | `/v1/ocpp/{cid}/sessions` | Sessions |
| POST | `/v1/ocpp/{cid}/start` | Start charging now (OCPP RemoteStartTransaction on connector 1). |
| POST | `/v1/ocpp/{cid}/stop` | Stop the charging session the charger last said it started. |

## outdoors

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/outdoors` | Every item on the KitchenOwl Outdoors list with the products it follows: price now and before, the lowest seen, the shop's "was" price, stock, and whether it has dropped in the last seven days. |
| POST | `/v1/outdoors/check` | Price every item now (or one). Takes a second or two per item. |
| POST | `/v1/outdoors/items` | Put an item on the KitchenOwl Outdoors list and price it now. |
| DELETE | `/v1/outdoors/items/{key}` | Tick an item off the KitchenOwl Outdoors list (its prices stay, for if it comes back). |
| GET | `/v1/outdoors/settings` | Which KitchenOwl list is the Outdoors list, and the household's lists to choose from. |
| PUT | `/v1/outdoors/settings` | Choose the KitchenOwl list to use (none: the one called Outdoors). Not the shopping list. |
| GET | `/v1/outdoors/{key}/history` | Every price each product this item follows has had, newest first. |

## outside

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/outside` | List Outside |
| GET | `/v1/outside/keys/all` | Every key the 3rd party modules declare and whether each is set (for the Modules page). |
| POST | `/v1/outside/preview` | Read a repository's newest release and its manifest, and start the image checks. Nothing runs yet. |
| GET | `/v1/outside/removed/{mid}` | Removed |
| GET | `/v1/outside/runner/next` | The oldest waiting job for the runner (it marks it taken). |
| POST | `/v1/outside/runner/{jid}/done` | Runner Done |
| GET | `/v1/outside/{mid}` | Get One |
| POST | `/v1/outside/{mid}/approve` | Install a held update, agreeing to anything more it asks for (what you tick). |
| PUT | `/v1/outside/{mid}/auto-update` | Auto Update |
| POST | `/v1/outside/{mid}/install` | Install a previewed module with what you agreed to share. Refused while its checks have a problem (high or critical vulnerabilities can be accepted for this version with allow_vulnerable). |
| PUT | `/v1/outside/{mid}/keys/{name}` | One of the keys its manifest declares; given to it when it next starts (it is restarted now). |
| POST | `/v1/outside/{mid}/remove` | Remove every trace of it: its container, storage and images (the runner), then its keys, token, Home Assistant entities, settings, history and its row. GET /v1/outside/removed/{mid} has the report. |
| PUT | `/v1/outside/{mid}/settings` | Its settings, checked against the fields its manifest declares (World Assistant draws them; the module never adds its own). |

## ovms

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/ovms` | Every car heard from: battery, range, 12 V, charging, locked, where, how recently it reported, its warnings now and its last notifications. `vehicle` links an OVMS vehicle id to a vehicle on the Vehicles page. |
| PUT | `/v1/ovms/settings` | Whether to listen, the topic prefix the car publishes under (OVMS: Config → Server V3 → topic prefix; "+" for any part), and which Vehicles-page vehicle each OVMS vehicle id is. |
| POST | `/v1/ovms/{vehicle}/charge` | Start or stop charging the car. |
| POST | `/v1/ovms/{vehicle}/climate` | Turn the car's remote climate (pre-heat/cool) on or off. |
| POST | `/v1/ovms/{vehicle}/command` | Run any OVMS console command on the car and return its output (e.g. "stat", "charge start", "climatecontrol ?"). Needs the broker on TLS with World Assistant's login allowed to write ovms/#. |
| GET | `/v1/ovms/{vehicle}/history` | Metric History |
| POST | `/v1/ovms/{vehicle}/lock` | Lock or unlock the car (needs the OVMS module PIN). The PIN is not stored or logged. |
| GET | `/v1/ovms/{vehicle}/metrics` | Every metric the car has sent, as it stands, with when. |
| GET | `/v1/ovms/{vehicle}/notices` | Notices |

## people

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/people` | List People |
| POST | `/v1/people` | Add Person |
| DELETE | `/v1/people/break-glass` | Remove |
| GET | `/v1/people/break-glass` | Whether there is a break-glass account, its username, when it was made and last used. Never the password. |
| POST | `/v1/people/break-glass` | Make the break-glass account (or replace it: the old username and password stop working). The username and password are in this answer only: World Assistant keeps a hash of the password and cannot show it again. |
| GET | `/v1/people/days` | For planning (meals, lifts): each day's bank holiday, each school's day (school or not, and why), and who needs a lunch: children with a school day, by how they have lunch. With `diets`: who has a diet or allergies. |
| GET | `/v1/people/me` | Me |
| GET | `/v1/people/oidc` | The trial's settings, the return address to give the provider, and who has linked an account. |
| PUT | `/v1/people/oidc` | Put Oidc Settings |
| POST | `/v1/people/oidc/check` | Can World Assistant reach the provider, and does it describe itself as expected? |
| GET | `/v1/people/schools` | The schools and their calendars, from today on. |
| POST | `/v1/people/schools` | Add School |
| DELETE | `/v1/people/schools/{sid}` | Remove School |
| PUT | `/v1/people/schools/{sid}` | Change School |
| GET | `/v1/people/shadow` | What would have needed elevated rights, from the audit log (nothing is refused yet). |
| PATCH | `/v1/people/{pid}` | Change Person |
| DELETE | `/v1/people/{pid}/credentials` | When someone has lost their authenticator and passkey: the other admin clears them, and the person adds new ones. Needs elevated rights (shadow for now). |
| POST | `/v1/people/{pid}/emails` | An email address of theirs that Pocket ID does not give (or keep the one it gives, should Pocket ID go). |
| DELETE | `/v1/people/{pid}/emails/{address}` | Forget an address added here (one from Pocket ID goes when they are unlinked or change it there). |
| PUT | `/v1/people/{pid}/profile` | A person's profile: adult or child is required, the rest is optional. |

## photoprism

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/photoprism` | Answers |
| GET | `/v1/photoprism/photos` | Of a person, by the exact name given to their face there, or matching some words. |
| GET | `/v1/photoprism/photos/{hash_}` | Small Photo |

## pihole

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/pihole/device-groups` | Each device's Pi-hole groups (Kids, Adults, IoT...), by MAC, for the Network page. |
| POST | `/v1/pihole/devices/{mac}/block` | Add the domains you ticked to Pi-hole: for this device only (its own extra group, beside the groups it is in) or for one of your groups. Your groups and lists are never changed otherwise. |
| GET | `/v1/pihole/devices/{mac}/suggestions` | Suggested blocks for this device: what got past your Pi-hole lists over the last days that does not serve you, each with why, and what blocking it may break. Things it needs are shown as "keep". |
| POST | `/v1/pihole/devices/{mac}/unblock` | Undo: the domains World Assistant added for this device taken out of Pi-hole (all of them by default, and then its own group too). |
| GET | `/v1/pihole/groups` | Your Pi-hole groups (Kids, Adults, IoT...), each with its devices, and what gets past your lists for them this week. |
| GET | `/v1/pihole/settings` | Pi-hole's address and whether its app password is on the Modules page. |
| PUT | `/v1/pihole/settings` | Pi-hole's address on your network (such as http://192.168.1.10:8080). |
| POST | `/v1/pihole/test` | Sign in to Pi-hole and read its groups: says whether the address and app password work. |

## places

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/places` | List Places |
| GET | `/v1/places/search` | Candidates for a described place, e.g. "the O2 in London". When a position is given (the phone's location), nearby matches are preferred so the right one is first. Read-only: nothing is saved. |
| DELETE | `/v1/places/{place_id}` | Delete Place |
| PUT | `/v1/places/{place_id}` | Put Place |

## planner

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/planner/charging` | The latest decision and why; how often it matched Home Assistant's plan; and each time they differed. |
| GET | `/v1/planner/demand` | How predictable evening demand is from the cold (a straight-line fit of each evening's kWh on its heating degree-hours), and tomorrow evening's likely need. Worked out at most every six hours unless fresh. |
| GET | `/v1/planner/live` | What is happening now, for the flow picture: the inverter's power flows, the stores, the car's and heat pump's power, and the efficiencies (measured where the records allow, otherwise typical figures, listed as assumed). |
| GET | `/v1/planner/loads` | The flexible loads and how the planner would share power between them now (shadow: nothing is acted on). |
| GET | `/v1/planner/outlook` | Now, expected, and for today and tomorrow either what is worth moving (what, when, how much, the saving) or the plain reason nothing is. |
| GET | `/v1/planner/reviews` | Each month (the last 12): what charging the car really cost and what it would have with the planner in charge, worked out on the 1st. Also the month so far. |
| GET | `/v1/planner/savings` | What the planner expected to save (pence) in each day, week, month or year, newest first, and by load. Anticipated from the prices and what each load needed; the bill is the measure of what really happened. |
| GET | `/v1/planner/settings` | Get Settings  |
| PUT | `/v1/planner/settings` | The demand statistic and evening; the house battery and grid power entities for solar to spare (and which sign is export); and "act": World Assistant starts and stops the charger itself (Auto only). |

## pollen

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/pollen/grid` | The stored forecast for every point of the nationwide lattice (what Home Assistant filters). |
| GET | `/v1/pollen/history` | Recorded pollen levels per day (up to 90 days): each allergen, their total, and the allergy risk. |
| GET | `/v1/pollen/near` | Pollen levels by allergen for today and the next three days, plus the allergy risk. |

## postcodes

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/postcodes/near` | The nearest postcodes to a point: a reverse lookup, for a pin dropped on a map. |
| GET | `/v1/postcodes/{postcode}` | One postcode's position. |

## power

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/power/cuts` | Power cuts now near a saved place (home by default) or a point, the ones at the place first. |
| GET | `/v1/power/history` | Every power cut recorded at a saved place (home by default) in the last `days`: how long it lasted, how many homes, and whether power came back later than first promised. Kept for good (ukpn_fault_history). |
| GET | `/v1/power/supply` | What supplies a place: whether it is on UK Power Networks' network, the grid supply point, primary and secondary substation feeding it, and power cuts there now. |
| GET | `/v1/power/works` | UK Power Networks' street works near a place: under way (open) and planned (proposed). |

## properties

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/properties` | Properties |
| POST | `/v1/properties` | Add |
| PUT | `/v1/properties/docs/{mid}` | A document tied to a property by hand (it stays, whatever its words say), or to none. |
| POST | `/v1/properties/from-message/{mid}` | A property from one of its bills: the supply address, postcode and meter numbers read off it. It is named after the address's first part (rename it); the bill, and the rest of its post, are tied to it. |
| GET | `/v1/properties/of` | The property each document is tied to, for the Inbox and Scans pages. |
| DELETE | `/v1/properties/{pid}` | Forget |
| GET | `/v1/properties/{pid}` | One |
| PUT | `/v1/properties/{pid}` | Change |

## recipes

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/recipes` | Overview |
| POST | `/v1/recipes/books` | Add Book |
| PUT | `/v1/recipes/books/{bid}` | Change a book; its drafts are converted again (a book's measures change their grams). |
| POST | `/v1/recipes/from-message/{mid}` | This scanned document is a recipe: queued to be read (a page can take minutes on a CPU). Marked twice, it is the same draft. |
| PUT | `/v1/recipes/settings` | Put Settings |
| DELETE | `/v1/recipes/{did}` | Forget a draft; its scan goes back to the Scans tab unless another draft still has it. |
| GET | `/v1/recipes/{did}` | One |
| PUT | `/v1/recipes/{did}` | Change a draft while it is a draft (or after sending, to send it again): converted again on saving. |
| POST | `/v1/recipes/{did}/again` | Read the scan again (your changes to the recipe are replaced; the book and pages are kept). |
| POST | `/v1/recipes/{did}/by-hand` | Stop waiting for the model: an empty recipe beside the scan, to type in. A reading that finishes later is dropped. |
| POST | `/v1/recipes/{did}/send` | Make the draft a KitchenOwl recipe (private to your household), or update the one it made before. |

## records

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/records` | Listing |
| POST | `/v1/records/from-message/{mid}` | A "File" suggestion for an email that was not thought worth keeping by itself. |
| PUT | `/v1/records/settings` | Save |
| POST | `/v1/records/{rid}/review` | Review |

## roads

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/roads/tfl` | Every current or scheduled disruption, unplanned first, worst first. |
| GET | `/v1/roads/tfl/at` | Disruptions within `radius_m` of a point, nearest first. |

## rooms

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/rooms` | Every room, floor by floor, with its quiet hours and which air conditioners and thermostats are in it. |
| PUT | `/v1/rooms/control` | Switch radiator valve control on or off. Off by default; on, World Assistant sets each valve in a room that has a target (slowly, in half-degree steps). |
| GET | `/v1/rooms/plans` | Plans |
| DELETE | `/v1/rooms/plans/{floor}` | Delete Plan |
| GET | `/v1/rooms/plans/{floor}/image` | Get Image |
| PUT | `/v1/rooms/plans/{floor}/image` | Put Image |
| PUT | `/v1/rooms/plans/{floor}/shapes` | Put Shapes |
| GET | `/v1/rooms/preheat` | What the look-ahead for a room's comfortable range would have done (it only notes so unless it is switched to act): the latest notes, newest first, and each air conditioner's learned rates in °C per hour, warming and cooling (empty until it has three runs of its own). |
| PUT | `/v1/rooms/preheat/acting` | Let the look-ahead start the units (off by default). On: when a note says it would have started a unit, it does, once, unless the room's or unit's Automation is off or it is inside quiet hours. |
| POST | `/v1/rooms/sync` | Refresh the rooms from Home Assistant (needs its address and token on the Home Assistant page). |
| GET | `/v1/rooms/temperatures` | Every room's temperature now (a room sensor, else the radiator valve's, else an air conditioner's indoor reading), and where it came from. Read-only; the Rooms page marks it on each slider. |
| GET | `/v1/rooms/valves` | The radiator valves by room, with what each would be set to. Read-only; control is switched on separately. |
| PUT | `/v1/rooms/{area_id}` | A room's settings: quiet hours (the plan never starts or changes its air conditioners in them; a unit's own quiet hours win), its target temperature (for the radiator valves) and its Automation switches. Only what is sent changes: quiet hours are replaced when either time is sent, the target when it is sent. |
| DELETE | `/v1/rooms/{area_id}/merge` | Undo a merge: the room is its own again (its devices return at the next sync). |
| POST | `/v1/rooms/{area_id}/merge` | Treat this room as part of another (Home Assistant has two areas for one room). Its devices and sensors count for the other room; Home Assistant is not changed. Undo with DELETE. |

## scans

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/scans` | Overview |
| POST | `/v1/scans/finish` | Put the pages scanned so far together as a document now (rather than three minutes after the last one). |
| POST | `/v1/scans/look` | Ask the printer again which resolutions its scanner offers (the listener does it within seconds). |
| PUT | `/v1/scans/printer` | The printer to scan from: the scan listener leaves the old printer's panel and joins this one's within seconds. |
| PUT | `/v1/scans/settings` | "World Assistant (archive)" on the printer's panel, scanning at one of the resolutions the printer offers: what is scanned to it is only filed (no events or things to do) and kept for good, at that resolution (read from a 300 dpi greyscale copy, as any scan is). And "World Assistant (recipe)": what is scanned to it is not read as post, but goes straight to the Recipes page. Leave either out to keep it as it is. |
| POST | `/v1/scans/{mid}/join` | Join |
| POST | `/v1/scans/{mid}/pages` | Pages |
| POST | `/v1/scans/{mid}/split` | Split |

## schools

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/schools/boards` | The same as /{id}/boards for a web address: a sixth form with its own site, or a school not in the lists. Kept a day. |
| GET | `/v1/schools/calendar` | The same as /{id}/calendar for a web address: a college, or a school not in the lists. Kept a day. |
| GET | `/v1/schools/near` | Open schools around a point, as Here shows them: {text, blank, sections, schools}. |
| GET | `/v1/schools/search` | Get Search |
| GET | `/v1/schools/{key}` | One school by its id: a URN in England, or the nation and its reference elsewhere (wal-6622001, sco-5244439, ni-1234567). |
| GET | `/v1/schools/{key}/boards` | Which exam boards the school says it uses, and their codes, read from its own website (no official source says). Kept until the next 1 July to 1 October, when boards may change for a new school year; ?refresh=1 reads again. |
| GET | `/v1/schools/{key}/calendar` | The school's term dates, holidays, INSET days and exam dates, read from its own website (no official source publishes them), each with its page and the line it came from; what could not be read safely is under `unsure`. Kept 30 days; ?refresh=1 reads again. |

## settings

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/settings/keys` | Which keys are set and where each comes from (settings, file, vault, env). Never a value. |
| POST | `/v1/settings/keys/to-vault` | Copy every key saved here or in a secret file into the vault, then (by default) forget the copies saved here, so the vault is where they come from. Each is checked by reading it back through the app's own vault login before its copy here is removed. The token is used for this one write and not kept. |
| DELETE | `/v1/settings/keys/{name}` | Forget the key saved here; the secret file (if any) applies again. |
| PUT | `/v1/settings/keys/{name}` | Save Key |
| GET | `/v1/settings/look` | Get Look |
| PUT | `/v1/settings/look` | Put Look |
| DELETE | `/v1/settings/mqtt` | Forget the settings saved here (and the password saved here): .env applies again. |
| GET | `/v1/settings/mqtt` | The broker in use, where the settings came from, and how the last publish went. Never the password. |
| PUT | `/v1/settings/mqtt` | Save the broker settings (they win over .env). An empty server turns publishing off. |
| GET | `/v1/settings/mqtt/ca` | The CA certificate (public, not a secret), for the OVMS module and Home Assistant to trust. |
| POST | `/v1/settings/mqtt/test` | Try to connect with these settings (and this password, or the saved one), without saving anything. |

## setup

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/setup` | The setup checklist: what each source unlocks, whether it is set up and working, and where to get a key. |

## shopping

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/shopping/basket/{retailer}` | What is in the retailer's basket now (needs that retailer's login). |
| POST | `/v1/shopping/basket/{retailer}` | Put the last priced list's products for this retailer in its basket, each up to the quantity on the list. Items already there are topped up, never doubled. It never books a slot or checks out: you finish on their site. |
| POST | `/v1/shopping/clear` | Empty the whole list ({confirm: true}). The items stay in KitchenOwl's recent items, quick to add back. |
| GET | `/v1/shopping/list` | Get List |
| POST | `/v1/shopping/list` | Add an item to the KitchenOwl list (as the assistant's add_to_list does). |
| GET | `/v1/shopping/lists` | Each household with its shopping lists (id, name, how many items), to choose from. |
| POST | `/v1/shopping/login/{retailer}/code` | The code the retailer texted (Sainsbury's) or emailed, while its login waits. |
| POST | `/v1/shopping/login/{retailer}/continue` | After clicking the link the retailer emailed: look again, and finish the login if it is confirmed. |
| GET | `/v1/shopping/login/{retailer}/screenshot` | The newest screenshot of the retailer's sign-in page: what it showed when a login failed or waited. |
| POST | `/v1/shopping/login/{retailer}/start` | Log in with the email and password saved on the Shopping page. Sainsbury's then waits for its SMS code. |
| POST | `/v1/shopping/logout/{retailer}` | Logout |
| DELETE | `/v1/shopping/match` | Forget Match |
| PUT | `/v1/shopping/match` | Set Match |
| GET | `/v1/shopping/menu` | Get Menu |
| GET | `/v1/shopping/orders/{retailer}` | Recent orders at a retailer (Sainsbury's: upcoming ones too; Ocado: delivered ones only), each with the list items it covers, ready to tick off. Needs that retailer's login. |
| GET | `/v1/shopping/price` | Last Price |
| POST | `/v1/shopping/price` | Price the list at each chosen retailer: best match or your usual per item, totals, and the cheaper one. |
| POST | `/v1/shopping/session/{retailer}` | Cookies exported from your own browser after logging in there: the fallback when the login here is refused. |
| PUT | `/v1/shopping/settings` | Save Settings |
| GET | `/v1/shopping/slots` | The next delivery slots at one retailer, read only, kept for an hour (Sainsbury's needs a browser: 10-20 s). |
| GET | `/v1/shopping/status` | What is set up and reachable. Always answers; each part says what is wrong with it. |
| POST | `/v1/shopping/tick` | Take these items off the list (they have been ordered, say). They stay in KitchenOwl's recent items. |

## solar

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/solar` | Today's and tomorrow's expected kWh, what is still to come today, the power expected now, and each hour. |
| GET | `/v1/solar/accuracy` | Each recent day: the total forecast the evening before, and what the panels made (Home Assistant's statistic chosen on the page). How far off it usually is says how far to trust tomorrow's. |
| POST | `/v1/solar/from-home-assistant` | The arrays set in Home Assistant's Forecast.Solar integration, read from its files over the share set on the Home Assistant page (not saved: check them, then Save). |
| POST | `/v1/solar/refresh` | Fetch the forecast now (uses one of the hour's 12 requests for each array). |
| GET | `/v1/solar/settings` | Get Settings  |
| PUT | `/v1/solar/settings` | Your arrays (up to 6: forecast.solar allows 12 requests an hour, one an array) and the Home Assistant statistic that is the panels' total output (for the accuracy check). |

## stations

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/stations` | Stations whose name contains q, with how many closures each has now. |
| GET | `/v1/stations/alerts` | What is closed now: at the stations given (and others in the same building), or everywhere. |
| GET | `/v1/stations/near` | The stations closest to a saved place (home by default) or a point. |
| GET | `/v1/stations/{station_id}` | A station in full: facilities, entrances, platforms, and closures now. |

## status

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/status` | Status |
| GET | `/v1/status/database` | Postgres from the inside: connections by program and state, the cache hit rate, the biggest tables and, when the statistics extension is loaded, the statements that took the most time. |
| GET | `/v1/status/events` | Live stored events, optionally only those tagged to a corridor. |
| GET | `/v1/status/events/map` | Every live road event nationwide with where it is, for a client that filters by its own location (Home Assistant). Unplanned events always; planned only if they start soon. |
| GET | `/v1/status/jobs` | Jobs |
| GET | `/v1/status/memory` | What this process holds in memory: its size, how many Python objects of each kind, and the cache sizes. |

## stops

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/stops/near` | Stops within a radius, nearest first. |
| GET | `/v1/stops/{atco}` | One stop by ATCO code, the id TfL and the bus tracker use. |

## subject

| Method | Path | What it does |
|---|---|---|
| POST | `/v1/subject/email-check` | Did a pasted email really come from who it says? Its DKIM signatures checked here, and the reader's mail provider's own results (DKIM, SPF, DMARC). The message is read, not kept. |
| GET | `/v1/subject/graph` | Everything found about one subject (kept for 15 minutes; fresh=true asks every source again). |
| GET | `/v1/subject/report` | A summary report of one subject: what was found, grouped by source, with confidence and links, and as Markdown. |
| GET | `/v1/subject/resolve` | Get Resolve |

## sunsynk

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/sunsynk` | State |
| GET | `/v1/sunsynk/config` | The inverter's configuration as last read: the six charge/discharge slots (start, end, charge target, power, grid charge, discharge), the work mode and the battery limits. Read it afresh with POST /config/refresh. |
| POST | `/v1/sunsynk/config/refresh` | Refresh Config |
| GET | `/v1/sunsynk/history` | History |
| POST | `/v1/sunsynk/refresh` | Refresh |
| PUT | `/v1/sunsynk/settings` | Which cloud (Sunsynk, or Inteless for a Deye), the mode and the power limit. The login and the inverter's serial number (the key sunsynk_serial) are on the Modules page. |
| PUT | `/v1/sunsynk/slots` | Check a change to the charge/discharge slots. In shadow mode (the default) it is checked and recorded as what would be sent, and never sent. In act mode with `send` true it is sent: a fresh read, the change, the whole timer group written back, then a read to confirm it applied. Every attempt is kept (`sunsynk_write`). Never more than one write every ten minutes. |
| GET | `/v1/sunsynk/writes` | Every change attempted: what, by whom, and the outcome. |

## tariffs

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/tariffs` | The last comparison (worked out only when asked: POST /v1/tariffs/compare) and the settings. |
| POST | `/v1/tariffs/bill/{mid}` | Compare tariffs for an energy bill in the inbox, in Tariff Compare: the bill's own house, its use and its tariffs (compared against, never saved: it may be another house's, and this house's comparison is not touched). |
| GET | `/v1/tariffs/bills` | The energy bills compared (newest first). |
| POST | `/v1/tariffs/compare` | Work the comparison out again now (it fetches every Octopus tariff: about half a minute). |
| PUT | `/v1/tariffs/settings` | Count readings from (when the house last changed); your house battery's usable kWh and charge rate (for the shifted costs); your region if your tariff code does not say; and tariffs from other suppliers' quotes. |
| GET | `/v1/tariffs/verdict` | Would moving to the suggested tariff (or `candidate`, an import tariff code) save money once the car, hot water and battery are re-planned for each tariff by the same rules? Uses the last comparison's rates and the energy flow's hours. |

## tfl

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/tfl/boards` | List Boards |
| DELETE | `/v1/tfl/boards/{board_id}` | Delete Board |
| PUT | `/v1/tfl/boards/{board_id}` | Put Board |
| GET | `/v1/tfl/boards/{board_id}/departures` | Departures |
| GET | `/v1/tfl/direct` | Is there a through train between two National Rail stations (three-letter codes) in the next couple of hours? A "no" is not proof of an impossible journey (it may be a quiet hour, or need a change), so it is a hint only. |
| GET | `/v1/tfl/lines/status` | Lines Status |
| GET | `/v1/tfl/stations` | Find a station or stop by name. `source` tfl gives TfL stop ids, nationalrail gives three-letter station codes, any searches both and says which source each result belongs to (a station on both is listed once, as National Rail). Every result has "source" so a board can be saved without choosing it by hand. |
| GET | `/v1/tfl/vehicles/{vehicle}/stops` | The stops a TfL vehicle (a bus, mostly) has still to make, with predicted times. Give `station` (the stop the board is for) and the list starts there. For National Rail the stops come with the board itself. |

## trips

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/trips` | List Trips |
| DELETE | `/v1/trips/{trip_id}` | Delete Trip |
| PUT | `/v1/trips/{trip_id}` | Put Trip |
| GET | `/v1/trips/{trip_id}/conditions` | Conditions now, and planned works, on a trip's route. |
| GET | `/v1/trips/{trip_id}/cost` | Fuel needed and cost for a routed trip, at typical and cheapest prices on the route. |
| POST | `/v1/trips/{trip_id}/route` | Route the trip with Valhalla and (re)build its corridor. |

## vehicle-checks

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/vehicle-checks` | List Checks |
| POST | `/v1/vehicle-checks/{vehicle_id}/check` | Check Now |
| PUT | `/v1/vehicle-checks/{vehicle_id}/registration` | Set Registration |

## vehicles

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/vehicles` | List Vehicles |
| GET | `/v1/vehicles/home-rate` | The rate an electric vehicle's trip cost uses when no home rate is given: the Energy tab's cheapest. |
| DELETE | `/v1/vehicles/{vehicle_id}` | Delete Vehicle |
| PUT | `/v1/vehicles/{vehicle_id}` | Put Vehicle |
| POST | `/v1/vehicles/{vehicle_id}/boost` | The one-off "charge to 100% for a long drive". The planner charges to 100% while it is on, and clears it once the car gets there. |

## weather

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/weather` | Now, the next 48 hours, and today plus the next six days in brief (low, high, rain, sunshine, heating degree-hours all day and 16:00 to 19:00). |
| GET | `/v1/weather/history` | Each past day as it turned out: low, high, rain, sunshine and heating degree-hours (all day and 16:00 to 19:00). |

## wishlist

| Method | Path | What it does |
|---|---|---|
| GET | `/v1/wishlist` | Every wish on the KitchenOwl wishlist: `now` is what is coming or on sale, `last_seen` the latest match, `last_on_sale` the latest on-sale date any match had. |
| POST | `/v1/wishlist/check` | Search Aldi and Lidl and read the shops' prices now, for every wish or one. Takes a few seconds per wish. |
| POST | `/v1/wishlist/items` | Put a wish on the KitchenOwl wishlist, as adding it in the app does, and check it straight away. Links to the product at shops are read first: those World Assistant can price go into its description (an existing wish gets them added), the others are said why. |
| DELETE | `/v1/wishlist/items/{key}` | Tick a wish off the KitchenOwl wishlist (its history stays, for if it comes back). |
| GET | `/v1/wishlist/prices` | The table of prices at the shops: each wish's products, now, the change over a week, the lowest, 30 days. |
| GET | `/v1/wishlist/settings` | Which KitchenOwl list is the wishlist, and the household's lists to choose from. |
| PUT | `/v1/wishlist/settings` | Choose the KitchenOwl list to use as the wishlist (none: the one called Wishlist). Not the shopping list. |
| POST | `/v1/wishlist/share` | A product's page shared from a phone (an iOS Shortcut or the share sheet): added as a link to the wish whose name it matches, or to the wish named, or as a new wish named from the page; then checked. |
| GET | `/v1/wishlist/{key}/seen` | Every product that matched this wish, the latest first. |

## Other

| Method | Path | What it does |
|---|---|---|
| GET | `/api/display` | TRMNL's call (and any screen's): where to fetch the picture, and how long to sleep. Its battery and signal, sent as headers, are kept. |
| GET | `/api/setup` | TRMNL's first call. Only from the home network, where no token is needed: the screen is told to carry on with none. |
| GET | `/healthz` | Liveness: the process is up. Does not touch dependencies. |
| GET | `/healthz/errors` | How many server errors this process has answered since it started, and its version (for updates). |
| GET | `/mcp` | Mcp Get |
| POST | `/mcp` | Mcp Endpoint |
| GET | `/readyz` | Readiness: Postgres and Redis are reachable. |
