# Nest thermostat (`nest`)

Your Nest's room temperature, humidity, target and whether it is calling for heat, read through Google's Smart Device Management API and kept; and its mode, heat target and Eco, which you can change here and from Home Assistant.

A one-time Google Device Access setup ($5) mints the four keys for the Modules page. Changes go straight to the thermostat

| | |
|---|---|
| Role | Source: fetches from outside |
| Reads | the Nest thermostat (Google Smart Device Management API) |
| Gives | Home Assistant: the thermostat as a climate entity, with room temperature, humidity, target and a heating binary sensor |
| **Controls** | the Nest thermostat: its mode, heat target and Eco (from the page or Home Assistant) |
| Keys | `nest_project_id`, `nest_client_id`, `nest_client_secret`, `nest_refresh_token` |
| Endpoints | `/v1/nest`, `/nest` |
| Scheduled jobs | `nest_sync` |
| Assistant tools | `nest_status` |
| Plugs into | `assistant.tools`, `listen`, `unlisten`, `ha.entities`, `ha.resend`, `ha.devices`, `device.describe`, `device.control`, `heating.controller` |

## Files

- `__init__.py`: Nest thermostat, read and controlled through Google's Smart Device Management API.
- `api.py`: The Nest thermostat (/v1/nest, the In the home → Heating tab): room temperature, humidity, the target, the mode and whether it is calling for heat, read...
- `devices.py`: The thermostat as a device (`device.describe`, `device.control`; module SDK 8): a room temperature, a heat target and a mode. Eco and the rest stay on its...
- `ha.py`: The Nest in Home Assistant, over MQTT, as a climate entity (climate.wa_nest_<device>): the mode (heat, off, and cool or heat/cool when the thermostat has...
- `page.py`: The Nest page (/nest, In the home → Heating): each thermostat's room temperature, target, humidity, mode and whether it is calling for heat, with controls...
- `sdm.py`: Google Smart Device Management (SDM): reading a Nest thermostat.
- `tools.py`: The assistant's tool for this module, served over MCP (/mcp) and to Siri (/v1/ask).
- `warmup.py`: How long the house takes to warm: learned from the Nest's own history (every reading says whether it was heating), not from a figure Google gives (it...

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
