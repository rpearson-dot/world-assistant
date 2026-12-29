# Energy flow (`energyflow`)

Where the house's energy came from (solar, battery, grid) and where it went (house, car, heat pump, battery, export), drawn as a flow, from the data sources you pick (Home Assistant statistics, the charger, the Ecodan); the hourly figures are kept for the tariff comparison.

Pick the data sources on the page; nothing is read until you do

| | |
|---|---|
| Role | Processor: works from other data |
| Reads | Home Assistant: the long-term energy statistics you pick (solar, grid, battery, house, car, heat pump) |
| Gives | a flow drawing and hourly figures for the tariff comparison |
| Uses when there | [planner](../planner/), [ocpp](../ocpp/), [ecodan](../ecodan/) |
| Endpoints | `/v1/energyflow`, `/energyflow` |
| Scheduled jobs | `energyflow_sync` |
| Assistant tools | `energy_flow` |
| Plugs into | `assistant.tools`, `energy.hours` |

## Files

- `api.py`: Energy flow (/v1/energyflow, the Energy → Energy flow tab): where the house's energy came from and went, from Home Assistant's long-term statistics kept by...
- `flow.py`: Where the house's energy came from and where it went. Pure: hourly kWh in, source-to-target links out.
- `overview.py`: The Energy flow page's pictures: a live drawing of where energy comes from, where it is kept and what uses it (now, or as planned for the next cheap...
- `page.py`: The Energy flow page (/energyflow, Energy → Energy flow): sources flowing into where the energy went, as a Sankey drawing over the last day, week or month,...
- `tools.py`: The assistant's tool for this module, served over MCP (/mcp) and to Siri (/v1/ask).

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
