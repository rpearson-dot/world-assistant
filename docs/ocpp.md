# Car charger (OCPP)

World Assistant can be your charger's **central system**: the server an OCPP charger connects to and takes its
orders from. It keeps everything the charger says, so a charger that restarts itself, drops off the network or
reports a fault can be seen doing it. It starts and stops charging, and it shows the charger in Home Assistant, where
the charging plan uses it.

The page is **Vehicles → Charger** (`/charger`).

## Moving the charger to World Assistant

A charger talks to one central system at a time. Moving it to World Assistant means Home Assistant's OCPP integration
stops seeing it; World Assistant publishes the charger to Home Assistant instead.

1. Switch the module on (Admin → Modules → Car charger).
2. In the charger's own settings (for the Sync EV, its local web page or installer app), set the OCPP server address
   to `ws://<your World Assistant server>:8010/ocpp/`. Most chargers add their own id to the end (the Sync EV's is
   `U1HKP`); if yours does not, use `ws://<server>:8010/ocpp/U1HKP`. OCPP 1.6J, no TLS, no password.
3. The charger connects within a minute or two. The page shows "Connected", and its first start-up.
4. On the page, under Settings, put the charger's id in "Chargers allowed to connect", so nothing else can.
5. In Home Assistant, remove or disable the OCPP integration, so it does not compete with World Assistant for the
   charger. World Assistant's own planner drives charging (see the Charger page); Home Assistant only shows its state.

To go back, point the charger at Home Assistant's address again.

Connections are accepted only from the home network: never through Tailscale or any other proxy.

## What is recorded

| | |
|---|---|
| Every message | Both ways, exactly as sent, kept two years (Settings → More → the last 100 messages) |
| What happened | Connected and disconnected (with how, and how long it had been quiet), started up (a **restart** while still connected is told from a first start), faults with the charger's own codes (once when one begins and once when it is over, however often the charger repeats it), status changes, every command and its answer |
| Sessions | Start and stop, meter readings, energy, and why each stopped |

A notification ("Car, charger and home" in Admin → Modules → System → Notifications) goes out when the charger restarts, reports a
fault, or has been silent for 15 minutes.

## Charging: Off, On, Auto

One switch at the top of the page (and `select.wa_ocpp_mode` in Home Assistant):

- **Off:** the charger is made unavailable (OCPP ChangeAvailability Inoperative), after stopping any session. It
  will not charge even with the car plugged in.
- **On:** charges whenever the car is plugged in: a session is started now if the car is waiting, and again each
  time it is plugged in. Home Assistant's plan cannot stop it.
- **Auto:** World Assistant's planner starts and stops it ([planner](planner.md): cheap hours, free sessions, your
  target), or Home Assistant through `switch.wa_ocpp_charging` if you let it (see Home Assistant below). If the
  charger stops by itself while the plan wants it charging (a fault, a restart) and comes back ready, World Assistant
  starts it again straight away rather than waiting for the plan.

**The car's target.** In Auto, a charge never goes past the car's charge target (Car page; 80% if none is set),
unless a boost is on. Each minute, if the car's battery reading (OVMS, at most 30 minutes old) is at or above the
target and the charger is charging, World Assistant stops it ("Stopped at the car's target: the car is at 81%, its
target is 80%"). Home Assistant's start, and the restart after the charger stops by itself, are refused for the same
reason. With no fresh reading it does nothing, so a car whose OVMS is offline still charges on the plan. On is
unaffected: it is the "charge it to full" setting.

**Charge now** (the button under the switch, "Charge now" in `select.wa_ocpp_mode`, or ask the assistant "charge the
car now"): charges straight away whatever else is set. The charger goes to On (so the plan, Home Assistant's switch,
the planner and the car's target are all ignored), any maximum current set on the charger is lifted, and a charge is
started. It is a one-off: when the car is unplugged (or after a day), the charger goes back to the mode it was in and
its current limit comes back. **End charge now** goes back early; choosing Off, On or Auto ends it and keeps the mode
chosen. The car's own charge limit (set in the car or its app) still applies: nothing here can override it.

In Off and On, Home Assistant's start and stop are refused and recorded ("not done, the charger is set to On").
The setting is kept and applied again whenever the charger reconnects. Everything else (allowed chargers, meter
readings, restarts, configuration, the raw messages) is under "Settings and tools".

- While a car is plugged in, World Assistant asks for meter readings every minute (the Sync EV never sends them by itself), and it asks every connected charger for its status every 5 minutes, so a change missed while the charger dropped off is put right. The page shows when the last reading came; a stale one shows as "no reading" rather than 0 kW.
- The Sync EV on its 2020 firmware has no current setting, so charging is start and stop at about 4.6 kW.

## Server WebSocket settings (needed for control)

The charger connects over a WebSocket, and two of the web server's defaults stop it **receiving** anything World
Assistant sends — so the charger's own messages (boot, status, meter) are recorded fine, but every command
(RemoteStart/Stop, ChangeAvailability, charging profiles) comes back "no answer within 30 s". The API process is
therefore started by `app/serve.py`, which runs uvicorn with both turned off; `docker-compose.yml` must keep using
the image's default command (do not override it with a bare `uvicorn …`), and the setting is guarded by a test in
`tests/test_ocpp.py`.

- **WebSocket compression (permessage-deflate) off.** uvicorn's default compresses each frame with a ~32 KB window.
  Some chargers — the Sync EV among them — cannot decompress that and silently drop every frame, so no command is ever
  received. OCPP-J messages are tiny, so compression gains nothing. (Home Assistant's OCPP server works only because
  the `websockets` library it uses negotiates a small 4 KB window by default.)
- **Automatic WebSocket pings off.** uvicorn pings every 20 s and drops the link if no pong arrives in 20 s; a charger
  that mishandles ping control frames is disrupted. Liveness is kept by OCPP Heartbeat (every 5 minutes) and World
  Assistant's own connection tracking instead. (Home Assistant's OCPP server disables automatic pings for the same
  reason.)

If control ever stops working after a server or dependency change, check these two first: point the charger at World
Assistant and watch **Logs** (From: Car charger, with raw messages) — a command answered with Accepted/Rejected means the charger is receiving us;
"no answer" every time means it is not, and compression is the first suspect.

## Two backends: built-in or ocpp2mqtt

The **backend** is who the charger connects to as its OCPP central system. You can switch between two, live on the
charger's settings (Modules, Its settings, Charger backend) with no redeploy — both run at once, and the switch chooses which one is in
charge. Either way the Charger page, the record, the master switch and the Home Assistant entities work the same,
because both write into the same tables.

- **Built-in** (the default): World Assistant's own WebSocket server (`app/modules/ocpp/server.py`). The charger
  connects to `ws://<server>:8010/ocpp/<id>` as above. Fewest moving parts, but it depends on the WebSocket settings
  above, and some chargers never answer its commands (see below).
- **ocpp2mqtt**: a dedicated container ([gyzod/ocpp2mqtt](https://github.com/gyzod/ocpp2mqtt)) is the central system
  the charger connects to; it runs the proven `ocpp` + `websockets` stack (the same one Home Assistant uses) and
  speaks to World Assistant over MQTT. World Assistant reads its state topics and drives it over the same broker
  (`app/modules/ocpp/bridge.py`). Use this when the built-in server connects and records fine but the charger ignores
  every command — the Sync EV behaves this way, and ocpp2mqtt's stack is what makes it obey.

To use ocpp2mqtt:

1. Bring up the container alongside World Assistant and an MQTT broker:
   `docker compose -f docker-compose.yml -f docker-compose.mqtt.yml -f docker-compose.ocpp2mqtt.yml up -d`
   (or add `docker-compose.ocpp2mqtt.yml` to `COMPOSE_FILE` in `.env`). Set `WA_OCPP2MQTT_CPID` to your charge point
   ID (default `U1HKP`); pin `WA_OCPP2MQTT_IMAGE` to a digest once deployed.
2. Point the charger's OCPP 1.6J central-system address at `ws://<server>:${WA_OCPP2MQTT_PORT:-3000}/<id>`
   (e.g. `ws://192.168.1.10:3000/U1HKP`) instead of the `:8010/ocpp/` address.
3. On the Charger page, set **Charger backend** to *ocpp2mqtt*. Keep the **ocpp2mqtt base path** equal to the
   container's `WA_OCPP2MQTT_BASE` (default `wa/ocpp`); the container publishes under `<base>/<id>/state/...` and
   listens for commands on `<base>/<id>/cmd`.

The command's answer comes back asynchronously over MQTT (shown in Logs, from the car charger as a command result), so the page
reports that a command was sent rather than waiting for the charger's reply. World Assistant's side of the bridge (the
subscription to the state topics) runs in the `wa-listeners` container, away from the web pages
([architecture](architecture.md)); the built-in server above stays in the api.

**How control works on this backend.** ocpp2mqtt is itself the central system, and it has its own `charging_enabled`
gate (default OFF): it authorises a `StartTransaction` only while that gate is ON *and* the id tag is in
`AUTHORIZED_TAG_ID_LIST` (the overlay sets `["WorldAssistant"]`, the tag World Assistant starts charges with).
So World Assistant drives the gate — ON before every RemoteStart, OFF after every stop and for Off/Auto — rather than
`ChangeAvailability`, which this charger ignores. In short, the lever is `charging_enabled` + RemoteStart/Stop. The
charger does not free-vend, so leaving it blocked keeps it idle until World Assistant (or the planner, in Auto) starts
a charge. If you ever see a charge start and then stop at once with the charger's `StartTransaction` answered
`Blocked`, the gate was off — check that the id tag matches `AUTHORIZED_TAG_ID_LIST`.

Home Assistant's `switch.wa_ocpp_charging` and `select.wa_ocpp_mode` work on this backend too: the bridge listens for
their commands, turns ON into the gate plus RemoteStart, and OFF into RemoteStop (or the gate off when nothing is
running). The mode is applied once when the charger connects, not again on every repeated "connected" message. A stop uses the charger's own number for the charge (ocpp2mqtt's, read from the charger's meter readings), not World
Assistant's session number, which the charger does not know.

## Home Assistant

Over MQTT, as the device "Charger U1HKP": `sensor.wa_ocpp_status`, `sensor.wa_ocpp_power` (kW),
`sensor.wa_ocpp_energy` (kWh meter), `sensor.wa_ocpp_session_energy`, `sensor.wa_ocpp_current`,
`sensor.wa_ocpp_error`, `sensor.wa_ocpp_last_boot`, `binary_sensor.wa_ocpp_connected`, `select.wa_ocpp_mode` (Off,
On, Auto, Charge now: always there, a manual override), and, only with **Let Home Assistant start and stop charging** ticked on the
Charger page, `switch.wa_ocpp_charging` (on starts a session, off stops it; obeyed in Auto).

That setting is **off by default**: World Assistant's planner decides when to charge. Unticking it removes the switch
from Home Assistant at the next update of the charger's state, and a start or stop that still arrives (an old
automation publishing to the topic) is refused and noted in the charger's log.

The car's side (World Assistant's decision, the car's battery, the charge target, Boost to 100% and the low level) is a
device of its own, "Car charging" ([planner](planner.md#in-home-assistant)), with a ready-made package and dashboard.

## API

| | |
|---|---|
| `GET /v1/ocpp` | every charger, its state, the week's restarts, drops, faults (and the commonest) and weak signal, and its current session |
| `PUT /v1/ocpp/settings` | allowed chargers, meter reading interval, Home Assistant on or off |
| `PUT /v1/ocpp/mode` | `{"mode": "off" \| "on" \| "auto"}`, applied to every connected charger |
| `POST /v1/ocpp/charge-now`, `DELETE` | Charge now (On, no current limit, a charge started, until unplugged), or end it early |
| `PUT /v1/ocpp/backend` | `{"backend": "builtin" \| "ocpp2mqtt", "mqtt_base"?: "wa/ocpp"}`, switch the backend live |
| `POST /v1/ocpp/{id}/start`, `/stop` | start or stop a session once |
| `POST /v1/ocpp/{id}/command` | `{"action": "Reset", "args": {"type": "Soft"}}`, GetConfiguration, ChangeConfiguration, TriggerMessage, UnlockConnector, ChangeAvailability, ClearCache |
| `GET /v1/ocpp/{id}/events`, `/messages`, `/sessions` | the record |
