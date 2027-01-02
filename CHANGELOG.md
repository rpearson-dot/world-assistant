# Changelog

Format follows [Keep a Changelog](https://keepachangelog.com/); versions follow [SemVer](https://semver.org/).

## [Unreleased]

## [0.174.1] - 2027-01-02

### Fixed
- **Exam boards: the exams office's own list is believed** over passing mentions on a school's other pages, which added boards it does not use. Exam timetables are no longer read for them.
- **School websites with very large pages are read.** Some put half a megabyte of styling before their menu, so no links were found.

## [0.174.0] - 2027-01-02

### Added
- **A school's term dates,** read from its own website when asked: terms, holidays, INSET days and exam dates, each with the page and line it came from. Lines that cannot be read safely are listed apart, never guessed, and mock timetables are given as links. On a school's card, for the assistant (`school_calendar`), and for Revision Assistant (`/v1/schools/{id}/calendar`, or `/v1/schools/calendar?url=` for a college or a school not in the lists). It does not find dates in pictures or behind a sign-in.
- **Exam boards from PDFs and shared Google Sheets,** where many schools list them, with the boards' codes and whether each is the GCSE or the A level. A sixth form with its own website can be asked by address (`/v1/schools/boards?url=`).

### Changed
- **A school lookup that someone asks for no longer stops at robots.txt,** which is for programs that gather pages by themselves. The yearly reading again still keeps to it.

### Fixed
- **A robots.txt that names World Assistant is kept to** by the jobs that read by themselves. It was passed over when everyone else was allowed.
- A school's website is connected to at the very address that was checked to be public.

## [0.173.1] - 2027-01-02

### Added
- **PhotoPrism** (module `photoprism`, docs/photoprism.md): your own photo library, looked through by person or by words. Cards opens on photos of whoever's birthday it is. Give its address and an app password under Modules. It only reads; private photos and videos are left out, and someone who may only look is not shown it.

### Changed
- **The setup walk asks for each key in words,** and shows an address as you type it. PhotoPrism is among them.

### Fixed
- **Cards prints to a printer that accepts only encrypted connections.** It answered "HTTP 426"; World Assistant now asks again, encrypted.
- **Plain words in place of codes.** Across the pages, "HTTP 502" and "Failed to fetch" now say what happened and what to do, and so does everything a printer refuses.
- **Cards takes an iPhone's photos (HEIC) from a computer.** A phone converts them as they are chosen; a PC does not, and they were refused. They are read in a limited process of their own.
- **A picture can be dropped on the Cards page or pasted,** as well as chosen. One that is still in OneDrive or iCloud and cannot be opened says so.

## [0.173.0] - 2027-01-02

### Added
- **Cards** (module `cards`, docs/cards.md): greetings cards from your own picture and words. Home offers one two weeks (or as long as you choose) before a birthday, anniversary, wedding and the like, found in dates of birth, the shared calendar and events accepted from emails and scans; never to the person whose day it is. Printed on A4 with marks to cut and fold on, 2 mm inside a C6 envelope all round, with the inside left blank, printed on the back, or on a plain-paper insert. An envelope to cut, fold and glue from a sheet of A4 can be printed too, with the address and who it is from. Cut by hand along marks, or choose a solid border for a machine that scans and cuts, such as a ScanNCut.
- **Printing straight to your printer** from the Cards page, as well as a PDF: a side at a time, with how to turn the paper, and a plain-paper test sheet that sets which way up the second side goes. Any AirPrint or Mopria printer on the home network; the Scans page's printer unless another is set.
- The assistant can say what cards are coming up (`cards_coming`).

## [0.172.4] - 2027-01-02

### Fixed
- **Buses: a stop used in both directions no longer stops a tracker being set up.** A bus station or a hospital can be one stop for both ways; World Assistant took it for the other side of the road and refused two stops its own page had offered.
- **The bus set-up form fits a phone.** A long stop name pushed the page wider than the screen.

## [0.172.3] - 2027-01-01

### Fixed
- **Read it and Remove take an email off Set aside at once,** and say what happened. The row used to stay until the rest of the page had been fetched again, and the message vanished.
- **Apple Calendar invitations from the household are recognised when Apple gives a stand-in organiser** (an imip.me.com address): the person's own address beside it is used. One that is still set aside says who organised it.
- **An Apple Calendar invitation suggests only its event,** not "accept or decline" or Apple's small print.

## [0.172.2] - 2027-01-01

### Added
- **A home page, privacy policy and terms** for the project (docs/index.html, privacy.html, terms.html, served by GitHub Pages), which Google asks for before a Nest connection can be published.

### Fixed
- **The newest release is remembered after every look for one.** Only Check for updates used to save it, so after an update the last known release could be days old, and the assistant reported one older than the version running. Update now and the nightly run save it too.

## [0.172.1] - 2026-12-31

### Changed
- **Suggestions to review are grouped by email** (and by document on Scans): the subject and who sent it once, everything suggested from it underneath, and Add all or Ignore all for the whole email. With more than three waiting, only the first starts open.
- **Recent emails is now Processed emails**, and starts closed: only emails with nothing left to review, with how many are still being read or could not be. An email still to review has the same buttons under More.
- **The ways to scan are back on the Scans page:** Standard, Recipe and Archive, each with a tick, and for Archive the resolution, from what the printer offers. They had moved out of sight, behind Settings, in 0.171.0. A button asks the printer again which resolutions it offers.

### Fixed
- **A Nest whose Google sign-in had ended could not be reconnected from its page:** the Connect box was hidden once keys were saved. It now comes back as "Sign in to Google again" and uses the saved project and client, so nothing is typed twice. An address pasted too late says so.

## [0.172.0] - 2026-12-31

### Added
- **The worker watches its own memory**, which has been climbing by about half a gigabyte a day. It notes which job adds to it and which kinds of object pile up, hands free memory back every hour, and above 1,500 MB restarts itself between jobs (`WA_WORKER_MAX_MB`; 0 never). `whats_wrong` says what it has found.

- **The assistant can start an update** when you ask it to (`start_update`), and say how it is going (`update_status`). It presses Update now and nothing more: the newest release, its signature checked, a backup first, and sent back if it fails. It must be confirmed, waits if the car is charging, and is refused to a client that may only read and to anyone known not to be an administrator.

### Changed
- **The charger's week counts what really happened.** A fault is counted once, when it begins, not each time the charger repeats it, and the page and the assistant say what the faults mostly were. Weak signal is counted apart from faults. On the ocpp2mqtt route, World Assistant or ocpp2mqtt restarting is no longer taken for the charger restarting or dropping off, and a real restart is no longer missed.

### Fixed
- **Off-site backups to OneDrive and the PC had not run since 0.142.1 (17 December).** Each run first rebuilt its container, which the updater could not do: Docker's settings folder is read-only there. It failed before the backup began, so nothing was recorded. Building now has a folder of its own, a failed rebuild uses the container already there, and a run that cannot start is recorded as failed with its reason.
- A night without an update copied the same old backup off-site again. A fresh one is taken first when the newest is more than 20 hours old.
- "Some files could not be read" now says how many and names the first few, and `whats_wrong` covers the backups, here and off-site.
- "The previous worker did not stop cleanly" was logged at nearly every update, because the new worker starts before the old one stops. It is now said only of one that was killed, and a worker that keeps stopping says so.
- The assistant's log tools also blank Octopus account numbers, electricity meter points and meter serial numbers.

## [0.171.0] - 2026-12-31

### Added
- **A new Home:** what needs you first (jobs due, emails and scans with suggestions, recipes to check, anything the self-check found), then today and tomorrow (weather, days off, school, meals, events), then a line on the house. Each person sees their own. Modules add to it through a new SDK point, `home.today` (SDK 22).
- **A way back in from the server** when somebody has lost every sign-in method: `docker compose exec -it api python -m app.people.reset_cli`. It only clears that person's methods, is logged, and tells the administrators.
- **The assistant can say what is wrong with World Assistant itself** (MCP and Siri). `whats_wrong`: the version, how the last update went and which check stopped it, the self-check, failing jobs, and errors grouped with their cause and where in the code. `read_logs`: the log by words, module, seriousness and time. Both only read, for administrators; secrets, private addresses and email addresses are blanked.

### Changed
- Settings are off the last everyday pages: Vehicles, Inbox, Scans (the printer) and Archive. They are under Admin, Modules, "Its settings", or the link at the foot of the page.
- Clearing somebody's sign-in methods also ends any admin mode they still hold.

### Fixed
- The Inbox's settings (the mailbox, the model, names, senders) could not be reached at all since 0.165.0: they were hidden with no link to them.
- The Inbox and its settings were wider than a phone's screen.

## [0.170.1] - 2026-12-31

### Fixed
- **Updates were refused from 0.165.0 on.** Once the big venues near home had been looked for, the page listing them crashed (a saved date was read as something else), and one crash is enough to refuse a new version. It also stopped the daily read of fixture calendars. Broken since 0.158.0.
- Choosing a currency in the house settings would have done the same.
- A new version is no longer refused over a check the running version fails as well: that kept out the release with the fix.
- When an update is sent back, the Updates page says which check failed.

## [0.170.0] - 2026-12-31

### Added
- **New questions for the assistant** (MCP and Siri): what World Assistant did in the house and why, the nutrition of the week's planned meals or of one recipe, your menus, and scanned recipes waiting to be checked. All only read.

### Changed
- The assistant guide lists every tool, by subject, written from the tools themselves; a test keeps it so. The assistant is also told which tools change something from the same list.
- The guides, the README and messages in the app use today's menu names (Admin, Modules, Tasks, Food), and cover Nutrition, Apps and Activity.

### Fixed
- A shop's order email whose first sender could not be read, as happens with some forwards, was still read like a letter and its small print became jobs. It is now recognised by its order number and the shop it names. Orders with suggestions still waiting are read again once.
- The inbox tool said "thing to dos".

## [0.169.0] - 2026-12-31

### Added
- **Logos on the Apps page.** World Assistant finds each app's logo on the app's own page and keeps it, so apps on plain http and those that keep their icon somewhere unusual have one too, at home or away. For any other: Edit, Change, **Choose a picture**.

## [0.168.0] - 2026-12-31

### Added
- **Nutrition**, a module you can turn on or off: energy, fat, saturates, carbohydrate, sugars, fibre, protein and salt for a serving of each KitchenOwl recipe, and for the meals planned over the coming week beside an adult's daily guide. The figures are from the UK's food tables, fetched from GOV.UK and worked out on your server. Each recipe says which ingredients are not counted; choose the food, type the packet's figures or give a weight once, and every recipe with it is right.

### Changed
- The spreadsheet reader is part of the module interface (`app.xlsx`, SDK 20).

## [0.167.0] - 2026-12-31

### Changed
- **A scanned recipe goes through three steps, one at a time: Reading, Check, Send.** While it is read, the page shows its pages and how long it has been, not an empty form, and a notification says when it is ready. Check puts anything doubtful at the top and folds the rest away. After sending there is a link to the recipe in KitchenOwl.
- **Ingredients have room**: each is on its own block, with its name the full width.
- **"World Assistant (recipe)" is on the printer's panel** whenever Recipes from scans is on. Untick it on the Scans page to take it off.
- The Recipes settings are under Admin, like the other pages'.

### Added
- **Type it in myself**, beside the scan, instead of waiting for the model.
- The model's ingredients are checked against the print on the page: an amount it left out is taken from there, and an ingredient it missed is added and marked. A fraction the scan did not show clearly is left for you, never guessed.

### Fixed
- A recipe whose reading was cut off stayed "being read" for good, and could not be read again. It now starts again by itself once, then says why it failed. The model has longer (25 minutes), one recipe is read at a time, and an answer that repeats itself is stopped.
- "4 eggs" could become "4 g", and "1 tsp vanilla" "1 g".

## [0.166.0] - 2026-12-30

### Changed
- **A shop's order email is one card, not a list of jobs.** The Inbox shows what was substituted, what is not coming and the collection or delivery slot. "Add to the calendar" sends the slot as an invitation; if a later email changes the slot, the card offers to move that entry, and if the order is cancelled, to take it out. Later emails about the same order update the card, and an order with nothing to raise asks nothing. What is not coming can go back on the shopping list. Returns, refunds and voucher terms never become things to do, and what you bought never goes on the shopping list. It works for every shop and courier the Inbox knows. The first time it runs, shops' emails with suggestions still waiting are read again this way; what you accepted or ignored stays.

### Added
- **Ignore all**, on each email with more than one suggestion.

### Fixed
- Small print ("no action required", "return faulty items within 30 days") is not suggested as a thing to do from any email.

## [0.165.0] - 2026-12-30

### Added
- **Activity**, under Home: what World Assistant did in the house and why, in plain words. "Started charging the car: cheap until 05:30", "Warming Office early: it is 16.2° and should be 19° by 07:00". It says who asked when somebody did, and when something did not work. It covers the charger, rooms and radiators, air conditioning, the thermostat, hot water, the battery's charge windows, the car's commands and Pi-hole blocks, from this version on. `GET /v1/actions`; migration 0116; module SDK 19 (`app.actions.did`).

### Changed
- **Settings are no longer on the everyday pages.** Each page's settings are a page of their own under Admin: Modules, the module's row, Its settings (or the link at the foot of the page, for an administrator). This covers the charger, planner, solar, inverter, energy flow, tariffs and heat pump, and the pages that already folded theirs away: buses, trains, events, shopping, bikes and air conditioning. Nobody else is shown them.

## [0.164.0] - 2026-12-29

### Added
- **Apps**, under Home: a tile for each web app that runs beside World Assistant. Pocket ID, ntfy, Home Assistant, KitchenOwl, Paperless, Tariff Compare and Pi-hole appear by themselves when their address is known. An administrator adds others by pasting an address, and chooses who sees each (everyone, administrators, or some people). The page is left out of the menu of anyone with no apps. Each app keeps its own sign-in. See docs/menu.md.
- Modules can put their own web app there (module SDK 18: `apps`).

## [0.163.0] - 2026-12-29

### Changed
- **No page shows a box for the API token any more**, whoever opens it and from wherever. World Assistant knows you by your Tailscale login. If Tailscale is down, `/signin` takes the main token for one tab.
- **Read only for whoever it cannot recognise.** Once an administrator in People has opened World Assistant at the Tailscale address, a device it cannot tell (the server's own address on the home network, or a Tailscale login that is nobody in People) may look and change nothing, and cannot open the main token, a backup or a shop's sign-in page. The API refuses the change; the page says "Read only: sign in". Until then, and on an install without Tailscale, nothing changes. Home Assistant, the updater, Shortcuts and scripts send a token, which works as before; a wall screen still sends its readings and buttons. See docs/menu.md.
- A token sent from the home network is now honoured for what it is, with its own access, instead of counting as "home network".

## [0.162.0] - 2026-12-29

### Changed
- **A much smaller menu.** Four tabs for everyone: Home, Tasks, Food and Out. An administrator has one more, Admin, with Modules and Logs. On a phone the tabs are along the bottom, with nothing behind a "More" button. There were 28 links in six groups, the same for everyone.
- **The menu follows who you are**, by your Tailscale login and your role in People, with nothing to sign in to. Where nobody can be told apart (the server's own address), it shows the four tabs and a link to the same page at the Tailscale address. An install without Tailscale, or with no administrator's login in People, shows everything, as before. This changes what is shown, not what is allowed: every page still opens at its address. See docs/menu.md.
- **Your menu** (`/menu`, your name at the top right): add Inbox, Scans, Properties, Wishlist, Fuel, Vehicles, Bikes or Graph, and choose the look of that device. An administrator starts with all of them, everyone else with none.
- **One list of logs** in place of six pages: what modules report, changes made and tokens refused, the charger's lines and messages, and network events. Filter by how serious, where from, how far back and words. Old links go to it with their filter. `GET /v1/logs` and `/v1/logs/from`.
- Settings has three tabs instead of six: Modules, System (people, Home Assistant, notifications, places, updates, backups, look) and Setup.
- `/` opens Home instead of the map.

## [0.161.0] - 2026-12-29

### Changed
- **One set of ten groups for modules**, the same in the setup wizard, Setup and the Modules page: Around you, Heating and cooling, Energy and solar, Car and charging, Travel, Shopping and meals, Household and post, Your network, Who is behind it, and Bikes. "In the home" had held 21 modules.
- 15 modules now declare every other module whose data they read, shown on the Modules page under what each depends on. A new test holds every module to it (module SDK 17).

### Fixed
- The map, the knowledge graph's home map and flood notifications leave out a module that is switched off. Before, they went on using the last flood warnings, road events, power cuts or fuel prices it had saved.

## [0.160.0] - 2026-12-29

### Added
- **A better start for a new install.** Weather, Floods, Here and Home and life are on from the first start (World Graph: the graph, Tell me about and Who is behind a place; Bike Assistant: the bikes). The setup wizard offers ten bundles you can open and pick from, instead of a tick box for each of 59 modules. Existing installs keep what they have.
- **Setup asks for an MQTT broker only when something needs it, and says what:** Home Assistant (a new question), a car's OVMS module, or a charger on ocpp2mqtt. Before, it was always required, so an install without Home Assistant never finished Setup. Modules say so themselves (module SDK 16: `mqtt.needed`).

### Fixed
- **Saving the setup wizard no longer switches off Bus tracker, Trip conditions, Vehicles, Network devices, Knowledge graph and Routing.** They were missing from the wizard and from the Modules page; both show every module now, and the wizard changes only what you tick or untick.
- World Graph or Bike Assistant installed alone opened on a "switched off" page.
- Setup and Modules no longer list modules of a product the install does not run.
- Trip conditions leaves out a source that is switched off and says so, instead of showing the last flood warnings, road events or street works it had saved.
- Home map in the graph could not be switched off while the graph was on.

## [0.159.1] - 2026-12-29

### Changed
- The updater's Docker command line is version 29 (from 28), the off-site backup image is on Alpine 3.25 (from 3.23), and the example outside module on Python 3.15 (from 3.13).
- CI builds and uses the updater and off-site backup images, which it only linted before: the updater drives current and older Docker servers, and a backup repository made by the previous image is carried on, checked and restored by the new one, to a folder and to an SMB share.

## [0.159.0] - 2026-12-29

### Security
- **The weekly vulnerability scan runs again.** Its workflow file had been invalid since 0.147.0 (22 December), so the scan of 28 December did not run. It now also checks the CI tools' lock file.
- ntfy v2.11.0 → v2.38.3 and Caddy 2.10 → 2.11, both with security fixes. Both had been held back by their pinned versions.
- Every Python library is at its newest version (29 updated), except `redis`, which `arq` keeps on version 5.
- Supermarket service: Playwright 1.64.1 → 1.66.1, and `axios` updated (no known vulnerabilities left).

### Fixed
- **39 settings the docs describe now work from `.env`.** The compose files never passed them to the containers (the pollen budget, map tiles, how many Home Assistant locations and routes, graph distances, the outdoors shops and others). Unset, each keeps its default. If your `.env` already has one of these, it starts to take effect with this version.
- `WA_POLLEN_GRID_DEG` in the docs is really `WA_POLLEN_GRID_STEP_DEG`.

### Changed
- Docs corrected against the code: Pi-hole's endpoints, the architecture page's containers, ports and tables, how images are updated, and two broken links. New page for the Nest, Ecodan, inverter and energy flow. Every page is in the documentation index. Examples no longer name a real school, stop or address.
- CI holds a silent WebSocket through the front door for 90 seconds, as the charger's connection can be, so a new Caddy cannot quietly cut it off.
- Ollama 0.40.21 → 0.40.26. Dependabot also watches the updater, backup, test and supermarket images, and the supermarket service's packages.

## [0.158.2] - 2026-12-29

### Security
- Supermarket service: `hono` 4.13.16 → 4.13.28.
- CI: CodeQL actions 4.39.6 → 4.39.7.

## [0.158.1] - 2026-12-29

### Changed
- Big events: fixture calendars are read once a day (05:23), not every 6 hours.

## [0.158.0] - 2026-12-29

### Added
- **Big events and parking** (new module, no key). The big venues within 25 km of home (stadiums, arenas, racecourses) come from OpenStreetMap, checked weekly. Fixtures come from the calendars clubs, leagues and venues publish, added on the new Big events page and read every 6 hours. TfL's special-event road warnings are included. A fixture at a big venue near you says when to expect busy roads and trains; tick "Your team" to hear about a club's games home and away.
- **Here: Big events nearby and Parking.** Parking lists the car parks within 600 m from OpenStreetMap: spaces, fee, how to pay (RingGo and its location code where mapped), longest stay, customers only.
- Assistant tools `big_events` and `parking_near`.

## [0.157.0] - 2026-12-29

### Added
- **People: profiles.** Each person has a short profile: adult or child (the one thing asked), and optionally born, school, lunch (school dinners, packed or at home), diet, allergies and notes.
- **People: schools**, each with its own term dates, holidays, INSET days and notes (moved from the bus route log). Upgrading makes the bus route log's saved calendar the first school.
- `GET /v1/people/days`: each day's bank holiday, each school's day, who needs which lunch, and who has a diet or allergies.

### Changed
- **This week's menu** shows each child's lunch on school days (packed, school dinners or at home), school holidays and INSET days, and a "Cooking for" line with diets and allergies.
- **Bus route log** follows a school chosen from those on the People page; its own calendar editor is gone. With no school entered, every weekday counts. It no longer starts with a particular school's dates built in.

## [0.156.0] - 2026-12-28

### Added
- **This week's menu** (Home and life) shows, for each day, whether it is a school day (lunches to plan), a school holiday, INSET day or bank holiday, and the events in the calendar (accepted from the inbox, and the shared calendar), to plan meals around.
- `GET /v1/buslog/school-days`: each day a school day or not, and why, from the school calendar.

## [0.155.1] - 2026-12-28

### Fixed
- **Compare tariffs** on an email showed nothing: its result (or why it failed) is now shown under the email, and the last comparison is shown again after a reload.
- A bill read by the inbox suggested too much: several "pay" to-dos now become one (the one due last); a bare "call us" or "email us" line, "would you like to switch tariff?" (use Compare tariffs), Yes/No as things to agree to, and form links that are not web addresses are dropped.

## [0.155.0] - 2026-12-28

### Added
- **Inbox: mail forwarded by the household is read.** An email a permitted person's iCloud rule or Gmail filter forwards automatically is admitted as from them, when Gmail's check shows their own address sent it on and the original's signature (or the forwarder's ARC seal) passed. Forged originals, softfails and forwarding from small domains stay set aside.
- **Inbox: Read it** on an email set aside: it is fetched from the mailbox again and read, as if whoever pressed it had pasted it (no receipt sent).
- **Inbox: Apple Calendar invitations** to the shared address, signed by Apple and organised by one of the household, are read and noted; a switch on the Inbox page offers them as events instead.

### Changed
- The Inbox page's Sender rules card says what sender rules are for.

### Fixed
- Inbox admission read only each result's own clause of the Authentication-Results header, so a result quoted inside an ARC comment is not taken for the mailbox's own.

## [0.154.0] - 2026-12-28

### Added
- **Properties** (new module, under Home and life): the houses World Assistant looks after, this one and any other, each with its address, postcode, meter numbers and region (from the MPAN). **Add a property from this bill** on an energy bill reads them off it.
  - Every emailed, pasted and scanned document is tied to its property by a meter number or the postcode in its words, never by anyone's name; **For:** on each item on the Inbox and Scans pages shows it and ties it by hand.
  - The Properties page lists each property's documents and its bills compared (Compare tariffs, apart from this house's comparison). The assistant's **property_documents** gives each property's latest post.

## [0.153.0] - 2026-12-28

### Added
- **Compare tariffs on an energy bill** in the inbox (emailed, pasted or scanned; on the Inbox or Scans page and its File card): Tariff Compare reads the bill's comparison QR codes and tariff boxes and ranks its tariffs for that house's region and use against what it pays now. The bill may be another house's: nothing from it touches this house's comparison, its tariffs are saved nowhere, and the answer is kept apart, without its postcode or meter numbers. The assistant's **bill_tariffs** answers from the bills compared. Needs Tariff Compare 0.2.0.

### Fixed
- The bus tests no longer fail over Christmas: their sample day is never a bank holiday.

## [0.152.0] - 2026-12-24

### Added
- **Menus** (new module, under Home and life): a meal of courses for a number of guests, made of your KitchenOwl recipes and shown as KitchenOwl shows them. Courses appear as you add dishes to them (name them, give each an eating time, reorder them); any dish can be a side at a smaller portion (½ unless you change it), and servings are worked out for the guests.
  - **Cooking schedule** to print or save as PDF, worked back from when the first course is served: preparation done ahead (the day before or that morning) unless a dish cannot be, each dish ready as its course is served, and time to eat each course. It warns when preparation falls while a course is being eaten, when two things are prepared at once, and when the oven is wanted at two temperatures at once. With each dish's ingredients for the guests.
  - **Menu card** to print or share.
  - **Put on KitchenOwl**: every dish on KitchenOwl's planner for the day, at the servings it needs, and its ingredients on the shopping list, scaled.

## [0.151.0] - 2026-12-24

### Added
- **Post, a recipe or to archive, by email too.** Say what an email is with a word of yours: the subject starting **Recipe:** or **Archive:** (Keep: and Certificate: mean archive), the word alone on the first line of your note, or the shared address with **+recipe** or **+archive**. A word in what you forward never counts.
  - **A recipe** goes to the Recipes page, never read as post: one recipe per attached PDF or photo; with none attached, the recipe pages it links to (up to three), read from the site's own recipe markup without the model when it has it, with the page as the recipe's source in KitchenOwl; else the email's words.
  - **To archive** is only filed: no events or things to do, and its File card keeps it for good.
- **What is this?** on every item on the Inbox and Scans pages (Post, A recipe, To archive), replacing **This is a recipe**: changing it reads the item again for that, or hands it to the Recipes page. Pasting has **This is** too.

### Changed
- **"World Assistant (archive)" replaces "(high resolution)"** on the printer's panel: scanned at the resolution you choose (from 300 dpi), only filed and kept for good. The setting carries over.
- Receipts say what was received: "Got it, a recipe: …" or "Scanned to archive: …".

## [0.150.0] - 2026-12-23

### Added
- A recipe's draft says where the method and the ingredients give different amounts ("vegetable oil: 50 g in the ingredients, 30 g in the method"): a small model can put an amount on the wrong line.

### Fixed
- A send KitchenOwl fails half way (it saves the recipe before its ingredients) no longer leaves a copy each time: the next send finishes the half-made recipe.
- An amount printed in grams ("50g honey") that the model put in its estimate is the amount, not a guess to check.
- The Recipes page lines up: labels over their boxes, an **Optional** column for the tick box, and × says it removes the line.
- Servings written as a bare number ("2") are the recipe's yield, rather than a line of text over the method.

## [0.149.0] - 2026-12-23

### Added
- **"World Assistant (recipe)" on the printer's panel** (tick it on the Scans page): what you scan to it goes straight to the Recipes page. Its text is read from the pages, but it is never read by the model as post, so there is no File card and no wait for the post reading; it is never put together with post scanned at the same time. A page with hardly any print is read as handwriting when a model that reads pictures is chosen. Forgetting its draft puts it on the Scans page, read as post after all.
- **Crop a scanned page** on the Scans page (**Pages**, then **Crop**, and drag over the part to keep), for a recipe on a two-page spread or a receipt on a big sheet. Cropping happens after turning and the page keeps its scan's resolution (`crop` in `POST /v1/scans/{id}/pages`).

- **It's a recipe** on a scan's File suggestion, beside File and Don't file.

### Changed
- A scan marked as a recipe is the Recipes page's: it leaves Scanned documents, its post suggestions (File and the rest) are set aside, its pages are kept while its draft is there, and marking it opens the draft. Forgetting the draft puts the scan back. Marking it twice opens the same draft.
- Scanned post has no Kind of sender (there is no sender to sort).

### Fixed
- Sending a recipe with the same ingredient twice (flour for the dough and for dusting) failed with KitchenOwl's HTTP 500: KitchenOwl holds an ingredient once a recipe, so they are sent as one, their grams added up. Tags are sent once each too.
- A turned page keeps its scan's resolution in the archive's PDF, and is saved at a higher JPEG quality (92).

## [0.148.0] - 2026-12-22

### Added
- **High-resolution scanning:** choose a resolution on the Scans page, from those the printer says its scanner offers (WS-Scan's ScannerConfiguration), and a second name, "World Assistant (high resolution)", appears on the printer's panel. Its pages are archived at that resolution; reading uses a 300 dpi greyscale copy, as for every scan, so one scan does both.
- **Recipes from scans** (new module, under Home and life): **This is a recipe** on a scanned page (tick **Handwritten** for a card in someone's hand) has it read by the model chosen on the Inbox page into a draft on the new Recipes page, beside the scan. Every amount becomes grams, liquids too, by the book's measures (UK by default; US or metric per book), with nothing below 10 g rounded beyond 0.1 g; things counted stay counts; a weight the table does not know is marked to check. Oven temperatures become °C, with an option to take 20 °C off for a fan oven where the recipe gives none. The book (title, author, publisher, year, ISBN, measures) and pages are kept, read from the page where it shows them, and everything can be changed before **Send to KitchenOwl** makes it a private KitchenOwl recipe that scales by its servings, with ingredients linked in the method. Sending again updates it.
- The inbox's models answer other modules' questions in their own shape (`llm.answer`), under the same consent rule for hosted models.

### Changed
- A scanned document's PDF holds each page as the scanner sent it (the JPEG placed as it is): no second compression, and little memory even at 1200 dpi.

## [0.147.0] - 2026-12-22

### Added
- **The printer's address is set on the Scans page** (`PUT /v1/scans/printer`): the scan listener leaves the old printer's panel and joins the new one's within a few seconds, with no setup or restart. Only an address on your own network is taken. Setup's answer is the starting point.

### Security
- The dependency audit accepts CVE-2026-137940 (Pillow's ImageMath divide and modulo, a crash; medium) until Pillow 13.1.0, which fixes it, is released: World Assistant never uses ImageMath.

## [0.146.0] - 2026-12-21

### Changed
- **Home and life is its own menu group**, beside Outside and Inside: **Tasks** (the household jobs page, which was itself called Home and life), **Inbox**, **Scans** (with **Archive** as its tab), **Shopping** (List and Outdoors) and **Wishlist**. Inside keeps Home, Rooms, Energy and Networking.

## [0.145.0] - 2026-12-20

### Added
- **Wishlist prices table:** every product tracked at a shop, with its price now, the change over a week (▼/▲), the lowest seen and when, and a 30-day line (`GET /v1/wishlist/prices`).
- **Suggestions from more shops:** the product sitemaps of Overclockers, Ebuyer, Box, M&S and Halfords are read weekly alongside John Lewis's, each list kept apart (its own size, age and last-good copy). A wish shows up to two products a shop, not from shops it already has a link to.

## [0.144.0] - 2026-12-20

### Added
- **Wishlist: links without typing them.** Ask the assistant to add a wish with its John Lewis or PriceSpy links (`wish_add` takes links, reads each before saving it, and adds them to a wish already there), or share a product's page from your phone with an iOS Shortcut (`POST /v1/wishlist/share`, docs/wishlist.md): it joins the wish it matches, or makes one named from the page.
- **Wishlist: John Lewis suggestions,** from the product sitemap John Lewis publishes (read weekly; about 250,000 products): each wish without a John Lewis link shows the products that match it, with **Track this**. A failed or much smaller refresh keeps the last good list, and its age shows on the page.

### Changed
- **Wishlist prices are read only from known, tested shops:** John Lewis, PriceSpy, EE, Cartridge Save, Epson UK, Overclockers, Ebuyer, Box, M&S, Sainsbury's, Waitrose and Halfords, each on its own address. A link to anywhere else is refused with that list, so a link can never make World Assistant ask anything else.
- Ink, cartridges and toner count as accessories in wishlist matching: an ink set "for ET-8500" is not the printer.

## [0.143.1] - 2026-12-20

### Fixed
- **Wishlist:** John Lewis's search is no longer read: its robots.txt asks robots not to (`Disallow: /search`), so every check said so. A wish's price at other shops comes from the product links in its description (John Lewis's product pages are fine).

## [0.143.0] - 2026-12-20

### Added
- **Wishlist prices at other shops.** Put a link to the product in a wish's KitchenOwl description and its price is read every morning, from the shop's own product page (the standard schema.org data most shops publish); John Lewis's search is read for every wish too. A PriceSpy link gives the lowest price across the shops it compares. The Wishlist page shows the best price now and each shop's price and stock; a notification (new kind **Wishlist prices**) says when a wish is at or under its "under £…" price, or at its lowest yet. Public pages only, robots.txt obeyed; shops that block automated visits (Currys, Argos and Very, when tested) say so instead. `python -m app.modules.wishlist.sources.wishlist.pages <link or words>` shows what is read.

## [0.142.2] - 2026-12-18

### Fixed
- **Tell me about's report** could fail with Safari's "The string did not match the expected pattern": making it asked every source again straight after the graph had, and hit World Assistant's own limit on how often it asks Wikidata. A subject's answer is now kept for 15 minutes (the report and opening it again use it; `fresh=true` asks again), sources that are busy answer "try again in a minute", and the report page says what the server answered instead of Safari's words.

## [0.142.1] - 2026-12-16

### Changed
- **Scans are documents, not letters:** the model is told a scan could be a letter, certificate, form, receipt or anything else on paper, and the Scans tab and docs say "document".

### Fixed
- **Off-site backup:** the updater rebuilds the backup container when its files change, so a new backup script is used without a manual build.

## [0.142.0] - 2026-12-16

### Added
- **How it was read** (Show what was read, on the Inbox and Scans tabs): each step (getting the text, reading pictures, reading it), what did it, how confident or how long, each with 👍/👎 and a note, and a summary of ratings by method and model.
- **Read it again with another model:** any model the Ollama in use has, for the text and, if you like, the pictures first (hard pages or every page). Earlier readings are kept to compare; Process keeps them too.
- **Signed by:** the names and roles under signatures, shown on the letter.
- **Off-site status on Settings, Backups:** OneDrive and the PC are listed before their first copy, a copy in progress shows as copying now, and the next run is given.
- **Where each backup is held** (Settings, Backups): a Held on column, 🖥️ this server, ☁️ OneDrive, 💻 the PC, and backups now kept only off-site listed too.

### Changed
- **Off-site backup sends only the newest World Assistant backup**, unpacked, instead of every file in the backups folder. restic keeps the history itself and can now tell what is unchanged, so a night sends only what changed rather than a whole new backup. The first run is much smaller too.
- **Old off-site snapshots are dropped** once a new-style one exists: they held the whole backups folder and the keep rules would otherwise have held one for years.

### Fixed
- A scanned letter was described to the model as an email, so a small model could say "The email was sent on…"; the page also headed the scanner's note "The email", and the note ("scanned at the printer") could make the printer the sender. A scan is now a letter throughout, the model is given all of it, and the note is left out.
- Answers such as "Not specified" or "N/A" are blank, not shown as values.
- **Off-site backup:** restic now waits five minutes for rclone (was one), so a slow first contact with OneDrive no longer fails the run, and a failure shows rclone's own error rather than "context deadline exceeded".

## [0.141.0] - 2026-12-16

### Added
- **Off-site backup** (`docker-compose.offsite.yml`, offered by setup; docs/backup.md "Off-site"). World Assistant's backups and the archive (Paperless-ngx's export) go to OneDrive nightly and to a PC's shared folder whenever it is switched on, as encrypted restic repositories (7 daily, 5 weekly, 24 monthly, 7 yearly; 5% read back monthly).
  - Setup takes the OneDrive sign-in from `rclone authorize "onedrive"`, checks it, and asks for the PC's share. It makes the restic password and tells you to keep a copy off the server.
  - Settings, Backups shows the last run to each; admins are told when one fails or stops (OneDrive two days, the PC two weeks).
  - The updater runs it in its own locked-down container; World Assistant holds none of its keys.

## [0.140.0] - 2026-12-16

### Added
- **Assistant tools for Home and life.** They answer over MCP and Siri, read only, and only when the inbox is shared with the assistant. Each gives what was recorded (title, kind, sender, date, who it is for, link), never what a letter says.
  - `inbox_to_review`: what is waiting on the Inbox and Scans tabs.
  - `scanner_status`: whether World Assistant is on the printer's panel, and pages waiting.
  - `records_search`: filed documents by words, including the archive's full text.
  - `records_due`: records due for review.

### Changed
- The README and the documentation index now cover Home and life: household, people, the shared inbox, scanned post and the archive, and schools.

## [0.139.0] - 2026-12-16

### Added
- **Sign in to the archive with Pocket ID.** Setup asks for the client you made in Pocket ID and keeps its secret in the secrets folder (`paperless_oidc.txt`), not `.env`. See docs/records.md.
  - A person's first sign-in makes their Paperless account, in the Household group.
  - The admin password keeps working.
- **`id-bridge`** (with Pocket ID): answers Pocket ID's tailnet address inside the stack, so apps that must call it from their own container can (Paperless). It presents the certificate Tailscale got for that address, which it reads again hourly. It runs as root, because that is the only way to read the key, but with no capabilities and a read-only file system.

## [0.138.0] - 2026-12-16

### Changed
- **The bundled Ollama's models are chosen on the Inbox page** (Set up, *The bundled Ollama's models*), not in setup. Setup only asks whether to add Ollama, and a new install starts with phi4-mini.
  - Give the text model and an optional vision model, then *Download and check*.
  - The updater container writes the names to `.env`, downloads them through the model proxy, runs the digest and file check, and starts Ollama again (`scripts/model-runner.py`, in the background so Update now is never held up).
  - The page shows progress and the log. On success the new models are in use; a failed check changes nothing in use.

## [0.137.0] - 2026-12-16

### Changed
- **Scanned post and the archive are modules of their own**, listed on the Modules page, each with its own tab of Home and life.
  - **Scans** shows the scanner, the scanned letters and what was found in them.
  - **Archive** shows the records due for review, the latest filed, and the self-employed setting.
  - The Inbox tab shows emails only.
  - Their APIs moved to `/v1/scans` and `/v1/records` (docs/records.md).
  - Filing is suggested only while the Archive module is on.

### Added
- **Hard-to-read pages are measured and shown.** Every page read by OCR is scored from Tesseract's confidence in each word, and PDF pages that are mostly pictures are spotted. See docs/inbox.md, "Hard to read".
  - A message with a hard page carries a *hard to read* badge and says which pages, and why.
  - *Show where* draws the page with its doubtful lines outlined.
  - Every suggestion from such a message says to check it against the original.
  - Pages of PDFs that are mostly pictures now have their pictures' words read too.
- **Reading pictures: a vision model for the hard pages only.** It can be the bundled Ollama's (setup offers granite3.2-vision:2b or qwen2.5vl:7b, downloaded and checked like the text model), your own Ollama, an OpenAI-compatible server, or Claude with your consent.
  - Its text replaces Tesseract's for that page before the message is read.
  - It runs as its own worker job, one message at a time.
  - *Read the pictures* sends a message's hard pages again.

## [0.136.1] - 2026-12-16

### Fixed
- **The nightly update could hang**, and Update now was then never picked up. Its check for newer images of the other containers waited for ever on Ollama's one-off model check, which a dry run never starts. The check no longer waits on what services depend on, is capped at five minutes, and the whole step at 30 minutes.

## [0.136.0] - 2026-12-16

### Added
- **Scan post at the printer.** World Assistant appears on the printer's panel under Scan, then Computer (WSD), with no Epson software (`docker-compose.scanner.yml`, offered by setup).
  - Pages scanned within three minutes of each other become one letter, read like an email (OCR on each page). *Finish now* puts them together straight away.
  - On the Inbox page, a scanned letter's pages can be turned, reordered, taken out, split into two letters or joined to another.
  - A scanned letter is kept until it is filed, and a reminder goes out if it waits more than a week.
- **Filing and records** (`docker-compose.paperless.yml`, offered by setup), in an archive run by Paperless-ngx 3 on its own tailnet address. See docs/records.md.
  - Letters and emails worth keeping get a *File* suggestion: kind, sender, date, reference, who it's for, and a review date. Any other email can be filed with its *File* button.
  - Accepted documents are filed in the archive: scans as one PDF, emails as themselves plus each attachment.
  - Review dates follow UK guidance: tax records 22 months after the end of the tax year (five years for the self-employed or landlords, a setting); policies 6 years; bills and receipts 2 years; certificates, pensions and medical letters kept for good.
  - *Records* on the Inbox page lists what is due for review: keep another year, keep for good, hold, or destroy. Destroying deletes the documents from the archive and its trash, and the record says when and by whom.
- The model now also says what a document is (kind, sender, title, date, reference, amount) for filing.

### Fixed
- Running setup again with Ollama kept added it to `COMPOSE_FILE` a second time.

## [0.135.0] - 2026-12-16

### Added
- **Your choice: optional requests become one decision.** Fundraising, volunteering, clubs and "if you'd like to" emails become one card (not a list of tasks), with the form's link, any reply-by date and each thing you could agree to.
  - "We're taking part", with what you signed up for ticked, adds a reminder on Home and life only for each agreed thing that has a date. "Not for us" files it.
  - A later email about the same thing shows what you decided before.
  - Open decisions with a reply-by date appear on Home and life as "Decide: …".
  - The model is asked for decisions too, and any tasks that only belong to taking part (fill in the form, spread the word) fold into the decision.

### Changed
- **Pasted emails copied from Outlook on the web or Gmail** (the subject, then the sender, then "You" or "to me") keep their sender and subject. "Sent on behalf of" is understood, so an email a school sends through Arbor is sorted as school.
- **Shortened links** (bit.ly, tinyurl and the like) are never opened: they are shown for you to open.
- **Rough dates** ("early 2027", "in July", "late March") are read.
- A thing to do with no date is due a week after it is accepted, not the same day. An email with nothing to do says so.

## [0.134.0] - 2026-12-15

### Added
- **Paste or drop an email** on the Inbox page:
  - text copied from a mail app (with its From, Sent and Subject lines if it has them);
  - saved emails (`.eml`) dragged in or chosen, each read as its own;
  - files such as a letter's PDF, a photo, or a Word or Excel file, read together with any pasted text (up to 10 files and 30 MB).

  Each is read exactly like one forwarded to the shared address, and it works before the mailbox is set up.
- **Each email has Process, Add all and Remove.** Process reads it again. Add all accepts every suggestion still waiting. Remove forgets the email and its undecided suggestions, keeping anything already added from it; set-aside emails can be removed too.

## [0.133.0] - 2026-12-15

### Changed
- **The bundled model is fetched and checked before Ollama may start.**
  - A new `model-proxy` is the download's only way out, and lets through just Ollama's library and Hugging Face.
  - `ollama-pull` downloads only when the model is missing, so starting again never changes it (`WA_OLLAMA_REFRESH=1` fetches it again on purpose).
  - A new `model-check`, with no network, checks every part against its published digest and reads the GGUF header, metadata, tensor table and chat templates with strict limits. Ollama starts only if it passes.
- **The model's fingerprint** is shown on the Inbox page, checked daily and before reading any email, and every admin is told if it changes.
- **Hugging Face models** can be chosen in setup (`hf.co/<owner>/<repo>:<quantisation>`) as well as Ollama's library.
- **The default bundled model is `phi4-mini`** (MIT licence), as `qwen2.5:3b` allows research and non-commercial use only. A model already chosen in setup is kept.
- `app.egress_proxy`: a small allow-list HTTPS proxy (CONNECT only, public addresses only, connects to the address it checked), the start of the outbound allowlist in the security plan.

## [0.132.2] - 2026-12-15

### Changed
- **How long an update takes** (Settings, Updates) is now the average of the last five updates, rounded to the nearest 5 minutes, instead of a fixed "about a quarter of an hour". Until an update has been timed it still says about 15 minutes.

## [0.132.1] - 2026-12-15

### Changed
- **Neo4j 2026.11.0** (from 2026.10.1) for the knowledge graph. The existing graph is upgraded in place and keeps its store format; only a graph made from scratch uses the new block format, and the graph is rebuilt from Postgres anyway.
- **The bundled Ollama is set up like the other bundled services.** `scripts/setup.sh` offers it (and which model), the model downloads by itself on `docker compose up` (a short-lived `ollama-pull` container, the only part with a route out), and the shared inbox uses it unless another model is chosen. `scripts/ollama-pull.sh` is gone, and nothing needs editing by hand.

## [0.132.0] - 2026-12-14

### Added
- **Shared inbox** (new module, a tab of Home and life; [docs/inbox.md](docs/inbox.md)). Forward school, club and shopping emails to one shared address and World Assistant reads them: the forward is unwrapped to its original sender and date (forwarded as an attachment, or inline from Gmail, Apple Mail, Outlook or Yahoo, nested too), the sender sorted (school, clubs and activities, shopping, or a rule you make), PDFs read page by page with OCR for scanned letters, Word, Excel and calendar files read, and links read only on trusted sites (anything that pays, replies, unsubscribes or needs a sign-in is never opened, only shown). What it finds is suggested on the Inbox page: events (accepted ones go to each person's own calendar as invitations from the shared address, and a later email that moves a date updates the same event), things to do (on Home and life, reminded like any job) and shopping (to the shopping list). Nothing is added until it is accepted, unless a kind of sender is set to act by itself. The mailbox is read over IMAP with an app password, read-only; the same password sends the invitations, so no Google Cloud project is needed. The sender is told by notification when their email arrives and when it has been read, and on Sundays each person gets their week ahead.
- **Who may email Home and life.** People have email addresses (the one from Pocket ID once linked, and any added on the People page), and a new **May email Home and life** permission. Only those people's emails are read, and only when Gmail's own check says the signature passed; anything else is set aside unread (sender, subject and date only, for 30 days), with one notification a day to admins.
- **A choice of model for reading the wording**: none (rules only), an Ollama you run, an OpenAI-compatible server (LM Studio, vLLM, llama.cpp, OpenAI), or Claude through Anthropic's API (only once you accept that email text is sent to it). `docker-compose.ollama.yml` adds a bundled Ollama for a server with none of its own: CPU only, no port and no route out, capped at 6 CPUs and 6 GB, with `scripts/ollama-pull.sh` to download a model.
- **The assistant's `inbox_coming_up` tool** ("what's on for the kids this week?"), answering only when the Inbox page allows it, from what was accepted, never the emails.

### Changed
- The image includes poppler-utils and Tesseract (English), for reading PDFs and scanned letters.
- Module SDK 15: `app.people.mail_senders` and `addresses_of`.

## [0.131.0] - 2026-12-14

### Added
- **Schools: disadvantaged pupils and their funding.** An English school's results now show, beside each headline figure, the same figure for disadvantaged pupils (those the pupil premium is for), when the Department for Education publishes it. Each English school's pupil premium allocation (the published deprivation element, for the financial year, from GOV.UK) and each Welsh school's Pupil Development Grant (from gov.wales) are read monthly and shown with the school.
- **Which exam boards a school uses**, by subject, from its own website, when asked (no official source publishes it): its curriculum, subject and exam pages are read (robots.txt obeyed, public addresses only, at most 13 pages, one a second) and a board named beside a subject is recorded with the page it was on. Kept until the next 1 July, 1 August, 1 September or 1 October (boards change, if at all, for a new school year), and in those months `schools_sync` reads again, 20 a day, the schools already asked about; a site that does not say is reported as such. "Exam boards" on a school's card in Here, `GET /v1/schools/{id}/boards`, and the assistant's `school_exam_boards` tool.

## [0.130.0] - 2026-12-13

### Added
- **Schools** (new module, shared by every product), across the UK, each nation from its own government's open list, fetched weekly: England from the Department for Education's register, Get Information about Schools (phase, ages, type, trust, size, free school meals, religious character, admissions, last Ofsted inspection, address and website); Wales from the Welsh Government's DataMapWales (including Welsh-medium category); Scotland from the Scottish Government's school contact details (placed by postcode); Northern Ireland from the Department of Education's school-level data (placed by postcode through postcodes.io). One nation's list failing leaves the others loading. No headteacher's or anyone else's name is kept. An English school's latest results and pupils come from Explore Education Statistics (no other nation publishes school-by-school results openly) when it is first looked at, and are kept 30 days: key stage 2 for primary schools, GCSE (key stage 4) for secondary, 16 to 18 for sixth forms and colleges, and the January census, each the newest year for all pupils, with suppressed figures left out. On Here ("Schools", by phase, with each school's results a tap away), in Tell me about a place, and as the assistant's `schools_near` and `school` tools. `GET /v1/schools/near`, `/search`, `/{urn}`.
- **Planning applications near a place**, from the councils' own planning portals as gathered by PlanIt (planit.org.uk), which covers about 420 UK councils; planning.data.gov.uk's own applications cover only a handful. Applications within 500 m in the last year, nearest first, each linking to the council's page, with which council and how many are undecided. A point is asked at most once a week, one request every five seconds, and a "too many requests" pauses it for an hour. In the place profile (Here's "Who is behind a place" and Tell me about).

## [0.129.1] - 2026-12-13

### Fixed
- **Pocket ID starts on a new install.** It runs as user 65532 whatever `PUID` says, so its data folder, made by root, was not writable and it restarted every minute. `scripts/setup.sh` now makes the folder owned by 65532, and on Unraid puts it on the pool's own path (`WA_POCKETID_DATA_DIR`, `/mnt/<pool>/...`) where the folder is on one pool: SQLite on the merged `/mnt/user` view can be corrupted. The unused `PUID`/`PGID` settings are gone.
- **The Pocket ID guide** now says to open its address itself for the first admin account (`/setup` is the sign-in page), and how to add the household: a group, the client allowed for it, and a login code each.
- **A new Tailscale key for Pocket ID is used.** Its container kept the device it had saved, and once that was removed in the admin console it failed with "node not found" forever. Giving setup.sh a new key now clears the saved device.

## [0.129.0] - 2026-12-12

### Changed
- **Outside data is kept as long as it takes to change, and Here and Environment share it.** Opening Environment after Here no longer asks every source again: river, rain, tide and overflow readings are kept 15 minutes, air quality an hour, the gauges near a point a day, events six hours and food hygiene ratings a day. Points within about 100 m share one answer, readings are asked from the quarter hour (they were asked from the second, so nothing was ever reused), and each page asks about one search area wide enough for both. Pages reuse the location found in the last ten minutes instead of asking for a new fix. Buses and trains are still asked live; floods, fuel, chargers, roads and power cuts were already read from World Assistant's own copy.
- **Each part says how old it is.** Here shows "As of 14:05 · Refresh" on any part answered from kept data, and Environment shows it once for the page. Refresh, "Ask again" and `?fresh=1` on any endpoint ask the sources again. Replies carry the time in an `X-Data-As-Of` header (`app/freshness.py`).

## [0.128.1] - 2026-12-12

### Security
- **The CI security scan now looks at every page.** OWASP ZAP's baseline scan used to follow links from the start page only, and on these JavaScript pages it reached almost nothing. A hook (`scripts/zap-hook.py`) now shows it every page in the menu; `scripts/zap-verdict.py` fails the build on a High alert or on a scan that saw fewer than 30 pages, and lists the rest in the job summary. ZAP 2.17.1.

## [0.128.0] - 2026-12-12

### Security
- **Every World Assistant container is hardened by default**: no Linux capabilities and no way to gain privileges (`no-new-privileges`), in the base compose file rather than only in `docker-compose.hardened.yml`. The updater cannot gain privileges either. The hardened overlay keeps the read-only root filesystem and now puts `/tmp` on a volume: its 64 MB in-memory `/tmp` was too small for the boundary, street, Land Registry and bus timetable downloads.
- Build actions brought up to date: sbom-action 0.24.4, cosign-installer 4.1.4, CodeQL 4.39.6 for every step.

## [0.127.0] - 2026-12-12

### Changed
- **Pages cope with a module that is off.** Where a page shows something from another module, it now hides it when that module is off instead of showing an error or asking for it anyway: fuel types from your vehicles, station closures on Trains, power cuts on Energy, flood warnings on Environment, the Nest, Ecodan and Airstage sections of Rooms, the energy flow (Planner), the week's menu on Home and life (Shopping), the car's charge on the charger page (OVMS), and "Tell me about" on the Graph page. The Here page leaves out the parts of a product this install does not run, rather than listing them as switched off. A test now requires every such page to check.

## [0.126.0] - 2026-12-12

### Changed
- **The knowledge graph's home map now comes from World Assistant** (a new module, "Home map in the graph", at the extension point `graph.rows`), so World Graph names none of World Assistant's tables and runs cleanly on its own. Nothing changes in the graph you see; switch the module off to leave the home map out.

## [0.125.0] - 2026-12-12

### Changed
- **The menu shows only what is on.** A page whose module is switched off, or that belongs to a product this install does not run, leaves the menu, and a group with nothing left goes too. An install running one product shows its name in the bar, and one without World Assistant itself opens on its product's front door (`/graph`, `/bikes`).

## [0.124.0] - 2026-12-11

### Added
- **Products.** World Assistant, World Graph and Bike Assistant are now named products on one core, with shared modules for outside data (`app/products.py`, docs/products.md). `WA_PRODUCTS` in `.env` chooses which an install runs; empty runs all of them, as before. A module may need only the core, the shared modules or its own product; a test holds every module to that.

## [0.123.0] - 2026-12-11

### Changed
- **Modules switch off cleanly, a step towards separate products.** The knowledge graph builds from whatever is installed: a part whose module is not there is skipped instead of failing the rebuild. Its checks and event mutes no longer bring in the Home Assistant and Events page code. The bike garage reaches watched-route corridors only through the National Highways module (`corridors.list`, `corridors.delete`) and the rain gauges through the environment module's named calls. Every page is told which modules are on (`window.WA_ON`, `WA.has`), and the Events page's "Who is behind the venue" hides when enrichment is off. A module that calls another module's API must declare it; a test holds every module to that.

## [0.122.0] - 2026-12-11

### Added
- **Pocket ID, a passkey sign-in service, on trial** (`docker-compose.pocketid.yml`, docs/pocket-id.md). Optional: `scripts/setup.sh` asks. It runs on its own tailnet address (`https://id.<tailnet>.ts.net`). On the People and access page, each person can link their Pocket ID account and test it again; World Assistant checks the sign-in properly (PKCE, signature, issuer, audience, expiry, nonce) and records which account and whether it agrees. It grants nothing yet: who you are still comes from Tailscale.

## [0.121.0] - 2026-12-11

### Changed
- **Faster merge and release.** No separate release pull request: `scripts/bump-version.sh X.Y.Z` sets the version in the pull request being released. The release gate counts the pull request's green checks when `main` has exactly its files, instead of waiting for CI to run again. CI runs the staged-update, PostgreSQL-upgrade, OpenBao and supermarket checks only when a change touches what they test (`scripts/ci-changes.sh`), and everything every night.

## [0.120.1] - 2026-12-11

### Fixed
- **Charger showed 0 kW while the car charged.** Meter readings were asked for only while World Assistant believed the charger was "Charging", so a missed status change (after a drop-out) meant none all charge. Readings are now asked for whenever a car is plugged in, the status is asked for every 5 minutes, after each reconnect and as soon as power is seen without "Charging", and the page shows the last reading's age, with "no reading" instead of a 0 that looked real.

## [0.120.0] - 2026-12-11

### Added

- **Charge now.** One button on the Charger page (also "Charge now" in Home Assistant's charger mode, and the `charge_now` assistant tool, "charge the car now") that charges straight away whatever else is set: the charger goes to On (so the charging plan, Home Assistant's switch, the planner and the car's target are ignored), any current limit is lifted, and a charge is started. When the car is unplugged (or after a day) it goes back to the mode and current limit from before; End charge now goes back early, and choosing a mode ends it. The car's own charge limit still applies.

## [0.119.0] - 2026-12-09

### Added

- **Tell me about: a director's other companies.** A director or officer in a company's list opens the companies the Companies House register says they serve or served (current first, with role and dates), each a company to open in turn. Reached only from a company's list, by the register's own id for them: never by searching a name, and nothing else is looked up about them.

### Changed

- **Tell me about a company: its registered office, and each person once.** The registered office is shown (on the graph, the report and the Here card). Directors, officers and people with significant control are one list, each person once ("SMITH, Jane" and "Ms Jane Smith" are the same person): what they hold, how they control it, and the address the register gives for them (its correspondence address; the register publishes no home addresses), trusted a level more when both parts of the register name them.
- **What is near a company's registered office says so on the line, not the title.** The air quality, crime and the rest around the office keep their own short titles ("Air quality"), and the line joining them to the company reads "near its registered office" (in the report: "Air quality, near its registered office").

## [0.118.1] - 2026-12-09

### Fixed

- **Tell me about: a website's checks were missing unless the subject was an organisation.** Any subject's official website on Wikidata (an award, a work, a place) is now the "Website" link to the website as a subject of its own, with who registered it, its email protection and whether it is the official site, instead of a plain line of text.

## [0.118.0] - 2026-12-08

### Security

- **Supermarket service: no vulnerable glob.** open-supermarkets brought in rimraf 3, which needs glob 7 (a reported vulnerability, with no fixed 7.x). The one plugin that used rimraf now gets a small stand-in built on Node's own `fs.rm`, so glob, minimatch, inflight and their old dependencies are no longer installed.

### Added

- **E-paper screen: pages, buttons and the screen's own sensors.** Up to five pages of up to six panels, with a dot for each in the band. Each of four buttons has a job pressed and held: change page, draw again, or run a Home Assistant scene, script or button (or toggle a switch or light); the answer is the picture to show at once. A screen sends its own readings (indoors, its outdoor sensor heard over Bluetooth, its battery and signal) to `POST /v1/epaper/report`: they show on the E-paper page and in a panel, and go to Home Assistant as a device of their own, so a screen given new firmware keeps its thermometer and outdoor sensor.

## [0.117.0] - 2026-12-08

### Added

- **E-paper screen.** A picture of what matters now for an e-paper screen that wakes, fetches it and sleeps: 800 by 480, black and white, with the day and time and up to six panels, each an assistant answer (the weather, trains home, jobs due, the battery, the next buses...). Pick and order the panels on the new E-paper page, which shows the picture as the screen will. Speaks TRMNL's own-server protocol (`/api/display`, `/api/setup`), or any screen can fetch `/v1/epaper/screen.png` (or `.bmp`); on the home network no token is needed. A SwitchBot Weather Station (the same 7.5-inch, 800 by 480 panel) can use it once open firmware for it is published.
- **Tell me about: property a company owns.** For a company (from Companies House, or a Wikidata item with its company number), the land and buildings registered to its number in HM Land Registry's company-ownership file (CCOD), when loaded: how many titles, and the first 15 by address with tenure, owner and title number. A body made by charter or statute that the file lists with no number (the Bank of England) is found by its exact registered name, among unnumbered owners only.

### Fixed

- **Settings, Backups took three minutes to list.** Each backup's manifest was read by name, which made every archive be decompressed in full; only the first entry is read now.
- **Tell me about said the same thing more than once.** Two sources linking the same outside page are one finding, listed once with both sources and trusted a level more (an organisation's website was listed three times: Wikidata's statement, its link, and the site's own "Back to main menu"). The site's own navigation is no longer read as a menu or services link.
- **The `tell_me_about` tool** shows each candidate's id when it asks which one is meant, and takes the id alone.

## [0.116.1] - 2026-12-08

### Fixed

- **Settings: "can't access property textContent, $(...) is null".** The keys panel moved into the Secrets row was lost when the module list redrew (the Updates tab redraws it), so the page stopped loading. It is now kept, whatever redraws.

## [0.116.0] - 2026-12-08

### Changed

- **Dependencies.** Neo4j 2026.10.1, Eclipse Mosquitto 2.1.4; in CI, CodeQL 4.39.3, cosign installer 4.1.3, Docker login 4.8.0 and dependency review 5.0.1.

## [0.115.0] - 2026-12-08

### Added

- **Tell me about: is it the official site?** Every website starts with a verdict (Official, Probably genuine, Not confirmed or Caution) and the checks behind it: named as an organisation's official website on Wikidata, a registrant on the Companies House register, a certificate naming a verified organisation, a logo mark certificate (BIMI), its age and when the Internet Archive first saw it; against it, a lookalike of an official website seen before, calling itself an organisation whose website is elsewhere, an untrusted certificate, and the Spamhaus and OpenPhish block lists.
- **Check an email.** Paste a message (Show original / View source) to see whether it really came from who it says: its DKIM signatures verified against the sender's DNS, or the mail provider's own DKIM, SPF and DMARC results, with warnings when replies go elsewhere. On the Graph page beside Tell me about, `POST /v1/subject/email-check` and the `check_email` tool.
- **Tell me about: companies' listings and groups.** Where a company's shares trade and its ticker and ISIN (Wikidata, by its own item), its LEI with the parent it reports and its subsidiaries (GLEIF, by LEI or company number), and a delayed share price with a free Alpha Vantage key (covers London) or Twelve Data key (free covers US only). LEIs are subjects of their own.

## [0.114.0] - 2026-12-07

### Added

- **Tell me about: books, films, TV, music and games.** A person or company shows the works a record ties to them (a Wikidata statement naming them as author, director, producer, designer, developer, publisher, label, performer or composer, works about them, and the books, films and TV, and albums listed under their own Open Library, TMDB and MusicBrainz ids, with their IMDb page), never a work found by name. Books (by ISBN or title, from Open Library), films and TV series (TMDB, a free key in Settings) and games and other works (Wikidata) are subjects of their own, with their makers followed on only when the credit carries a Wikidata id.

## [0.113.0] - 2026-12-07

### Added

- **Tell me about: websites.** A domain or web address is a subject of its own, and an organisation links to its website. Its registration from the registry (RDAP: registered, expires, registrar, and an organisation registrant's name and address, matched to Companies House; a sole trader's when the site is their business; never a private person's otherwise), who handles its email and how well it is protected from forgery (DMARC, SPF, DKIM, MTA-STS, TLS reporting, BIMI, DNSSEC, graded with what is wrong), who runs its DNS and hosting, the services it has verified, what its home page is built with and loads, its social profiles, and the other websites tied to it by the same registrant, address or analytics id.
- **Tell me about: summary report.** Any answer as a report to read, print, save as PDF or copy as text, grouped by source with confidence and links: Summary report on the graph, `/v1/subject/report`, and `tell_me_about` with `report=true`.

### Fixed

- **Tests: Home and life no longer depend on the day they run.** (A job made or ticked "today" counted from the real date.)

## [0.112.0] - 2026-12-06

### Added

- **Rooms: a plan of each floor.** A new Plan tab on Rooms shows each floor's plan with its rooms coloured: by heating (each room's temperature against its target or comfortable range) or by Home and life jobs (overdue, due today, coming up). Tap a room for its details and links. Edit adds the floor's picture, exported from a floor plan app (SVG, PNG, JPEG or WebP, up to 4 MB): by default it is tidied in the browser to just its walls and rooms (door, window and furniture symbols and the grid removed, doorways closed), and the rooms are found from its walls, so each only needs tapping to say which room it is. Where none is found, drag a rectangle; a room of several parts is drawn as one. Merged rooms count as one. The picture is only ever shown as an image, so an SVG's scripts cannot run. `/v1/rooms/plans`.

## [0.111.0] - 2026-12-06

### Added

- **Tell me about: Members of Parliament from Parliament itself.** An MP or peer gets their seat (or the Lords), party, current government, opposition and other posts, and committees from UK Parliament's Members API, found by the parliament.uk id Wikidata gives (never by name), linked to their members.parliament.uk page; Wikidata's positions now say the constituency. A name with a title or letters after it ("… MP", "Sir …") is also searched without them, so "Antonia Bance MP" finds her.

## [0.110.0] - 2026-12-06

### Added

- **Home and life: rooms.** A job can belong to a room (Home Assistant's areas). The new Rooms card gives each room its people, who do and are reminded of its jobs unless a job names someone else (a child's bedroom to that child), and adds its cleaning jobs in one go (tidy, vacuum, dust, mop, bed linen, toilet and basin, surfaces, bins, windows, skirting boards, wardrobe), the ones that suit the room ticked already, each with how often. Filter the list by room. Rooms merged on the Rooms page are one room here too (a job or people given to an area before it was merged follow it), and the merged-in names count when suggesting cleaning (a "Downstairs loo" gets the toilet).
- **Home and life over MCP.** The assistant (Claude or any MCP client, and Siri) can now add jobs (`household_add`: what, how often, for whom, a room), see anyone's jobs by name or one room's (`household_due`), and tick off for a named person when it cannot be signed in (`household_done`).
- **Home and life: how often, quickly.** Adding a job offers every day, every other day, twice a week, weekly, fortnightly, monthly, every three or six months and yearly, with "Something else…" for any rule; starters can have their frequency changed before adding.

### Fixed

- **Home and life: the job form's layout.** Labels sit above full-width fields and the tick boxes line up, on a phone too.
- **Graph: a "Tell me about" answer could be drawn out of sight.** The view kept wherever the last graph had been moved or zoomed to, so a new answer could land off screen and the graph look empty. A new answer now opens in view, the graph brings itself back into view whenever it settles with nothing on screen, and a Fit button does it on demand. The things' names in Customise the view are no longer cut off, and the summary reads "held by: …, since …" without brackets inside brackets.

## [0.109.0] - 2026-12-06

### Added

- **Home and life, a new module (`household`).** Inside → Home and life: the household's recurring jobs in one place, daily to yearly, from vacuuming and the bed linen to the tax return. Each job repeats from when it was last done or on a schedule (every other Tuesday, the last day of the month, 31 January each year), shows in Overdue / Today / Coming up / Later, can be shared or taken in turns by people from the People page, reminds on the day (and optionally ahead), and is ticked off with who did it and when ("someone" when that cannot be told), skipped, taken back, with its history. A starter library adds common jobs in one go. A car's MOT expiry and tax due date join by themselves from Tax and MOT. Assistant tools `household_due` and `household_done`. See docs/household.md.
- **The menu, planned in KitchenOwl.** Home and life shows this week's menu from KitchenOwl's own planner (recipes given a day there), with the empty days and a link to plan; the starter library adds "Plan the menu (KitchenOwl)" (Sundays; add Wednesday for twice a week), which ticks itself off once each day until the next planning day has a recipe. Any job can tick itself off from a module's check ("Ticks itself when"; the new `household.checks` point). `GET /v1/shopping/menu`.
- **Notifications to each person's own topic.** What is meant for one person (their household jobs) goes to their own ntfy topic, listed on the Notifications page to subscribe to on their own phone; a new kind, Household jobs.
- **Module SDK 14:** the `household.due` point (a module offers dates something must be done by), `app.people.everyone` (the household's people) and `app.notify.send(person=...)`.

## [0.108.0] - 2026-12-06

### Added

- **The Gazette, a new data source module (`gazette`).** Notices from the UK's official public record: planning, road traffic orders, environment, water and energy notices around your places, and companies' insolvency and register notices (winding-up petitions, liquidation, administration, struck off, restored). Shown as a Here part, in Tell me about (for a company by its Companies House number, including organisations on Wikidata that record one, and for places) and through the assistant tool `gazette_notices`. No key. Notices about people (bankruptcies, deceased estates, partnerships, Trustee Act notices) are never read in, and the submitter's name is never kept: the Open Government Licence does not cover personal data. Following The Gazette's fair use policy and robots.txt: only its search feed, one request every 10 seconds across processes, a 429's Retry-After respected, the nightly search (02:23) only between 21:00 and 07:00, and a question asked within a week answered from what is kept. See docs/gazette.md.
- **Module SDK 13: the `subject.sections` point.** A module adds what it knows about a Tell me about subject (a company by its number, a place by its position) as sections.

## [0.107.0] - 2026-12-06

### Fixed

- **A Land Registry load could wipe a table.** Files are staged in an UNLOGGED table, which Postgres empties after any unclean stop, while the "carry on from row N" record survives. The next run skipped the rows it thought were staged and swapped in only what came after, so the live table lost them (the restrictive covenants were left empty). A load now checks the staged rows are really there before carrying on, starts the file again if not, and refuses to swap in fewer rows than it read. The morning job also loads a file again when its table holds under half the rows recorded for it, so the covenants come back by themselves at the next run.

### Added

- **Tell me about says who does the job now, for every role.** An organisation's chief executive, chair, director or manager and board, a place's head of government and head of state, a person's positions and an office's holder are shown current first (no end date, Wikidata's preferred statement) with the one before, instead of the first six Wikidata lists, which are the oldest. An organisation on Wikidata with a Companies House number also gets the register's current directors and officers and its people with significant control (listed as the register lists them, not followed as people). The answer leads with who does the job now.
- **Tell me about an office says who holds it.** "Prime Minister of the United Kingdom" now answers "held by: <name> (since <year>, as recorded on Wikidata)" and who held it before, instead of a count of findings. Wikidata lists every holder oldest first; the current one (no end date, the preferred statement) is picked. The answer leads with the key facts in words, and each person, place or organisation a fact names can be followed like any other connection.
- **Tell me about follows connections.** Selecting a business near the place, or a company that owns land there, tells about it and adds what is known to that node, as if it had been asked about. Direct connections are gathered in the background as soon as they appear; their connections when selected; nothing more than two steps out (those offer a fresh start instead). A business near a place is a subject of its own (`biz:` ids).

### Changed

- **Tell me about says each thing once, and says when sources agree.** Duplicates (the same website or menu link however spelled, the same page linked twice, the same branch from the company's site and from OpenStreetMap) are one finding; one that different sources agree on names them ("confirmed by: website, openstreetmap") and is trusted a level more.
- **Tell me about: a heading's items are its own nodes, shown when you ask.** Each lease under "Registered leases here", each title under "Company-owned land nearby" and so on is a node joined to its heading (`LISTS`, up to 8 each), not a loose node on the place. Select the heading and press **Show the N listed** to bring them out, each to select. The same address in different capitals is no longer two nodes; two leases at one address stay two.

## [0.106.1] - 2026-12-06

### Fixed

- **Land Registry lookups read whole tables after a monthly load.** A load deletes the dataset and inserts the new file in one go, and never refreshed Postgres's statistics, so the planner could still think a table of millions of rows was empty and read all of it for a lookup of a few metres (3 minutes 24 seconds for one point). Each load now ends with `VACUUM (ANALYZE)` of its table.

## [0.106.0] - 2026-12-06

### Fixed

- **Here left out "Who is behind this place" (the Land Registry).** The place profile counted every Land Registry title row by row on each request (tens of seconds on the national file), so Here gave up on the whole part. It now uses Postgres's own estimate, reads the titles, sales and leases/covenants side by side, and gives the planning and food hygiene lookups 10 seconds each, so a slow one no longer hides the land figures.
- **The `here` tool said nothing about a part that did not answer.** It now ends with the parts that gave no answer in time ("No answer in time from: …; ask again for those") instead of leaving them out as if there were nothing there.

### Changed

- **Secrets and logging are in the Modules page's core list.** **Secrets (keys)** is a core row holding what was the "Where your keys are kept" card; the Logs module is now **Logging**, and its row says where the logs go, with a link to Logs → Sending.

## [0.105.0] - 2026-12-06

### Fixed

- **The car charged to 100% overnight on the ocpp2mqtt backend.** Home Assistant's charging switch was never listened to on that backend, so the plan's stop at the target went nowhere and the charge ran on until the car was full. The bridge now listens for `switch.wa_ocpp_charging` and `select.wa_ocpp_mode` and acts on them.
- **Stops over ocpp2mqtt used the wrong charge number.** World Assistant sent its own session number in RemoteStopTransaction, but ocpp2mqtt gives the charger its own (from 1), so the charger would refuse the stop. The bridge now records the charger's number from its meter readings and stops with that.
- **The charger's mode was re-sent every 10 seconds.** ocpp2mqtt repeats "connected"; each repeat was taken as a new connection, set Auto again and switched the charging gate off (about 26,000 log lines a day). It is now done once per connection.
- **Pi-hole asked to sign in every minute after refusing.** A 429 (its API sessions all in use) now waits 10 minutes before asking again, and the worker signs out when it stops, so it no longer holds a session until Pi-hole times it out.

### Added

- **Car charging in Home Assistant: a device, a package and a dashboard.** World Assistant publishes a **Car charging** device: its decision and why (`sensor.wa_car_charging_decision`), the car's battery (`sensor.wa_car_battery`), and controls it obeys: charge target, Boost to 100%, the low level and charge when low. On the Home Assistant page: `packages/world_assistant_car.yaml` (a one-line summary) and `dashboards/car-charging.yaml`, with nothing to edit. They replace the old `wa_ev_plan.yaml`; delete it from Home Assistant if it is still there.
- **The low level and "charge when low" live in World Assistant** (Planner settings `low_soc`, `low_on`), set from Home Assistant's Car charging device; Home Assistant's old helpers are read only until they are set. Saving the Planner page keeps them.
- **Home Assistant starting and stopping the charger is a setting, off by default.** Charger page → **Let Home Assistant start and stop charging**. Off: World Assistant's planner decides, Home Assistant has no charging switch, and a start or stop that still arrives, such as from an old copy of the removed `wa_ev_plan.yaml`, is refused and logged. The Off / On / Auto select stays in Home Assistant either way. `ha_control` in `PUT /v1/ocpp/settings`.
- **In Auto, a charge stops at the car's target.** If the car's battery (OVMS, fresh within 30 minutes) is at or above its target (80% if none) and the charger is charging, World Assistant stops it, and refuses Home Assistant's start and the restart after a charger hiccup for the same reason. A boost lifts it; On is unaffected; with no fresh reading it does nothing. Each stop or refusal is recorded on the Charger page.
- **The database, Redis and front door's logs, from the app.** Logs → Sending has **Also the database, Redis and the front door**: saving it asks the updater to add or remove `docker-compose.logging.yml` and restart those three (shown under Settings → Updates as "Applying settings"). No `.env` to edit. A new updater job, `apply`, and `GET /v1/auto-deploy/server` (what to switch); the updater changes only that file in `COMPOSE_FILE`.
- **wa-logs passes lines on to your own server** when the Logs page names one (UDP, TCP or TLS 1.2 or later), so the other containers always send to it over UDP on the same machine: a log server that is down can never stop them starting.

### Changed

- `WA_LOG_DRIVER_ADDRESS` is gone: the other containers always send to `wa-logs`, which keeps or passes on.
- A `wa-logs` that cannot write to its folder says to use Update now, which puts the folder right.

## [0.104.0] - 2026-12-05

### Added

- **Send the logs to a syslog server.** On **Logs → Sending**: nowhere (the default), the provided server, or one you already have (address, port, UDP, TCP or TLS, and the lowest level). Every World Assistant process (api, worker, listeners, network listener) sends every module's log, as RFC 5424 with the process as the app name and the module as the message id (TLS: 1.2 at the least, 1.3 when the server has it); changes apply within a minute, and a slow or absent server never holds a process up. **Send a test line** checks it. `GET`/`PUT /v1/logs/forwarding`, `POST /v1/logs/forwarding/test`. Module SDK 12 (`app.logship`).
- **A provided syslog server, `wa-logs`.** Keeps what it is sent in daily files under the data folder (`logs/<sender>/<date>.log`), for `WA_LOG_KEEP_DAYS` days (30) and at most `WA_LOG_MAX_MB` (2048). It runs from World Assistant's own image, so it updates with it.
- **The other containers too:** `docker-compose.logging.yml` sends Postgres, Redis and the front door's output to the same place with Docker's syslog log driver.

### Changed

- The Problems log can be filtered to the listeners process.

## [0.103.0] - 2026-12-05

### Added

- **Choose whether fuel prices go to Home Assistant.** On the Home Assistant page, under **What is sent** (`PUT /v1/ha/publish`). Fuel prices are every station in the UK as hundreds of map-tile sensors every half hour, so they are now **off unless switched on**; switching them off removes the fuel sensors from Home Assistant at the next publish. The Fuel dashboard and package need them on.
- **The listeners have their own container, `wa-listeners`.** The car (OVMS), the charger's MQTT bridge and the Home Assistant command topics for the air conditioners and the Nest ran inside the api, on the same event loop as every page, so a slow page could hold up a charger message. If the container is missing or stopped, the api listens itself after 90 seconds. The charger's built-in OCPP server stays in the api. Module SDK 11: the `listen` and `unlisten` points.
- **A held-up event loop is logged.** The api, worker and listeners each note when their loop is blocked for over 100 ms, naming the requests or jobs running (`the event loop was blocked for … ms; running: …`); `GET /v1/status/memory` counts the api's.

### Changed

- **Containers use two memory arenas** (`MALLOC_ARENA_MAX=2` in the image), so the thread pool no longer keeps far more memory than it uses.
- **The knowledge graph is rebuilt only when what it is made from has changed**, by Postgres's own write counters, and at least every six hours; it was rebuilt every half hour regardless.
- **Unchanged road events are not touched at all.** Events a complete pull no longer returns are cleared by id, so the "last seen" time is no longer rewritten on every live event every ten minutes.
- **Postcodes and bus stops load with COPY and one merge,** in one transaction, instead of about 425 batches of row writes.
- **Pi-hole: one session, kept.** The minute job signed in afresh every minute and left an HTTP client open each time; it now signs in once and closes what it opens.

## [0.102.0] - 2026-12-05

### Changed

- **Home Assistant is sent the same sensors with far fewer questions.** Every five minutes the publisher asked the API about 35 questions for 16 kinds of sensor, though most change a few times a day; it caused most of the route and status queries in the statement log. Each kind now has its own interval (5 minutes for live readings and departures, 10 to 15 for roads, trips, air and water and power, up to an hour for fuel, chargers, events, the wishlist, outdoors, food alerts and vehicle checks, six hours for pollen) and its last answer is sent again in between. The year of power-cut history and a bus tracker's 30-day record are worked out once a day and once an hour.
- **Road events are only written when they change.** Each poll rewrote every live event in full and re-tagged its corridors (about 186,000 statements a day). An event whose version is unchanged now just has its "last seen" time moved on, in one statement.
- **Jobs that run every few minutes keep fewer history rows.** A failure is always recorded; a success at most every 15 minutes, and always the first one after a failure. The capture job no longer writes a row when capture is switched off.
- **The watchdog measures the database's size once an hour,** not every few minutes.

- **Trip conditions are kept until there is news.** The answer for a trip "now" is reused until the road, TfL, flood or street-works poll stores something new, a trip is edited or its route rebuilt (15 minutes at most). The pollers say so through `app.changes`, new in module SDK 10.
- **Electricity rates are read from the database once every few minutes,** and again straight after a sync, instead of the whole rates table for every price question.
- **Each heat pump's, thermostat's and inverter's newest reading is found by index,** one lookup per device, instead of reading every stored reading (the same change the air conditioners had in 0.101.3). A new index covers the heat pump and thermostat readings.
- **The status page's job summary is kept for a minute.**

- **Bus trackers are no longer sent to Home Assistant.** Their sensors are deleted from Home Assistant on the first publish after updating; the Bus page and API are unchanged. The trains device is now called "Trains". The `bus.nearest_slot` module point and the old bus-only MQTT helpers are gone.

### Fixed

- **Cleared road events are deleted after 7 days.** They were never deleted: 544,000 rows (832 MB) against about 1,300 live.
- **Saved raw responses are deleted after a few days even when capture is switched off.** The clean-up ran only inside the capture job, so old captures (754 MB) were never removed.

## [0.101.3] - 2026-12-05

### Fixed

- **The conditions check along a route is faster.** `/v1/conditions` and the trip checks built the route's line from its JSON points inside each of the three or four database statements a request runs (about a second each in the statement log). The line is now built once, kept for five minutes, and handed to each statement.
- **The air-conditioner status reads one row per unit.** Finding each unit's newest reading, and newest successful one, read the whole readings table each time (about 200 ms, two thousand times a day). It now steps from unit to unit through the index; a new partial index covers the successful readings.
- **The Modules page no longer counts the national Land Registry files.** Counting `enrich_sale` and `enrich_covenant` took about 40 seconds each. It now uses Postgres's own estimate (and analyses a table once if it never has been), exact for small tables. The road-events total on the status page does the same.
- **Old job-history rows are cleared hourly, not with every job.** The delete ran about once a minute.

## [0.101.2] - 2026-12-05

### Fixed

- **The environment summary no longer takes minutes.** `GET /v1/environment/summary` (polled by the Home Assistant publisher and the pages) asked each air, river, rain, flow, tide and overflow source one after another, up to 20 seconds each, and every caller that arrived while the cache was cold started its own run: the slow-request log showed 14 to 458 seconds. The last good answer is now kept: up to five minutes old it is returned as it is, up to an hour old it is returned at once while a single refresh runs, and only the first call after a restart waits. The independent sources for a place are fetched together.
- **The source cache keeps what has not expired.** It was capped at 256 entries (0.101.0), but one summary asks for hundreds of addresses, so it could drop answers it still needed. It is now capped at 2048 and forgets expired answers first.

## [0.101.1] - 2026-12-04

### Changed

- **Every room's slider shows the temperature now.** The marker was only drawn for rooms with radiator valves, so a room with an air conditioner or just a sensor (the bedrooms, an en-suite) said "No room reading". It now comes from the room's own sensor, else the radiator valve's, else the air conditioner's indoor reading, from the new `GET /v1/rooms/temperatures`. The marker is a pointer under the track with its value ("Now 19.4°"), so it stays visible when the room is at the target, and the line above the slider says where the reading came from when it isn't a sensor.

## [0.101.0] - 2026-12-04

### Added

- **Settings > Status can show where memory and database time go.** `GET /v1/status/memory` reports the API's size, the Python objects it holds by kind and how full each cache is; open it twice a day apart and whatever grew is what is filling it. `GET /v1/status/database` reports connections by program and state, the cache hit rate, sorts that spilled to disk, the biggest tables and (once Postgres has restarted with the new settings) the ten statements that took the most time. Postgres now logs any statement over a second.

### Changed

- **Postgres is tuned for a home server.** It shipped with settings for a 1 GB machine. The compose file now starts it with 2 GB of shared buffers, a 6 GB cache estimate, 16 MB per sort, 256 MB for maintenance, compressed write-ahead log and a larger checkpoint window, plus 512 MB of shared memory. Commits still wait for the disk, so nothing is traded away for speed. Set `WA_PG_SHARED_BUFFERS`, `WA_PG_CACHE_SIZE`, `WA_PG_WORK_MEM` or `WA_PG_MAINTENANCE_MEM` in `.env` to change them (lower them on a machine with less than 16 GB). The database restarts once when the update is applied. `COMPOSE_REVISION` is unchanged: an older compose file simply keeps the old settings.
- **Every process has a known number of database connections.** The 31 sync jobs and probes each built their own engine with SQLAlchemy's defaults (5 connections and 10 more on demand); they now hold at most 2 and 3 more, the API and worker 10 and 10, and none keeps a connection longer than half an hour. One new core module, `app.db`, makes them (module SDK 9).
- **The Graph page remembers its fixed questions for two minutes**: the counts, the overview, a preset and expanding a node. A rebuild clears them. Your own Cypher and search are never remembered.
- **Caches that were keyed by place or route can no longer grow for ever.** The TfL, crime, food, environment and shopping-slot caches keep their newest 256 entries (module SDK 9: `app.ttlcache`).

## [0.100.2] - 2026-12-03

### Added

- **Slow requests and slow graph queries are logged.** Any page or API call that takes 1.5 seconds or more to start answering, and any graph query over a second, is written to Logs > Problems with its path (or Cypher) and time, so a slow page can be traced to what it called. The Graph page's "Everything around home" question took 3 seconds on the live graph (it walked every two-step path from a place with hundreds of nearby things); it now takes the best 60 links from home and at most 3 onward from each.

## [0.100.1] - 2026-12-03

### Changed

- **A QR code to add an authenticator app.** Adding an authenticator now shows a QR code to scan with the app's camera (the old link opened the Passwords app on a phone instead). The key to type by hand is still shown. The page also says why passkeys are unavailable when it is opened on the home-network address (they need the https tailnet address). Adds the small `segno` library to make the code on the server.
- **People can be edited on the People page.** Each person's name, Admin or User, and Tailscale login are editable in the table (Save), beside Disable/Enable and Clear sign-in methods. The table shows who has an authenticator, how many passkeys and how many backup codes are left (`GET /v1/people` gains `signin`, never the secrets). Authenticators and passkeys are still set up by the person themselves on their own device, from "Your sign-in methods" (the table links to it).

## [0.100.0] - 2026-12-03

### Added

- **Merge rooms.** When Home Assistant has two areas for one room (say Downstairs Loo and Ground floor Loo), the Home Assistant page (under Find my setup) has "Rooms that are the same room": pick one room, say it is part of another, and Merge. The merged room's devices, sensors and valves count for the other, and the Rooms page shows it as one; Undo is listed there. Home Assistant is not changed, and the merge survives updates from Home Assistant (`POST` / `DELETE /v1/rooms/{area_id}/merge`).


### Changed
- **Bank holidays: choose the part of the UK on the Modules page.** The Bank holidays row in the Core list has an England and Wales / Scotland / Northern Ireland choice and shows the next five bank holidays. The choice is saved (`PUT /v1/bank-holidays/division`) and overrides `WA_BANK_HOLIDAY_DIVISION`; clearing it goes back to the environment's value.
- **MQTT settings are in the MQTT row of the Core list** on the Modules tab of Settings (server, port, user, password, encryption, Test connection, Save, Use .env, Download ca.pem, and what it last sent), like the other modules' settings. MQTT is no longer on the Settings bar; `/mqtt`, the setup checklist and the first-run wizard now lead to the Modules tab.
- **One People page.** The people list (add a person, disable or enable, clear someone's sign-in methods) is now on **People and access** (`/people`) with your own sign-in methods, admin mode and the break-glass account. The duplicate People tab on Settings is gone, and an old `/settings#people` link goes to the new page. A plain user no longer sees the list; an admin does, and so does a device that is not matched to anyone (that is how the first admin is added).
- **Rooms page: tighter spacing, and a slider for the temperatures.** Each room's settings sit closer together. The target and the comfortable low and high are now three handles on one temperature track (10 to 32°, half-degree steps, arrow keys work), with a marker for the room's temperature now and a line saying whether it is below, inside or above the range. "Add comfortable range" and "No target" buttons replace the empty boxes.

## [0.99.0] - 2026-12-03

### Added
- **A system account for the updater.** The updater now calls the API with a token of its own, not the main token. The API makes it at start (a client called "Updater", marked as a system account), keeps only its hash, and writes the token to the keys folder (`updater_token.txt`) for the updater to read. It can make only the updater's five calls (`GET /v1/auto-deploy`, `request/claim`, `available`, `progress`, `report`); anything else answers 403, even from the home network. The audit log and the admin-mode report now say "Updater" for those calls. Shadow first: if the file is missing or the API does not accept it, the updater falls back to the main token, so an update can never be stopped by it.
- **A break-glass account.** On **People and access**, an admin can press **Generate break-glass account** to get a username and a long password, each with a Copy button. They are shown once; only a slow hash of the password is kept. Making a new one replaces the old one. Its single power is clearing a person's sign-in methods (**Locked out? Use the break-glass account**, `POST /v1/break-glass/reset`): from the home network only (never the tailnet, never with a token), five wrong tries lock it for five minutes, and using it tells every admin and is logged. It cannot change settings, read data or hold admin mode. `GET`/`POST`/`DELETE /v1/people/break-glass` manage it.

## [0.98.3] - 2026-12-03

### Changed
- **Admin mode guards starting an update, not the updater's reports.** The switch and "Update now" (and cancelling it) still count as secrets-and-system changes in the "would have needed admin mode" list. The updater's own status posts (claim, available, progress, report) no longer do: they come with no person signed in, so they could never have had admin mode, and refusing them once enforcement is on would have stalled an update part-way.

## [0.98.2] - 2026-12-03

### Fixed
- **A Land Registry load carried on after a restart is no longer cut off after five minutes.** The resumed run got the worker's default timeout, not the four hours the daily run has, so it was stopped part-way every time and held the database busy while jobs such as the planner and Home Assistant sync timed out. It now gets the same four hours.

## [0.98.1] - 2026-12-03

### Changed
- **Job runs and progress are in the log.** A job that runs 20 seconds or more puts a line in the log when it ends (what it read and did), under its module; a long job puts its progress in the log as it goes (the first note, then one every five minutes), for example `land_registry_sync: res_cov: 16,900,000 rows read, 779 s`. A job that finishes with problems lists every one of them (the Companies House 502s were cut off after the first). The quick jobs that run every minute stay out. Logs, Problems with Show set to everything has them all.

### Fixed
- **Octopus rates work again.** Octopus now answers `410 Gone` to the old REST account call used to find your tariff; the tariff is now found through the GraphQL API when that happens (setting `WA_OCTOPUS_TARIFF` still skips the lookup).
- **The graph rebuild no longer fails on a time zone with a part-minute offset.** Dates going into the knowledge graph are written as UTC text, so `utcoffset must be a whole number of minutes` can't stop the rebuild, and any other error in the job is logged and reported instead of escaping.

## [0.98.0] - 2026-12-02

### Added
- **The World Assistant log.** Warnings and errors from every module and the API, and when the api and worker start and stop, are kept in the database for 30 days (`app_log`) and shown on **Logs, Problems** (`/logs/problems`, `GET /v1/logs/app`), filterable by module, process and level. The Modules page shows each module's last warning or error, with a link to its log. The same message repeating is one line with a count and its latest time.
- **A worker that stops without saying why now leaves evidence.** At each start the worker says whether the last one stopped cleanly and, if not, when it was last seen, how long it had been up, its memory and which jobs were running.
- **A job cut off by a restart is marked `interrupted`**, not left as "running" for ever. A running job can say what it is doing (shown on the Modules page).
- **Price Paid sales fetched by the app.** A **Fetch the Price Paid sales now** button on the Modules page (`POST /v1/enrich/sales/fetch`) and a weekly worker job download the last ten years' yearly files (no key needed), skip years already held, and fetch this year's and last year's again when the copy is over 25 days old. Only the Land Registry's price paid host is fetched, over HTTPS, with a size limit; progress shows while it runs.
- Errors and warnings are now logged where they were only returned or swallowed: a job that fails or finishes with problems, every API answer of 500 or 502/503/504 (filed under its module), and about forty places that talk to Home Assistant, devices, the car, the charger and outside services.

### Changed
- **Land Registry files load in steps that survive a restart.** The monthly files (CCOD is about 1.5 GB) go into a staging table with COPY in committed chunks of 50,000 rows, carry on from the last chunk after a restart (the worker resumes at once), and replace the live rows in one short step, placing each by its postcode. Progress is shown while it runs; a second load of the same dataset is refused; the unzip no longer holds up the api; the download has a 30-minute limit. A dataset with no full file, or already loaded, is now logged.

## [0.97.0] - 2026-12-02

### Added
- **Admin mode (elevated rights), with an authenticator app or a passkey.** On the new **People and access** page (Settings, `/people`) a person adds an authenticator app (Google or Microsoft Authenticator, Authy, 1Password, Bitwarden: any six-digit-code app) and/or a passkey (a phone's or computer's own unlock), and gets eight backup codes. An admin presses **Admin mode**, confirms it is them, and holds elevated rights for 15 minutes or until Done; the other admins are notified. Five wrong answers lock it for five minutes. Passkeys work only over https (the tailnet address) on the address they were made on. No new dependency: codes and passkeys are checked with the standard library and `cryptography`.
- **Recovery:** the other admin clears someone's lost sign-in methods; they add new ones.
- **Shadow report** of what would have needed admin mode, recorded with whether the person held elevated rights (`GET /v1/people/shadow`). Two kinds of "critical" are kept apart: *core* (keys, backups, updates, outside modules, people and tokens) and *critical to the household* (what could leave the house cold or without power: the radiator valves, the inverter's charge windows, and handing World Assistant control for the first time). The list is in `app/people/classes.py`. **Nothing is refused yet.**

### Changed
- What was called "admin step-up" in comments and the module guide is now **elevated rights**.

## [0.96.0] - 2026-12-02

### Added
- **Module SDK 8: devices.** A module can describe its devices (`device.describe`: kind, what each can read and do, the range of every level or target, warnings such as noisy, and what it serves) and act on them (`device.control`). The core checks a request first (the device and capability exist, the value is inside the range) and, for World Assistant acting on its own, keeps to the device's Automation switch and quiet hours. `GET /v1/devices`. Air conditioners, the Nest, the heat pump (serving its space heating and its hot-water store), the charger and the inverter with its battery describe themselves; the air conditioners and the Nest can be controlled this way.
- **House settings** (`/v1/house`): facts several modules read, declared once (all-electric house, currency). A module lists the ones it reads.
- **Who may view and who may change** each tool, page, key and act, declared by the module (`GET /v1/access`). Declared only: nothing is refused yet. A key is never shown.
- **House settings are asked once**: a card on the Setup page ("About the house") and in the command-line walk (`python -m app.setup_cli`), for the ones nobody has answered.
- **Discovery's guesses are devices too** (marked not sure, with no capabilities) when a device looks like something a module could look after and none does yet. A person may correct a guess's kind or name (`PUT /v1/devices/{identifier}/override`; `DELETE` goes back to the guess); a device a module describes cannot be overridden.
- **What a module does on its own** (`Module.acts`) is listed on the Modules page, with its switch and whether it starts in shadow or off: rooms (air conditioners, valves), the heat pump and the inverter.

### Changed
- The room look-ahead starts air conditioners through the device layer instead of importing the Air conditioning module, so Rooms no longer depends on it, and the Automation switch and quiet hours are checked in one place.
- **Bus log marks differ in shape as well as colour** (circle, triangle, diamond, square), so red, orange and green no longer have to be told apart; the legend matches.
- **The planner says "No benefit in moving any consumption tomorrow"** (or today) instead of explaining which day the cheapest hours fall on.

## [0.95.0] - 2026-12-02

### Added
- **The comfortable-range look-ahead can start the units**, behind a box on the Rooms page that is off by default (`PUT /v1/rooms/preheat/acting`). Switched on, each note that says it would have started the units now starts them, once, through Air conditioning, unless the room's or a unit's Automation is off or it is inside quiet hours; the note records what happened. Read the notes for a week or two before switching it on.
- **The Octopus account number is asked for like a key**, on the Modules page and in the command-line walk (`octopus_account`); `WA_OCTOPUS_ACCOUNT` in `.env` still works and the page's value wins. `setup.sh` no longer asks for it.
- **Required and optional modules.** A module declaration can say `required` (module SDK 7); only the MQTT broker does, with your home place. Once those are ready, the Setup page folds the optional data sources away, and `python -m app.setup_cli` stops after the core and asks before walking the modules that need a key.

## [0.94.2] - 2026-12-02

### Fixed
- **Car charging now shows on Energy flow when the charger reports a running meter total** but the session records carry no energy. Hours are taken from the larger of the session figures and the meter-total history.
- **The "nothing recorded" notes for the car and heat pump say why**: how many sessions had energy and how many meter messages arrived; for the heat pump, whether the counters sit at 0 kWh (no meter fitted), never change, or have gaps over three hours.

## [0.94.1] - 2026-12-02

### Changed
- **`setup.sh` no longer carries its own list of keys.** It was a copy of the module declarations that had fallen behind (no Nest, Ecodan or Sunsynk). Keys are asked for once the stack is running, from the same checklist as the Setup page: "carry on here" at the end of `setup.sh` (or `python -m app.setup_cli` any time), or the Modules page.

## [0.94.0] - 2026-12-02

### Added
- **Finish setup at the command line.** `docker compose exec -it api python -m app.setup_cli` prints the core components and asks, without echo, for the key each module you have switched on still needs, saving it as the Settings page does. `scripts/setup.sh` offers it once the stack is running ("carry on here, or in the web page").

### Changed
- **Setup and Modules show the core.** Setup's first group is "You and the core" and now includes Notifications; its summary says how many items are left. Modules lists the core modules (MQTT, Notifications, Logs, Bank holidays) under "Core (always on)", each with a link to its page.
- **MQTT and Notifications are core modules with pages of their own** (`/mqtt`, `/notifications`), in the Settings row beside Home Assistant, and are off the Settings tab bar. They are always on and not listed on the Modules page. Old `/settings#mqtt` and `/settings#notify` links go to the new pages.

## [0.93.0] - 2026-12-02

### Added
- **A comfortable range per room, for warming and cooling.** On the Rooms page a room with an air conditioner can have a low and a high temperature. Inside the range nothing happens. Just outside it the unit runs only as part of energy shifting (cheap or spare power), and keeps going half a degree into the range so it does not stop and start at the edge. Past the unit's own floor or ceiling (Air conditioning page) it runs whatever the cost, as before. Give a time as well and World Assistant notes when it would have started to have the room in range by then, from the room's own learned warming and cooling rates (about 1° an hour until it has three runs); a start that falls in quiet hours is noted as held. The look-ahead only writes notes; it sends nothing to a unit yet. Rooms and units with Automation off are left out.

## [0.92.1] - 2026-12-02

### Added
- **Energy flow says why a part is missing.** Under "Which data sources", each part shows the hours recorded, or why there are none: the charger had no sessions or no meter readings, or MELCloud sent no readings or no electricity counters (`GET /v1/energyflow/parts`).

## [0.92.0] - 2026-12-02

### Changed
- **Rooms and Climate are one page.** Rooms now opens with the whole house (thermostat, heat pump, air conditioning), then your floors and rooms. `/climate` sends you there.
- **The Inside menu is flatter:** Home, Rooms, Energy, Networking, Shopping. Networking is its own section (Overview, Devices, Ubiquiti, Pi-hole, Discovery).
- **Automation sliders.** Each room, each air conditioner and each room's radiator valves has an Automation switch. Off means World Assistant never acts there on its own (planning, load shifting, pre-heating, valve nudging); manual control, alerts and recordings carry on. The old single valve switch is now per room.

### Fixed
- The "How predictable are your evenings?" caption no longer mentions a line that is not drawn yet.

## [0.91.0] - 2026-12-01

### Added
- **Tariffs kept in Tariff Compare are priced on your real readings.** Tariff Compare is the new family tool (https://github.com/rpearson-dot/tariffCompare) that keeps every supplier's tariffs, several options each, read from screenshots, PDFs or the supplier's pages. Put its address and token on the Tariffs module's keys (Settings → Modules, `tariffcompare_url` and `tariffcompare_token`) and *Work it out again* on Energy → Tariffs also reads its electricity tariffs for your region and ranks them with Octopus's and the ones you typed. They are read only at that moment, never on a timer, and Octopus's own are not taken twice. Left out, with the reason shown under the skipped list: Economy 7 tariffs, weekday and weekend rates, tariffs not sold by direct debit, ones no longer on sale. Prices published without VAT have 5% added. Each carries the date its figures were gathered. If Tariff Compare is down or on a newer data format, the comparison still runs and says so.

### Fixed
- **The graph's "Finding" nodes made no sense.** A finding from Tell me about said "Tap one to look it up" with nothing to tap, and pressing Expand on it showed "no label 'Finding'". Findings and subjects are the answer to Tell me about, not records in the graph database, so they no longer offer Expand and say so if you double-tap them, and the nearby-businesses finding now tells you to type a name into Tell me about.

## [0.90.0] - 2026-12-01

### Changed
- **A simpler menu.** The top bar is now five groups: Outside (Here, Map, Events, Environment, Places), Inside (In the home, Energy, Shopping), Transport (Buses, Trains, Fuel, Vehicles, Bikes), Graph and Settings (Settings, Home Assistant, Logs). The pages of the group you are in open in a row below it, above a section's own tabs. On phones the menu lists the same groups under headings.
- **What is switched off is not talked about.** A module can now tie its note, and an assistant tool its description and arguments, to a key or feed switch (`Module.note_feed`; `Tool.feed`, `plain`, `drop`). While the switch is off they read as if the feature did not exist. Here uses it for what3words: its note, the three-words box on the Here page and the tool's `words` argument disappear while the what3words key is switched off, and return when it is switched on. The what3words code is unchanged.

### Fixed
- **GDELT always said "too many requests".** GDELT often refuses a first request and accepts the same one seconds later, but one refusal paused GDELT for 15 minutes and the next try was refused again. A refusal is now retried after a short wait (twice, waiting as long as GDELT asks), and only three refusals in a row pause it, for 5 minutes. Shared by the news check and the press check (`app.gdelt`).
- **Update card said an older version was available.** A check made before an update still said "0.88.0 is available" once the server ran 0.89.1. The card now compares the checked version with the one running now, and the wait note reads "it usually takes about a quarter of an hour" so it is not mistaken for time elapsed.

## [0.89.1] - 2026-12-01

### Added
- **Registered leases and restrictive covenants.** With the Land Registry key and the two extra licences agreed, the morning fetch also loads the Registered Leases and Restrictive Covenants files (placed by postcode). A place profile lists the registered leases near it (date, term, whether selling or subletting is limited) and says how many nearby titles have a restrictive covenant recorded; it does not claim what a covenant restricts. Hand loading: `PUT /v1/enrich/titles/leases` or `/res_cov`.

## [0.89.0] - 2026-12-01

### Changed
- **Modules, keys and 3rd party modules are one Settings tab.** The Keys tab and the separate Modules page are gone: Settings has a Modules tab (folded rows with a slider, purpose, dependencies, keys, last runs) with the 3rd party modules below the built-in ones (what was "Outside modules") and where your keys are kept at the bottom. `/modules` and the old `#keys` and `#outside` links go there. "Outside modules" is now called 3rd party modules everywhere you read it.
- **Updates and Backups are separate Settings tabs.** `#backup` goes to Updates.

### Added
- **Fetch the Land Registry files now, and see what happened.** The Modules page has a button on the enrichment module that starts the Land Registry fetch at once (in the background), and every module now shows the last run of each of its jobs with what it did, or the error. Before, the fetch ran only at 06:25 and its result was visible nowhere.

### Fixed
- **Car alerts name the charge figure they add.** The line added to a car alert says "dashboard" when it is the car's dashboard figure and "car's own estimate" when the car is not sending that one, and is left out when the reading is more than ten minutes old.

## [0.88.0] - 2026-12-01

### Changed
- **Times are UTC; one setting for the household's zone.** Stored and passed-around times are UTC. "Today", "this month" and what is shown use one setting, `WA_LOCAL_TZ` (default `Europe/London`), through the new `app.clock`. The places that had London written in (events, wishlist, bank holidays, bikes, the bus log, bus departures, the graph's events query, what3words' monthly count) now follow it, and the places that used the server's own clock (`date.today()`) no longer depend on how the server is set. The lint rules for times without a zone now pass.

### Changed
- **Modules and keys on one page.** Each module on the Modules page is now a folded row showing only its name and a slider; open it for what it is for, what it needs, uses and is needed by, whether it asks who is acting, what it reads, gives and controls, and its keys. Each key has Save, Forget, Test and its own slider (keyless sources such as GDELT have a slider too). Spacing on the page is tighter.
- **Pauses for asking too often.** When an outside service says we ask too often (GDELT, Companies House, the Guardian), its slider moves to off with the reason and the time it comes back, and it switches itself on again then. A slider you switched off is never switched on by the app. A key that is off reads as not set; the key itself is kept. New module SDK version 6 (`app.feeds`, `Module.feeds`).

### Fixed
- **Air quality never had a reading.** Defra's UK-AIR now names each series' pollutant by a European vocabulary address (`…/pollutant/8`) in place of a name, so no series was recognised and the note said the nearest station had no recent reading. The address is now understood (NO2, ozone, PM10, PM2.5) and, failing that, the series' and station's own wording is used. Defra's -99 missing-value flag is no longer taken as a reading.
- **GDELT "too many requests".** The buzz module's news check and the enrich module's press check each had their own rate limit for GDELT, so together they went over what it allows, and a look-up that failed was never remembered, so the next run asked again. Now both draw on one budget (one request every 8 seconds), a refusal pauses every caller for 15 minutes, and a press look-up that failed is not repeated for 6 hours. Newspaper mentions are now kept 14 days (was 7) before they are asked for again.

## [0.87.0] - 2026-11-30

### Added
- **Land Registry key.** Add `land_registry_api_key` (Setup page) and the monthly company-ownership files (CCOD and OCOD) are fetched from the Land Registry service and loaded for you each morning, skipping a month already loaded; `POST /v1/enrich/titles/sync` does it at once, and the key test checks the key. The key is sent only to the service's own API, never to the file download. Loading by hand still works.

## [0.86.0] - 2026-11-30

### Added
- **People (core), first step.** The household's people are recorded (Settings, People and access; `/v1/people`) and a request that comes through the Tailscale sidecar is matched to its person by the sign-in login. The audit log records who made each change. Nothing is refused because of who it is yet; the last admin cannot be demoted or disabled. Module SDK 5: `app.people` and `Module.people`: a module may ask who is acting or not care, and never keeps user details of its own (checked by the boundary test). See docs/people.md.
- **Places open Here.** A saved place's name on the Places page opens the Here page for that place (`/here?lat=&lon=`), with every part Here shows for where you are.
- **What properties sold for.** HM Land Registry Price Paid Data (a CSV for each year, the monthly update, or the complete file) is loaded with `PUT /v1/enrich/sales` or `python -m app.modules.enrich.sales FILE`. Here, "Who is behind this place" and the `place_profile` assistant tool then list the newest sales within 150 m (address, date, price, type) with the count and median over ten years. The data has no names and is joined to none. The complete file loads from the command line, in resumable batches. See docs/enrich.md.
- **Tell me about, chains and a company's own pages.** An organisation says what kind of thing it is on Wikidata and compares three sources of how many locations it has, each as its own finding: Wikipedia's infobox, the company's own website (its structured list of branches, each opening in Here, read carefully: public addresses only, robots.txt obeyed, two pages at most, kept a week) and OpenStreetMap (now a fallback, not a count). Any menu or list-of-services link found on the company's site is kept as a finding. A search that finds nothing is retried without a trailing word like "restaurant", so "The IVY restaurant" finds "The Ivy". Web addresses in the graph's detail panel are clickable links.
- A repository check (`scripts/check-private-names.py`) that fails the build if names from a private list, supplied by CI as a secret, appear anywhere in the repository.

## [0.85.2] - 2026-11-30

### Fixed
- Social chatter: the latest flag shown for an area is now looked up against the time the answer is for, not the database's own clock (only visible in tests, which fail after 20:05 UTC on the day they were written).

## [0.85.1] - 2026-11-30

### Changed
- Phone navigation: the bottom tab bar is gone. A burger button at the top left opens a dropdown of every page (Buses, Trains and the rest, none hidden), which stays above the map and closes on a tap outside or Escape. Wide screens keep the top bar.
- Settings, Backups and updates: Backups now sit at the bottom of the page, with the update progress card just above them. An hour after an update finishes, that card stops showing the steps and shows the version now running.

## [0.85.0] - 2026-11-30

### Added
- **Social chatter, much better judged.** Buzz now reads back up to 28 days of history for an area and sends one ntfy message when it is ready; judges against the same hour of the week; counts unique accounts, not posts; detects repeated or near-copied wording and catchphrases and labels it by behaviour (repeated wording, coordinated posting, possible automation) the same way for every party or cause; checks news (GDELT, Guardian) and official signals; and gives every flag a low/medium/high confidence with reasons. Check a place before you go (`/v1/buzz/check`, assistant `area_chatter` with a place name), watch a place until you arrive (`watch_trip`), and switch alerts on per area (`chatter_alerts`; off by default, medium confidence or better, at most two a day, worded as unverified). Every flag is logged to `/v1/buzz/alerts` whether sent or not.
- **Confidence on enrich findings**, shown as a chip on Here and Events, using the same shared scale (`app/confidence.py`).
- New **Tell me about** module (`subject`) and a "Tell me about" row on the graph page: pick a place, company, charity or public figure and see what is known about it as a small graph, each finding with its confidence (dashed when below high). Public figures only from Wikipedia and Wikidata, no private individuals. Assistant tool `tell_me_about`. See docs/subject.md.
- Notification kind `chatter`.

## [0.84.0] - 2026-11-30

### Added
- New **Social chatter** module (`buzz`), shadow-first. It reads public Bluesky posts that name an area (needs a Bluesky handle and app password in Settings), keeps only counts, and flags when talk of an incident (police, fire, road closed, crash...) is unusually high compared with that area's own usual, with a rough glad/unhappy share. Shown as a "Social chatter" part on Here and an `area_chatter` assistant tool; `/v1/buzz/flags` lists past flags with links so they can be checked by eye. A flag is a hint to look, never a report. See docs/buzz.md.

## [0.83.0] - 2026-11-30

### Added
- New **Who is behind a place** module (`enrich`), self-contained. From Companies House (company, directors, people with significant control, filings, charges), the Charity Commission, planning.data.gov.uk (constraints and applications), Land Registry company-owned land (a file you load), and press mentions (Guardian, GDELT: headline, outlet, date, link only), it builds a picture of the organisation behind a venue or business and records dated changes, including a possible change of ownership (a different party beginning and ceasing control within 120 days). It appears as a "Who is behind this place" part on Here, a "Who is behind the venue" button on each event, Organisation and OrgChange nodes in the graph, and three assistant tools (who_is_behind, ownership_changes, place_profile). Public roles only: no home addresses or birth dates are read. Needs a free Companies House key (others optional). See docs/enrich.md.
- Module SDK 4: the `graph.contribute` and `here.parts` extension points.

## [0.82.1] - 2026-11-30

### Added
- Assistant: a new "trains_home" tool ("check trains home"). It finds the station nearest where you are, and lists the next trains from there that call at the station nearest home (or a station you name), with when each arrives. If the nearest station has no train that way it tries the next two. It needs your location (a point or a postcode), which the phone app can send.

## [0.82.0] - 2026-11-30

### Added
- Settings, Backups and updates: **Restore** beside each backup (type RESTORE to confirm). The updater saves a copy of the current data, stops the worker, puts the backup back in one transaction, restarts and checks, and the page shows each step. A backup from another database layout is not offered for restore, with the reason. **Delete** removes an old backup.
- **Check for updates**: looks for the newest release without installing it, and shows what changed in every release since the one running, to read before pressing Update now. Releases from 0.82 on carry their change log in the image; before that it is read from the release tag when the server's folder is a git checkout, otherwise the page says none was found.
- A checklist on the page for an update, a check or a restore: each step shows waiting, running, done, failed or skipped, with notes (the backup's name, the version found).

## [0.81.4] - 2026-11-30

### Fixed
- Trains: a board narrowed to a place such as Worcester Park now shows the trains that call there on the way to somewhere else, not only those that end there. For National Rail, a single place (a name or a three-letter code) is passed to National Rail itself, so a busy station's next ten departures are all trains that call there. Both "only destinations containing" and "never destinations containing" also match any stop a service calls at, so excluding a place drops the trains that call there.

### Changed
- Energy flow: each World Assistant choice now says what it reads, for example "the inverter (Sunsynk), its solar generation" or "the charger (OCPP), the car's charging sessions", and the help text says one inverter feeds solar, grid in and out, battery in and out and the house.

### Added
- Trains page: tap a service on a board to expand the stops it has still to make, with expected times (late or cancelled ones marked). National Rail services show their calling points straight from the board; a service that divides marks the other portion. TfL buses show their predicted arrivals at the following stops, starting at your stop. The open services stay open when the page refreshes.
- Assistant: a new "train_stops" tool says where a train or London bus calls next, picked by time or destination ("what stops does the 07:58 from Stoneleigh make?").
- Trains page: Find now also offers bus stops, so a bus stop can be saved as a board and its buses expanded the same way. This covers TfL (London) buses; buses elsewhere are not on this page yet.
- Trains page: the "only" and "never" boxes each have a Find, so a place is picked from a search rather than typed. For a National Rail board, picking an "only" place also checks for a through train in the next two hours and warns if there is none (for example Waterloo to Aberdeen); it is a hint, not a block.

## [0.81.3] - 2026-11-29

### Changed
- Energy flow: every part now defaults to World Assistant's own records instead of a Home Assistant statistic. Solar, grid in and out, battery in and out and the house use the Sunsynk inverter's daily counters (read every five minutes, turned into hourly kWh); the car uses the charger's OCPP sessions, each session's kWh shared across the hours it ran; the heat pump uses the Ecodan's MELCloud counters. The flow and the planner's tariff comparison use those hours.
- Energy flow: "Which Home Assistant statistics" is now "Which data sources". Each part can still be set to a Home Assistant energy statistic, or to "not used". A part you had already set to a statistic keeps it; one that was blank now uses the default.
- Energy flow: a part with no stored hours yet is filled from the last sixty days, so a newly defaulted part fills in at once. If Home Assistant is not answering, the parts that do not come from it still update.

## [0.81.2] - 2026-11-29

### Fixed
- Trains: adding a TfL board no longer needs a TfL line id. With none given, the station's live predictions are used. The field is now optional.
- Trains: Find searches National Rail and TfL together and each result carries its own source, so there is no Source dropdown to set. National Rail results come back as three-letter codes (e.g. SNL), by name.

- Trains: asking for "Waterloo" no longer silently reads the Tube stop and reports no trains. National Rail's "London Waterloo" and the Tube's "Waterloo" count as the same name, so it asks which you mean (as it already did for Victoria).

- Bikes: a reminder that only the calendar asks for (the weekly tyre pressure check, sealant, a yearly service; not brake fluid, which ages unridden and still reminds) now waits until the bike has been ridden since the last one. A bike that has not been ridden, or a wheel that is not fitted to a bike, is no longer reminded about. Reminders that wear by distance or hours are unchanged.

- Rooms: a room's temperature now counts the Nest and the air conditioners, not just Home Assistant sensors, and the Rooms page shows each room's temperature and where it comes from. A radiator valve's own temperature sensor is used only when the room has no other (it reads warm), and says so. A valve whose climate entity has no reading shows its sensor's.

### Added
- Trains: a board shows the station notices National Rail sends (engineering work, lift outages, disruption) with their "More details" link, and says why there are no departures when it has a notice. Lift outages also appear in the "Lifts and step-free access" card for National Rail stations.

## [0.81.1] - 2026-11-29

### Fixed

- **Car commands (Climate on, Start charge, Lock) failed with "JSONDecodeError: Expecting value".** The car's stored
  topic prefix is a plain text value, and the lookup tried to read it as JSON text. It now reads either, so the
  commands reach the car.
- **One row of tabs for "In the home", that stays put like Energy's.** Overview, Climate, Rooms, Networking and the
  networking pages (Devices, Pi-hole, Ubiquiti, Discovery) are one row on every page of the area, with the current
  tab lit; Heating, Heat pump and Air conditioning light Climate. Before, each area swapped in a different row.
- **The tariff comparison is described as using every provider with an API,** not just Octopus (Octopus Energy is the
  only one today; another with a public API would be added the same way).
- **The "grid" legend on the Energy flow charts no longer wraps** (its label dropped under its swatch). A page-wide
  layout class called `grid` was being applied to it.
- **"Find my setup" no longer says the Nest thermostat is missing when it is there.** Home Assistant lowercases entity
  ids, but the thermostat's device id has capital letters, so the check looked for an id that cannot exist. It now
  compares ignoring case and also finds the thermostat by its unique id.
- **A car command's answer now shows beside that car's buttons,** not at the bottom of the page under every vehicle.
  When World Assistant can't reach the broker it says "Connection to the car is not available" with the reason (no
  broker set, the car has not reported yet, or the broker refused). When the car itself is offline (no 4G or Wi-Fi, so
  it does not answer) it says so and when the car last reported, instead of "The car did not do that".

## [0.81.0] - 2026-11-29

### Added

- **One Climate page.** Heating, the heat pump and air conditioning are now sections of a single Climate page, each
  showing its state in its title and opening and closing as you like (what is open is remembered). Their own pages still
  work, and open on their own from each section.
- **Nest control.** The Heating page can now change the thermostat: its mode, the heat target and Eco. Changes go
  straight to the thermostat (no shadow stage) and every one is logged with Google's reply. Eco is turned off first
  when a target or mode needs it, because Google refuses those while Eco is on. The page lists what the thermostat can
  do (modes, Eco, fan) and what Google does not offer (its schedule and Home/Away; Eco is the nearest thing).
- **Which thermostat controls the whole house.** A tick on the Heating page flags it (the only thermostat is the
  main one by default). Other modules read it through a new `heating.controller` service (its temperature, target,
  mode, Eco and whether it is heating), so the planner and heat pump can work from the thermostat that is in charge.
- **Put devices in their rooms.** A button on the Home Assistant tab puts each air conditioner and the Nest in the
  Home Assistant room whose name is closest to theirs (a misspelling or a missing apostrophe still matches). A device
  that already has a room is never moved, and a weak or tied match is left and reported. Needs the Home Assistant
  address and token.
- **Rooms.** A new Rooms page under In the home copies Home Assistant's floors and rooms into World Assistant and shows
  which air conditioners and thermostats are in each. Each room can have quiet hours (a start and an end time); an air
  conditioner without quiet hours of its own uses its room's, so the plan never starts or changes it then. Home
  Assistant stays the source of truth for the rooms: the copy is refreshed from it and never written back. "Put devices
  in their rooms" refreshes it too.
- **Radiator valves, prepared.** Thermostatic valves in Home Assistant (climate entities other than World
  Assistant's own) are found with their room and battery. Each room can have a target temperature, and an on/off switch
  on the Rooms page lets World Assistant set the valves: coarsely (opened two degrees when the room is more than half a
  degree below target, eased off when above, otherwise at the target), at most hourly, judged by the room's own sensors,
  because a heat pump system is slow and steady. Radiators ignore quiet hours. Low valve batteries are reported weekly
  through ntfy. Each room's temperature, target and valve state are recorded every ten minutes so each room's behaviour
  can be learned later.
- **Time to temperature.** Google gives no such figure, so it is learned from the thermostat's own heating history
  (median rise per hour over 45 days of heating runs, once three runs exist): "about N minutes to reach 21 °C" and,
  given a time, when to start.
- **The Nest in Home Assistant as a climate** (`climate.wa_nest_<device>`): mode, target, an Eco preset, heating
  or idle, room temperature and humidity, on the same device as the existing sensors. Changes made in Home Assistant
  are sent to the thermostat. It is checked by Find my setup and can be sent again from the Home Assistant tab.

## [0.80.1] - 2026-11-29

### Added

- **Sensor batteries and offline sensors.** The Home Assistant temperature sensors that make up the whole-house temperature are
  checked every 15 minutes. A battery sensor on the same device is found automatically (or a battery level on the sensor
  itself). You get a phone notification (ntfy) when a battery is at 10% or less, once a week for each sensor, or a sensor has said
  nothing for six hours, once a day. The Heat pump page's sensor list shows each sensor's battery and state.
- **A sensor that goes offline no longer drops out at once.** The whole-house temperature uses what the sensor usually reads at
  that hour (from its own readings over the last two weeks), counted at half weight and marked estimated, for up to 48 hours;
  after that it is left out. It needs a few days of readings before it can stand in. The four limits are settings.

## [0.80.0] - 2026-11-29

### Added

- **A new Planner page.** Gauges for the house battery, the car (with its target), hot water, the house temperature and
  solar; the rate now and next; Today and Tomorrow cards that either say what is worth moving, when and what it saves, or
  one plain reason nothing is ("No demand": the car is already charged, hot water is at temperature, or the saving is under
  your minimum); a 48-hour timeline of price, solar forecast and each load's planned run with quiet hours shaded; and the
  expected saving by day, week, month and year. The settings sections are collapsed until opened.
- **A new Energy flow page.** A picture of where energy comes from (solar, grid), where it is kept (house battery, car,
  hot water, the house's warmth, each with its level, target and efficiency) and what uses it, as it is now, as planned for
  the next cheap window, and as forecast for 12:00 tomorrow; then today hour by hour and the last two weeks' share by
  source. The car's power comes from the charger and the heat pump's from its meter counter, so the house's use is split;
  the heat pump's coefficient of performance and the battery's round-trip efficiency are measured from your own records
  (over two and four weeks) once there is enough, otherwise typical figures are used and marked as assumed.
- **Planner outlook for today and tomorrow (`/v1/planner/outlook`)**, **anticipated savings kept per day**
  (`/v1/planner/savings`), **what is happening now for the flow** (`/v1/planner/live`) and **the energy history**
  (`/v1/energyflow/history`). The smallest saving worth moving a day's load for is a setting (30 p to start, about £10 a
  month). The saving is what the planner expects from the prices, never what the bill shows.
- **A read-only "World Assistant home" device in Home Assistant.** For dashboards: the whole-house temperature and each
  floor's, the car charging decision with its reason, the total planned flexible load and each load's share of the
  power. Nothing in it changes a setting.
- **The Home Assistant tab checks the air conditioners.** "Find my setup" now confirms each air conditioner's entity is in
  Home Assistant (or says which are missing, with a "Send again" button). A module can offer its own entities to this
  check.

### Changed

- **Air conditioning planning is simpler.** Groups are numbered 1 to 4; quiet hours are a start and an end time; each unit
  always warms its room below one temperature (16 °C to start) and always cools it above another (27 °C), and the kW box is
  gone. Quiet hours still hold a unit unless it is ticked to run quietly when its room needs it.
- The air conditioners' Home Assistant status moved from the Air conditioning page to the Home Assistant tab.

## [0.79.1] - 2026-11-29

### Added

- **Connect Nest from its page.** Enter the Device Access project ID and the OAuth client ID and secret, open the Google
  link WA makes, allow access, then paste back the google.com address you land on. WA trades the code for the refresh
  token and keeps all four keys, so nothing is copied by hand. The page reminds you to put the consent screen "In
  production" (in Testing, Google ends the connection after 7 days).
- **The planner and the Solar page can use the inverter's own readings.** The inverter module now offers its newest
  reading (battery level, grid power, solar, house use) and each day's solar energy to the other modules. The planner
  notes the inverter's battery level and export beside Home Assistant's at every check, and shows both on its page. A
  new box, off by default, makes the planner use the inverter's figures instead of the Home Assistant entities: tick it
  once the two agree. The Solar accuracy table fills any day Home Assistant has no figure for from the inverter's
  "made today" counter.

- **Whole-house temperature: pick the Home Assistant sensors from a list, with their rooms and floors.** The Heat pump
  page now lists every Home Assistant temperature sensor under its floor and room (as Home Assistant has them). Tick the
  ones that count, and give each a weight and a correction (this one reads warm). Each floor has its own correction too
  (upstairs runs warmer). Sensors in one room count as one room, so a room with three sensors does not outvote another,
  and each air conditioner can be told which room it is in so it is not counted twice. The page shows each floor's
  temperature as well as the house's.

### Changed

- **The inverter's serial number is now a key.** It is `sunsynk_serial` on the Keys page, next to the Sunsynk email and
  password, instead of a box on the Inverter page. Several serials can be separated by commas. The page keeps only the
  cloud, the mode and the power limit.

### Fixed

- Vehicles → the Leaf's Climate on (and the other car buttons) could fail with a bare "500" and leave no trace. A failed
  command now says why on the page and is recorded in the car's messages, and stray control characters in the car's reply
  can no longer stop the note being saved.
- Solar → "How far off it has been": when Home Assistant has readings for only a few of the forecast days (a new or renamed
  statistic), the page now says so, with how many days it has and from when, instead of a table of dashes.

## [0.79.0] - 2026-11-29

Also includes 0.78.0, 0.78.1 and 0.78.2 below, which were not released separately.

### Added

- **Flexible loads: one plan for the car, the house battery, the hot water and the air conditioners.** A new core
  module (`app/loads.py`) shares the power available between the loads that can be moved in time, by weight with
  floors, inside two limits you set: the inverter (5 kW) and the mains fuse with a margin (100 A at 80%). Weights, the
  car's cold-weather priority (it matters more below about 10 °C and tapers from 70% to the 80% target) and the other
  thresholds are settings on the Planner page. The plan runs in shadow: it is recorded with each planner decision and
  shown on a new "Sharing power between loads" card, and nothing is controlled by it yet. A module offers loads at the
  new `planner.loads` extension point.
- **Hot-water control for the Ecodan (Energy → Heat pump), shadow first.** It decides every ten minutes whether to boost
  the hot water on spare solar or in a cheap window, using the planner's share for the hot water, a comfort floor,
  minimum on and off times (no cycling) and quiet hours, and records each decision with its reason (`ecodan_decision`).
  Nothing is sent to MELCloud until the mode is switched to Act and the behaviour is ticked; then it is written with
  the flags pymelcloud uses, at most once per decision. Space heating is never changed (the Nest drives it). The
  MELCloud room temperature is now labelled as the office sensor.
- **Air conditioners as loads, with quiet hours per unit.** Each unit has planning settings (a comfort floor, quiet
  hours, pre-heat, pre-cool, its draw, and "run quietly below the floor") on the Air conditioning page, or inherits them
  from a named group; a unit's own value beats its group's. During quiet hours the plan never starts or changes a unit,
  except a unit that is the only heat on its floor, when its room is about to drop below the comfort floor and you
  allow it. Shadow only.
- **Tariff verdict (`/v1/tariffs/verdict`, `tariff_verdict` tool).** Whether the recommended tariff still saves money when
  the car, a share of the heat pump (hot water) and the battery are re-planned for each tariff by the same rules, so a
  tariff the house already fits is not favoured. The saving is split into rates alone, the car and hot water moved, and
  the battery, with the exit fee and a plain reason. Needs a week of energy-flow data.

- **Air conditioning → Home Assistant: says what it is doing.** The units were already sent to Home Assistant over MQTT as
  `climate.wa_aircon_<unit>`, but a failure was only logged quietly. The Air conditioning page now has a Home Assistant
  box: whether an MQTT broker is set up, the last result (or why it failed), the entity ids to look for, and a button to
  send the units now.

- **Whole-house temperature, and pre-heat in shadow (Energy → Heat pump).** The air conditioners' room sensors are combined
  into one house temperature, each counted less while its unit is running (it senses its own air), with stale, missing or
  odd readings left out and one room never taken for the house. Home Assistant temperature sensors you tag (one per line,
  with a weight) join in. The heat pump's control now records a pre-heat decision (bank heat in a cheap or solar window while
  the house is below its target plus a half-degree tolerance); it does not write to the heat pump yet.
- **Inverter (Sunsynk / Deye) module, Energy → Inverter.** Reads solar, grid, battery and house-load power and today's energy
  from the Sunsynk (or Inteless) cloud every five minutes, keeps them, sends them to Home Assistant as sensors, and has a
  `solar_battery` assistant tool. It reads the inverter's six charge/discharge windows and checks them against the tariff
  plan. Changing a window is **shadow by default** (checked and recorded, never sent); in Act mode it reads the inverter,
  writes the whole timer, reads it back to confirm, allows one change per ten minutes, and keeps every attempt. Keys:
  `sunsynk_email`, `sunsynk_password`; set the serial number on the page. Written from the cloud's documented behaviour,
  not copied from the community integrations. Not tested against a live account.
- **ADR 0010:** World Assistant now controls the devices its planner shares power between, shadow first, and Home Assistant
  is the main interface (supersedes the "WA reports, HA acts" part of ADR 0008).

### Changed

- The car counts as cold below **6 °C** (was 10 °C), still a setting on the Planner page.
- The tariffs module now uses the energy flow module (`energy.hours` extension point) for the hourly use by target.

## [0.78.2] - 2026-11-28

### Fixed

- **The charger's power and session energy never updated over ocpp2mqtt.** The Sync EV sends no meter readings unless
  asked (the built-in server already asks while it charges), and the ocpp2mqtt route did not, so the page showed 0 kW,
  0.00 kWh and an unchanged meter while the car charged. While the charger is Charging, World Assistant now asks for a
  meter reading every `meter_every_s` seconds (default 60). The routine requests and their "Accepted" answers are not
  written to the log.

### Changed

- **The "What happened" log on the charger page folds away** like Settings and tools.

## [0.78.1] - 2026-11-28

### Fixed

- **The charger page said "Starting" while the car was charging.** The charger sent no power reading, so 0.76's rule
  could not tell, though the car's lights were on and it rose from 62% to 64%. The car's own report (OVMS "charging",
  if heard in the last half hour) now counts: Charging when either the charger shows power or the car says it is
  charging; "Starting" only when the charger says Charging and the car says it is not, or says nothing. The power
  reading itself is still missing from the charger and is worth looking at.
## [0.78.0] - 2026-11-29

### Added

- **Energy flow (Energy → Energy flow):** where the house's energy came from (solar, battery, grid) and where it went
  (house, car, heat pump, battery, export), drawn as a flow over a day, week, month or three months, from the hourly
  statistics Home Assistant keeps. You pick the statistic for each part on the page (any left blank is worked out or left
  out). Solar serves the house first, then the battery, then export; the car and heat pump take their share of every
  source. The hourly figures are kept (`energy_hour`) for the tariff comparison. New `energy_flow` assistant tool.
- **The tariff suggestion says where its saving comes from:** unit rates, standing charge, export and the battery model,
  adding up to the saving, and what the saving is without the battery model. The `best_tariff` tool and the Tariffs page
  show it. The battery model treats your grid readings as the house's need and lets the battery cover any of it (the car
  too), which may count your battery's existing shifting twice, so this is what shows how much of a move to a single long
  cheap window rests on it.

## [0.77.1] - 2026-11-28

### Fixed

- **The charging plan used a stale car level.** It trusted the Home Assistant helper `sensor.wa_car_charge_level` over the
  car's own reading, so on 28 Nov it said "Full: the car is at 100%" while the car was at 61%, and in Auto it would never
  have charged. The car's own reading (the dashboard figure, the one on the charger page) is now used first; the helper is
  only the fallback, and a difference of 5 points or more is recorded with the decision.

## [0.77.0] - 2026-11-29

### Added

- **Heat pump: much more of what the Ecodan reports.** What it is doing now (idle, heating hot water, heating the house,
  defrosting, legionella), compressor frequency, defrost, faults, Eco hot water, the tank maximum, holiday mode, and each
  heating zone's room temperature, set point, mode (room thermostat, fixed flow, weather curve), flow target and whether
  it is calling for heat. Heating and hot-water CoP, and an energy-by-day table. The `ecodan_status` tool reports the
  same.
- **Zones are a setting.** Energy → Heat pump → Zones: Auto (from the unit's own flags), 1 or 2, with optional names.
  A unit with one zone shows one.
- **What this heat pump reports** (`/v1/ecodan/capabilities`, a button on the page): the unit's own record with account
  and house details hidden, which fields it has, and which of them World Assistant knows how to write. Read from the last
  poll, so it makes no extra MELCloud call.

Still read-only: control (hot-water boost on spare solar and in cheap windows, tank target, holiday, stop flags, pre-heat
with a room-temperature tolerance), each first in shadow mode with its own enable switch, comes in 0.78 and after.

## [0.76.0] - 2026-11-28

### Changed

- **The charger says what is happening in four plain words:** Disconnected (no car), Ready to charge (plugged in, with why
  it is waiting: the plan, or Off), Charging (with kW and kWh added) and Charging complete. Also Charger offline, Fault and
  Switched off. "Charging" with no power drawn (under 100 W, as on 28 Nov) now reads "Starting: the charger says charging
  but the car is not drawing power yet" instead of a green Charging. The `charger` assistant tool uses the same words.

## [0.75.0] - 2026-11-28

### Added

- **Where a station is.** Each National Rail station offered when a name is shared (or confirmed by `station`) now says
  its town, council and county ("Stoneleigh (SNL), Epsom and Ewell, Surrey, 0.7 km away"): the NaPTAN locality at the
  station plus the council and county from the boundary data when that is loaded. A part that only repeats the station's
  name is left out.

### Fixed

- **`trains Waterloo`** chose an exact-name station far away (Merseyside) over London Waterloo and found no trains. When
  the exact matches are all further than 25 km and a partial match is nearer, the near ones now join the choice.
- **`search_place`** sorted purely by distance, putting O2 phone shops before The O2 Arena. Places with different names
  keep the search's own order; only places of the same name go nearest first, and differently named candidates are
  always asked about.
- **`charging_plan`** said the same reason twice ("do nothing: the car is not plugged in (the car is not plugged in)").

## [0.74.0] - 2026-11-28

### Added

- **Station names with codes.** A list of National Rail stations (name, three-letter code, position), fetched weekly into
  `rail_station` (the NaPTAN module's second job, at 03:05; credit and licence in `docs/data-sources.md`). `trains` and
  `station` now find a station by name anywhere in Great Britain. When two stations share a name the nearest to home (or
  to the `place`, `postcode` or `lat`/`lon` given) is taken if it is within 25 km and three times nearer than the next;
  otherwise they ask which, with the distances.
- **`search_place` measures distance** from `near_lat`/`near_lon`, else from home: nearest first, the clearly nearest
  taken (with how far away it is), otherwise "Which did you mean?" with the candidates and their distances (and, with
  nowhere to measure from, a prompt to say roughly where you are).
- `app/nearest.py` (module SDK): the shared ranking and "ask when not clear" rule; provider point `rail.stations`.

### Changed

- A name found only in NaPTAN (no code in the list yet, for example on the first night) still gets the honest reply
  from 0.73.0.

## [0.73.0] - 2026-11-28

### Fixed

- **Stations by name.** National Rail has no name search (only a three-letter code), so a name that is not a saved board
  gave "no station matches". `station` and `trains` now check the stored NaPTAN railway stops: if the station exists
  they say so and ask for its code (for example SNL for Stoneleigh) or to save it as a board.
- **`search_place`** returned the first wording that found anything, so "the O2 in London" could give an unrelated
  building. It now prefers the wording whose results mention what was named, and falls back to the old answer only
  when none do.
- **`here`** with `about=stops` showed nothing: the parts are named buses and stations. `stops` (and `bus`, `trains`)
  now mean those.
- **`evening_demand`** showed an old copy for up to six hours after an update changed its content. The cache key is
  now versioned, so an update starts fresh.
- **`charging_plan`** read "would unplugged"; it now says what it would do ("do nothing: the car is not plugged in").

### Changed

- Test suite deprecation warnings cleared: `httpx2` added to the dev tools (Starlette's `TestClient` now wants it), the
  one remaining `on_event` start-up hook in the tests moved to a lifespan handler, `path_separator = os` in
  `alembic.ini`.
- `scripts/setup.sh` is now executable (`./scripts/setup.sh` works as well as `bash scripts/setup.sh`).

## [0.72.1] - 2026-11-28

### Added

- **Test results to read afterwards.** `scripts/run-tests.sh --record` writes `.test-results/latest.txt` (PASSED or
  FAILED, version, time, the end of the output; last ten kept). With `WA_TESTS_AFTER_DEPLOY=1` in `.env`, `deploy.sh`
  starts it in the background after an update passes its own checks (never a reason to roll back).

### Fixed

- **The test runner's own services.** First run on a server: Redis exited at start (its entrypoint changes file
  ownership, which needs capabilities the container does not have), so the rate-limit tests could not connect; and the
  script that removes PostGIS's tiger geocoder ran before the image created it, so 29 database tests failed. Redis now
  starts as its own user and the script runs last. CI now starts the runner for real and runs the tests that need each service.

## [0.72.0] - 2026-11-28

### Added

- **More security and hygiene checks in CI.**
  - `hygiene` job: Bandit on our own code (new medium or high findings fail; the 60 reviewed ones are in
    `.bandit-baseline.json`), `pip-audit` on the locked dependencies, and hadolint on every Dockerfile. The tools come
    from `requirements-ci-tools.lock`, hash-locked like the rest.
  - dockle on the built image (user, secrets left in layers, setuid files, package caches).
  - An OWASP ZAP baseline scan of the running pages in the `stack` job (spider and passive rules only, sending the API
    token as a browser would). High alerts fail; the rest are listed as warnings and the report is kept for 14 days.
  - `pip-audit` also runs weekly, with the image scan, so a new advisory shows up without a pull request.
  - OpenSSF Scorecard (weekly, and on `main`), published to the Security tab; `CODEOWNERS` for the security-sensitive paths.
  - `tests/test_compose_hardening.py`: no service is privileged, on the host's network or process space, given
    devices or extra capabilities, and only the updater mounts the Docker socket.

### Fixed

- `opentelemetry-api` 1.45.1 to 1.45.2 (CVE-2026-126360, found by the new `pip-audit`).
- The five places that fingerprint text with SHA-1 now say they are not for security (`usedforsecurity=False`).
- The staged-update check no longer hides a dropped request: a failed request is counted and reported by name
  (it ended the background request loop and then failed on killing it, which made one rare blip look like a script error).

### Changed

- **Setup and settings sit at the bottom of each page.** Bus (the tracker setup), Trains (add a board), Events (muted
  words), Shopping (retailer logins), Bikes (riders, Garmin keys, settings) and Aircon (add or edit units) now put what you
  use every day first. The parts you set up once are gathered into one folded "Setup and settings" group at the
  end. It opens by itself when there is nothing yet (no tracker, no boards, no riders, no units), and when a link
  points at something inside it. Other pages can join by marking a block `data-setup`.


## [0.71.0] - 2026-11-28

### Added

- **An optional test runner on the server.** `scripts/setup.sh` offers `docker-compose.tests.yml`; `scripts/run-tests.sh`
  then runs ruff and the suite in throwaway PostGIS, Redis and Samba containers beside World Assistant, so the 43
  PostGIS tests and `test_ha_smb.py` run on the server and not only in CI. It is its own compose project behind the
  `tests` profile (never started by `up`, `deploy.sh` or the updater), holds no secrets, has no outbound route, and
  mounts the source read-only. CI validates the overlay and builds the runner image.

### Fixed

- **Pollen and events over MCP and Siri.** The assistant called the web routes' functions directly, so a parameter
  written `Query(...)` arrived as the `Query` object itself: pollen crashed ("type Query doesn't define `__round__`")
  and events reported "no events source is set up" with the keys in place. Tools now go through `call_route`, which
  fills in declared defaults as FastAPI would; the same gap in the bus-disruption, GRIDSERVE, TfL station and power-cut
  tools is closed, and a test fails if a tool calls a route function with a default left out.
- **A bug is no longer reported as "Bad arguments".** Only a value that will not convert is; anything else says it
  failed on the server and keeps the detail in the log.
- **Stations and place search no longer need a saved place.** `station` finds a station by name anywhere in Great Britain
  (TfL, else National Rail), and lists TfL and other railway stations near a postcode, a point or a saved place.
  `search_place` looks at your saved places first and, when the words as given find nothing, tries "the O2 in London" as
  "O2, London" (Nominatim matches names, not sentences); it says what it tried.
- **The `bus` tool no longer needs a tracker.** Given a postcode, a point or a place it shows the next buses at the
  stops near it (London from TfL's countdowns, elsewhere estimated from BODS, the same as `/v1/live-buses/departures`,
  which the assistant could not reach before). With one tracker and no place it answers about that tracker as before.
  `live_buses_near` also takes a postcode or a point.
- **`evening_demand` says which side is short.** "0 days with both weather and demand" now adds how many hourly readings
  Home Assistant gave for the chosen statistic, how many were whole evenings, and how many past days of weather there are.

### Changed

- **MCP tools carry hints.** `tools/list` says which tools only read (`readOnlyHint`) and which are marked to confirm
  first (`destructiveHint`), so a client can run reads freely and ask before `clear_list`.
- **A read-only client can use the assistant's reading tools.** It could not use `/mcp` at all before; now it is refused
  only the tools that change something.
- One shared lookup for a saved place's position (`app.places.place_row`), in place of six copies.
- `app.outside.api.save` checks the column names it builds into SQL against the `xmod` table's columns.

### Removed

- `dump.rdb`, a Redis dump of test rate-limit keys committed by mistake; `*.rdb` is now ignored.

## [0.70.2] - 2026-11-28

### Fixed

- **Two Home Assistant log warnings from World Assistant's own sensors.**
  - Timestamp sensors (the next saving-session / free-electricity start times) logged `Invalid state message ''`
    whenever nothing was scheduled, because an empty payload cannot be parsed as a time. Their MQTT discovery now
    renders a blank to *unknown* instead, so "nothing scheduled" is quiet.
  - The `sensor.wa_events_home_upcoming` REST sensor (events near your home zone, in `world_assistant_events.yaml`)
    stored up to 20 events as attributes, which could exceed Home Assistant's 16 KB attribute cap — HA then dropped
    the attributes and warned about recorder performance. The default is now 10 events; for a longer list, exclude
    that sensor from the recorder and raise it.

## [0.70.1] - 2026-11-23

### Removed

- **The Home Assistant car-charging and bus packages/dashboards, which World Assistant now owns.** Gone from `/ha`
  (and the SMB copy): `packages/wa_ev_plan.yaml` (the car-charging automation — it polled the charger every minute
  and wrote the logbook every five, a steady source of Home Assistant log growth), `packages/world_assistant_ev.yaml`
  and `dashboards/leaf.yaml` (the public "chargers near you" finder), `packages/world_assistant_bus.yaml` and
  `dashboards/trains-buses.yaml` (bus-time settings and the bus/departure boards). The car grid was removed from
  `dashboards/home-charging.yaml`, leaving its battery/solar/tariff plan. Charging is driven by World Assistant's own
  planner now (over its OCPP server or the ocpp2mqtt bridge). World Assistant still publishes the bus, train and
  charger sensors over MQTT; only the Home Assistant copy of this logic is removed.

### Changed

- **Gear cables, brake cables and bar tape are no longer flagged by age.** Their life is now distance only (cables
  5,000 km; bar tape is no longer reminded at all, though its fitted date is still kept on the part). Time-based
  services and checks — brake-fluid bleed, tubeless sealant, suspension services, tyre-pressure check and the rest —
  keep their intervals. (This also removes a wall-clock dependency that was about to make a bike part read as due a
  year after fitting regardless of use.)

### Fixed

- **`docker-compose.ocpp2mqtt.yml` no longer requires the bundled MQTT broker.** The overlay declared
  `depends_on: wa-mqtt`, which is only a service when `docker-compose.mqtt.yml` is included; with your own or Home
  Assistant's broker (no bundled one) compose rejected the whole project ("depends on undefined service wa-mqtt").
  The dependency is removed — ocpp2mqtt reconnects to MQTT on its own — so the bridge starts against whichever broker
  `WA_MQTT_HOST` points at.
- **The Charger page no longer shows "Offline" on the ocpp2mqtt backend.** The overview gated "connected" on the
  built-in server's Redis WebSocket-holder key, which ocpp2mqtt never sets (the charger connects to that container,
  not here). On the ocpp2mqtt backend it now trusts the connection state the bridge records.
- **Auto drives the charger through the active backend.** The planner's Auto start/stop always called the built-in
  WebSocket server; on the ocpp2mqtt backend it now publishes RemoteStart/Stop through the bridge, so Auto charging
  reaches a charger connected to ocpp2mqtt.
- **The Auto description names World Assistant, not Home Assistant.** With "act" on it is World Assistant's own
  planner that starts and stops the charger, so the Charger page says so.
- **ocpp2mqtt charges now, instead of answering its own StartTransaction "Blocked".** ocpp2mqtt has its own
  `charging_enabled` gate (default OFF); it authorises a transaction only while that is ON and the id tag is allowed,
  so a RemoteStart was accepted by the charger but then immediately blocked by the bridge. World Assistant now drives
  that gate: it is turned ON before every RemoteStart and OFF after every stop (and for Off/Auto), through the bridge,
  so the API, the On switch and the planner all work. ChangeAvailability — which this charger ignores — is no longer
  used for the mode; `charging_enabled` + RemoteStart/Stop is the lever.

## [0.70.0] - 2026-11-23

### Added

- **A second OCPP backend, ocpp2mqtt, switchable live from the Charger page.** When the built-in WebSocket server
  connects and records a charger fine but the charger ignores every command (the Sync EV does exactly this), the
  charger can instead connect to a dedicated [ocpp2mqtt](https://github.com/gyzod/ocpp2mqtt) container, which runs the
  proven `ocpp` + `websockets` stack (the same one Home Assistant uses) and speaks to World Assistant over MQTT. World
  Assistant reads its state topics and drives it over the same broker, writing into the same tables, so the Charger
  page, the record, the master switch and the Home Assistant entities work unchanged. Both backends run at once and
  **Settings → Charger backend** chooses which is in charge — no redeploy — so you can try one and fall back to the
  other without waiting for a second deployment. New overlay `docker-compose.ocpp2mqtt.yml`; see `docs/ocpp.md`.

## [0.69.0] - 2026-11-23

### Added

- **App diagnostics reach the syslog listener over the tailnet.** Tailscale Serve forwards raw TCP port 5514 to the
  `wa-syslog` listener, so the MCP-to-Intent app can send its captured MCP requests/responses and OAuth steps to World
  Assistant's **Logs** from anywhere on the tailnet (host `world-assistant.<tailnet>.ts.net`, port 5514, TCP — Serve
  forwards TCP, not UDP). Tailnet-only, no Funnel; on the home network the app can use the server's LAN IP instead.

## [0.68.0] - 2026-11-22

### Fixed

- **The OCPP charger can finally be controlled.** Every command World Assistant sent (RemoteStart/Stop,
  ChangeAvailability, TriggerMessage, charging profiles) went unanswered — "no answer within 30 s" — even though the
  charger's own messages (boot, status, meter) arrived fine. The cause was WebSocket compression: uvicorn's default
  permessage-deflate uses a 32 KB window, which the charger (a Sync EV) could not decompress, so it silently dropped
  every frame World Assistant sent while its own frames, compressed with a smaller window, were read without trouble.
  The API now runs with WebSocket permessage-deflate off (OCPP-J messages are tiny, so nothing is lost) and with
  uvicorn's automatic WebSocket pings off — the same choices Home Assistant's OCPP server makes — so the charger can
  read our commands. Liveness is kept by OCPP Heartbeat instead.

## [0.67.0] - 2026-11-22

### Added

- **Save a place by describing it, or from where you are.** On the Places page a "Find a place to add" search (e.g.
  "the O2 in London") returns candidates to pick from, and a "Use my location" button saves wherever the phone is
  (its nearest postcode becomes the label). The assistant gains a `search_place` tool and `add_place` now resolves a
  described place too (asking which when a name matches more than one), biased towards the caller's location when it
  is sent. Lookups are live (Nominatim / OpenStreetMap, no key; the base URL is configurable for a self-hosted
  instance); nothing is stored as a station or place list.
- **"Next trains" works from any station by name or code, not just a saved board.** Say a National Rail station
  anywhere in Great Britain ("Stoneleigh", "Waterloo", or a CRS code like "SNL") or a London Tube, DLR, Overground or
  Elizabeth line station ("Oxford Circus"); stations are resolved live, and a name that matches more than one asks
  which. Tube and the like show live arrival predictions; National Rail shows the timetabled departure board. A saved
  board (by id or name) still works as before.

### Changed

- **A shopping "usual" survives an item being ticked off and re-added.** KitchenOwl gives a re-added item a new id,
  which used to orphan the confirmed product for it; matches now also carry the item name and are found by name when
  the id has changed, so "Milk" keeps its usual pint. Older matches are named in the background the next time the list
  is priced.

## [0.66.0] - 2026-11-21

### Added

- **The car charger's log now arrives over TCP as well as UDP.** A plain "log server: IP + port" field on a charger
  usually means TCP syslog, which the listener did not accept; it now listens on both on the same port (host maps the
  TCP port too). Whatever a charger sends from its address is captured — raw, even before its format is understood — so
  Logs → Charger finally shows it.
- **The charge target and "boost to 100%" live on the car.** On the Vehicles page each electric car now has a
  **Charge to %** (the state of charge to stop at) and a **Boost to 100%** button for a long drive; the planner reads
  both from the car instead of a Home Assistant helper. The boost has moved off the Charger page onto the car.
- **Maximum charging current on the Charger page.** Set (or clear) a current limit in amps; World Assistant sends it to
  the charger as an OCPP charging profile and keeps it. Not every charger honours it, so the page shows the charger's
  own answer, and the charger's log shows what it then did.

## [0.65.0] - 2026-11-21

### Added

- **Capability manifest (`GET /v1/capabilities`).** World Assistant now describes everything it can do as a list of
  typed capabilities — `query` (answers a question), `action` (changes something), `page` (a UI page) and `feed`
  (what it publishes to Home Assistant) — built from the module declarations, so adding a module adds its capabilities
  automatically. Each query/action carries an **App-Intent** block (title, one-line summary, sample phrases, parameters
  and whether it's safe for Siri without confirmation), ready for an iPhone app to turn into Siri shortcuts. The
  response has a version hash and supports `ETag` / `If-None-Match`, so a client's sync is a cheap `304` when nothing
  has changed. This is Phase A of the iPhone work; the companion app is a separate project.
- **Every assistant tool documents itself.** All ~68 tools now carry a title, summary, sample phrases and a kind
  (read or action); a new test fails if a tool is added without them, so the manifest can never fall behind.

## [0.64.0] - 2026-11-21

### Added

- **Logs tab: one home for the raw diagnostic feeds.** A new **Logs** page gathers the feeds you reach for when
  something's wrong — **Charger** (the charger's own syslog), **OCPP messages** (every protocol frame to and from the
  charger), and **Network** (the DNS/firewall/client event stream) — each on its own sub-page, filterable and paged.
  Logs is always available and reads straight from the tables, so a module's log can still be read **after you've
  switched that module off over a fault** — which is usually exactly when you need it.
- **The car charger's own syslog.** Point the charger's log server at this machine (the same UDP syslog port the UniFi
  gateway uses, 5514 / `WA_SYSLOG_PORT`) and its lines — plugging in, charging, faults, Wi-Fi drops — are kept in the
  charger's log and shown under Logs → Charger. Lines are matched to a charger by the address it last connected to the
  OCPP server from, and, should that address change, by the charge-point ID it names itself; anything unmatched still
  flows to the network log, so nothing is lost. Kept for a month.
- **Select all / Deselect all for network block suggestions.** The suggested-blocks list (Networking → Pi-hole, and
  the device Network page) now has Select all and Deselect all buttons, so you can start from none and pick a few
  instead of unticking a long pre-checked list.

### Changed

- **Charger page decluttered.** The raw "last 100 messages, as sent" viewer has moved off the Charger page into
  Logs → OCPP messages; the Charger page keeps its curated "What happened" timeline and links across to Logs.
- **Planner page reframed around World Assistant's own control.** Now that World Assistant controls the car charger
  directly (Home Assistant's charger automation having been removed), the planner page drops the "in shadow" framing and
  the Home-Assistant comparison (the "When they differed" table, the Home Assistant plan column and the agreed-% figures).
  It now shows World Assistant's plan, why, whether it is acting, and the month-by-month cost.

## [0.63.0] - 2026-11-21

### Changed

- **Clearer tyre setup in the garage.** Editing a tyre now has a **Tube** dropdown (Tubed / Tubeless) instead of a
  type-it-yourself yes/no box, and width and the other numeric specs are proper number inputs — so a wheel's tube type
  and tyre width are easy to set per tyre. (The bike's "Its answers" form still carries the front/rear defaults.)

### Fixed

- **The car's "All metrics" no longer runs off the page.** Long OVMS values (the per-cell voltage and temperature
  arrays) now wrap in a tidy key/value grid instead of stretching the Vehicles page sideways.
- **The Events page shows as many events as it says.** The count is now in step with the list (it was counting events
  that a later "today, already started" filter removed), and a **Show more** button raises the number shown (up to the
  API's 100) so you can get past the first screenful of a long list.

### Changed

- **Air quality finds the nearest station, however far it is.** Instead of reporting "none within 20 km", the air
  reading now uses the closest station(s) whatever the distance and shows how far away each is — on the Environment
  page and in Here.

## [0.62.0] - 2026-11-16

### Added

- **Boost to 100% (Charger page).** A one-press boost for a planned long drive: the planner tops the car up to 100%
  (at the cheap rate, a free hour or on spare solar) instead of stopping at your usual target, then clears itself once
  it gets there — or cancel it any time. Its own setting, so saving planner settings never disturbs it.
- **Networking split into Pi-hole and Ubiquiti, with block suggestions.** In the home → Networking now has its own
  pages. **Pi-hole** ranks devices by lookups (flagging the ones that talk a lot), shows what gets past your lists that
  doesn't serve each device, and keeps the one-tap *Add to Pi-hole* (with Undo). **Ubiquiti** reads the UniFi gateway's
  firewall log: which devices reach the most outside hosts, the tracker-like domains they resolve, and **advisory
  firewall-block suggestions** with the exact rule to add — advisory only, World Assistant never changes your firewall.
  A new `chatty_devices` assistant tool surfaces the chattiest devices.
- **Confirm what a device is (Networking → Discovery).** Each device now has a *What it is* you can set — accept
  Discovery's guess or type your own — so the guess becomes a fact kept on the device record.

- **Heat pump (Energy → Heat pump).** Reads your Mitsubishi Ecodan through MELCloud every ten minutes (MELCloud limits
  how often it can be asked) and keeps it: hot-water tank temperature and target, the hot-water boost, flow/return and
  outdoor temperatures, the heating zone, power and daily energy — on a page with a history chart (tank, flow, return,
  boost shaded), published read-only to Home Assistant as sensors plus a hot-water-boost sensor, and available to the
  assistant. Tracking only for now; using spare solar to store hot water and keeping hot water on the cheapest windows
  come next, shadow-first (see `claude/ecodan-design.md`). The MELCloud login goes on the Keys page (`melcloud_email`,
  `melcloud_password`).

### Fixed

- **The planner can stop a charger that reports transaction id 0.** Some chargers (the Sync EV among them) send
  StopTransaction with id `0` instead of the id World Assistant assigned, so the session never closed and the planner
  believed the car was charging for ever — unable to start or stop it correctly. A stop now closes the charger's open
  session whatever id it reports, and the live meter follows the open session too.
- **The charger's battery gauge now reads true.** It rounded each 20% segment up, so ~81% painted a full bar; it now
  fills in proportion (80% reads 80%, with the headroom to 100% shown) using the dashboard figure.
- **The planner's fallback SoC used the low GID figure.** When Home Assistant had no charge level, the planner read the
  car's GID-based `v.b.soc` (which reads low) and could have charged past the real target; it now uses the dashboard
  figure, matching the rest of World Assistant.

### Changed

- **In the home is now two areas: Climate control and Networking.** *In the home* is a hub that opens into **Climate
  control** (Heating/Nest, Heat pump/Ecodan and Air conditioning together) and **Networking** (Devices, Pi-hole,
  Ubiquiti and Discovery). The Setup list groups these modules under *In the home* to match (the separate "Your network"
  heading is retired).
- **The car charger moves to Energy; the car folds into Vehicles.** The OCPP **Charger** tab now lives under **Energy**
  (its schedule is part of energy). The standalone Car page is gone: each car's live OVMS data — battery, charging,
  12 V, all metrics, and the charge/climate/lock controls — now shows under that car on the **Vehicles** page, beside
  its DVLA/MOT block.
- **KitchenOwl updated to v0.8.1** (was v0.7.10). The bundled shopping-list container now tracks the current release.
  0.8 is a rootless image; its entrypoint fixes the data directory's ownership on first start — back up
  `WA_DATA_DIR/kitchenowl` before updating, and if it can't start, chown that folder to the uid the logs name.

## [0.61.0] - 2026-11-15

### Fixed

- **The OCPP charger no longer drops every few seconds (binary WebSocket frames).** OCPP-J frames are JSON text, but
  some chargers — the Sync EV among them — send them in **binary** WebSocket frames. World Assistant read them with
  `receive_text()`, which raised `KeyError: 'text'` on a binary frame and dropped the charger's connection, so
  commands (ChangeAvailability, start/stop) went unanswered and nothing held the charger to the plan. The server now
  accepts either frame type.

## [0.60.0] - 2026-11-15

### Added

- **Nest thermostat (In the home → Heating).** Reads a Nest through Google's Smart Device Management API every few
  minutes and keeps it: room temperature, humidity, the target, the mode, and whether it's calling for heat — on a page
  with a history chart (room vs target, heating shaded), published read-only to Home Assistant as sensors plus a heating
  binary sensor, and available to the assistant ("what's the thermostat doing"). Tracking only, no control. Needs the
  one-time Google Device Access setup, which mints the four keys (`nest_project_id`, `nest_client_id`,
  `nest_client_secret`, `nest_refresh_token`) for the Keys page.

### Fixed

- **The Leaf's charge now matches its dashboard.** OVMS reports two states of charge — a GID-based `v.b.soc` adjusted
  for battery degradation that reads low (~65%), and the value on the car's own dashboard (~80%). World Assistant now
  shows the dashboard value when the car sends it (for the headline charge, the battery bar and the low-battery
  warning), so WA, the car and Home Assistant agree; it falls back to `v.b.soc` when the dashboard value isn't present.

## [0.59.0] - 2026-11-15

### Added

- **A Car page (a tab under Vehicles) showing everything the OVMS module reports.** A headline summary (charge, range,
  charge power and time-to-full, locked, cabin/outside/battery temperature, tyres, odometer), a chart of any kept
  metric over a day/week/month/year, and all readings grouped and labelled — battery, charging, cabin & doors, tyres,
  position, motor, module & network, and the Leaf's own dashboard readings. Many more metrics are now kept so they can
  be charted.
- **Car controls: charge, climate and lock over MQTT.** The Car page can start/stop charging, turn the remote
  climate on/off, and lock/unlock the doors (the lock asks for the OVMS module PIN, which is never stored or logged),
  by sending the car's OVMS module a command and showing its reply. A generic command box backs it. These need the
  broker on TLS with World Assistant's login allowed to write `ovms/#`.

### Changed

- **The tariffs page is easier to fill in.** Adding a tariff from another supplier's quote no longer needs the
  typed `from-to pence` band syntax: give the standard unit rate, and tick a box to add cheaper time-of-day windows
  with proper time dropdowns (the all-day rate is filled in behind the scenes, in the right order). Region is now a
  named dropdown (e.g. "C — London") instead of a bare letter, and the quote fields have example placeholders.

### Fixed

- **Charge planner settings: clearer, and no longer overlapping.** The long entity id in the House use statistic
  dropdown overflowed its grid cell and bled behind the Days of history field; form controls are now contained. The
  settings are grouped into three labelled sections — evening demand (the house), charging the car from spare solar,
  and controlling the car charger — and every mention of "the charger" now says **car charger**, so it is never
  confused with the house battery (which is read only as a signal and said so).
- **Tariff comparison ignores 0p/unit tariffs.** Octopus sometimes returns a tariff priced at 0p for every half-hour
  of the day — missing rate data, not a free tariff — which would cost nothing and wrongly top the ranking. Such a
  tariff is now dropped from the comparison and listed under "skipped" with the reason. Genuine negative Agile rates
  are kept.

## [0.58.0] - 2026-11-15

### Added

- **Edit and rename air conditioners one at a time.** Each unit's card has an **Edit** button to change its name,
  address or device id, with **Remove**; the box below adds new ones. A unit now keeps a stable id (minted once,
  never taken from its name), so renaming it keeps its reading history and its Home Assistant `climate.wa_aircon_<id>`
  entity — previously a rename made a fresh unit and dropped the old one's history. Removing a unit retracts its
  Home Assistant entity instead of leaving it unavailable. New endpoints `POST`/`PATCH`/`DELETE /v1/airstage/units`.
- **Set every air conditioner at once.** An "All units" bar turns them all off or on, sets them all to one
  temperature, or all to a mode. Each unit is changed on its own, so one that does not answer is reported and the
  rest still change (`POST /v1/airstage/set-all`).
- **Type a target temperature.** The − / + on each unit now flank a box you can type into. A run of taps or a typed
  value is sent to the unit once, when you pause or leave the box, rather than one write per tap (which answered
  slowly). The page no longer refreshes over a field while you are typing in it.

### Fixed

- **A dropped write to an air conditioner no longer rolls an update back.** The update trial counted any 5xx as a
  fault in the new version; a 502 (an air conditioner that did not answer one write during the trial) made 0.57.0
  roll back and not deploy. The trial now counts only a 500 or an uncaught exception — a fault in the version itself
  — not a deliberate 502/503/504, which means a device or outside service did not answer and happens whichever
  version runs.
- **Air conditioning: the mode and fan buttons stay inside their rounded box** when they wrap to a second row (a
  pressed button, such as Auto or High, poked past the corner).

## [0.57.0] - 2026-11-15

### Added

- **How full each bus is, from the day BODS sends it.** A weekly check (Mondays) looks for occupancy in what BODS
  sends for the route and notifies you the first time it appears (new notification kind "Bus log news"). From then
  the school run shows how full each bus was at Worcester Park and at the school, each stop's row shows it, and the
  playback labels each bus with it. Every BODS field is already recorded, so the days since it appeared show it too.

### Changed

- **Network is two modules: the UniFi gateway log and Pi-hole**, each with its own Set up and Turn off, listed
  together under a new heading, **Your network** (with Discovery). Either works alone: Pi-hole now reads its own
  network table every ten minutes, so it names devices without the UniFi log. Pi-hole's endpoints moved to
  `/v1/pihole` (settings, test, groups, device-groups, suggestions, block, unblock). A choice that had Network on keeps
  both on. Pi-hole's app password can be entered on the Network page as well as Settings → Keys, and Pi-hole now has
  its own card on the Keys page.
- **Module headings are a curated list** (`CATEGORIES` in `app/modules/model.py`): Getting around, Places, Energy and
  vehicles, In the home, Your network, Services, Other data. Settings → Setup is grouped by them (it was by whether a
  key is needed). An outside module must say which (`category` in `wa-module.toml`, now required); a module with an
  unknown one is listed under Other data.

### Fixed

- **A charger given the address with a trailing slash connects.** Like Home Assistant's OCPP integration, World
  Assistant's address is given without the charge point ID and the charger adds "/<its ID>"; given as
  `ws://<server>:8010/ocpp/` that made `/ocpp//U1HKP`, which was turned away. Both now reach it.
- **UniFi Network 11's log is read.** A UDM Pro sends `UDM-Pro CEF:0|Ubiquiti|...`, which was taken for a program
  called "CEF" and kept as a plain system line, so no device appeared. Client joins and leaves now give the client's
  own MAC, address and name (not the access point's, which UniFi 11 sends beside it), and "Blocked by Firewall"
  lines become firewall events with the device, destination, port and the policy's name.
- **Devices on other VLANs.** Pi-hole knows a device on another VLAN only by its address; it is now kept by that
  (`ip:10.0.1.254`) with Pi-hole's name for it, and becomes one device with its MAC when the UniFi log names it.

- **An overnight update no longer stops the car's charge.** Updates restart World Assistant at 04:00, inside most
  cheap charging windows; its energy sensors were briefly unavailable in Home Assistant, the charging plan read that
  as "not cheap" and the automation stopped the charge (and started it again a few minutes later). Now:
  - the charging plan (`wa_ev_plan.yaml`) keeps its last decision while World Assistant's sensors are unavailable or
    unknown, for up to 45 minutes, and says why;
  - the nightly update waits while the charger says it is charging, trying again every 10 minutes for three hours
    (Settings → Automatic updates, "Wait while the car is charging", on by default);
  - the nightly update's time is set in Settings ("Every night at"), so it can be moved out of the cheap hours.
- **The car is not started again for a percent.** After reaching its target and resting, a car that read 79% was
  started again and stopped 13 seconds later at 80%. It is now started again only once it is 3% or more below the
  target (within 12 hours of reaching it).
- **Weather: Open-Meteo busy for a moment is asked again** (after 5 and 30 seconds) instead of failing the hour.
  It refused the server with 503 from 14 Nov 18:00 to 15 Nov 07:00 while answering elsewhere; it answers again.
- **The charging log says why.** A charge started by the charge schedule's cheap window (Cosy's 22:00–00:00) said
  "the rate is not cheap now"; it now says "the charge schedule's cheap window (22:00–00:00)". A stop just after
  midnight gave the next cheap time as the window that had just ended ("Sat 22:00"); it now gives the next one to
  come (04:00).

## [0.56.0] - 2026-11-14

### Added

- **The school run, Buses → Route log.** Every timetabled 213 from Worcester Park towards Kingston in the morning
  and what happened to it at Coombe Girls School: due and left at Worcester Park; due, expected (TfL's first and last
  predictions) and arrived at the school, actual (TfL's prediction ended as it arrived) or probable (from its GPS).
  It says when a bus turned and where (the A3 roundabout after Blakes Lane, the Fountain roundabout), left the route
  and what it missed, or reached the school from the other side of the road (counted as made it), and when TfL first
  showed it 5 minutes late. Tap a bus for every stop. **Reliability over time**: per morning, buses recorded, made
  it, the percentage and in time by 08:30. **Playback**: marks on the timeline for each moment, tap to jump; play at
  1×, 10×, 30× or 60× from the buses' GPS. **Download this day** gives the whole recording as one file.
- **Discovery, In the home → Discovery.** What each device on your network probably is (likely or possibly, and
  why: its network adapter's maker from the IEEE register, the name the router gave it, what it looks up, the ports
  it uses), and the module that would suit it: turn one on, set it up for this device (with its address), or that
  it is already looked after. It changes nothing. Needs the Network module. See `docs/discovery.md`.
- **Network, In the home → Network.** Every device on your network and what it does, from the UniFi gateway's syslog
  (a new `wa-syslog` listener on UDP 5514) and Pi-hole v6's own API. You see joining and leaving, DNS lookups
  allowed or blocked, and firewall decisions, plus your Pi-hole groups and a notification for a new device. **Suggested
  blocks** cover only what gets past your Pi-hole lists: on a manufacturer's tracker list, named for telemetry and
  the like, or looked up around the clock. What a device needs is shown as "keep", and what blocking may break is
  said. Copy the list, or Add to Pi-hole for one device (its own extra group, beside yours) or one of your groups,
  with Undo. Nothing goes to Home Assistant. See `docs/network.md`.

## [0.55.0] - 2026-11-14

### Added

- **Outside modules from GitHub repositories, Settings → Outside modules.** Paste a repository's address: World
  Assistant reads its newest release and its manifest (`wa-module.toml`), and checks its image. The image must be
  signed by the repository's own release workflow for that tag, carry a build attestation and an SBOM, and pass a
  vulnerability scan. You then see what it reads, gives and controls, the hosts it reaches, its keys and limits, and
  a tick box for each kind of personal data (your home's location at a precision you choose, places, vehicles,
  accounts). Install sends only what you ticked.
  - **Sealed:** each module runs in its own container (not root, read-only, memory and process limits, its own
    storage volume) on a network with no way out except the new **module gate** (the `wa-modgate` service). The
    gate gives it what you agreed, logs each piece of personal data, publishes only its own Home Assistant
    entities, and is its only route to the hosts and home devices it declared.
  - **Up to date:** new releases are read each day and install by themselves (started beside the old one, rolled
    back if they fail). A release that asks for more, fails a check, or changes its licence waits, with a "needs
    your attention" notification. Installed images are scanned again each week, and falling behind is a warning.
  - **Removed completely:** Remove deletes its container, storage, images, keys, token, Home Assistant entities,
    settings, notifications and history, then searches every place again and shows a report of each.
  - Its keys appear in Settings → Keys, its settings (drawn by World Assistant from its manifest, up to its limit
    of fields) on its row, and its pages in a sandboxed frame at `/x/<id>`.
  - The runner (`scripts/module-runner.py`) runs in the updater container, which now includes Python. A guide for
    developers is in `docs/outside-modules.md`, with an example module in `examples/outside-module`.
- **The documentation describes World Assistant's wider role:** it now decides inside the home too, and Home
  Assistant is the screen.

## [0.54.0] - 2026-11-14

### Added

- **Solar forecast, Energy → Solar** (forecast.solar, no key). Your arrays' expected output today and tomorrow,
  hour by hour, refreshed every hour, with what is still to come today and the power expected now. Each day's total
  as forecast the evening before is kept and set against what the panels made, from Home Assistant's statistics.
  Arrays can be copied from Home Assistant's Forecast.Solar integration. In Home Assistant as sensors, and shown on
  the Planner tab next to tomorrow evening's likely use. See `docs/solar.md`.
- **What each module does with data**, on Settings → Setup and in each module's README: its role (source,
  processor or output), what it reads, what it gives (Home Assistant entities, notifications, pages, assistant
  tools) and what it controls in the real world (the charger, the air conditioners, the planner when it acts). A
  test checks these against the code.
- **Module SDK version 3:** `Module.role`, `reads`, `gives` and `controls`; `app.ha_stats` (Home Assistant's states and long-term statistics) and
  `app.ha_smb.read_config_file` in the published interface.

## [0.53.2] - 2026-11-14

### Fixed

- **Air conditioning: the page failed (500) as soon as a unit had answered.** Reading each unit's last good reading
  looked one column past the end. The two-minute read hit the same fault after keeping each reading, so its
  notifications were not sent either. Units saved before the fix are kept and appear once it is installed. An
  answer a unit sends in an unexpected shape is now shown against that unit instead of stopping the page.
- **Charger set-up text.** "its id" is now "charge point ID", with what it is (the name the charger gives itself,
  set next to the address in its settings), filled in when one charger is listed as allowed. The address shown
  is the server's home-network address with port 8010; opened through Tailscale, the page no longer offers the
  Tailscale name, which a charger on the home network cannot use. The server's home address can be set on the
  Charger page (Settings and tools), so the right address is shown wherever the page is opened.
## [0.53.1] - 2026-11-14

### Added

- **The planner's month.** On the 1st, what charging the car really cost last month against what it would have cost
  with the planner in charge (the same kWh at the times it said "charge", at the rates in force), with how often it
  agreed with Home Assistant. Sent to your phone and shown on the Planner tab, with the month so far.

- **In the home**, a new menu page: what is running in the house at a glance (each air conditioner on or off, what it
  is doing, the temperature, faults and filters), with **Air conditioning** as its tab (moved from Energy).
- **Set up, and Turn off or on, on every module** in Settings → Setup. Set up opens the module's page (or the Keys
  tab for a module that only needs a key). A module others need can't be turned off on its own.

### Changed

- **The tariff comparison runs only when you ask** (Work it out again): no daily run.

### Fixed

- **Modules with nothing set up say so.** The charger, car, air conditioning and tariffs modules showed "Starting"
  indefinitely until a charger connected, a car was heard, a unit was added or meter readings arrived. They now show
  "Not set up" with the step that is missing.

- **A slow endpoint no longer stops an update.** The page and endpoint check that gates a staged update counted an
  endpoint taking over 30 seconds as a failure, so a slow police data service (`/v1/crime`) sent 0.53.0's first
  install back. Slow answers are now reported as "slow" and not counted; a 500 still fails. The database-upgrade
  check in CI now prints what failed instead of hiding it.
- **The school calendar drops what is over.** Terms and holidays that have ended, and past INSET days and notes,
  are taken out each night (and when the calendar is shown or saved). Only today and later are ever used.
- **Events that have already started today are no longer shown** (on What's on, Here, the assistant and Home
  Assistant). Events with no start time, and ones running past today, still are.

## [0.53.0] - 2026-11-14

### Added
- **Car charger (OCPP), Vehicles → Charger.** World Assistant can be your charger's OCPP server instead of Home
  Assistant's integration. One switch, **Off / On / Auto**: Off makes the charger unavailable, On charges whenever the
  car is plugged in, Auto lets Home Assistant's charging plan decide. Beside it, the car's charge as a five-segment
  battery and one word: Unplugged, Connected, Charging, Fault, Switched off or Offline. Every message to and from the
  charger is kept, with each connection, drop, restart (told apart from a first start), fault, status change and
  command in words, so a charger that resets itself can be seen doing it; a notification for restarts, faults and
  silence. In Home Assistant: the charger's sensors, its charging switch and the Off/On/Auto mode, which the charging
  plan (`wa_ev_plan.yaml`) uses by itself. In Auto, a charger that stops by itself (a fault, a restart) while the
  plan wants it charging is started again as soon as it is ready. See `docs/ocpp.md` for moving the charger across.
- **The car's own module (OVMS).** Battery, range, 12 V battery, charging, locks, doors and position, read from the
  MQTT broker, on the car's pane on the Vehicles page with its warnings (12 V low, alarm, tyres, doors or boot open,
  unlocked or handbrake off while parked, battery low, gone quiet) and its own messages. Warnings and the module's
  alerts go to your phone once each. Reading only: commands wait for the broker to have TLS. See `docs/ovms.md`.
- **Air conditioning (Fujitsu Airstage), Energy → Air conditioning.** Each unit on your home network, directly (never
  through Fujitsu's cloud): temperature inside and out, Off/On, mode, target, fan, swing and the extras; readings kept;
  notifications for an error code, a dirty filter or a unit not answering; each unit a climate entity in Home
  Assistant; "set the bedroom to 21" to the assistant. Replaces Home Assistant's Airstage integration. See
  `docs/airstage.md`.
- **World Assistant watches itself.** Every five minutes: the worker alive, every job still running and not failing
  over and over, the disks under 90% full, a backup under two days old. Weekly, the newest backup is restored into a
  scratch schema and checked table by table. Problems show in Settings → System → Health and go to your phone ("World
  Assistant itself" notifications).
- **One token per client.** Settings → System → Clients: a token for each thing that calls World Assistant from
  outside your home network, with only the access it needs (read only; read and ask the assistant; everything;
  optionally only some paths), revocable on its own. The main token still works.
- **Notifications: "Check each step"** (Settings → Notifications). When nothing arrives on the phone, it checks each
  step it can from the server (switched on, the phone's address for the server, the server reachable and calling
  itself by the same address, a test message accepted and held) and names the first one to fix.
- **An audit log** of every change made through the API and every refused token, with who (Settings → System).
- **Bus log:** the route drawn clearly with its stops visible at every zoom; each bus labelled with its numberplate
  and where it is going; tap a stop for its next hour (timetable and TfL's expected buses); tap a bus for its times at
  every stop to the end of its route against the timetable, on time, early or late and by how much; **Download
  schedule now**; the school's terms, holidays and INSET days as an editable table.
- **Weather (Open-Meteo), Environment → Weather.** The weather at home now, hour by hour for a week, each day's
  heating degree-hours (how cold, added up, which is what heating follows), and the past as it turned out (back 92
  days the first time). In Home Assistant as sensors. No key. See `docs/weather.md`.
- **Your meter's half-hourly readings from Octopus**, import and export, fetched each morning (back a year the first
  time) and priced at the rates in force, so plans can be checked against what was really bought and sold
  (`GET /v1/energy/usage`).
- **Home energy planner, Energy → Planner.** Every five minutes, what World Assistant would do with the car (charge
  on the cheap rate, a free hour, when low, or with solar to spare once the house battery is full; never from the
  house battery) and why, beside Home Assistant's plan, with how often they agreed and each time they differed. In
  shadow until you tick "act", when it starts and stops the charger itself (Auto, on World Assistant's OCPP) and
  Home Assistant's start and stop stand aside. Also **how predictable your evenings are**: each evening's use against
  how cold it was, how much the cold explains, and tomorrow evening's likely use. See `docs/planner.md`.
- **Tariff comparison, Energy → Tariffs.** Your real half-hourly use priced at every Octopus tariff's rates today
  (Agile and Tracker at the last 30 days' average), and at any other supplier's you type in from a quote: as used,
  and with your house battery filling in every cheap window and covering the rest. Each tariff's cheap hours, their
  windows and the longest gap between them; exports priced apart (Flux with its own); the best import and export to
  move to and the saving a year. Readings count from a date you set and never from more than a year back. The meter
  readings now go back a year. See `docs/tariffs.md`.
- **Bike garage: routes you ride.** Routes ridden more than 5 times in the last 5 years (both settings), found
  from your rides' GPS routes either way round, with how often and when last. Watch one and its corridor is kept,
  so road works and closures along it are found like a trip's.
- **Events without a postcode** are now checked against their town's centre (the middle of the venues already seen
  there, at their postcodes): a listing more than 25 km from it is moved there, as a misplaced postcode is.
- **Module SDK version 2:** a `startup` extension point, modules' own menu tabs (`Module.tabs`), jobs that run only at
  times (`Module.occasional`), and a version number a module is checked against (`docs/module-sdk.md`).

### Fixed
- **Car charging: the start is sent again in more cases** (Home Assistant's `wa_ev_plan.yaml`). After the charger
  restarts it can come back suspended or finishing rather than ready, and the start was then never sent again (the
  car sat uncharged 04:00 to 07:00 on 14 November). Now any not-charging state for 10 minutes, with the switch on and
  the plan wanting to charge, gets the start again (at most every 30 minutes).
- **Car charging: a faulted charger is a fault, not "unplugged".** The charger's faults (OtherError, clearing after
  about 7 minutes, several a day) were filed as "unplugged", which hid them; the plan now carries on and says so.
- **Car charging: you are told when it should be charging and is not.** After 15 minutes of the plan wanting to
  charge with nothing happening, a notification says so and the likely why (a charger fault and its code; "control the
  charger" off; starts refused; or the start sent again, and to check the plan's automation is on: it was switched
  off on the night of 13 November): in Home Assistant, and on your phone if "WA car: notify service" names one
  (Home charging dashboard → Car settings). Copy `wa_ev_plan.yaml` and `home-charging.yaml` across again.
- **Backups held every row of the bus log twice** (0.52.0): its monthly partitions were copied as well as the table,
  and a restore would have failed on the duplicates. A split table is now kept once, through its parent, and the bus
  log's raw answers (about 30 MB a recorded day) are left out of backups (they stay in the database a school year).
- **The update to 0.52.1 stopped at its first step** on a server: 0.52.1 added a secret file (for the MOT ScopeURL)
  that the updater cannot create, and Docker will not start a container whose secret file is missing (0.52.0 kept
  running throughout). That key is now kept where the Keys page keeps keys, and a test stops any release adding a
  new secret file.
- **The events test aged:** it used fixed dates and failed once they passed.

## [0.52.1] - 2026-11-13

### Changed
- **Keys page: the MOT History keys are named as DVSA's email names them** (Client ID, Client Secret, API Key,
  ScopeURL, TokenURL), so each value goes in the box with the same name. ScopeURL is new and optional: the usual
  `https://tapi.dvsa.gov.uk/.default` is used when it is empty.
- **Vehicles page: one pane per vehicle.** Each vehicle opens to show what it runs on, its registration with Check now,
  its tax and MOT result and advisories, and Edit and Remove. The heading shows the registration and when the MOT and
  tax run out (or the warning). Edit opens in the vehicle's own pane; "Add another vehicle" is below them all.
- **Places: postcode and position, both shown and both editable.** Each place lists its postcode and its latitude and
  longitude, with Edit and Delete. A place can be given a postcode, a position, or both; changing only the postcode
  moves the place to it.

## [0.52.0] - 2026-11-13

### Fixed
- **Car charging (Home Assistant's `wa_ev_plan.yaml`):**
  - **It could stop starting at all.** If the charger's switch stayed on after the last charge, the plan never sent
    a new start, so a car plugged in later waited all night. Now, when the charger has sat ready ("Preparing" or
    "SuspendedEVSE") for 10 minutes with the switch on while the plan wants to charge, the start is sent again (off,
    then on), at most every 30 minutes. It goes in the logbook.
  - **It could charge to 100%.** When the car's charge level stopped arriving (OVMS asleep or out of signal, or the
    entity renamed), the target was not checked, so the car charged until it stopped by itself. The plan now works
    from the car's last figure plus an estimate of what the charger has added since, using its power, or the
    current it was set to, over the new "WA car: usable battery" (20 kWh to start, so it stops early rather than
    late). The reason line says when it is estimating, and when it has never had a level at all.

### Added
- **Bus route log (Buses → Route log, `/buslog`).** A record of every bus on the 213 during the school run, made to
  show exactly what happened. From 07:00 to 09:00 on school days it asks BODS for the buses' positions every 10 s,
  TfL for its predictions every 15 s and for the route's status every 2 minutes. Before the window it takes the day's
  route (TfL's stop order with NaPTAN's positions) and timetable from each end. Every request is kept, including the
  ones that failed or came back empty, with its answer exactly as it came. A failed request is never read as a bus
  that did not come. Predictions are kept when they appear, when they move by 15 s or more, and when they go.
  - The page has a map of the route's stops with each bus as a red box holding its numberplate, at any moment of a
    recorded day. A strip for each source shows every minute as answered, empty, failed or not asked.
  - School days follow Coombe Girls School's 2026/27 calendar (terms, half terms, INSET days) and the bank holidays.
    A test switch records every day; "Record now" records straight away for up to 4 hours.
  - Stored in Postgres in monthly partitions, only ever added to. Raw answers are kept 13 months (about 30 MB a
    recorded day). See `docs/bus-log.md`.
- **New installs start with the essentials.** The setup wizard asks "What do you want it for?" and switches on only
  the areas you tick. Existing installs are unchanged.
- **Leaf dashboard: every warning from the car.**
  - "Before you go" lists any warning OVMS reports (binary sensors of class problem or safety), so new ones appear
    without a change.
  - It says "Handbrake off while parked" when the handbrake has been off for 5 minutes with the car standing still.
    An applied handbrake is normal, so it is not shown.
  - The Health view has a "Warnings from the car" card listing them all, with the handbrake as applied or off.

### Changed
- **Every module in its own folder.** Each area (fuel, buses, the bike garage and the rest) now lives in
  `app/modules/<id>/`, with its API, pages, jobs, assistant tools, notifications and outside services, and a
  `README.md` written from its declaration. The core never imports a module: modules plug in at declared extension
  points (assistant tools, map layers, Home Assistant sensors, key tests, setup checks and others), and a test holds
  both sides to the written interface, `docs/module-sdk.md`. Nothing changes in use.
- **Documentation refreshed.** The README is now a shorter overview of what World Assistant is for and what it
  does, grouped by area. `docs/architecture.md` has new diagrams of the stack, the data and an update.
  `docs/README.md` is an index of every page. `docs/api.md` lists every endpoint and is written from the code
  (`python scripts/api-doc.py`), with a test that keeps it current. The data sources page lists every source.
- **Contributing a module:** `docs/contributing-a-module.md` explains how to add a new area as a pull request, step by
  step, and how an outside package can add one, with what it cannot do yet.

## [0.51.0] - 2026-11-09

### Added
- **Update now** in Settings (Backups and updates): installs the newest signed release straight away, the same way
  as the nightly update, whether automatic updates are on or off. The page follows it through to the result.
- **Updates with no gap.** A front door, `wa-proxy` (Caddy), now holds the published port, and Tailscale and
  Traefik point at it. An update starts the new version beside the running one and checks it. It then tries it on
  one request in five for 2 minutes, and gives it every request while the old version stands by for 10 minutes.
  Last, it hands the worker over: the old worker finishes its running jobs first. If the new version fails at any
  point, the old one has answered throughout and carries on. The database keeps the new version's additions, and
  nothing is restored. See the runbook, "Staged updates".
- **The updater container** (`wa-updater`) runs the nightly update and Update now, instead of the Unraid User
  Scripts. `scripts/deploy.sh` starts it, adding `COMPOSE_PROFILES=updater` and `WA_PROJECT_DIR` to `.env`. It has
  the server's Docker socket, publishes no port, and installs only signed releases. Delete the old User Script;
  left in place it does no harm.
- **The nightly update** also brings Postgres, Redis, the front door, Tailscale and ntfy to their newest images.
  Only those with a newer image restart, briefly, at 04:00. Each successful update removes release images older
  than the one before it, so Docker's disk use stays flat.
- **Database changes only add** ([docs/migrations.md](docs/migrations.md)): removing or renaming takes two
  releases. A test checks every new migration, and CI now updates the previous release to each change in stages,
  with requests running throughout. That check must pass before a release.

### Changed
- **The first update to this version** replaces everything at once, as before (about a minute's gap), to put the
  front door in. Updates after it have no gap. `COMPOSE_REVISION` is 2: a project folder that is not a git
  checkout needs the new compose files first.

## [0.50.0] - 2026-11-09

### Added
- **Ready to ride:** each bike shows every battery it needs and its level as last reported, or "--" until one is.
  This covers the derailleur (AXS) and shifter batteries, the speed, cadence and power sensors last seen on it, and
  your heart rate strap. The summary says "Ready to ride", "Charge or replace first: …", or that levels are not
  reported yet. It is on the Bikes page under each bike and in the Garage, with a tick or warning on each bike's tile.
- **Rides synced before 0.46.0** have their files read once, up to four weeks back, so their sensors and batteries
  show without waiting for a new ride.
- **Last ride and Garmin sync:** each bike shows the date of its last ride. The Bikes page and the Garage show
  when Garmin last synced, and how many new rides that brought in.

### Changed
- **Places open on where you are:** Pollen, Events, Fuel, Environment and the map list "Where I am" first, then
  Home, then your other places A to Z. Each opens on where you are, or on Home when your location is refused,
  not found, or the page is not on the https address. Environment still remembers a place you picked.

### Fixed
- **The Load button** next to the hidden token box no longer shows on any page when no token is needed. Each
  page loads by itself.

## [0.49.0] - 2026-11-08

### Added
- **River flow** on Environment → Floods and rivers, in the assistant and as a Home Assistant sensor: the
  Environment Agency's flow estimates (m³/s) where a gauge measures flow. Each is compared with that river's usual
  flows from the National River Flow Archive, from very low (below Q95) to very high (above Q05), and as a share of
  the mean.
- **Muting events:** each event has a Mute button, and the Events page has a list of muted words. Muted events are
  left out on the Events page, on Here, by the assistant, in Home Assistant and in the graph. "Show muted events"
  brings them back, faded.
- **Crime by borough:** the point's borough is compared with the boroughs next to it, in crimes a year per 1,000
  residents. This uses the latest published month from data.police.uk, Boundary-Line districts and ONS population
  estimates. It falls back to per km² when there is no population. The comparison is on Here and in the `crime` tool.

### Changed
- **Map** opens where you are (the https address, with your permission), else at home, and stays put. 📍 Me
  centres it again.
- **Here** shows each part as soon as it answers, waiting up to 45 seconds for each, with "No data yet" while
  waiting. A part that fails says whether it was not set up, refused, or did not respond. Lists are one item to a
  line, and events link to themselves on the Events page, which can now open at a point.

## [0.48.0] - 2026-11-08

### Added
- **Notifications to your phone** through World Assistant's own ntfy server, reached over the tailnet on port 8443
  of its Tailscale device (part of `docker-compose.tailscale.yml`; an iPhone wakes through ntfy.sh).
  - What can be sent:
    - bike batteries low, parts due and new sensors after each Garmin sync;
    - firmware changes;
    - environment warnings: floods, high air pollution, very high pollen;
    - system alerts: a Garmin sync failing, a key running out, a safety recall.
  - Set up in Settings → Notifications, with a switch for each kind, quiet hours, a test button and the last ones sent.
  - Each notification is sent only once.
  - See docs/notifications.md.
- **Environment** replaces Pollen in the menu, with tabs: Air, Pollen, Floods and rivers, Tides, and Overflows,
  for any of your places. `/pollen` still opens the Pollen tab.

### Changed
- **Battery levels** of AXS batteries, shifter coin cells, Di2 batteries and sensors show as reported by Garmin
  ("good (80%)"), or "--" until there is a reading, on the Bikes page and in the Garage (where they stay grey until
  then). The ride-hours estimate of an AXS battery's charge is shown beside it, as an estimate.

## [0.47.0] - 2026-11-08

### Added
- **The Garage** (`/bikes/garage`): one bike at a time with its parts marked on its drawing, ringed green to amber
  to red by wear; the spares shelf, a bin and a shop counter always on screen. Tap a part for its card and a dynamic
  list of what could replace it (spares that fit, things to buy that match its speeds, freehub and calliper); drag
  spares onto the bike or anything into the bin; jobs (replace, service, bin, buy) go onto a service list done in
  one go, the buys onto the Outdoors list. New routes: `GET /v1/bikes/parts/{id}/options`, `POST /v1/bikes/jobs`;
  each bike has `spots` (where its parts are on its drawing) and each part its `spot`.

## [0.46.0] - 2026-11-08

### Added
- **Groupsets:** fit a groupset to a bike (26 of them, Shimano and SRAM, from 2005's XT and 2010's Force to 2025's
  13-speed Rival AXS E1 XPLR and NX Eagle): the bike's answers are set to match and each part gets its make, model,
  speeds and freehub. Every bike now has its levers or shifters and brake levers, derailleurs, crankset and callipers.
- **What goes together:** each bike's card says what does not: chain and cassette speeds, freehub bodies, rotor mounts
  and sizes, mineral oil in a DOT brake, tyre width and wheel size. New answers: speeds, widest tyre, rotor sizes,
  wheel size and bars. A brake's bleed part follows its fluid answer.
- **Sensors:** your Garmin speed, cadence, heart rate, power and radar sensors become kit, with the battery each last
  reported (from rides and from other activities, such as a run with the heart rate strap). Low is due; log a new
  battery.
- **AXS batteries from your rides:** each new Garmin ride's file gives the status and voltage the AXS derailleur
  reported; a low battery is due to charge. The file also gives the ride's route.
- **Rain along the route:** wet or dry is suggested from the rain gauges along the ride, not just where it started.
- **Wear by surface:** gravel rides count 1.3 times and mountain-bike rides 1.6 times for the drivetrain, pads and
  tyres (changeable in Settings).
- **Chain measurements:** log a chain checker's reading; the readings predict the km the chain will be worn out at.
- **Pre-ride and service checklists** for each bike, from its answers, with your own items; ticking the pressure,
  hanger, spoke and timing chain checks restarts those counts.
- **Records:** frame number, purchase, insurer and policy, BikeRegister ID, a photo of the frame number.
- **Safety recalls:** a weekly search of GOV.UK's product safety recalls for your makers.
- **Spares to keep:** a shelf below the number you want goes onto the Outdoors list.
- **Today's tyre pressures** for road, gravel or wet riding.
- **Remove a part the bike does not have:** every part has a Remove button. A dropper (or suspension) service on a bike
  without one changes the bike's answers to say so and takes all of that thing's parts off; any other part comes off and
  is not added back when the answers change. A part with nothing logged is deleted; one with history is retired.
  Changing a bike's answers now deletes, rather than keeps as history, default parts that never had anything logged.
- **Build a wheel in the workshop:** front or rear, a name and wheelset group, starting empty or with a bike's usual
  wheel parts; it goes into storage, ready for parts to be dragged onto it and then for it to be dragged onto a bike.
  The spares shelf has Add a spare.
- **Folding on the Bikes page:** every card folds by its heading, Your bikes as a whole, and each bike (to its name,
  type, distance and how many parts are due), with Fold every bike and Open every bike; kept on each device.

### Changed (tyres)
- **Tyre sizes:** a tyre's size as written on it (700x40c, 29x2.4, 650x47b, 26 x 2.10, or its ETRTO such as 40-622) gives
  its width, ETRTO and wheel size, for its pressure and for buying the same again (the Outdoors list and the
  replacement carry them). The suggested pressure now also allows for wheel size (a 26-inch a little higher than a
  700c at the same width), and each bike shows the size it is for. Casing TPI and the tyre or rim's maximum psi are
  among a tyre's details.

### Fixed
- A part's yes-or-no detail reads as its name ("Tubeless"), not "True".

### Changed
- **Bike pictures** from your photos: new paints Burnt orange (metallic copper) and Slate; **Pinstripes** (thin lines of
  another colour along the tubes, as on a Trek 1.2) and **Fade into the second colour** (down the fork and stays, as on
  a Planet X Reiver) in Its answers; one chainring and a bigger cassette on a 1x; the Reiver's dropped seatstays; a
  full-suspension bike's brace from the seat tube to the top tube with the shock under it (black body, silver piston
  from the seatstays' eye), as on a Yeti ASR; the Viking tandem's second long tube to the stoker's seat tube, its rear
  rack, the stoker's bars reaching back, and the timing chain on the drive side.

## [0.45.0] - 2026-11-08

### Added
- **Workshop** on the Bikes page: your bikes in a row, each with its front and rear wheel and an odometer, and shelves
  below for spares, kit and wheels in storage. Drag (mouse or finger) a part onto a wheel or a bike, a wheel onto a
  bike, or either onto a shelf; a spare dropped where there is one already replaces it (logged, its count starting
  again). Tap a part or wheel for its odometer and wear. One off a pile of spares can be fitted.
- **Checks on where a part can go:** a cassette or hub gear only on a rear wheel; wheel parts on wheels and bike parts
  on bikes; a rotor or disc pads need a disc brake at that end, rim pads a rim brake, sealant a tubeless tyre, a tube a
  tubed one; a chain or a belt as the drive is; gear cables, coin cells, a Di2 battery as the shifting is; suspension
  services as the bike has; an AXS battery only on a bike with AXS shifting or a wireless dropper; and no second
  tyre, cassette, chain (and so on) where there is one already. A wheel moved onto a bike whose answers do not suit its
  parts is fitted with a warning.
- **Tandems:** timing chainrings and an eccentric bottom bracket (checked every six months: the timing chain's tension)
  join the long timing chain (noted as often two chains joined); the picture shows the captain's single timing ring
  with its eccentric, the timing chain to the stoker's crank, and the stoker's two drive rings. An existing tandem gets
  the new parts when its answers are saved again.
- **Each wheel's odometer:** the distance of the rides of the bikes it was on.

### Changed
- **Bike pictures** redrawn from real frame geometry for each type (stack, reach, angles, chainstay, wheelbase, wheel
  and tyre size), facing right so the drivetrain shows: spoked wheels, suspension forks and a full-suspension linkage
  and shock, disc rotors, drops, aero or flat bars, crank, chain and rear mech, a dropper post, an e-bike's battery and
  motor, a tandem's double-diamond frame (two seat tubes, the boom and the long diagonal) with stoker bars, a hybrid's
  mudguards and rack. **Its answers** now has a Model (its own geometry: Planet X Reiver 2025, Yeti ASR-SL 2005, Trek
  1.2 2008, a 26-inch Viking tandem) and a frame and second colour (twenty named paints, Bronze and Barbie pink among
  them); without them the frame takes the theme's colour.
- **Deploy** restarts the Tailscale container once the new api is healthy (after 0.44.0 the tailnet address stopped
  reaching the api until it was restarted).

## [0.44.0] - 2026-11-08

### Fixed
- **Bikes:** an AXS battery put on a bike became an ordinary part of it, so it no longer showed as a battery; it
  stays your kit.
- **The map page** had not worked since 0.40.0 (a name declared twice stopped its script). A new test parses every
  page's scripts.
- **Police:** data.police.uk answered "too many requests" on the first live check. Requests now go one after another,
  at most about seven a second, with a 429 waited out (its Retry-After, up to 5 s) and tried again.
- **Buses:** setting up the way back failed when a stop on the other side of the road has another name, with no way to
  choose. The way back's stops are now shown to choose from, found by name where they match.
- **Food alerts** are checked the first time they are looked at, rather than only the next morning.
- The air and water probe no longer counts UK-AIR's nearby search (broken since 7 November, not used since 0.38.1) as a
  failure.

### Changed
- **Bikes:** each bike's card has **Its answers**, to change what the bike has after adding it (SRAM AXS shifting,
  a wireless dropper, brakes...): parts it now needs are added, ones it no longer has retired. A bike with AXS shifting
  or a wireless dropper shows its batteries, with Fit a battery (from your kit), Add a battery and Take off.
- **Here** says when the point is one of your saved places (within 150 m), and does not offer to keep it again.

## [0.43.0] - 2026-11-08

### Changed
- **Bikes:** a rider's Garmin key, sync and bike rules are in the rider box at the top of the page (no separate Garmin
  Connect card), and a new rider can be given their Garmin key as they are added.

### Added
- **Commute** as a kind of Garmin ride for choosing its bike: a ride Garmin marks as a commute goes to that bike first,
  whatever kind of ride it is. The Garmin probe counts rides by event type and commutes.
- **Many rides at once:** Rides to confirm has "Mark every unanswered ride dry" (optionally leaving the ones the rain
  gauge says were wet) and "Keep every bike as it is", with how many there are. Rides without a bike are grouped by
  kind of ride (Garmin's names from the sync and its CSV taken as the same kinds): a bike for each kind gives them all
  theirs, and becomes the rule for new rides. `POST /v1/bikes/rides/bulk`.
- **Wheels:** Add a wheel on a bike (front or rear, wheelset group, fitted now or kept in storage, with the bike's
  usual wheel parts or none); Add a part on a wheel; a wheel part's Move to… onto any other wheel; a Wheels in storage
  card; moves can be dated in the past (rides since then count on the wheels moved); Recent rides shows each ride's
  wheels.

## [0.42.0] - 2026-11-08

### Added
- **Crime and police** on Here (and the `crime` tool): street-level crime within a mile over the last 12 months the
  police have published (data.police.uk), worked out when you look and not stored: how many, about how many a month,
  the main kinds, how often someone was dealt with, each month as small bars, and the neighbourhood police team with
  its number, latest priority and coming events.
- **Food standards** (`food` module, no key): hygiene ratings of the nearest food businesses on Here (and the
  `food_hygiene` tool); the FSA's allergy alerts and product recalls read each morning and matched against the
  KitchenOwl list and your usual products ("check this"), on `/v1/food/alerts`, the `food_alerts` tool and a Home
  Assistant sensor.
- **Tax and MOT** (`vehiclechecks` module): give a vehicle its registration on the Vehicles page; DVLA's Vehicle
  Enquiry Service (tax and MOT status and dates) and DVSA's MOT History API (tests, mileage, advisories, recalls) are
  asked each Monday and with Check now. Warnings 30 days before tax or MOT is due, Home Assistant sensors of days
  left, and the `vehicle_checks` tool. New keys: `dvla_api_key`, and DVSA's `dvsa_mot_api_key`, `dvsa_mot_client_id`,
  `dvsa_mot_client_secret` and `dvsa_mot_token_url`.
- **A default theme for every device**: Settings, Look, "Make this the default for every device". A device that has
  not chosen its own follows it; "Follow the server's default" forgets a device's own choice.
- **Glass** theme: frosted, see-through cards over soft colour, rounder corners and the system font, light and dark.

## [0.41.0] - 2026-11-08

### Added
- **Bike garage stage 2, first part: rides from Garmin Connect** (`docs/bikes.md`, "Garmin Connect"). Each rider saves
  their own Garmin Personal API key on the Bikes page (checked with Garmin, kept in the keys folder, never shown again).
  Rides come in every morning (and on Sync now): the first sync reads the whole history, later ones the last month,
  following rides changed or deleted in Garmin. A ride already imported from the CSV becomes the Garmin one, keeping
  its bike and wet answer. Each kind of Garmin ride can go to a bike; your weight comes from Garmin. A warning
  a fortnight before the key runs out.
- `python -m app.bikes.garmin` probes what a key gives (history, gear, GPS, device batteries, tyre pressure fields,
  weight, rate limits), and is in the live check. A small FIT reader (`app/bikes/fit.py`) for activity files.

## [0.40.0] - 2026-11-08

### Added
- **Themes** (`docs/themes.md`): every colour and the design language (fonts, corners, headings) now come from
  `app/themes.py` as named tokens, with five themes (Standard, Forest, High contrast, Paper, and Windows 95: grey metal, bevelled buttons and
  navy title bars, its dark side High Contrast Black), each light and dark.
  Choose one on **Settings, Look**, with Automatic, Light or Dark; each device keeps its own. The map, graph and
  pollen charts draw in the theme's colours and redraw when it changes. A test keeps raw colours out of pages and
  checks every theme's contrast.

### Changed
- Standard's green is a shade darker (#187847), to read clearly on its pale green background; on the dark accent,
  buttons have dark text.

## [0.39.0] - 2026-11-08

### Added
- **Bike garage** (`/bikes`, `docs/bikes.md`), stage 1: riders (anyone can add themselves), bikes of every type (road,
  gravel, cyclocross, hardtail and full-suspension MTB, hybrid, time trial, tandem; any as an e-bike) with default
  parts from their answers (brakes and suspension front and rear separately), labelled sets (wheels, swapped singly or
  as a group), parts with lives by distance, hours or time, the due list, the service log, tyre pressures and checks,
  sealant, labelled AXS batteries with their health, a spares shelf, rider kit, running cost, wet rides suggested
  from the rain gauges and confirmed, rides by hand or from Garmin Connect's CSV export, photos and brand pictures (else
  generic drawings), due parts onto the Outdoors list, and assistant tools. Each part has its kind's model details
  (teeth, speeds, diameter, size...), and is replaced with the same again or something different, its history saying
  what changed. Imported rides are asked about their bike (Garmin keeps the last one), with the likely wrong ones
  flagged from their activity type. Migration 0044. Garmin's API comes in stage 2.
- Bike garage: **undo** anything logged (a replacement puts the old part back and the spare back on the shelf),
  delete a ride, a part or a bike added by mistake, and **retired bikes** with their distance, cost, parts and history.
- Live check: the bike garage, and a rain gauge probe for its wet suggestions.

### Fixed
- Events: a listing whose map position is more than 10 km from its own postcode (a Swansea show that Ticketmaster
  placed near home) is moved to the postcode, from the local Code-Point table, and left out when that is outside the
  search. Also for the events kept for the knowledge graph.

## [0.38.1] - 2026-11-07

### Fixed
- The smoke check after an update failed the Wishlist and Outdoors pages when those modules were switched off at
  /modules, which stopped the update before its live check. A page of a switched-off module now shows as "off" and
  is not a failure; a page that is really missing still is.
- Air quality: Defra UK-AIR's search for stations near a point answers HTTP 500 (its full station list and readings
  work). World Assistant now reads the full list (kept for a day, and the last one used if UK-AIR fails) and finds the
  nearest stations itself.
- what3words: a refusal (the free plan answered "Quota exceeded or API plan does not have access to this feature" on
  its first request) is said briefly on Here ("not available on this key's plan"), and what3words is not asked again
  for six hours, then tried again in case it was a mistake.
- The live check shows the 406's timetable probe as INFO (TfL's buses publish no BODS timetable), not a failure.
## [0.38.0] - 2026-11-07

### Changed
- The graph has event **venues** (`Venue`, from Skiddle and Ticketmaster), kept for a year after an event there was
  last listed, NEAR places and IN areas; and an **event is in the graph only while it is on** (today, from its start
  until it ends), AT its venue. Before, every event of the next fortnight was in, with no venues. The graph page's
  "What's on now, and where" and "Event venues near my places" show them. Data Thistle's events are not stored (its
  terms). Migration 0043: `event_venue`, and `local_event.ends` and `venue_id`.

## [0.37.2] - 2026-11-07

### Fixed
- Data Thistle events had no location (so no distance, and could be left out of "near"): the live API puts `lat` and
  `lon` on the venue, not in the feed format's `loc`. Its performance properties come as a list, which is read too
  (a non-empty one would have failed). Its own `_distance` is in miles and is not used.
- what3words errors say what what3words said (its HTTP status, code and message), and a plan that does not allow a
  request is no longer reported as the month's allowance used.

### Changed
- The live check skips the checks of modules switched off at /modules: they show as OFF and are not failures.
## [0.37.1] - 2026-11-07

### Fixed
- The Keys page had no field for the what3words key, Data Thistle's refresh token or National Highways' secondary key:
  it shows the keys of the sources it lists, and Here was not listed while the other two were not among their
  source's keys. Here is listed now (it works without a key; better with what3words'), and a source can show keys it
  does not need (`more_keys`). A test checks that every key the page can save has a field on it.

## [0.37.0] - 2026-11-07

### Added
- **what3words** on Here (`what3words_api_key`, free plan): the three words for every point Here is asked about, on
  the page (linked to what3words' map), in `/v1/here`'s data and the assistant's answer; and three words
  (`///filled.count.soap`) typed into Here's box, sent as `/v1/here?words=` or given to the `here` tool, instead of a
  postcode. Those look-ups are counted and stop at 90 a month (`WA_WHAT3WORDS_MONTHLY_LIMIT`; the free plan allows
  100). The key goes in a header, never the address.
- Here takes a postcode as well as the browser's location (`/v1/here?postcode=`): a box on the page, pointed to when
  the browser cannot give a location (the plain http address, location not allowed, no fix).

### Changed
- Wishlist and Outdoors are parts of Shopping: no longer in the menu themselves, but tabs (List, Wishlist, Outdoors)
  along the top of each, with Shopping shown as the current page.
  A part switched off at /modules is left out of the tabs (and with both off there are none).

### Fixed
- Wishlist: Aldi and Lidl are asked for an item's distinctive words ("kamado", not "kamado bbq", which brought back
  177 BBQ sauces and snacks ahead of any Kamado). Whether a product is the thing still goes by every word.
- Wishlist: things Aldi sells only in its shops are no longer shown as sold out.

## [0.36.1] - 2026-11-07

### Fixed
- The version in `pyproject.toml` had stayed at 0.30.0 since 0.30.0, so updates kept servers on the 0.30.0 image:
  `deploy.sh` reads it to choose the release. It now says 0.36.1, and three checks stop it happening again: the
  release refuses to run unless `pyproject.toml` and the changelog both name the version, a test keeps
  `pyproject.toml` level with the changelog, and `deploy.sh` says which release is running and stops with a warning
  when it is not the one the files are.

## [0.36.0] - 2026-11-07

### Added
- **Sigma Sports** in Outdoors: its product links are followed, and it is searched for items without a link (only at
  addresses its robots.txt allows). `WA_OUTDOORS_SIGMA`, `WA_OUTDOORS_SIGMA_SEARCH`.
- **Preferred shops** (`WA_OUTDOORS_PREFERRED_SHOPS`, Sigma Sports by default): their price is shown beside the cheapest
  even when dearer, with how much more.
- Bikesy deals name the shop they are at (from the deal's logo or text), as "Sigma Sports (via Bikesy)".

### Fixed
- Outdoors reads product links only from the shops' own sites, not from look-alike addresses.

## [0.35.0] - 2026-11-07

### Added
- **Tradeinn** in Outdoors (Trekkinn and Bikeinn by default, `WA_OUTDOORS_TRADEINN_SHOPS` for others): its own search,
  priced for delivery to the UK. Prices in another currency are shown in it and not compared with pound prices.

### Changed
- Outdoors handles failed shops: one that refuses, times out or answers unexpectedly is skipped for the rest of the
  check and named on the page; a followed product that cannot be read keeps its last price and says since when.

### Fixed
- Here no longer waits on a slow source: each part has 15 seconds, and one that takes longer says so while the rest
  are shown.

## [0.34.1] - 2026-11-07

### Added
- **Live check** (`scripts/live-check.sh`): asks every outside source World Assistant uses (Defra, the Environment
  Agency, the overflow Hub, Aldi, Lidl, GO Outdoors, Bikesy, Data Thistle, BODS, TfL...) and its own endpoints for
  home, and writes one text report with an OK/FAIL summary. `scripts/deploy.sh` runs it after every update in the
  background, into `WA_DATA_DIR/live-checks` (latest ten kept); it never decides whether an update is kept.
  `WA_LIVE_CHECK=0` turns that off.

## [0.34.0] - 2026-11-07

### Added
- **Next buses** at the stops nearest a point (`GET /v1/live-buses/departures`, and Here's "Next buses"): TfL's
  countdowns at London stops; elsewhere, BODS's live positions along each nearby line's timetable (as the bus tracker
  works them out), with the weekday timetable's next times where no bus is on its way. Timetables are fetched in the
  background and kept twelve hours, so an answer never waits long for one.
- **Bus disruptions near a point** (`GET /v1/bus-disruptions?lat=&lon=`, and on Here). Every current disruption is now
  kept with the points it names (`bus_disruption_point`), not only those near a saved place; the plain listing still
  shows only those near your places.

- **Bank holidays** from GOV.UK's feed (`GET /v1/bank-holidays`, the `bank_holidays` tool; `WA_BANK_HOLIDAY_DIVISION`
  for Scotland or Northern Ireland). A bus tracker set to weekdays only now rests on a bank holiday instead of counting
  its buses as missed, and next buses gives no weekday-timetable times on one. Fetched weekly and kept; a built-in
  2026-27 list stands in until the first fetch.

- **Data Thistle** as a third events source (theatre, comedy, gigs, exhibitions, family days out, festivals): secret
  `datathistle_token` (free tier, 1,000 requests a month; the token lasts 30 days). Asked live, once per area per 12
  hours for the next fortnight (its terms allow 24), kept under `WA_DATATHISTLE_MONTHLY_LIMIT` (900), left out of Home
  Assistant's repeating location refreshes, and credited on the Events page and Here. Save the refresh token as
  `datathistle_refresh_token` too: World Assistant renews the pair every 25 days and when the token is refused, saving
  both new ones, and the Events page warns if a renewal fails.
- **Bikesy** in Outdoors: items without a link are also looked for in Bikesy's deals from 30-odd UK bike shops (its tag
  pages; its search pages are closed to automated readers).

### Fixed
- Here's bus stops part asked NaPTAN for stops of kind "bus" (they are "bus_stop"), so it showed an error; it is now
  the next buses part.

## [0.33.0] - 2026-11-07

### Added
- **Here** (`/here`, docs/here.md): everything World Assistant knows about where you are now, from the browser's
  location (over the https Tailscale address), without saving a place: the area, bus stops and buses, stations, fuel
  and GRIDSERVE chargers, flood warnings, air quality, rivers, rain, tides, storm overflows, pollen, events, roads and
  power cuts, each part on its own so one failing does not hide the rest. **Save as a place** keeps it. Assistant tool
  `here` (lat and lon, or a postcode). EV chargers, stations, power cuts and the air and water endpoints now take a
  point as well as a saved place.
- **Outdoors** (`/outdoors`, docs/outdoors.md): a KitchenOwl list ("Outdoors") of outdoor gear, priced every morning
  at GO Outdoors (searched by name, or a pasted product link) and Decathlon (a pasted product link only): the price
  now, the shop's sale price, the lowest seen, stock, and price drops, kept for each product's history. Home Assistant
  sensor `wa_outdoors_price_drops`, and the `outdoors`, `outdoors_add` and `outdoors_check` tools.

## [0.32.0] - 2026-11-07

### Added
- **Wishlist** (docs/wishlist.md): a KitchenOwl list ("Wishlist") the whole family adds to, searched at Aldi
  (Specialbuys) and Lidl (Middle of Lidl) on Wednesday and Saturday evenings or on demand. It remembers every match,
  so it says what is coming or on sale now (price, date, link) and when the rest were last seen and last on sale. A
  description such as `under £300` or `must: kamado` narrows an item. Wishlist page, a Home Assistant sensor, and the
  `wishlist`, `wish_add`, `wish_remove` and `wishlist_check` tools. Reads the retailers' own website searches
  (unofficial); `python -m app.wishlist <words>` shows what each sends.
- Assistant tool `bus_setup`: set up a bus tracker by saying it, e.g. "track the 406 from Epsom station to Kingston,
  arrive by 8:30". Stops can be named loosely and the direction is worked out; with only a line it lists the stops.
  It never replaces an existing tracker unless told to.

## [0.31.0] - 2026-11-07

### Added
- **Air and water** (docs/environment.md): air quality near each place as Defra's Daily Air Quality Index (1-10) with
  the NO2, ozone, PM2.5 and PM10 readings behind it (Defra UK-AIR); river levels near home with their usual range and
  trend, rainfall in the last hour and day, and tide gauges near coastal places (Environment Agency). Live, no key.
  Home Assistant gets an "Air and water" device; the assistant gets `air_quality`, `river_levels` and `tides`.
  `python -m app.environment` shows what each source sends.
- **Storm overflows**: Thames Water's monitors (via Water UK's National Storm Overflow Hub) near home and on the rivers
  you watch (`PUT /v1/environment/overflows/rivers`, or the `watch_rivers` tool), within 15 km to catch spills upstream:
  which are discharging now and for how long, which did in the last 48 hours, which monitors are offline. HA sensor
  `storm_overflows_<home>` counts the spills, for an automation to alert on; assistant tool `storm_overflows`.
- Find my setup fills in the address Home Assistant uses for World Assistant from the `wa_*` lines in `secrets.yaml`
  (address only), so lines it writes match even when the page is opened at another address.
- Find my setup lists sensors World Assistant **no longer provides** (removed places, retired sensors) that sit in Home
  Assistant as unavailable, and **Remove leftovers** deletes them. They are no longer mixed in with "World Assistant
  sensors unavailable".
- Car charging plan (`wa_ev_plan.yaml`, Home charging dashboard): **charge current**, set before each start where the
  charger offers it (OCPP Smart Charging's maximum current), and **charging from the house battery**: outside cheap
  times, while the house battery is above a level you set, at a lower current (10 A is about 2.3 kW) the battery can
  cover. Off by default; it does not start if the current cannot be set. Copy both files again.

### Changed
- Energy plan: a joined **Free Electricity hour gets its own slots** in the inverter schedule when there is room
  (Agile, Go), instead of borrowing the slot it falls in, so it charges for exactly that hour to the free target and
  nothing has to be put back. With no room (Cosy), it is borrowed as before. A free hour already under way counts.
  Copy `wa_energy_plan.yaml` again.

### Fixed
- UK Power Networks: planned roadworks failed every run since the portal renamed the dataset ("associated with"
  became "connected to"). Both titles are known, and a title that differs only in such filler words still counts.
- A test that passed only because an earlier one left a database engine behind; a lint warning in the UKPN code.
- Sensors that went while World Assistant was restarting stayed in Home Assistant for good: what was published is
  now remembered across restarts, so they are removed.

## [0.30.0] - 2026-11-05

### Added
- Shopping: **Ordered? Tick it off.** Reads your recent orders at Sainsbury's (upcoming ones too) or Ocado (delivered
  ones; that is all it can read there) and finds what on the list each covers, by the product chosen for that item or
  the same name. Untick what should stay, then take the rest off the KitchenOwl list in one go.
- Shopping: **Clear the list**, after asking. Items taken off stay in KitchenOwl's recent items.
- Assistant tools `orders`, `tick_off_order` and `clear_list` (which needs `confirm: true`); `/v1/shopping/orders/{retailer}`,
  `/v1/shopping/tick` and `/v1/shopping/clear`. The supermarket service has `GET /orders`.

### Security
- Both images install the distribution's pending security updates when built (a new `apt` fix had made both images
  fail the scan).

## [0.29.0] - 2026-11-05

### Added
- **Every feature is now reachable by an assistant** (MCP at `/mcp`, and Siri or scripts at `/v1/ask`). New tools:
  - answers: `shopping` (the list, or what it came to), `floods_near`, `road_disruptions_near` (TfL),
    `live_buses_near`, `bus_disruptions`, `stops_near`, `postcode`, and `connections` (the knowledge graph: how a
    place joins up and what is disrupting its trips);
  - acts: `add_to_list` (several at once: "milk, eggs and bread"), `price_list`, `send_to_basket` (fills a basket,
    topped up, never doubled; never orders or pays), `add_place` and `add_trip`.
- `POST /v1/shopping/list` adds an item to the KitchenOwl list.
- A test fails if a feature module has an API but no assistant tool, or a tool belongs to no module.

### Fixed
- The MCP server and the API description reported version 0.23.5 whatever was running; they report the real one.

## [0.28.0] - 2026-11-04

### Added
- **Send to basket**, under each retailer's total in *Price this list*: puts the products chosen there in that
  retailer's basket, each up to the quantity on the list. Anything already in the basket is topped up, never doubled,
  so sending twice is safe. It asks first, says what was added, topped up, already there or failed, and the basket's
  new total. It needs that retailer's login, and nothing is ordered: you check out on their site or app.
- Shopping, retailer logins: a login the retailer wants confirmed now waits for you (five minutes) instead of
  failing. A code texted or emailed is typed in on the page; for a link in an email (as Ocado sends for a new
  device), click it and press **Continue**.
- The service signs in with a browser it remembers between logins (`WA_DATA_DIR/supermarket/browser`), so once a
  retailer has confirmed it, it is a known device and the retailer stops asking. A profile still signed in needs
  no form at all.
- The Shopping page shows the screenshot of the retailer's sign-in page while a login waits and when one fails
  (**Last screenshot** shows it again), instead of only naming a file on the server.

## [0.27.2] - 2026-11-04

### Fixed
- Shopping, retailer logins: the Ocado login stopped at "waiting for button[type=submit]" (its sign-in button is not
  one). Logins now try the retailer's button, then any button that says Sign in, Log in or Continue, then Enter in the
  box, then submit the form directly; they also cope with a sign-in that asks for the email before the password. The
  Sainsbury's code is sent the same way.
- A login that fails keeps a screenshot of the page in `WA_DATA_DIR/supermarket/login-debug` (the last five) and the
  error says which file, so it shows what the retailer put on the screen.

## [0.27.1] - 2026-11-04

### Fixed
- Shopping: saving the KitchenOwl token and the retailer emails and passwords on the Shopping page answered "Not Found"
  (it sent them to /v1/keys instead of /v1/settings/keys). A test now checks that every address the page calls exists.

## [0.27.0] - 2026-11-04

### Added
- **Shopping** (`/shopping`, docs/shopping.md): the family's list in **KitchenOwl**, priced at **Sainsbury's and Ocado**.
  - `docker-compose.kitchenowl.yml`: KitchenOwl v0.7.10 (iPhone, Android and web apps, shared households), with its
    own Tailscale device and `tailscale serve` at `https://kitchenowl.<tailnet>.ts.net`, no LAN port and Funnel off.
    Share that device with the family in the Tailscale admin console.
  - `docker-compose.supermarket.yml`: a small supermarket service on open-supermarkets 3.0.0 (unofficial; personal
    use), published by the release as its own signed image. It only searches, reads slots and logs in: it never books,
    fills a basket or buys.
  - **Price this list**: each item at each retailer (counts like "2" or "3 tins" in the description multiply the
    price), the total at each, which is cheaper on the items both have and by how much. **Change** picks the product
    you mean; it is remembered per KitchenOwl item. Searches are kept six hours.
  - **Delivery slots**, read only, and the retailer logins: Sainsbury's sends an SMS code, typed in on the page;
    pasting cookies from your own browser is the fallback. Passwords stay with World Assistant's keys.
  - `scripts/setup.sh` asks about both; new secrets are created by `scripts/init-secrets.sh` (run by every deploy).
- **Leaf: "Last heard from the car"** under Before you go, and a 📡 warning when nothing has come from OVMS for
  15 minutes while the car is away (or an hour at home), so a page of last-known values no longer looks live.

### Changed
- Leaf: the map's trail note is a comment in the dashboard file instead of a card (it landed away from the map).
- Releases build and scan both images before pushing anything, so a scan finding no longer leaves an unscanned
  `:latest` behind. CI runs the supermarket service's tests, builds and scans its image, and checks the overlays.

## [0.26.0] - 2026-11-04

### Added
- **Bundled OpenBao vault: `bash scripts/openbao.sh upgrade`**, once, if you run it. OpenBao 2.6 stopped getting fixes on 1 October, and 2.7 can no longer read the "file" storage the vault was set up with, so this copies the vault folder into the backups folder, moves the data to raft storage (`WA_DATA_DIR/openbao/raft`) and starts OpenBao 2.7.2 on it. It comes back sealed and unseals by itself when the key is stored on the server; the unseal key and root token do not change. If anything fails it goes back to file storage as it was. See docs/openbao.md.
- New vaults start on OpenBao 2.7.2 with raft storage. A new check runs the move on a real vault, including a failure that goes back.

### Changed
- The vault's version and settings file come from `.env` (`OPENBAO_VERSION`, `OPENBAO_CONFIG`). Without them it is OpenBao 2.6.5 (the last 2.6) on file storage, so updating World Assistant alone does not touch the vault.

## [0.25.0] - 2026-11-04

### Changed
- **Up-to-date components**, installed by the usual update:
  - **Python 3.14** in World Assistant's image (was 3.12, which now gets security fixes only).
  - **Redis 8** (was 7). It holds only the job queue and short-lived caches, nothing on disk, so nothing carries over.
  - **Mosquitto 2.1.2** for the bundled Home Assistant broker (was 2.0.20). Its settings and the stored sensors carry on as they are.
  - **Neo4j 2026.10** for the graph (was 5.26). The graph is rebuilt from the database, so the new version starts on a new folder (`WA_DATA_DIR/neo4j/data-2026`) and fills at the next build (:08 and :38 past the hour, or `POST /v1/graph/rebuild`); the old `neo4j/data` folder can be deleted.
- The tests run on Python 3.14; the GitHub workflow actions are on their current versions (CodeQL, docker login, setup-python).
- The image no longer contains pip: nothing in it uses pip, and the copy in the Python 3.14 base image bundles older msgpack, urllib3 and setuptools that the release's security scan flags. CI now runs the same scan on every change, so a finding stops a pull request rather than a release.

## [0.24.0] - 2026-11-04

### Added
- **Moving the database to PostgreSQL 18 (PostGIS 3.6)**: `bash scripts/pg-upgrade.sh`, once, on the server. A new major version of PostgreSQL cannot open the old one's data folder, so it backs up, stops World Assistant, copies the database into a new folder (`WA_DATA_DIR/pg18`) running PostgreSQL 18, checks every table has the same rows, then starts everything and checks every page: a few minutes' downtime. If any step fails it goes back to PostgreSQL 16 and the old folder by itself; the old folder is never changed, and `--rollback` goes back to it afterwards. See docs/postgres-upgrade.md.
- New installs start on PostgreSQL 18 (`scripts/setup.sh`); the tests and the whole-stack check now run on it, and a new check runs the move from 16 on a real stack, including a failure and a rollback.

### Changed
- The database image and folder come from `.env` (`WA_PG_TAG`, `WA_PG_DIR`, `WA_PG_MOUNT`), set by the upgrade; with none set it is PostgreSQL 16 on `pgdata`, as before, so updating World Assistant alone changes nothing. Do not change the image tag by hand.

## [0.23.7] - 2026-11-04

### Fixed
- **The car charging automation could loop, sending stop after stop to the charger and filling the logbook (dozens a second).** Since 0.23.4, a stop at the target marks when the car was full, which changes the plan sensor's "rests until" time; the automation ran on any change to the plan sensor, including that one, so each stop set off the next. It now runs only when the plan, the charger's status or the switch actually changes (not their details), and sends a stop at most every 5 minutes while the charger says it is charging (every 30 when it is not). A flood of stops may be why the charger did not stop at the target. Copy `wa_ev_plan.yaml` to Home Assistant again (Settings page, Copy to Home Assistant), then turn the "WA car charging: start and stop the charger" automation back on.
- **Home Assistant's Map page is no longer covered in "PP5" markers.** Each pollen forecast point carried a map position, and the Map page shows every entity that has one, so about 55 of them sat across Britain. The points now keep their position as `lat`/`lon`, which no map picks up, and the Pollen dashboard's map of points is gone: its forecast map is the image above it, and the "Pollen this week" card still finds the point nearest you. Copy the dashboards to Home Assistant again (Copy to Home Assistant).

## [0.23.6] - 2026-11-03

### Added
- **Bus tracker: why a bus did not arrive.** In "Today's buses", a scheduled bus that did not reach the target stop now says which bus it was (its vehicle id) and why, for example "Bus LJ12ABC: Left Worcester Park station 07:31; turned back at New Malden / Fountain Roundabout at 07:40, 15 stops short of the end of the route; then due at St James Church 07:46." The reasons:
  - it turned back, or stopped reporting, after leaving your stop (where and when, and where it was due next);
  - it reached the target after the deadline (when);
  - it was last seen somewhere on the way and not at the target;
  - a bus turned back before it reached your stop;
  - no bus was seen leaving your stop for it.
- The reasons are logged with each day (database migration 0036), so past days keep them; the `/log` endpoint gives the bus and reason for each failure, and the `/target` endpoint gives them on each missed journey (`vehicle`, `why`, `why_kind`), and the bus on each one that arrived.
- **Bus tracker: how full each bus is, when its operator shares it.** The Bus Open Data feed has an optional "how full" field (full, standing room only, seats available, sometimes with seat counts) that few operators fill in yet (on 3 November, 2 of 1,213 buses around Kingston: London General's school routes 668 and 669; none on the 213). It is now kept with every GPS report of the buses being followed, so it is there from the day an operator starts. "Today's buses" has a "How full" column (as each bus left your stop), showing "Not shared" until then, with a note under the table saying whether this route's buses share it; "Next buses" shows it beside each bus that does. Also in the `/positions`, `/live` and `/target` endpoints.

### Changed
- **Recent events are consistent about time.** "When" is now when each thing happened: an early end is logged only once the bus shows up going the other way, so it used to show the time it was logged, with the time it was last at the stop missing; it now shows the time it was last there, and the list is in that order. The time after the stop it went on to is when it was due there (a prediction), so it now says "then due at" rather than "next seen at". The same event logged again within 15 minutes (the feed flickering a bus between directions, or a bus waiting at the garage) is shown once.

## [0.23.5] - 2026-11-03

### Fixed
- **No more "Received invalid sensor state: unknown … expected a number" in Home Assistant's log** for the home pollen sensors (`world_assistant_pollen.yaml`): with no reading for an allergen (or none near enough), they gave the text "unknown", which a numeric sensor may not have; they now give no value, which Home Assistant shows as unknown without an error.
- **No more "Error adding entity sensor.wa_events_home_upcoming"** at Home Assistant start-up: before World Assistant has answered (the home zone is not loaded yet when Home Assistant starts), the events sensors are now unavailable rather than the text "None", which a numeric sensor may not have.

## [0.23.4] - 2026-10-31

### Fixed
- **The car no longer bounces on and off once it is full.** After charging stops because the car reached its target, the car's reading often slips a point, which started it again within minutes, over and over. Now:
  - it rests for "After a full charge, wait before starting again" (a new setting on the Home charging dashboard, 60 minutes to 6 hours, starting at 60) before starting again, unless the car drops more than 5% below the target; the dashboard says when it may start again;
  - a stop is sent once: while the charger still shows on but is not charging, it is not sent again for 30 minutes (it always is while it charges).

## [0.23.3] - 2026-10-31

### Fixed
- **Tailscale stays signed in.** The sidecar signed in again with the key on every start, so once a one-off key had been used, a restart (an update, a reboot) logged the device out. It now uses the key only when the device is not signed in already (`TS_AUTH_ONCE`).

### Added
- **The car can leave room for free electricity.** A new setting on the Home charging dashboard, "Leave room per joined free hour" (0 = off, the default): for each Free Electricity hour you joined in the next 24 hours, cheap charging stops that much below the car's target, and the free hour fills the rest. While it holds back, the plan says so ("leaving 20% for the free electricity at Sun 13:00: charged to 60% until then"). One hour at the Sync EV's 4.6 kW is about 4.6 kWh, roughly 20% of a 24 kWh usable battery. "Always charge when low" still charges.

## [0.23.2] - 2026-10-31

### Changed
- **The bus tracker no longer reports "Reported at an earlier stop than before"**, at any stop: a bus listed at an earlier stop in the same direction is the live predictions shifting, not the bus, so it is not recorded, and ones recorded before are not shown (`?type=reverse_movement` still lists them). Direction changes, turnarounds, early ends and trip starts are reported as before.

### Fixed
- **Tailscale signs in with an ordinary auth key.** The sidecar added `?ephemeral=false` to every key, which only an OAuth client secret (`tskey-client-…`) understands; an auth key (`tskey-auth-…`) then failed with "invalid key: unable to validate API key". It is now added only to an OAuth client secret, and stray spaces or a newline in the key file are ignored.

## [0.23.1] - 2026-10-31

### Fixed
- **A pinned release image no longer holds an update back.** The nightly update pins the release it installs (`WA_IMAGE` in `.env`); moving the files on by hand (`sync.sh --deploy`) then started the old image with the new files, so new features were missing. Now:
  - `deploy.sh` keeps the pin on the same release as the files: when they differ it uses the files' release image (signature checked) and says so, or stops before anything changes if the files are newer than any release, saying what to do;
  - `sync.sh` with a pinned image takes the newest **release**, not the newest main (`--main` for main);
  - `auto-deploy.sh --now` runs the nightly update straight away, even with the switch off (same checks and rollback).

### Added
- **Copy the keys into the vault** from the Keys tab: with a vault set up, one button copies every key saved on the page or in a secret file into it (keeping what is there; never over a change made meanwhile), checks each through the app's own vault login, then forgets the copies saved on the page. It asks for a vault token that can write (the app's own login only reads), uses it once and does not keep it.

## [0.23.0] - 2026-10-31

### Added
- **GRIDSERVE EV chargers** ([docs/ev.md](docs/ev.md)), with a GRIDSERVE open data key (`gridserve_api_key`, Settings > Keys):
  - every site, each charger's live status, its connectors and power, and prices (with VAT), read hourly (`WA_GRIDSERVE_INTERVAL_MIN`, 5 to 60);
  - `GET /v1/ev/sites` (nearest a place, or by name), `/v1/ev/sites/{id}` and `/v1/ev/trips/{trip}` (along a route, in the order you pass them), filtered by connector (`ccs`, `chademo`, `type2`) and to sites with a free charger;
  - chargers are counted as boxes in the car park, not leads: a CHAdeMO lead on a charger busy on CCS is not free;
  - the assistant's `ev_chargers` tool, an "EV chargers" map layer (green free, amber busy, red none working), and `ChargeSite` in the knowledge graph near your places and along your corridors;
  - `python -m app.integrations.gridserve.probe` shows what the API sends and how it is read.
  - **open now**: each site's opening hours give open or closed now and when it opens; a closed site says so and is left out of "free now";
  - **reliability**: each read records how many chargers worked and were out of order (kept 400 days); a site asked about by name says how often one was out of order over the last 30 days (`/v1/ev/sites/{id}?days=`);
  - **your car's connector**: set it on the Vehicles page (migration 0035); the assistant then counts only chargers your car can use, and the API takes `vehicle=`;
  - **Home Assistant**: every site published in map tiles (`sensor.wa_ev_tile_*`) with a summary; the Leaf dashboard's "Chargers near you" lists the nearest for whoever is looking (their phone while away, else home), for the car's connector; a new EV package adds a connector picker and `sensor.wa_nearest_free_charger` for automations, measured from one person or home.

## [0.22.2] - 2026-10-26

### Fixed
- **The Outcomes logbook shows only outcomes.** Its lines were written against the helper that also holds the outcome log's bookkeeping, so every change of that helper showed too, as raw JSON (`{"kind":"cover","from":"16:00",...}`). The lines now go to their own helper, `input_text.wa_outcome_log`, which the logbook shows.

## [0.22.1] - 2026-10-25

### Fixed
- **The car charging plan acts, and its tiles show.** Home Assistant names a template sensor's entity from its name, so "WA car charging plan" is `sensor.wa_car_charging_plan`, not `sensor.wa_ev_plan`, which the package's own automation, the Home charging dashboard's Plan tile and its plan text were watching. Nothing triggered on a change of plan, and the tile said "Entity not found". The same went for the Leaf dashboard's new range tiles (`sensor.wa_car_range_miles`, `sensor.wa_car_full_charge_range`). Everything now uses the ids Home Assistant gives, and a test checks every file for this.

## [0.22.0] - 2026-10-25

### Fixed
- **The knowledge graph's Overview shows all your places.** It took the first 200 links it found, which were nearly all home's and Brighton's hundreds of nearby things. It now takes up to 12 for each place, trip, vehicle and bus tracker: its areas, routes and power supply first, then what is nearest.
- **What's on is read around all your places, not the first five.** The events sync read only home and the next four places by name, and the first 100 events from each source at each, which in London is about a day's worth. It now reads up to 20 places (`WA_EVENTS_SYNC_PLACES`) and up to three pages of 100 from each source (`WA_EVENTS_SYNC_PAGES`), stopping when there is no more.
- **More of the graph is tied to its towns.** Fuel stations near your places or along a corridor, Home Assistant zones, power cuts, UK Power Networks street works and live flood warnings are now linked `IN` their district, county and region, as places, stations, bus stops, events and TfL disruptions already were.
- **The Leaf dashboard shows the same charge level as the car and the Home charging dashboard.** Its gauge and "Nothing to do" line read OVMS's `battery_level` (worked out from the battery's energy against a new battery's capacity), so it disagreed with the dashboard figure the charging plan uses. Both now read the car's own instrument figure (`sensor.<car>_instrument_soc_nissan_leaf`).
- **The Leaf's range tiles agree with that charge level too.** The car charging package adds `sensor.wa_car_range_mi` (the car's range in miles) and `sensor.wa_car_full_range_mi` (today's range scaled up to 100% of the instrument figure), and the Leaf dashboard uses them instead of hand-made templates; so it now needs `wa_ev_plan.yaml` installed.

## [0.21.1] - 2026-10-25

### Fixed
- **Find my setup reports only real problems** (from the first real run):
  - a sensor whose World Assistant id has hyphens (a bus tracker named "lotties-bus-journeys") is not "renamed": Home Assistant writes hyphens as _;
  - World Assistant sensors that kept older names are a problem only when one of your files (installed or pasted in the editor) names them; otherwise one line says how many and that nothing needs doing;
  - a name prefix a dashboard uses to find a set of sensors (`sensor.wa_pollen_tile_`) is not a missing sensor;
  - map-area tiles with no current data (fuel, roads, pollen) are listed as normal, not as unavailable sensors;
  - dashboards pasted into the editor are checked for missing World Assistant sensors too ("Sensors your files need"), so a tile showing "Entity not found" is named;
  - a package sensor that asks World Assistant directly (`sensor.wa_events_home_upcoming`, a REST sensor) is reported as failing, with where to look.
- **Free Electricity and Saving Sessions kept up to date when Octopus is slow**: the sessions query (the part that says which ones you joined) timed out after 30 seconds at busy times, leaving the stored list as it was. It now waits up to 90 seconds and tries once more.

### Added
- **Dashboards that update by themselves.** "Copy to Home Assistant" (Samba) can now put World Assistant's dashboards in Home Assistant's sidebar as YAML dashboards (ticked by default): it adds them to `configuration.yaml`, backed up first, under a marked block it rewrites on later copies. A `lovelace:` section of yours is never edited; the lines to add are shown instead. After one restart every copy updates the dashboards, with nothing to paste. Find my setup says whether this is set up, and which pasted dashboards can then be deleted.
- **Find my setup checks secrets.yaml** for the installed packages: every `wa_*` line they use is there, each URL ends in World Assistant's path for it, and `wa_authorization` is World Assistant's current API token. Values are compared, never kept or shown.

### Removed
- **Carbon intensity** (UK Power Networks): the Energy tab card, `/v1/power/carbon`, the assistant's "carbon" answer, the half-hourly sync job and its table (migration 0033). Home Assistant's `sensor.wa_power_carbon_intensity` and `sensor.wa_power_cleanest_start` are removed from MQTT on the next publish, and the "Grid carbon now" tile is gone from the Home charging dashboard. The unused rota block sensor is cleared the same way.

## [0.21.0] - 2026-10-25

### Added
- **Find my setup** on the Home Assistant page (/ha): with the Samba share saved, World Assistant reads Home Assistant's own records (version, home and time zone, integrations, entity and device registries, zones, people, dashboards, and which World Assistant files are installed) and checks everything the two share:
  - **the names your files need**, found and offered: the inverter, the OCPP car charger, the OVMS car and the Forecast.Solar sensors (a second array's `_2` names too), with "Use what was found" and Save;
  - **World Assistant's sensors** in Home Assistant: how many, any Home Assistant renamed (`..._2` after a clash, which silently breaks a package), and any the installed packages need that are missing;
  - **the MQTT broker** Home Assistant uses against the one World Assistant publishes to;
  - **each World Assistant file**: not installed, current, or different (copy again), shown on each file's row;
  - Home Assistant's version (the packages need 2024.10 or later) and whether its home is World Assistant's home.

  - **zones and places, both ways**: Home Assistant zones that are not World Assistant places can be made places in one click (`POST /v1/ha/zones/import`); World Assistant places that are not zones are offered as a package of zones, `packages/wa_zones.yaml` (download or copy over Samba), so Home Assistant's own zones are never edited;
  - **dashboards pasted into Home Assistant's editor** are compared with the shipped ones too (current, or different: paste again);
  - **live checks**, with Home Assistant's address and a long-lived token (optional; the token is kept in the keys folder and never shown): each named entity is reporting, and World Assistant's sensors are live, not unavailable.

  Nothing in Home Assistant is changed except a file you choose to copy, and no password or key from any integration is kept. Results are kept (`GET /v1/ha/inventory`).
- **Names in your files** (/ha) replaces the single inverter name: inverter, car charger, OVMS car and the four Forecast.Solar sensors, used in every download and Samba copy (`PUT /v1/ha/names`). The inverter name saved earlier carries over.
- **Energy plan: fill the battery in cheap windows** ("WA energy plan: charge mode", the default "Fill (leave room for solar)"). Each charging window now fills the battery as far as the battery health max, less room for the solar expected after it beyond what the house uses then, so cheap energy is stored and sunshine isn't exported. "Just enough" keeps the previous behaviour (only what the house needs until the next cheap window). What the house needs is still the minimum, and still what triggers the suggestion to raise the health max. The dashboard's plan table shows "Needed" beside the plan and any room left for solar.
- **Car charging plan** for Home Assistant (`wa_ev_plan.yaml` on /ha), for an OCPP charger in Home Assistant's OCPP integration and, optionally, the car's charge level (OVMS or any integration). The car charges only while the rate is cheap (World Assistant's live rate band, so it follows Cosy, Go or Agile as they are, plus the energy plan's charging windows), in Free Electricity hours you joined, or, if "always charge when low" is on, below a level you set; it stops at its target (80%). The charger and car entities are settings on the dashboard (empty = a Sync EV charger named "charger" and an OVMS Leaf), read through the plan's own sensors so the dashboard and outcome log follow them. It starts and stops the charger every 5 minutes or as things change, asks for meter readings while it charges, logs every start and stop, and starts as a dry run. The Home charging dashboard has a Car section with Start now / Stop now, and the outcome log says how much went into the car in each window and each day.
- **Energy plan outcomes** in Home Assistant: a logbook line at the end of each charging window (the target, what the battery reached, short by how much and what the window could add at the inverter's charge rate, where it started, kWh into the battery and from the grid), at the start of the next window (the lowest the battery went against the floor, kWh bought at dearer rates, solar), and at midnight (the day's grid import, how much was outside the cheap windows, battery charge and solar). It uses the inverter's own counters, kept as running totals across midnight, and logs whether or not the plan is applying. Shown as "Outcomes" on the Home charging dashboard.

## [0.20.0] - 2026-10-24

### Added
- **The energy plan works with any Octopus tariff.** World Assistant now works out the inverter's six daily slots from your real rates (`/v1/energy/schedule`, Home Assistant `sensor.wa_energy_charge_schedule`): a slot starts at each cheap window, grid charge on, and at its end, up to three windows a day (the cheapest), for Cosy, Go, Flux or Agile alike. Each charging slot says what it must cover until the next cheap window: night, day and evening hours of load, the share of today's and tomorrow's solar in that time (so the afternoon window now counts the sun after 16:00), stopping at a joined Free Electricity hour, and whether a joined Saving Session falls in it. A joined Saving Session inside a charging window is warned about.
  - The Home Assistant package applies it: every 15 minutes and when the schedule changes it sets each charging slot's target and the others to the battery floor, and with the new "WA energy plan: set slot times from the tariff" switched on it also writes the slot start times and grid-charge switches (in an order that keeps them sorted). Off, it only applies when the inverter's slots already match, as before. The logbook gets one entry per new plan, not one per run.
  - **Charge rate**: a window can only add the inverter's grid charge rate times its hours ("WA battery charge rate", read from the inverter's grid charge current, battery maximum charge current, battery voltage and rating, less 5%; "WA battery charge rate from the grid" if they cannot be read). When a window cannot put back what the next stretch needs, the window before it charges higher to make up the difference.
  - Loads are now night 00:00-07:00, day 07:00-16:00 and evening 16:00-24:00; "WA share of the solar forecast to count on" (0.8) replaces the before-13:00 share. The Home charging dashboard shows all six slots, the tariff's cheap windows, the charge rate and any warning.
- **Battery floor in the energy plan** ("WA battery floor", 20% by default, was a 15% reserve). Every charge target is the floor plus what the house needs, and at 21:00 and 12:30 the non-charging slots (1, 3 and 5) are set to the floor, since their target is how low the inverter lets the battery discharge (it was 10%). A slot borrowed by a Free Electricity hour is left alone. The Home charging dashboard shows the floor and what slots 1, 3 and 5 are set to.

### Fixed
- Home charging dashboard: the inverter's slot targets show as whole percentages (80%, not 80.0%).

## [0.19.1] - 2026-10-24

### Added
- **Home Assistant energy plan: Free Electricity.** One minute before a Free Electricity hour you have joined, the slot it falls in charges from the grid to "WA target during free electricity" (100%), so the house runs from the grid and the battery fills for free; the slot's own target and grid-charge switch are put back when the hour ends (back-to-back hours handled, and after a restart). The 04:00 target only covers the morning up to a joined free hour tomorrow. Hours you have not joined are ignored; dry run and slot check apply as before. Every plan decision is now logged against "WA energy plan: apply to inverter".
- **The energy plan package and the Home charging dashboard are on the Home Assistant page (/ha)**, to download or copy over Samba with the others (they were in `docs/ha/`). The package keeps its name, `wa_energy_plan.yaml`, so a copy replaces the one you have.
- **Your inverter's entity name on the Home Assistant page (/ha).** The energy plan and Home charging files are written for `office_inverter`; save your own name (or paste an entity id such as `sensor.my_inverter_battery_soc`) and every download and Samba copy uses it. Left unset, the files are as shipped.
- **Battery health max** ("WA battery health max charge", 80% by default) in the energy plan: no slot is charged above it. Each window's wanted level is kept (`sensor.wa_wanted_charge_*`, and `wanted` on each target); when the house would need more before the next cheap window, the plan stops at the max and suggests raising it (a notification after the 21:00 and 12:30 runs, a warning on the dashboard, the logbook). Free hours fill to it too.
- **Home charging dashboard** for Home Assistant (built-in cards): power flows, prices, free hours and Saving Sessions, Forecast.Solar, the charge targets against the inverter's settings, the plan's decisions and its tuning.

### Fixed
- **UK Power Networks, read as the portal really sends it** (from the first live probe):
  - Power cuts: the restoration time came out as 1970 (the `restored` customer count was read as a date); it now comes from `etr`, and when power actually came back from `date_of_restoration`. Planned/unplanned is read from `planned` (TRUE/FALSE), the id from `fault_id`, homes affected from `confirmed_off` + `restored`.
  - The feed also lists cuts that are already over (status Complete). Only cuts still in progress count as current; finished ones go straight to the history with their real end time.
  - Cuts name postcode **sectors** ("KT3 4"), not full postcodes, so none matched a place. A place now matches on its sector (when the cut lists no full postcodes), its full postcode, or distance.
  - Street works: the street and town come from `location` ("STREET, TOWN"), not from a road category number, with the real description, category, traffic management and dates. Works under way stay listed even after their planned end.
  - Grid supply point, primary and local substation names and codes come from the right fields; carbon intensity is matched to your grid supply point by its code or name ("BEDDINGTON (SPN)" and "BEDDINGTON").
  - The rota block is no longer looked up: UK Power Networks publishes the rota as a document, with no map areas.
- **Free Electricity: your joined hour comes first.** Weekend Happy Hours are announced hour by hour and you join the ones you want. Home Assistant's "Free electricity now" is on only during an hour you joined, "Next free electricity starts" is your next joined hour (with `joined`, `type` and `end`), and the Energy tab and assistant name the type ("Weekend Happy Hour").
- Removed the "official" Octopus Free Electricity query and `WA_OCTOPUS_MPAN`: that query does not exist on Octopus's API (it errored); the sessions feed already has everything.
- TfL stations: the fare zone is read again.

## [0.19.0] - 2026-10-24

### Added
- **UK Power Networks** (module `ukpn`, London, the South East and the East of England; `ukpn_api_key` optional, `WA_UKPN_POLL_ENABLED`, on by default but reads nothing unless a saved place is on their network). From their open data portal (CC BY 4.0):
  - **Power cuts**, planned and unplanned, read hourly, and every 15 minutes while a cut is at home (`WA_UKPN_FAULT_INTERVAL_MIN`, `WA_UKPN_FAULT_ALERT_INTERVAL_MIN`). **Every cut is kept for good** (`ukpn_fault_history`): first and last seen, when it ended, the most homes affected, the restoration time first and last promised, and which of your places it was at. `/v1/power/history`, a past-year line on the Energy card, a Home Assistant sensor and the assistant ("how many power cuts have we had this year?").
  - Current power cuts: at a place (by its postcode, or within 1 km) and nearby, with customers affected and the estimated restoration time.
  - **Their street and road works**, under way (every 2 hours) and proposed (daily). They join TfL and National Highways on **Trip conditions** (a road closure counts as serious, signals or a lane closure as moderate), and are kept with each record as published.
  - **What supplies each place**: whether it is on their network or an independent operator's, its grid supply point, primary and local substation, and its **rota load disconnection block**.
  - **Energy tab: a Power cuts card**: power at home (red when there is a cut, with the time power should be back), cuts within 5 km with homes affected and postcodes, your rota block, and the substations home is fed from.
  - **Local carbon intensity** half-hourly at the grid supply point feeding home: now, and the cleanest block ahead, as a card on the **Energy tab**.
  - API `/v1/power/cuts`, `/works`, `/supply`, `/carbon`; assistant tool `power`; Home Assistant **Power** device (power cut at home, cuts and works nearby, rota block, carbon intensity, cleanest hours); graph `PowerCut`, `StreetWork` and `Substation` nodes, with `FEEDS` from grid supply point to primary to local substation to your place, and works `AFFECTS` the corridors they lie on.
  - Datasets are found by their published title, and fields by name, so the portal can rename things; `python -m app.integrations.ukpn.probe` shows exactly what it finds. Migration 0031.
- **TfL stations: layout, facilities and closures** (module `tflstations`, London; on by default, `WA_TFL_STATIONS_POLL_ENABLED`). Every Underground, Overground, DLR, Elizabeth line and tram station with its lines, fare zone, entrances, platforms (and which way they go), facilities (lifts, toilets, car park, wifi) and step-free access, loaded nightly from TfL's StopPoint API; and what is closed now (lifts out of service, escalators, entrances), every 10 minutes. Stations in one building (a TfL "hub", such as Wimbledon's District line, tram and rail) share their closures. Migration 0030.
- **Lift alerts on the Trains tab**: each board shows lifts and step-free routes out of service at its station (and the others in the same building), with a summary at the top. Boards at National Rail-only stations are named as not covered by TfL's data, rather than shown as "all working".
- **API**: `GET /v1/stations?q=` (search), `/v1/stations/near` (around a saved place), `/v1/stations/{id}` (in full), `/v1/stations/alerts` (closures; `lifts_only`, and which of the stations asked about TfL covers).
- **Assistant (MCP) tool `station`**: a station's lines, zone, entrances, platforms, facilities and closures, or the stations near a place and what is closed there.
- **Graph**: `RailStation`, `Line`, `Entrance` and `StationClosure` nodes, with `SERVES`, `HAS`, `AT` and `INTERCHANGE` links, `NEAR` your places and `IN` their areas, searchable by name; ready-made questions for stations near your places and closures at them.
- **Bus disruptions module (BODS, optional, off by default)**: every 10 minutes, the bus, tram and ferry disruptions local authorities publish to BODS (SIRI-SX) that are current and within 25 km of a saved place, at `GET /v1/bus-disruptions`. Only some authorities publish (Greater Manchester, West of England, South and West Yorkshire, Merseyside, Cornwall, Devon, Hampshire and a few more; not London or the Midlands), so it is suggested on the Modules page only there and needs `WA_BUS_DISRUPTIONS_POLL_ENABLED=true`. Open-ended ones older than 90 days are dropped as left over. Migration 0032. [docs/bus-disruptions.md](docs/bus-disruptions.md).

- **Octopus Free Electricity sessions are back**, from Octopus's official query (per account and import meter, found from the account or `WA_OCTOPUS_MPAN`), read with the Saving Sessions every 30 minutes: on the Energy tab's Octopus sessions card, Home Assistant "Free electricity now" and "Next free electricity starts", and the assistant's electricity answer. Power Up events in the Saving Sessions feed (which say whether you joined, and were stored but never shown) are Free Electricity too; a session in both places is shown once, joined if either says so. The energy probe shows them, and lists only the past week's and upcoming Saving Sessions.

### Changed
- **Graph page: "Customise the view" is a panel beside the graph**, on the left, with the details on the right; **Hide** gives the graph the room (remembered, **Customise** brings it back). The Graph page now uses the window's full width. On a phone the panel sits below the graph.

## [0.18.1] - 2026-10-23

### Added
- **TfWM route probe**: `python -m app.integrations.tfwm.routes_probe 907 [lat lon]` finds which of TfWM's internal route ids is a bus line, since the portal has no route list. It tries TfWM's GTFS timetable, BODS's West Midlands GTFS (built by the same company) and matching the line's stops against the stops TfWM's live trips call at, and reports each. Nothing is stored.
- **Energy plan (Home Assistant) checks the inverter's slots before changing anything.** A new sensor, "WA inverter slot check", compares the six slot start times (00:00 04:00 07:00 13:00 16:00 22:00) and the grid-charge switches of slots 2, 4 and 6 with what the plan is written for. If any differ, the plan writes what changed to the logbook and does not apply, even when switched on. An inverter integration that does not expose slot times is not blocked; the logbook says they were not checked. When the plan is switched on but the inverter's remote control (`switch.office_inverter_allow_remote_control`) is off or missing, the logbook now says that is why nothing was applied.

## [0.18.0] - 2026-10-23

### Added
- **Vehicles tab** (`/vehicles`), moved out of Places: each vehicle runs on **Petrol, Diesel, LPG or Electric**, with its grade (unleaded E10 or super E5; diesel B7, premium, B10 or HVO), and can be edited in place.
- **The Fuel tab offers only your vehicles' fuels**, each named with the vehicles that use it; tick **All fuels** for the rest (remembered). With no vehicles saved, every fuel is offered.
- **LPG**: Fuel Finder publishes no LPG prices, so an LPG vehicle takes your own price per litre and its trip cost uses it. Migration 0029 (`vehicle.fuel_pence_per_litre`).
- **Electric trip costs use the Energy tab's cheapest rate** (the lowest in the next 48 hours, else the past week; a negative Agile price counts as free) when no home rate is given. `GET /v1/vehicles/home-rate` shows it; a trip cost says which rate it used.

### Changed
- `/v1/vehicles` rows gain `type` (petrol, diesel, lpg, electric); `kind` accepts those four as well as the earlier `fuel` and `ev`.

## [0.17.4] - 2026-10-23

### Fixed
- **Places > Vehicles: a second car could not be added.** The boxes had only grey hints, which vanish once a box has a value (Battery health starts at 100), so a battery size typed into the wrong box left Battery size empty; the save was refused and the reason shown at the top of the page, out of sight. Every box now has a label, the browser points at an empty required box, a refusal is shown under the form and names the box, the fields shown follow the chosen type after a save, and saving a name that already exists asks before replacing it.

## [0.17.3] - 2026-10-23

### Added
- **BODS disruptions probe**: `python -m app.integrations.bods.disruptions_probe [lat lon] [km]` reads the bus, tram and ferry disruptions local authorities publish to BODS (SIRI-SX, same `bods_api_key`), lists who publishes, and shows the ones within 25 km of home (by the stops and places they name). Nothing is stored yet: the probe shows whether coverage is worth a module.

### Fixed
- **`WA_TFWM_BASE_URL`, `WA_EXTRA_MODULES`, `WA_HA_PUBLISH` and `WA_HA_INTERVAL_MIN` set in `.env` now take effect.** Compose did not pass them into the containers. A test now checks that every setting in `.env.example` is passed.
- **TfWM connection errors say what went wrong.** `https://api.tfwm.org.uk` presents ITO World's `*.itoworld.com` certificate, so HTTPS fails; the error now says so and how to use plain HTTP instead (`WA_TFWM_BASE_URL=http://api.tfwm.org.uk`, which sends the key unencrypted).

## [0.17.2] - 2026-10-23

### Fixed
- **BODS timetables from big operators.** National Express West Midlands (and others) publish every route in one archive, larger than the 80 MB that was allowed, so line 907 found no timetable. There is now no size limit (whoever switches buses on wants the whole timetable): the download goes to a temporary file, the archive is read one file at a time and only the files naming the line are kept. Every timetable dataset the operator publishes is tried, not just the first 12. The per-file note says how many files named the line and how many had it.

## [0.17.1] - 2026-10-23

### Fixed
- **`scripts/deploy.sh` creates any missing secret files before starting.** Upgrading to 0.17.0 failed with "bind source path does not exist: …/tfwm_app_id.txt" until `scripts/init-secrets.sh` was run by hand. Existing files are never changed.

## [0.17.0] - 2026-10-23

### Added
- **Modules.** World Assistant is now a small core plus modules, each one a single declaration (its keys, routes, scheduled jobs, assistant tools, optional containers and the region it covers). The routes, the worker's jobs and schedules, the assistant's tools and the Setup list are all built from those declarations, with nothing changed for you: an upgrade leaves everything on. Design: [ADR 0009](docs/adr/0009-modular-core.md); guide: [docs/modules.md](docs/modules.md).
- **Modules page (`/modules`, linked from Settings)**: switch modules on or off with no restart, start from the essentials only, see what each needs, test a TfL, BODS or TfWM key, and see which regional modules cover your home place. A switched-off module's pages and API answer 404, its jobs do nothing and its assistant tools disappear; its data is kept. API: `/v1/modules`.
- **Modules from outside the image** can be added (a Python entry point, or `WA_EXTRA_MODULES`). They can't replace a built-in and can always be switched off. Installing them is not automated.
- **`scripts/setup.sh` asks where to keep your keys**: files (default), the bundled OpenBao, a Vault or OpenBao you already run, or your own key manager through a command. It also asks for the TfWM keys.
- **Transport for West Midlands (probe only)**: a reader for TfWM's GTFS-Realtime trip updates (no new dependency), the `tfwm_app_id` and `tfwm_app_key` secrets, a Setup entry, and `python -m app.integrations.tfwm.probe [stop]`, which shows the feed's stop ids and the next predicted times at a stop. Over HTTPS only unless `WA_TFWM_BASE_URL` says otherwise (the portal documents plain HTTP, which would send the key in the open). Not used by the bus tracker yet: the probe comes first.

### Changed
- When BODS has no timetable for a line, the message now says why for each file it tried: could not download, would not parse, had no such line, or had it but for stops away from the buses.

## [0.16.1] - 2026-10-23

### Fixed
- **BODS no longer picks the wrong route.** With no timetable files for an operator (TfL's bus companies publish none), it used to search the line number across Britain and take the first match, which was a different route 213. It now uses only the operator's own files, says plainly when there are none, and rejects a timetable whose stops are not near the buses it is following. London lines keep using TfL.
- **`boundaryline.sync --list` and `usrn.sync --list` crashed without `--file`.** They now download the file to look inside it.

## [0.16.0] - 2026-10-23

### Added
- **Bus tracker for any route in Britain.** Type any route number on the Bus page. London lines still use TfL (stops, timetable, live predictions). Any other line uses the Bus Open Data Service: the operator's timetable file gives the stops and weekday times, and each bus's GPS position, placed along the route, gives the countdown (an estimate: distance at a typical bus speed, no traffic). Needs the `bods_api_key`. Tracker names default to the route number, so a second route no longer replaces the first. `GET /v1/bus/lines/{line}/stops` reports `_source` and `_operator`; a tracker config gains `source` and `operator`. A probe shows what BODS sends for a line: `python -m app.integrations.bus.bods_probe 213` ([docs/bus.md](docs/bus.md)). Not yet run against the live service.
- **Council and region boundaries (OS Boundary-Line)**: regions, counties and districts or boroughs, loaded on first start, simplified so they stay small, and reloaded twice a year. `WA_BOUNDARY_KINDS` adds wards, parishes and constituencies. Shown on the Setup list ([docs/boundaries.md](docs/boundaries.md)). Migration 0027.
- **Street numbers (OS Open USRN)**: every street's USRN and line, the number roadworks are reported against. A million and more streets, so off unless `WA_USRN_POLL_ENABLED=true`.
- Both read an OS GeoPackage with no new dependency, and `--list` shows what a download holds. Not yet run against the live OS downloads.
- **Knowledge graph: areas, road disruptions and what's on**: `Area` nodes (the regions, counties and districts your places, stops, events and disruptions sit in, with `IN` links up the hierarchy; only areas something is in), `Disruption` nodes (live TfL road works and incidents, `AFFECTS` the corridors they lie along, `NEAR` places) and `LocalEvent` nodes (Skiddle and Ticketmaster, `NEAR` and `IN`). New ready-made questions for each.
- **What's on is now stored** (`local_event`, migration 0028): every six hours the next two weeks around your saved places are copied from Skiddle and Ticketmaster (`WA_EVENTS_SYNC_*`), so the graph can relate them. Does nothing without a key.
- **Graph page > Customise the view**: choose which kinds of thing and which links are shown, pick each kind's colour, size nodes by how connected they are, show names always, when zoomed in or never, hide link names, and set node size and spread. Remembered in the browser; Reset puts it back.

### Changed
- **Bus page, today's buses**: one row for every scheduled bus, split into the start stop (scheduled, actual), the target stop (scheduled, late or early) and **Arrived today?** (arrived at a time, did not arrive, or not yet). The target stop's scheduled time comes from its TfL timetable, matched to each departure in order. `GET /v1/bus/trackers/{id}/target` gains `journeys`, `board_label` and `alight_label`.

## [0.15.0] - 2026-10-22

### Added
- **Settings > MQTT**: the broker World Assistant publishes to, with server, port, user, password and an **Encrypted (TLS)** switch (the port follows it between 1883 and 8883), **Test connection** with failures explained in words, Save (wins over `.env`, used from the next publish, no restart) and **Use .env**. The Setup list and the Home Assistant page show the broker in use.
- **Copy straight into Home Assistant** on the `/ha` page, over SMB (the Samba share add-on): the ticked packages to `packages/`, the dashboards to `world_assistant/dashboards/`, and optionally the missing `secrets.yaml` lines (backed up first, existing lines never changed, differing ones reported). Unchanged files are skipped. A `configuration.yaml` snippet turns the copied dashboards into YAML dashboards that update with each copy. Tested against a real Samba server in CI. Adds `smbprotocol` (with `cryptography`) to the locked dependencies.

- **`scripts/mqtt-ca.sh`**: your own certificate authority for MQTT over TLS (no domain or DNS provider needed): a 10-year CA kept in the secrets folder and a 5-year broker certificate for every name and IP you give, written where Mosquitto reads it (`--out`, `--restart` to restart it); re-running renews the broker certificate with the same CA, so clients need no change. World Assistant trusts that CA by itself (alongside the public roots), and Settings > MQTT offers `ca.pem` to download for the OVMS module and Home Assistant.

### Fixed
- The pollen grid could stop refreshing: points the pollen service cannot answer were "never fetched", so tried first on every run, and four failures in a row ended the run before any other point. Now a failing point waits (2 days, doubling to 30), only failures of points that have worked before end a run early, and the job reports which points failed.
- The Pollen dashboard's forecast-point map labels each point with its allergy risk (0 to 10) instead of its initials ("PP5"), and shows every point instead of grouping them into "+4" bubbles. Copy the new `pollen.yaml` (the Home Assistant page marks it as changed). The pollen map's legend now says what grey means (no forecast nearby).

## [0.14.0] - 2026-10-22

### Added
- **The web pages are an app.** Installable on a phone (Add to Home Screen) with its own icon, a bottom tab bar (Buses, Trains, Map, Fuel, More) and a More sheet on phones, a top bar with every page on wider screens, safe-area support, and a service worker that keeps the pages available offline over HTTPS (it never caches the API). `/` opens the map, or Settings before home is set.
- **Settings** replaces Status (`/status` redirects): a **setup wizard** (home, keys, Home Assistant), the Setup list, a **Keys** tab where data-source keys can be pasted and saved from the browser (kept in `WA_DATA_DIR/keys`, used at once, never shown again), Backups and updates, and System (version, worker heartbeat, raw status).
- **Graph page** (`/graph`): the Neo4j knowledge graph as an interactive node and edge view (drag, pinch, zoom, tap for details, double-tap to expand), search, ready-made questions, and read-only Cypher (`POST /v1/graph/query`; writes are refused and the session is read-only). The Setup list shows whether the graph is on.
- **Tailscale** (`docker-compose.tailscale.yml`): World Assistant on your tailnet as its own device with HTTPS (`https://world-assistant.<tailnet>.ts.net`). In a browser there the pages need no token; Siri Shortcuts, MCP and the API still do ([docs/tailscale.md](docs/tailscale.md)).
- **MQTT over TLS**: `WA_MQTT_TLS` (and `WA_MQTT_TLS_CA` for a private CA) for World Assistant's own connection, a TLS listener on 8883 in the bundled broker once certificates are in place, and a guide from the car's OVMS module through a forwarded port to Home Assistant ([docs/mqtt-tls.md](docs/mqtt-tls.md)).
- `setup.sh` also asks about the knowledge graph and Tailscale. CI now runs Neo4j and checks every ready-made question, and checks that a key saved from Settings is used and that another site cannot save one.

### Changed
- `deploy.sh` and `setup.sh` create `WA_DATA_DIR/keys` for the app; `docker-compose.yml` mounts it at `/keys`.
- The Home Assistant page has Copy beside Download for the packages too (to paste into a new file in Studio Code Server or the File editor), and every Copy button now works over plain `http://` on the home network, where browsers withhold the clipboard API.

## [0.13.0] - 2026-10-22

### Added
- **No token on the home network.** The web pages and API let in requests that come straight from a private, loopback or Tailscale address, for a home-network host name, and (for changes) from this server's own pages; the token box disappears. Anything through a reverse proxy, another site's page, or a request from outside still needs the token. `WA_LOCAL_NO_TOKEN=false` turns it off; `WA_LOCAL_HOSTS` adds host names ([docs/security.md](docs/security.md#access)).
- **`scripts/setup.sh`**: first-time setup as questions (folders, Home Assistant broker, routing, each key with what it unlocks and where to get it, typed without echo), then it starts the stack. Safe to re-run; Enter keeps each answer.
- **Setup checklist** on `/status` (`GET /v1/setup`): every source, Home Assistant, routing and your home place, shown as working, set up and waiting, failing (with the error) or not set up (with what it would unlock and where to get a key).
- **Home Assistant page** (`/ha`): the broker to use, the packages to copy (with download buttons), the exact `secrets.yaml` lines for this server (token included on request), and each dashboard to copy into the raw editor, all from the running version. It marks files changed since the version you last copied (`homeassistant/manifest.json`, checked by a test).
- **Bundled MQTT broker**, optional: `docker-compose.mqtt.yml` runs Mosquitto with a generated password and anonymous access off, for a Home Assistant that has no broker yet.

### Changed
- Home Assistant is optional: the stack no longer insists on `WA_MQTT_HOST`. Empty means nothing is published, and the Setup list says so.
- On a new install, fuel stations, bus stops and postcodes load when the worker starts, not at the nightly run.
- `.env.example` keeps data and keys in this folder by default (`./data`, `./secrets`, both ignored by git and Docker builds), with the Unraid paths as a comment. Existing `.env` files are untouched, and the compose defaults are unchanged.
- The smoke check sends its "no token is refused" requests as if from outside; `init-secrets.sh` lists every key with what it is for.
- TfL road disruptions keep the area TfL says they affect (its `geometry`, a MultiPolygon) when there are no street lines, instead of a single point, so trip conditions and `GET /v1/roads/tfl/at` now find long works anywhere along their length. Run the TfL sync (or wait 15 minutes) after updating. The probe reports how many are stored as lines, areas and points ([docs/tfl-roads.md](docs/tfl-roads.md)).

## [0.12.1] - 2026-10-22

### Changed
- Trip conditions ignore TfL disruptions it rates "No impact" (unless the road is closed). The TfL probe also shows the shapes of `roadDisruptionLines` and `roadDisruptionImpactAreas`, which the parser does not use yet.

### Added
- A tracker for the way back. In bus setup, **Also track the way back** (default 15:00 to 17:30) creates a second tracker, `<name>-return`, from the other side of the stop you got off at to the other side of the stop you got on at, with its own times and record. The worker now also polls 14:00 to 18:59.
- Live bus positions for the tracker (Bus Open Data Service, needs the `bods_api_key`): GPS position, bearing and destination of the buses being followed, kept 30 days (`GET /v1/bus/trackers/{id}/positions`) and added to events about them. Collected only inside each tracker's own journey window, only for buses TfL shows heading for its stops. A "reported at an earlier stop" event whose bus is still heading the same way is marked as the predictions shifting. `WA_BUS_LIVE_ENABLED=false` turns it off. Migration 0026 ([docs/bus.md](docs/bus.md)).

## [0.12.0] - 2026-10-22

### Added
- Trip conditions: what is on the way. `GET /v1/trips/{id}/conditions` (and `GET /v1/conditions` for every routed trip) combines National Highways events on the trip's corridor, TfL road disruptions near the route and Environment Agency flood warnings crossing it, as **now** (clear, minor, disrupted, severe, with the items and a sentence to read aloud) and **planned** (works starting later, `days` ahead), with a `when` option for a later departure. Shown on the Places page, as two Home Assistant sensors per routed trip (status; planned works count) under a new Trips device, and as an assistant tool, `road_conditions` ([docs/trip-conditions.md](docs/trip-conditions.md)).
- London road disruptions from TfL (works, closures, collisions, incidents), every 15 minutes, kept with where they are: `GET /v1/roads/tfl` lists them and `GET /v1/roads/tfl/at` finds those near a place or point. A probe (`python -m app.integrations.tflroads.probe`) shows the real response. `WA_TFLROADS_POLL_ENABLED` turns it off. Migration 0025 ([docs/tfl-roads.md](docs/tfl-roads.md)).

### Changed
- Bus tracker events say where and which way. "Ended early", "Turned round", "Changed direction" and "Started its route" now name the stop and where that bus was heading ("towards Kingston" or "towards Sutton"); the Home Assistant "ended early" sensor includes it too. "Went backwards along the route" is renamed "Reported at an earlier stop than before", with the two stops, because it is usually the live predictions shifting rather than the bus going backwards. Events recorded before this update keep their old, shorter text.
- On the Home Assistant Events dashboard, each event name links to its page (details and tickets) when it has one, for events near home and near the extra places. Replace `events.yaml` in your dashboards; the extra places also need the new worker, which now publishes each event's link.

### Fixed
- The Fuel and Trains and buses dashboards no longer show "Entity not found" when the optional fuel or bus package is not installed: the dropdown and bus-time controls appear only once their package exists, with a one-line note until then.
- Bus tracker setup: a stop served in both directions now appears twice in the boarding list as "Stop (towards X)" and "Stop (towards Y)". Before, both read the same, so you could not tell which direction you were choosing and the destinations only ran one way.

## [0.11.1] - 2026-10-22

### Added
- An `electricity` tool for the assistant (`/v1/ask/electricity`, Siri, MCP): the price now and next, the next cheap and peak times, the cheapest block of hours and Saving Sessions, as a spoken sentence.

### Changed
- The Home Assistant sensors "Next cheap window starts/ends" and "Next peak window starts" are renamed "Cheap window starts/ends (current or next)" and "Peak window starts (current or next)", because they show the window you are in when you are in one. Entity ids are unchanged.

### Added
- `docs/ha/wa_energy_plan.yaml`: a Home Assistant package that sets the charge target of the three Cosy charging slots on a Deye/Sunsynk inverter from expected use and the solar forecast. Dry run until switched on. It also reads the Saving Session sensors: a joined evening session raises the afternoon charge target, a low battery during a joined session sends a notification, and a joined session outside 16:00-22:00 is flagged ([docs/energy.md](docs/energy.md)).

### Removed
- The Free Electricity sessions list: its community-run source stopped updating in October 2025 and Octopus now announces these on a calendar. Its sensors, setting (`WA_ENERGY_FREE_SESSIONS_ENABLED`) and probe section are gone; stored rows are cleared on the next sync.

## [0.11.0] - 2026-10-22

### Added
- **Energy page** at `/energy`: the rate and band now, a 48-hour chart coloured cheap / standard / peak, the next cheap and peak windows, the cheapest block of 1 to 6 hours, and Octopus sessions.
- Octopus **Saving Sessions** (announced events, and whether you joined) and **Free Electricity** sessions (from a community-run list; switch `WA_ENERGY_FREE_SESSIONS_ENABLED`). `GET /v1/energy/sessions`, and new Home Assistant sensors for each session being on now and the next one. World Assistant never joins a session. Migration 0024.
- `python -m app.energy.probe` prints what Octopus really returns for your account (account number and tokens blanked), to check the session parsers against the real service ([docs/energy.md](docs/energy.md)).

## [0.10.0] - 2026-10-22

### Added
- Energy supply module (phase 1): Octopus unit rates for your tariff (fixed, Cosy, Go, Agile) every 30 minutes, banded cheap / standard / peak from the rates themselves. `GET /v1/energy/now`, `/rates` and `/windows`, and an **Energy** device in Home Assistant with the current rate and band, a cheap-now flag, the next change, the next cheap and peak windows and the cheapest block, for Home Assistant to act on; World Assistant never controls the inverter. New secret `octopus_api_key`, settings `WA_OCTOPUS_ACCOUNT` / `WA_OCTOPUS_TARIFF`, switch `WA_ENERGY_POLL_ENABLED`. Migration 0023 ([docs/energy.md](docs/energy.md)).

## [0.9.0] - 2026-10-22

### Added
- Live buses anywhere in Great Britain from the Bus Open Data Service: `GET /v1/live-buses` and a `buses` map layer show where every bus that reports a position is right now, near a place. Needs a free BODS key in the new `bods_api_key` secret; without one the map says so and the rest is unaffected. Nothing is stored; positions are cached for 10 seconds ([docs/live-buses.md](docs/live-buses.md)).
- Every UK postcode with a position, held locally from Ordnance Survey's Code-Point Open (about 1.7 million, Open Government Licence). Adding a place by postcode now looks it up in your own database first and falls back to postcodes.io only for one the file lacks, so day-to-day use no longer sends your postcodes anywhere. `GET /v1/postcodes/{postcode}` and `/v1/postcodes/near` (the nearest postcodes to a point, for a dropped pin). A daily job downloads the file when the table is empty or a month old; `WA_CODEPOINT_POLL_ENABLED` turns it off. Migration 0022 ([docs/postcodes.md](docs/postcodes.md)).
- Flood warnings from the Environment Agency (England; no key needed), every 15 minutes: `GET /v1/floods` lists them, `GET /v1/floods/at` says which cover a place or point, and the map draws each warned area as a coloured shape. Boundaries are fetched once and kept. In the knowledge graph a warning `COVERS` the places inside it and `CROSSES` the corridors it runs over, and `/v1/graph/disruption` reports both ([docs/floods.md](docs/floods.md)). `WA_FLOOD_POLL_ENABLED` turns it off. Migration 0021.
- Where every bus stop, station and ferry terminal in Great Britain is, from NaPTAN, the national register (about 400,000 records, Open Government Licence). The bus tracker had stop ids and names but no positions, which is why stops could not be drawn or measured from. A job checks daily and reloads the register into `naptan_stop` when it is empty or a week old (migration 0020); `GET /v1/stops/near` finds stops around a point and `GET /v1/stops/{atco}` looks one up. The map gains a `stops` layer, and the knowledge graph gains `BusStop` nodes for the stops a tracker watches, joined to the tracker (`CALLS_AT`) and to any place they are near ([docs/naptan.md](docs/naptan.md)). `WA_NAPTAN_POLL_ENABLED` turns the job off.

## [0.8.0] - 2026-10-22

### Removed
- The PostGIS image installs `postgis_tiger_geocoder`, a United States census address geocoder, which puts `tiger` on the search path along with its own `place` table — ours won only because `public` comes first. Nothing here geocodes anything, so migration 0019 drops it: 34 empty tables and a trap gone.

### Changed
- PostGIS, installed since the first migration but never used, now does the distance work. Every table with coordinates gains a point column Postgres keeps in step with lat and lon by itself, and a spatial index over it (migration 0018), so "within 10 km, nearest first" is an indexed query instead of reading the table and filtering in Python. Fuel searches, the map layers and the graph's proximity all use it, and distances are now measured on the spheroid, so they move by a few hundred metres ([ADR 0007](docs/adr/0007-postgis.md)). CI tests against the same PostGIS image production runs.

### Added
- An optional knowledge graph (Neo4j) holding how the data joins up: trips to the places and corridors they use, closures to the corridors they sit on, stations near a place or along a corridor ([docs/graph.md](docs/graph.md), [ADR 0006](docs/adr/0006-knowledge-graph.md)). `GET /v1/graph/neighbours` and `GET /v1/graph/disruption` follow those connections; `docker-compose.graph.yml` and `WA_GRAPH_ENABLED` turn it on. It owns no data — the `graph_build` job rebuilds it from Postgres twice an hour, so it is safe to drop and is left out of the backup.
- A map of everything with coordinates, a layer at a time: saved places, Home Assistant locations, road corridors, open road events, motorway signs, fuel stations priced from cheapest to dearest, and the pollen lattice. The `/map` page draws them over street tiles, behind `GET /v1/map/layers` and `GET /v1/map/geojson` ([docs/map.md](docs/map.md)). Leaflet is served from the app itself, so no page loads a third-party script; tiles are the only outside fetch and `WA_MAP_TILE_URL` points them wherever you like.
- A Home Assistant dashboard for the Leaf (`homeassistant/dashboards/leaf.yaml`, [docs/leaf.md](docs/leaf.md)): what you need before driving on the first view, diagnostics on the second. A "Before you go" card stays silent unless the car is plugged in but not charging, low, unlocked, open, short of 12V, alerting on cells, or off its tyre pressures. Fed by OVMS; it needs nothing from World Assistant.

### Fixed
- The coloured trail on the Leaf map (24 hours of positions) looked like something marked on the road, so the dashboard and [docs/leaf.md](docs/leaf.md) now say what it is and how to turn it off.
- Dashboard cards showed a red "Configuration error" where a note sat in the card's footer: Home Assistant accepts only `buttons` and `graph` there. The notes on the Leaf and Trains and buses dashboards are now cards of their own, and a test rejects any other footer type.
- A pollen test pinned a forecast to a fixed date, so it passed on the day it was written and failed from the next day on. It now uses the day the app is living in.

## [0.7.6] - 2026-10-21

### Added
- Bus tracker records where along the route each run first appears in the TfL feed (anomaly type `first_seen`: stop, position, seconds ahead). It is bookkeeping, left out of `/anomalies` unless asked for with `?type=first_seen`.

### Fixed
- Bus tracker: each bus now claims the nearest scheduled departure that no earlier bus has claimed, so two bunched buses no longer count as one and leave a neighbouring departure marked as missed. Buses are also matched to departures in order (they do not overtake, so a late bus cannot take a slot ahead of the bus in front). Re-running the backfill corrects the slot of buses already on record.

## [0.7.5] - 2026-10-21

### Changed
- The Unraid icons' cable is now a green USB data cable with a USB-A plug (it looked like a power lead).

### Added
- Add routes and places to watch for events from Home Assistant: a Manage dashboard with four helpers and four scripts (`world_assistant_manage.yaml`, `manage.yaml`), backed by `POST /v1/ha/routes` (two positions, saved as places and a trip each way, routed locally and capped by `WA_HA_ROUTES_MAX`, default 12) and `POST /v1/ha/routes/delete`. A route's corridor becomes a roads sensor. Home Assistant's places and trips are marked (`place.origin`, `trip.origin`, migration 0017; ids start `ha-`) and never touch the ones made on the web pages. New secrets `wa_routes_url` and `wa_routes_delete_url`.
- Bus tracker: the deadline, earliest departure and the time to stop showing the chance are settings you can change without resetting anything: `POST /v1/bus/settings`, the Bus page, or three time helpers on the Trains and buses dashboard (new `homeassistant/packages/world_assistant_bus.yaml`, secret `wa_bus_settings_url`).
- Bus tracker: a daily log of buses that end a trip early while watched (`/v1/bus/trackers/{id}/terminations`, an `ended_early` sensor and a section of the Bus tracker card): where each was last seen, when, whether it turned back or stopped reporting, and where it next appeared.
- Bus tracker: the chance the next bus gets to the target by the deadline (from how often that departure made it over the last 30 days; weekday mornings only, hidden after `show_until`, default 08:00), a success/failure log of every scheduled bus (`/v1/bus/trackers/{id}/log`), and `chance` and `record` sensors in Home Assistant. Reaching the stop on either side of the road now counts (`either_side`, on by default), and the Bus tracker card on the Trains and buses dashboard shows the next bus at your stop, the chance, the last bus and the recent record.
- A fuel dropdown on the Fuel dashboard (Petrol or Diesel) in place of the two fixed cards: one price card follows it. Needs the new `homeassistant/packages/world_assistant_fuel.yaml`.
- Icons in Unraid's Docker tab: a simple green earth with a USB cable hanging off it, and a coloured band naming each supporting container's role (worker, database, cache, routing, vault). The compose files carry the `net.unraid.docker.icon` labels, the api also gets a `net.unraid.docker.webui` link to `/status`, and the icons are served by the api at `/icons/<name>.png` without a token. Sources in `deploy/unraid/`.

### Fixed
- The new log of buses that end early no longer fills with the previous day's buses on the first poll of the morning: a trip silent for more than ten minutes (overnight, say) is not logged as having ended.
- Bus tracker recorded no successful runs at all (0 of 5 on a morning when six buses reached the target in time). The buses on the stretch you travel were labelled `inbound` by TfL while set-up had stored `outbound`, and the matcher ignored every trip whose label differed. It no longer looks at the label: the stops are specific to one side of the road, so a bus seen at your boarding stop and then at the target (in that order) counts. A bus seen at the target before the boarding stop does not.
- `python -m app.integrations.bus.backfill <tracker> [day]` records a day's successful runs from the buses the tracker still remembers, for a day the live matching missed. Safe to repeat.
- Bus tracker sensors in Home Assistant were only published by the poller during its 05:00-11:00 window, once per worker start, so they were missing after re-adding MQTT and went quiet the rest of the day. They now come from the regular Home Assistant publisher, with the day's answer (last bus, buses seen, summary) available at any hour; the live values still only update while polling. Entity ids are unchanged (`sensor.wa_bus_<tracker>_…`).
- Fuel in Home Assistant showed only the 944 stations (of about 7,900) that had updated their price in the last 48 hours, because most stations only report when a price changes. It now publishes every price up to 30 days old (`WA_HA_FUEL_MAX_AGE_H`), each with its age. The Fuel dashboard looks within 16 km and at prices up to a week old by default (`radius_km` and `max_age_h` at the top of each card) and marks prices more than two days old with ⚠️. The national median still uses only prices under 48 hours old.
- Home Assistant no longer loses the attributes of busy fuel and road-event map tiles. A tile whose
  data would pass the recorder's 16 KB limit is now split across several sensors (`…_p2`, `…_p3`);
  the dashboards read them all.
- The events package survives the home zone not being loaded at start-up (it asked with an empty
  location and stayed empty for an hour). It now re-checks a minute after start-up, and a failed
  request shows as unknown instead of 0.


## [0.7.4] - 2026-10-21

### Removed
- `scripts/pollen-survey.py` (about 100 provider calls, far over the 40 a day the key allows).

### Fixed
- Pollen provider limit. The provider allows only 40 requests a day on a key; the nationwide grid (about 150 a day as first built) and the four-hourly saved-place job exceeded it. All pollen requests now draw from one daily budget of 36 (`WA_POLLEN_DAILY_LIMIT`). Stored forecasts are read by date, so a point stays usable for four days; the grid job refreshes the 12 stalest points twice a day (`WA_POLLEN_GRID_CALLS_PER_RUN`), keeping 6 requests back (`WA_POLLEN_RESERVE_CALLS`); the saved-place history job runs once a day.

## [0.7.3] - 2026-10-21

### Added
- Extra places for events in Home Assistant. `rest_command.wa_add_location` registers a name and position (`POST /v1/ha/locations`); the worker publishes a `sensor.wa_events_place_<name>` for each over MQTT and the events dashboard lists whichever exist. Capped at 8 (`WA_HA_LOCATIONS_MAX`); each is searched every 12 hours (`WA_HA_LOCATION_REFRESH_H`), about 4 provider requests a day per place; places not renewed within 30 days are dropped, and within 7 days once 75% of the cap is used. Migration 0016.
- Each pollen forecast point is a Home Assistant sensor with a position (`sensor.wa_pollen_point_<lat>_<lon>`), and the pollen dashboard has a map card of them: tap a marker for the allergy risk and each allergen by day.
- Nationwide pollen. The worker fetches a lattice of about 51 points across Britain three times a day (gently, 10 s apart; setting `WA_POLLEN_GRID_DEG`), stores it (`pollen_grid`, migration 0015) and publishes it to Home Assistant as pollen tiles plus a colour-coded map image (`image.wa_pollen_map`). New `GET /v1/pollen/grid`; `/v1/pollen/near?lat&lon` answers from the nearest stored point, so the provider never sees anyone's location.
- Pollen dashboard: the map, each viewer's pollen this week, and a history graph for the home location, fed by a static package (`homeassistant/packages/world_assistant_pollen.yaml`, no setup or secrets).

### Changed
- Events in Home Assistant now use `zone.home` and no longer follow each person. `scripts/ha-setup.py` and the per-person location and events sensors are gone, replaced by a static package, `homeassistant/packages/world_assistant_events.yaml` (two secrets, no generator). Entities are `sensor.wa_events_home_upcoming` and `_next`.
- Home Assistant location is now per person. The fixed package file is replaced by `scripts/ha-setup.py`, which writes events sensors for each person you list (their app location while away, else `zone.home`). The fuel, roads, events and pollen dashboards show each viewer data for where they are, picking their person by the logged-in user's name. Someone 100 miles from you no longer sees your pollen count or petrol prices.

## [0.7.2] - 2026-10-21

### Added
- Pollen, events, fuel and roads in Home Assistant follow where you are: the Home Assistant mobile app's location when you are away from home and it reports one, otherwise `zone.home`. A new `sensor.wa_location` in the package (one edit: your `person` entity) drives the dashboards and the requests.
- Pollen and events follow Home Assistant's own location. `/v1/pollen/near` and `/v1/events/near` accept `lat` and `lon` (instead of a place); a Home Assistant package (`homeassistant/packages/world_assistant.yaml`) fetches them for `zone.home` hourly, with a sensor per allergen so each has its own history. The per-place pollen and events devices over MQTT are gone, and the pollen and events dashboards now use the package. See docs/home-assistant.md.
- Road closures and speed restrictions in Home Assistant. The worker publishes every live National Highways event nationwide, with positions, in map tiles, and the roads dashboard lists the closures and speed restrictions near Home Assistant's own `zone.home` (changeable at the top of each card). New `GET /v1/status/events/map` (unplanned events, and planned works starting within `planned_days`, default 7).

## [0.7.1] - 2026-10-21

### Added
- Ready-made Home Assistant dashboards, one per data source (pollen, fuel, trains and buses, roads, events) in `homeassistant/dashboards/`, using only built-in cards. See docs/home-assistant.md.

### Fixed
- Home Assistant sensors now also send `default_entity_id`, because Home Assistant is retiring `object_id` in MQTT discovery. Entities already created keep their ids.

## [0.7.0] - 2026-10-21

### Added
- Home Assistant sensors over MQTT discovery for fuel prices, train and bus departures, road works, pollen and nearby events. Nothing uses World Assistant's default place: fuel is published nationwide (in half-degree map tiles with station coordinates) for Home Assistant to filter by its own zones, and pollen and events are published for each saved place. The worker reads the service's own API every `WA_HA_INTERVAL_MIN` minutes (default 5) and publishes retained sensors that go `unavailable` if the worker stops. `WA_HA_PUBLISH=false` turns them off. New `GET /v1/fuel/all`. See docs/home-assistant.md.

## [0.6.1] - 2026-10-21

### Fixed
- The automatic update job's signature check now matches the release workflow's identity whatever the capitalisation of the repository name. In 0.6.0 it looked for `World-assistant` while releases are signed as `world-assistant`, so every update would have been refused.

## [0.6.0] - 2026-10-21

### Added
- This is a new public repository. The project's earlier history (releases 0.1.0 to 0.5.0) stays in a private archive; the first release from here is 0.6.0.
- Documentation brought up to date for a public repository: a README that explains the purpose of the project, current architecture, schema and code layout, data credits and licences, and what automatic updates trust. Issue and pull request templates, and `docs/repo-settings.md` (branch protection for `main` and the other repository settings). Examples and tests use central-London coordinates, never real home ones.
- The server's project folder can be a git checkout of the repository (`scripts/git-setup.sh`, once, with a read-only GitHub token), updated with `scripts/sync.sh [tag|commit] [--deploy]`. The nightly automatic update moves the folder to the release tag along with the image, and back again on a rollback, so compose and script changes arrive too. See docs/runbook.md.
- Automatic updates for the server itself, from a switch on the `/status` page. A nightly job (`scripts/auto-deploy.sh`, set up once with Unraid's User Scripts plugin) updates to the newest signed release when the switch is on: it verifies the signature, takes a backup, updates, runs the page and endpoint check, rolls back (including the database change) if that fails, and reports the result on the status page. A release that needs newer compose files is refused (`COMPOSE_REVISION`). New `/v1/auto-deploy` endpoints and an `app_setting` table (migration 0014). See docs/runbook.md.
- Comfort tests. CI has a new `stack` job that starts the real compose stack on PostGIS (pollers off), runs the migrations, requests every page and every GET endpoint (`python -m app.smoke`: no 500s, pages complete, the API refuses a missing or wrong token, a missing key gives a clear 503, never a crash), takes the last migration down and up, does a backup, delete and restore round trip, and loads every page in a real browser with the token entered (`scripts/page-check.py`, no script errors). The release gate and automatic merging now require `stack` as well as `test`, `secrets` and `image`. `deploy.sh` runs the read-only smoke check once the api is healthy and fails if anything does. `tests/test_migrations_chain.py` guards against two migration heads.
- Optional automatic updates (repository variable `AUTO_UPDATES=true`): safe Dependabot updates merge once CI passes, CI runs on `main` after, and a changed Python base image opens a GitHub issue. A second variable, `AUTO_RELEASE=true`, also releases the next patch version through the gated release. Dependabot now checks daily and also watches the compose files. Releases record their base image. `deploy.sh` pulls the latest third-party and base images. See docs/runbook.md.

### Changed
- The worker records its heartbeat as soon as it starts, so `/status` shows it alive straight after a deploy instead of up to five minutes later.
- The release workflow is gated: it refuses unless the commit is the tip of `main`, the version is new and CI (`test`, `secrets`, `image`) has passed on it, waiting up to 5 minutes for CI. No override. See docs/runbook.md.

## [0.5.0] - 2026-10-21

### Changed
- Redis is now part of the stack: a password-protected `wa-redis` with no published port, password in the new `redis_password` secret (`init-secrets.sh` creates it). `WA_REDIS_URL` is optional; remove it from `.env` to use the bundled one. See docs/runbook.md.
- Home is the default place: the fuel, events and pollen endpoints and assistant tools no longer need a `place` (they use your home), and the `/fuel`, `/events` and `/pollen` pages start on it. See docs/assistant.md.

### Added
- Pollen: pollen levels by allergen and the allergy risk near a saved place, today and the next three days, from the Austrian Pollen Information Service (free personal key in `pollen_api_key`; non-commercial use, credit shown). `/pollen` page, `/v1/pollen/near` (add `hourly=true` for hourly risk), assistant tool `pollen`, probe `python -m app.integrations.pollen.probe`. Cached for 4 hours.
- Pollen history: a worker job fetches for every saved place every 4 hours and records one value per day and pollen, kept for 90 days. `/pollen` shows a total graph and a graph per pollen (with the allergy risk), and `/v1/pollen/history` returns the data. `python -m app.pollen_history` records once, now. New migration 0013.

## [0.4.0] - 2026-10-21

### Added
- Events: what is on near a saved place, from Skiddle and Ticketmaster (free keys in `skiddle_api_key` and
  `ticketmaster_api_key`; either alone works), merged and sorted by date; one source failing still shows the other. `/events` page,
  `/v1/events/near`, assistant tool `events_near`, and probes for each source (`python -m app.integrations.skiddle.probe`, `...ticketmaster.probe`).
  Results are cached for 10 minutes and never stored.
- OpenBao, bundled and optional: `docker-compose.openbao.yml` runs it beside the app, and
  `bash scripts/openbao.sh setup` initialises it, creates the KV store and a read-only AppRole, copies your
  secret files in and points the app at it. Unseal keys and the root token are shown once and never stored;
  `deploy.sh` unseals after upgrades only if you opt in with `store-key`. See docs/openbao.md.
- Optional auto-unseal for the bundled OpenBao: `scripts/openbao.sh store-key` starts a helper that unseals it after any restart.
- `python -m app.secretsctl dump-json` (refuses a terminal) for moving secrets into a vault.

## [0.3.0] - 2026-10-21

### Added
- Backups: built in, no extra tools. A **Back up now** card with downloads on `/status`, `/v1/backups`,
  `python -m app.backup create|list|restore`, and `scripts/deploy.sh`, which backs up before every
  upgrade and stops if the backup fails. Keeps the latest 14. Restores are one transaction. See docs/backup.md.
- Fuel: the cheapest station nearby, any brand, is always shown at the top of `/fuel` and returned as
  `cheapest_overall` by the API, whatever brands are ticked. New "prices no older than" control.

### Fixed
- Fuel: brand spellings from the feed are merged (`SAINSBURYS`, `Sainsbury's`), shown evenly, and the major
  supermarket brands count as supermarkets whatever the feed's flag says.

## [0.2.0] - 2026-10-20

### Changed
- Secrets: one lookup for every key and password (`app/secretstore.py`). Files in the secrets directory
  (with or without `.txt`) remain the default; optional key vault backends: HashiCorp Vault / OpenBao
  (KV v2, token or AppRole) and a generic command backend for 1Password, Bitwarden, Azure, AWS, Google
  and others. Vault outage falls back to the last values and then to files. New
  `python -m app.secretsctl check` shows where each secret comes from without printing values.
  `init-secrets.sh` now also creates `nr_access_token`; vault sign-in files are only mounted via the optional `docker-compose.vault.yml`. See docs/secrets.md.
- All browser pages (`/status`, `/bus`, `/trains`, `/fuel`, `/places`) share one cleaner look with a nav bar,
  cards and automatic dark mode. No data or API changes.

### Added
- Fuel: tick brands (or all supermarkets) on `/fuel` to compare the absolute cheapest with the cheapest of your
  chosen brands, with the extra pence per litre, the extra cost for a fill and the distance saved.
  API: `brands=Tesco,Asda`, `supermarkets=true`, `fill_litres` on `/v1/fuel/near` and `/along`; the
  assistant `fuel_cheapest` tool takes `brands` and `supermarkets`.
- Bus tracker: follows every bus on a line, times legs between configurable stops of interest,
  records which buses reached a target stop before a deadline (weekday polling window), captures
  terminations and turnarounds, slot reliability history. See docs/bus.md.
- Question answering: `/mcp` (MCP over HTTP) and `/v1/ask/{tool}` (Siri Shortcuts, scripts) for fuel,
  trip cost, trains and buses, with spoken-sentence answers. See docs/assistant.md.
- Rail departures from National Rail (any GB station, via the Rail Data Marketplace) as well as TfL: boards have a `source`; probe tool
  `python -m app.integrations.rail.probe`.
- `/trains`: optional display grouping by platform (browser-only setting; the data is unchanged).
- `/bus` page: live buses, target-stop run, leg times, reliability, events, and guided tracker setup
  (pick stops from a list; ids, direction and return side are worked out).
- MQTT publishing with Home Assistant discovery for bus tracker sensors.
- TfL departures: saved boards (station, lines, destination filter), live departures with delay and
  status, line status, station search, `/trains` page, probe tool.

### Fixed
- Train boards keep showing the last good reading (up to 15 minutes) when the provider errors.
- Rebuilding a route could fail with a 500 (duplicate corridor tag for an event); tagging is now idempotent.

### Changed
- Release: GitHub provenance attestation is optional (`ENABLE_GH_ATTESTATIONS`), since private personal repos cannot store it.
- All GitHub Actions moved to their latest releases (Node 24) and pinned to commit hashes.

### Fixed
- CodeQL workflow no longer fails on a private repository: it runs only when `ENABLE_CODEQL` is set, and uses CodeQL Action v4.

## [0.1.0] - 2026-10-20

First tracked release.

### Added
- National Highways adapter: closures, speed managed areas and message signs, polled
  (live every 10 minutes, planned every 2 hours), stored with history, tagged by corridor.
- Fuel Finder adapter: stations (daily) and prices (every 30 minutes), change history,
  cheapest-near-place and cheapest-along-corridor queries.
- Places, trips and vehicles with web pages and API; postcode lookup.
- Valhalla routing: trip to route to corridor; base journey time and road numbers.
- Trip cost for petrol/diesel and electric vehicles; detour-aware station ranking.
- Status page and API, job tracking, bearer-token authentication.
- Hash-locked dependencies, multi-stage non-root image, hardened compose override.
- CI, release workflow (build once, scan, SBOM in SPDX and CycloneDX, keyless signing,
  provenance), CodeQL, secret scanning, Dependabot.
