# Inverter (Sunsynk / Deye) (`sunsynk`)

Your Sunsynk or Deye hybrid inverter read through the Sunsynk (or Inteless) cloud: solar, house use, grid and battery power and today's energy, kept and sent to Home Assistant; reads its charge and discharge windows and can move them when you allow it.

Through the cloud, read about every five minutes; the inverter must be connected to it by its Wi-Fi stick. Window changes are shadow (recorded, not sent) until the mode is set to Act

| | |
|---|---|
| Role | Source: fetches from outside |
| Reads | the Sunsynk / Deye inverter (through the Sunsynk or Inteless cloud) |
| Gives | Home Assistant: solar, grid, battery and house power, battery charge and today's energy |
| **Controls** | the inverter's charge and discharge windows (shadow by default: recorded, not sent, until the mode is set to Act; every change is kept) |
| Keys | `sunsynk_email`, `sunsynk_password`, `sunsynk_serial` |
| Endpoints | `/v1/sunsynk`, `/sunsynk` |
| Scheduled jobs | `sunsynk_sync` |
| Assistant tools | `solar_battery` |
| Plugs into | `assistant.tools`, `inverter.now`, `device.describe`, `inverter.daily`, `inverter.energy_hours` |

## Files

- `__init__.py`: Sunsynk / Deye hybrid inverter, read through the Sunsynk (or Inteless) cloud; its windows change only once set to Act.
- `api.py`: The Sunsynk / Deye inverter (/v1/sunsynk, the Energy → Inverter tab): solar, battery, grid and house-load power and today's energy, read from the Sunsynk...
- `cloud.py`: The Sunsynk cloud (api.sunsynk.net, or pv.inteless.com for Deye accounts): sign in and read one inverter's solar, battery, grid and house-load power....
- `config.py`: The inverter's configuration and its charge/discharge windows. Pure: parse the cloud's settings, check a change, and build the write. Nothing here talks to...
- `devices.py`: The inverter and its battery as devices (`device.describe`; module SDK 8): both are read, neither is controlled through here (the charge windows stay...
- `page.py`: The inverter page (/sunsynk, Energy → Inverter): solar, house use, grid and battery now, today's energy, a day chart, and the inverter serial number(s)....
- `provide.py`: What the inverter module offers other modules (the extension points inverter.now and inverter.daily).
- `tools.py`: The assistant's tool for this module, served over MCP (/mcp) and to Siri (/v1/ask).

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
