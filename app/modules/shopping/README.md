# Shopping (`shopping`)

The family's KitchenOwl list, priced at Sainsbury's and Ocado.

Needs docker-compose.kitchenowl.yml, and docker-compose.supermarket.yml for prices (docs/shopping.md)

How to use it: [docs/shopping.md](../../../docs/shopping.md).

| | |
|---|---|
| Role | Processor: works from other data |
| Reads | KitchenOwl (your list); Sainsbury's and Ocado prices (the supermarket service) |
| Keys | `kitchenowl_token` |
| Endpoints | `/v1/shopping`, `/shopping` |
| Assistant tools | `shopping`, `add_to_list`, `price_list`, `send_to_basket`, `orders`, `tick_off_order`, `clear_list` |
| Plugs into | `home.today`, `assistant.tools`, `household.checks`, `apps` |

## Files

- `menu.py`: The week's menu, from KitchenOwl's own meal planner (recipes given a cooking date there).
- `shopping.py`: Shopping: the family's KitchenOwl list, priced at Sainsbury's and Ocado.
- `shopping_page.py`: The Shopping page: the family's KitchenOwl list, priced at Sainsbury's and Ocado, and the retailer logins.
- `tools.py`: The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
