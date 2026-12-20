# Wishlist (`wishlist`)

A KitchenOwl list of things to look out for in Aldi's Specialbuys and the Middle of Lidl, and their prices at other shops.

Add a KitchenOwl list called "Wishlist". Reads Aldi's and Lidl's own website searches (unofficial, so they may need fixing when they change), once a day the price on product pages you link, and weekly the shops' product sitemaps, for suggestions

How to use it: [docs/wishlist.md](../../../docs/wishlist.md).

| | |
|---|---|
| Role | Source: fetches from outside |
| Reads | Aldi and Lidl special offers; Shops' product pages you link: prices; Shops' product sitemaps: suggestions |
| Gives | Home Assistant: wishlist matches; notifications: a wish at your price or its lowest yet |
| Keys | `kitchenowl_token` |
| Needs | [shopping](../shopping/) |
| Endpoints | `/v1/wishlist`, `/wishlist` |
| Scheduled jobs | `wishlist_check`, `wishlist_prices`, `shop_lists` |
| Assistant tools | `wishlist`, `wish_add`, `wish_remove`, `wishlist_check` |
| Plugs into | `assistant.tools` |

## Files

- `sources/wishlist/clients.py`: Aldi's and Lidl's own product search, read for the wishlist.
- `sources/wishlist/pages.py`: Prices from shops' own product pages, for wishes with a link to one.
- `sources/wishlist/shop_index.py`: Shops' product lists, from the sitemaps they publish for search engines, to suggest a wish's product page.
- `tools.py`: The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).
- `wishlist.py`: The wishlist: a KitchenOwl list of things to look out for in Aldi's Specialbuys and the Middle of Lidl, and the prices of things at other shops (a link to...
- `wishlist_page.py`: The Wishlist page: the family's KitchenOwl "Wishlist" list, looked for in Aldi's Specialbuys and the Middle of Lidl, with when each was last seen.

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
