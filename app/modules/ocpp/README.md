# Car charger (OCPP) (`ocpp`)

World Assistant as your charger's OCPP server: start and stop, every restart, drop and fault recorded, and the charger in Home Assistant.

Point the charger's OCPP 1.6J central system at ws://<this server>:8010/ocpp/<charge point ID> on your home network. It replaces Home Assistant's OCPP integration (a charger talks to one central system)

How to use it: [docs/ocpp.md](../../../docs/ocpp.md).

| | |
|---|---|
| Role | Source: fetches from outside |
| Reads | the car charger (OCPP 1.6J, on the home network) |
| Gives | Home Assistant: charger sensors and switch; notifications: charger restarts, faults and drops |
| **Controls** | the car charger: start and stop charging, Off/On/Auto, availability |
| Uses when there | [ovms](../ovms/), [vehicles](../vehicles/) |
| Endpoints | `/v1/ocpp`, `/charger`, `/ocpp` |
| Scheduled jobs | `ocpp_watch`, `ocpp_housekeep` |
| Assistant tools | `charger`, `charge_now` |
| Plugs into | `assistant.tools`, `ocpp.energy_hours`, `device.describe`, `startup`, `shutdown`, `listen`, `mqtt.needed`, `unlisten` |

## Files

- `api.py`: The charger API (/v1/ocpp): how each charger stands, its settings, starting and stopping, other commands, and its record (events, messages, sessions). Plus...
- `bridge.py`: The charger over MQTT, through the external ocpp2mqtt bridge (https://github.com/gyzod/ocpp2mqtt).
- `chargenow.py`: Charge now: start charging the car straight away, whatever else is set.
- `devices.py`: The charger as a device (`device.describe`; module SDK 8): its power and energy. Starting, stopping and the charge current stay with its own page and the...
- `energy.py`: The car's charging electricity by the hour (`ocpp.energy_hours`), for the energy flow and the planner. Two ways, the larger taken for each hour: from the...
- `guard.py`: The target guard: in Auto, the charger does not take the car past the charge target set on it.
- `ha.py`: The charger in Home Assistant, over MQTT: its status, power, energy and connection as sensors, and a "charging" switch that starts and stops a session...
- `lifecycle.py`: The charger's two backends. The built-in OCPP WebSocket server (server.py) runs in the api, because the charger connects to the api's own port. The...
- `page.py`: The Charger page (/charger): the charger's state now, start and stop, its restarts, drops and faults in a timeline, its sessions, its settings and its...
- `protocol.py`: OCPP 1.6J, the part a home charger needs, as pure functions: reading and writing frames, the central system's answer to each thing a charger says, and...
- `server.py`: World Assistant as the charger's central system: the charger connects to ws://<server>:8010/ocpp/<its id> and stays connected. Everything it says and...
- `state.py`: What the charger's status means for the person: one plain word and, when it helps, why.
- `store.py`: The charger's record (migration 0049). Messages, events and sessions are only added to; ocpp_charger holds how each charger stands now.
- `syslog.py`: Reading one syslog line from the charger. Pure, and self-contained (no other module): ordinary syslog, so it belongs to no feature.
- `tools.py`: The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
