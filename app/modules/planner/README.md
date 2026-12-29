# Home energy planner (`planner`)

When to charge the car (cheap rate, free hours, solar to spare), decided every five minutes beside Home Assistant's plan, and how predictable evening demand is from the weather.

In shadow until you turn on "act": it decides and keeps each decision, and only starts or stops the charger when told to (Auto, with the charger on World Assistant's OCPP). Reads Home Assistant

| | |
|---|---|
| Role | Processor: works from other data |
| Reads | Home Assistant: the house's use statistic, the plan, the charger and car sensors, the battery and grid entities |
| Gives | notifications: the planner's month; Home Assistant: the Car charging device (the decision and why, the car's battery, and its charge target, boost and low level, which Home Assistant can change) |
| **Controls** | the car charger: start and stop, only with "act" ticked and the switch on Auto |
| Uses when there | [octopus](../octopus/), [weather](../weather/), [ocpp](../ocpp/), [ovms](../ovms/), [solar](../solar/), [vehicles](../vehicles/), [ecodan](../ecodan/), [energyflow](../energyflow/) |
| Endpoints | `/v1/planner`, `/planner` |
| Scheduled jobs | `planner_tick`, `outlook_job`, `demand_job`, `planner_review` |
| Assistant tools | `charging_plan`, `evening_demand` |
| Plugs into | `assistant.tools`, `listen`, `unlisten` |

## Files

- `api.py`: The home energy planner (/v1/planner, the Energy → Planner tab).
- `charge.py`: When to charge the car: the decision World Assistant makes, in shadow beside Home Assistant's plan until it is trusted. Pure: given what is true now, the...
- `demand.py`: How predictable the house's evening demand is from the weather. Pure: given each day's evening kWh (16:00 to 19:00 by default) and the same evening's...
- `ha.py`: The car's charging in Home Assistant, over MQTT, as one device ("Car charging"): World Assistant's decision and why, the car's battery, and the settings...
- `hass.py`: Home Assistant reading for the planner: the core's (app.ha_stats), kept under this name for the planner's code.
- `loadplan.py`: The planner's view of every flexible load, in shadow: the car and the house battery (which the planner knows itself) and whatever other modules offer at...
- `outlook.py`: The planner's outlook for today and tomorrow: what needs power, when it would be cheapest to give it, how much that saves against just doing it now, and,...
- `outlook_api.py`: The planner's outlook (/v1/planner/outlook): where things stand now, what is expected today and tomorrow, what is worth moving and when (or one plain reason...
- `overview.py`: The planner page's picture: the stores as gauges, the rate, today and tomorrow, the next 48 hours, and the expected saving by day, week, month and year....
- `page.py`: The planner page (/planner, a tab of Energy): what World Assistant does with the car now and why, what charging cost month by month, and how predictable...
- `review.py`: The planner's month against what really happened: each month, what charging the car really cost and what it would have cost had the planner been in charge,...
- `tools.py`: The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
