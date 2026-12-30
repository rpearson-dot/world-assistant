# Tariff comparison (`tariffs`)

Your real half-hourly use priced at every tariff offered through a provider's API (today Octopus Energy; any other provider with one is added the same way) and any you add from a quote, as used and with your house battery moving use into each tariff's cheap windows, ranked, with the best import and export to move to.

Worked out only when you press Work it out again on Energy → Tariffs. Needs the Octopus module's meter readings (the account number and API key). Tariffs come from every provider with a public API (today Octopus Energy); other suppliers' are typed in by hand, or kept in Tariff Compare (give its address and token here and they are read each time a comparison is run, never on a timer)

| | |
|---|---|
| Role | Processor: works from other data |
| Reads | Octopus Energy's public tariffs |
| Keys | `tariffcompare_url`, `tariffcompare_token` (optional) |
| Uses when there | [octopus](../octopus/), [energyflow](../energyflow/), [inbox](../inbox/) |
| Endpoints | `/v1/tariffs`, `/tariffs` |
| Assistant tools | `best_tariff`, `tariff_verdict`, `bill_tariffs` |
| Plugs into | `assistant.tools`, `apps` |

## Files

- `api.py`: Tariff comparison (/v1/tariffs, the Energy → Tariffs tab): your real half-hourly consumption, from the Octopus module's meter readings, priced at each...
- `bill.py`: An energy bill in the inbox (emailed, pasted or scanned) compared in Tariff Compare: its own house's use and tariffs, which need not be this house's.
- `catalogue.py`: Octopus Energy's current tariffs for your region, from its public products API (no key): each product open to new customers (not business, not prepay, not...
- `page.py`: The tariffs page (/tariffs, a tab of Energy): the best tariff to move to, every tariff ranked on your own use at today's rates (as used, and with your...
- `price.py`: Pricing your real consumption at each tariff's rates today. Pure.
- `reshift.py`: Would moving to another tariff really save money once the house shifts its use to suit it? Pure.
- `tariffcompare.py`: Tariffs kept in Tariff Compare (https://github.com/rpearson-dot/tariffCompare), read when a comparison is run.
- `tools.py`: The assistant's tool for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
