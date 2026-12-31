# The menu, and who sees what

Everyone has four tabs: **Home** (rooms, energy, [activity](#activity), [apps](#apps)), **Tasks**, **Food** (shopping, menus, recipes) and **Out** (here, buses,
trains, the map, weather, events). An administrator has one more, **Admin**:

- **Modules:** every module with its switch, keys and status; **System** beside it has people, Home Assistant, notifications,
  places, updates, backups and the look; **Setup** has the checklist and the wizard.
- **Logs:** every log in one list. Choose how serious, where from, how far back, and words to find. It starts with warnings and
  errors; "with raw messages" adds the charger's protocol messages and network events.

## Home
What needs you comes first, then today and tomorrow, then a line on the house.

- **Needs you:** jobs due or late on [Home and life](household.md) (yours, or nobody's in particular), emails and scanned
  post with suggestions waiting, scanned recipes to check and, for an administrator, anything the self-check found. When
  there is nothing, the box is not there. Inbox and Scans count only for someone who has those pages in their menu.
- **Today and tomorrow:** the weather, bank holidays, a day off school (for a school a child here goes to), meals planned in
  KitchenOwl, accepted events and the shared calendar.
- **The house:** heating, hot water, air conditioning and the car charger.
- Something that could not be read is named at the foot of the page, so a short list is never a silent gap.

## Settings are not on the everyday pages
A page shows what you use it for. Its settings are on a page of their own, reached from **Admin, Modules**, the module's row,
**Its settings**, or from the link at the foot of the page (administrators only). The address is the page's own with
`?settings=1`: `/charger?settings=1`.

## Activity
**Home, Activity** lists what World Assistant did in the house and why: the car started charging because power is cheap until
05:30, the office was warmed early to reach 19° by 07:00. Everyone can see it. **Only what it decided itself** leaves out what
somebody asked for, on a page, through the assistant or in Home Assistant.

- It covers the car charger, rooms and radiators, air conditioning, the thermostat, hot water, the battery's charge windows,
  the car's own commands and Pi-hole blocks. Something that did not work says so, once an hour at most.
- Only what World Assistant sends is here. What a Home Assistant automation does by itself is not, nor what World Assistant
  would have done in shadow mode (that is on the module's own page).
- Kept 400 days. The lines are in **Logs** too, with everything else.

## Apps
**Home, Apps** has a tile for each web app that runs beside World Assistant. Pocket ID, ntfy, Home Assistant, KitchenOwl,
Paperless, Tariff Compare and Pi-hole appear by themselves once World Assistant knows their address.

- **To add one** (an administrator): **Add an app**, paste its address, check the name, choose who sees it (everyone,
  administrators, or some people). **Edit** changes, hides or removes one.
- An address that works only at home says so. Change it to the app's Tailscale address to use it away.
- **Logos** are found by World Assistant itself on each app's own page, the first time the tile is shown, and kept for a
  month, so they also show away from home. For one it cannot find: **Edit**, **Change**, **Choose a picture** (any picture;
  it is made small for you). **Find its logo again** looks afresh. Without one, a tile shows its first letter.
- A tile is a link: it signs nobody in and passes nothing on, and leaving someone off does not close the app to them.

## Your own menu
Your name at the top right opens **Your menu** (`/menu`): add the pages you use (Inbox, Scans, Properties, Nutrition, Wishlist, Fuel,
Vehicles, Bikes, Graph) and choose how pages look on that device. An administrator starts with all of them, everyone else with
none.

## How it knows who you are, and who may only look
By your Tailscale login, matched to a person in [People](people.md). There is nothing to sign in to and no token to type. That
works only at the Tailscale address (`https://<name>.<tailnet>.ts.net`), at home or away.

| Where you open it | What you get |
|---|---|
| The Tailscale address, your login in People | Your own menu, and you may make changes |
| The Tailscale address, a login nobody in People has | The four tabs, **read only** |
| The server's own address on the home network | The four tabs, **read only**, with a link to the Tailscale address |
| Anywhere else | Nothing, and where to go instead |

Read only means every page can be looked at and the assistant can be asked, but nothing can be changed: no ticking off a task,
no shopping list, no settings. The main token, backup downloads and a
shop's sign-in page cannot be opened either. The refusal is in the API, not only on the page.

- **It starts once an administrator has been recognised.** Until someone who is an administrator in People has opened World
  Assistant at the Tailscale address, everything stays open on the home network, so a new install can be set up and a mistyped
  login cannot shut everyone out. An install without Tailscale stays that way.
- **Things that call it by themselves** (Home Assistant, the updater, Shortcuts, scripts) send a token and are not affected, at
  home or away. A script that relied on needing none at home now needs one to make changes: Admin, Modules, System, Clients. A
  screen on the wall ([e-paper](epaper.md)) can still send its readings and button presses without one.
- **If Tailscale is down:** open `/signin` at the server's own address and type the main token (`api_token.txt` in the secrets
  folder). It lasts until the tab is closed.
- What a known person may do does not depend on their role yet, apart from the menu.
