# Modules

World Assistant is a small core plus modules. The core is the web, API and assistant (MCP) server, sign-in, the
key store, settings, places, status, Home Assistant publishing, backups and updates. Everything else (fuel prices,
the bus tracker, flood warnings, events, pollen, energy, boundaries, the graph) is a module you can switch on or
off. Why it is built this way: [ADR 0009](adr/0009-modular-core.md).

## Choosing what is on

Open **Settings > Modules** (`/settings#modules`; `/modules` goes there). Each module is a folded row with a slider; open it for what it is for, what it needs and its keys. Keys have Save, Forget, Test and a slider each, and 3rd party modules are listed below the built-in ones.

- **A new install starts from the essentials**: the always-on core, plus Weather, Floods, Here and each product's own page
  (Home and life; the graph, Tell me about and Who is behind a place; the bike garage). Only Who is behind a place wants a key. The setup wizard then asks
  what to add, in a few bundles you can open and pick from. Saving it changes only what you tick or untick. An install from before modules existed has nothing chosen, so everything stays on. Press
  **Start with the essentials only** to go back to that set, then switch on what you want. **Turn everything on** goes
  back.
- A switch takes effect within seconds, with no restart. A switched-off module's pages answer "switched off", its
  scheduled jobs do nothing and its assistant tools disappear. Its data stays, so switching it back on loses nothing.
- A module that needs a key says which. Put keys under **Settings > Modules**, then **Test key** where offered (BODS,
  TfL and TfWM have a live test; for the others the Setup list shows whether they are working).
- Modules that cover only part of Britain are marked **suggested** when they cover your home place (London for
  TfL, the West Midlands for TfWM). Boundary-Line regions are used when loaded, otherwise a rough box.

The same from the API (token needed): `GET /v1/modules`, `PUT /v1/modules {"mode": "only", "on": ["bus"]}`,
`POST /v1/modules/{id}/enable`, `POST /v1/modules/{id}/disable`, `POST /v1/modules/{id}/test`, `DELETE /v1/modules`.

## What a working install needs

Your home place, and the MQTT broker when something here uses it: Home Assistant (a question in Setup), a car's OVMS
module, or a charger on ocpp2mqtt. Setup names what needs it. A charger on the built-in server connects directly and
needs no broker. Everything else is optional.

## The core rows

The Modules page ends with **Core (always on)**: the parts every module relies on, shown as rows like the others but
never switched off. Among them **Secrets (keys)** (where keys are kept, below) and **Logging** (where every process's
log goes, set on Logs → Send the logs to a syslog server), beside MQTT, Notifications, People and access, and Bank holidays.

## Where your keys are kept

Set up by `scripts/setup.sh`, and shown on the Modules page under **Core (always on) → Secrets (keys)**: files in the secrets folder (default), the bundled
OpenBao (`bash scripts/openbao.sh setup`), a Vault or OpenBao you already run, or your own key manager through a
command (1Password, Bitwarden, pass, sops, AWS, Azure, Google). Details: [secrets](secrets.md).

## Adding a module (for developers)

The full guide, step by step: [contributing a module](contributing-a-module.md). In short:

A module is one `Module(...)` declaration (see `app/modules/model.py` and the built-ins in
`app/modules/builtin.py`): keys, routes, worker jobs and schedules, assistant tools, URL prefixes, dependencies and
coverage. Add it to `BUILTIN` and nothing else in the core changes. `tests/test_modules.py` checks the declaration
against the code.

### From outside the image

Declare a `Module` (or a list, or a function returning them) in your own Python package and either

- register an entry point in the group `worldassistant.modules`, or
- name it in `WA_EXTRA_MODULES` as `package.module:NAME` (the package must be importable).

It is found when the API and worker start. It cannot reuse a built-in's id, it can always be switched off, and if it
fails to load it is logged and skipped. Installing such a package into the image is not automated yet.
