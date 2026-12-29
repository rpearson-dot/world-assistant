# Heat pump (Ecodan) (`ecodan`)

Your Mitsubishi Ecodan read through MELCloud: hot-water tank temperature and target, the boost, flow/return and outdoor temperatures, the heating zone, power and daily energy — and hot water on spare solar and in cheap windows (shadow only until you switch it on).

MELCloud throttles hard, so it is read every 10 minutes

| | |
|---|---|
| Role | Source: fetches from outside |
| Reads | the Mitsubishi Ecodan heat pump (MELCloud); Home Assistant: room temperature sensors you tag toward the whole-house temperature |
| Gives | Home Assistant: tank temperature and target, flow/return and outdoor temperatures, and a hot-water-boost sensor; notifications: a low battery or an offline sensor among those toward the whole-house temperature |
| **Controls** | the heat pump's hot-water boost, on spare solar and in cheap windows (shadow only until switched on) |
| Keys | `melcloud_email`, `melcloud_password` |
| Uses when there | [planner](../planner/) |
| Endpoints | `/v1/ecodan`, `/ecodan` |
| Scheduled jobs | `ecodan_sync`, `ecodan_control`, `ecodan_sensor_health` |
| Assistant tools | `ecodan_status` |
| Plugs into | `assistant.tools`, `planner.loads`, `device.describe`, `ecodan.energy_hours` |

## Files

- `__init__.py`: Mitsubishi Ecodan heat pump, read through MELCloud; its hot-water boost is controlled only once switched on.
- `api.py`: The Ecodan heat pump (/v1/ecodan, the Energy → Heat pump tab): tank temperature and target, the hot-water boost state, flow/return and outdoor temperatures,...
- `control.py`: Ecodan control: hot water on spare solar and in cheap windows, shared with the other loads by the planner. Shadow by default: every decision is logged with...
- `devices.py`: The heat pump as devices (`device.describe`; module SDK 8). One outdoor unit is a heat *source* that serves two things: the space heating (the radiator...
- `energy.py`: The heat pump's electricity by the hour, from the Ecodan's own consumption counters (read through MELCloud every ten minutes), for the energy flow and the...
- `health.py`: The health of the Home Assistant sensors the whole-house temperature is built from: every 15 minutes read each ticked sensor, keep its reading (so an...
- `melcloud.py`: MELCloud: reading a Mitsubishi Ecodan air-to-water (ATW) heat pump.
- `page.py`: The Ecodan page (/ecodan, Energy → Heat pump): each heat pump's tank temperature and target, the hot-water boost, flow/return and outdoor temperatures, the...
- `tools.py`: The assistant's tool for this module, served over MCP (/mcp) and to Siri (/v1/ask).

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
