# Heating, inverter and energy flow

Four modules read what the house itself is doing. Each has its own Set up and Turn off in Admin → Modules → Setup, and needs
nothing unless you have the equipment. The full list of what each reads, gives and controls is in its own README, linked
below.

| Module | Page | What it shows | What it can change |
|---|---|---|---|
| Nest thermostat ([nest](../app/modules/nest/README.md)) | In the home → Heating (`/nest`) | room temperature, humidity, target, and whether it is calling for heat | its mode, heat target and Eco, when you change them here or in Home Assistant |
| Ecodan heat pump ([ecodan](../app/modules/ecodan/README.md)) | Energy → Heat pump (`/ecodan`) | hot-water tank and target, boost, flow, return and outdoor temperatures, power and daily energy | the hot-water boost, on spare solar and in cheap windows: shadow only (recorded, not sent) until you switch it on |
| Sunsynk or Deye inverter ([sunsynk](../app/modules/sunsynk/README.md)) | Energy → Inverter (`/sunsynk`) | solar, house, grid and battery power, and today's energy | the charge and discharge windows: shadow only until the mode is set to Act |
| Energy flow ([energyflow](../app/modules/energyflow/README.md)) | Energy → Energy flow (`/energyflow`) | where energy came from (solar, battery, grid) and where it went (house, car, heat pump, battery, export) | nothing |

## Setting them up

- **Nest:** a one-time Google Device Access registration (Google charges $5) gives four values for the Modules page:
  `nest_project_id`, `nest_client_id`, `nest_client_secret` and `nest_refresh_token`.
- **Ecodan:** your MELCloud login (`melcloud_email`, `melcloud_password`). MELCloud limits how often it may be asked, so it
  is read every 10 minutes.
- **Sunsynk or Deye:** your Sunsynk or Inteless login (`sunsynk_email`, `sunsynk_password`, `sunsynk_serial`). The
  inverter must be connected to that cloud. It is read about every five minutes.
- **Energy flow:** no keys. Pick the Home Assistant statistics on its page; nothing is read until you do. Its hourly
  figures are also used by the [tariff comparison](tariffs.md).
