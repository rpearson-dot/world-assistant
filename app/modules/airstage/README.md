# Air conditioning (Fujitsu Airstage) (`airstage`)

Fujitsu Airstage air conditioners on your home network: temperatures, on and off, mode, target and fan, from the page, the assistant and Home Assistant.

Talks to each unit directly on your network (its address and device id), never through Fujitsu's cloud

How to use it: [docs/airstage.md](../../../docs/airstage.md).

| | |
|---|---|
| Role | Source: fetches from outside |
| Reads | the air conditioners (Fujitsu Airstage, on the home network) |
| Gives | Home Assistant: a climate entity for each unit; notifications: error codes, filters, units not answering |
| **Controls** | the air conditioners: on and off, mode, target, fan, swing and extras (from the page, the assistant or Home Assistant); offers each unit to the planner as a flexible load: comfort floor, quiet hours, pre-heat and pre-cool (shadow only) |
| Endpoints | `/v1/airstage`, `/aircon` |
| Scheduled jobs | `airstage_poll`, `airstage_housekeep` |
| Assistant tools | `aircon`, `aircon_set` |
| Plugs into | `assistant.tools`, `startup`, `shutdown`, `planner.loads`, `house.temps`, `ha.entities`, `ha.resend`, `ha.devices`, `device.describe`, `device.control` |

## Files

- `api.py`: Air conditioning (/v1/airstage): your Fujitsu Airstage units on the home network, read every two minutes, changed from the page, the assistant or Home...
- `devices.py`: The air conditioning units as devices (`device.describe`, `device.control`; module SDK 8): each can be switched, set to a mode and a target temperature,...
- `ha.py`: The air conditioners in Home Assistant, over MQTT, as climate entities (climate.wa_aircon_<unit>): mode (off, auto, cool, dry, fan_only, heat), target...
- `loads.py`: Air conditioners as flexible loads for the planner (shadow). Each unit has its own settings, or inherits them from a named group (several units can share...
- `page.py`: The air conditioning page (/aircon): each Fujitsu Airstage unit with its temperature, an on/off switch, mode, target and fan, and the units' setup folded...
- `tools.py`: The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).
- `unit.py`: A Fujitsu Airstage indoor unit's own API on the home network (no cloud): POST /GetParam and /SetParam on its address, naming the unit by its device id....

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
