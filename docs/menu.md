# The menu, and who sees what

Everyone has four tabs: **Home** (rooms, energy), **Tasks**, **Food** (shopping, menus, recipes) and **Out** (here, buses,
trains, the map, weather, events). An administrator has one more, **Admin**:

- **Modules:** every module with its switch, keys and status; **System** beside it has people, Home Assistant, notifications,
  places, updates, backups and the look; **Setup** has the checklist and the wizard.
- **Logs:** every log in one list. Choose how serious, where from, how far back, and words to find. It starts with warnings and
  errors; "with raw messages" adds the charger's protocol messages and network events.

## Your own menu
Your name at the top right opens **Your menu** (`/menu`): add the pages you use (Inbox, Scans, Properties, Wishlist, Fuel,
Vehicles, Bikes, Graph) and choose how pages look on that device. An administrator starts with all of them, everyone else with
none.

## How it knows who you are
By your Tailscale login, matched to a person in [People](people.md), so there is nothing to sign in to. That works only at the
Tailscale address (`https://<name>.<tailnet>.ts.net`), at home or away. At the server's own address and port nobody can be
told apart, so everyone gets the four tabs, with **Open your view** at the top right to go to the same page at the Tailscale
address (shown when `WA_NTFY_PUBLIC_URL` is set, which is where that address comes from).

- **"Not recognised"** at the top right means the Tailscale login is nobody in People: open it, and put the login on the right
  person.
- **An install without Tailscale**, or with no administrator who has a login in People, shows the whole menu to everyone.

**This is what is shown, not what is allowed.** Every address still answers as before. So if Tailscale is down, open
`/settings` or `/logs` at the server's own address.
