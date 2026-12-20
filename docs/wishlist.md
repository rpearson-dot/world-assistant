# Wishlist

A KitchenOwl list of things to look out for in **Aldi's Specialbuys** and the **Middle of Lidl**, and the **prices of
things at other shops** (any shop's product page you link). Anyone in the family
adds a wish in the KitchenOwl app (or on the Wishlist page, or by asking the assistant); World Assistant searches Aldi
and Lidl for each one and remembers every time something matched, so it can say what is coming or on sale now and,
for the rest, when each was last seen and last on sale.

## Setting it up

1. In the KitchenOwl app, add a list called **Wishlist** in the same household as the shopping list (or choose
   another list on the Wishlist page). It must not be the shopping list.
2. Add things to it: "Kamado BBQ", "Ski jacket", "Air fryer".
3. Open **Wishlist** in World Assistant, or wait for the next check.

An item's description in KitchenOwl can narrow it:

| Description | Means |
| --- | --- |
| `under £300` (or `max £300`, `£300`) | only count it at or under £300 |
| `must: kamado` | a product's name must have "kamado" (instead of every word of the item's name) |
| a link to the product at a shop | its price is read every morning (see Prices at other shops) |
| anything else | left alone |

A product counts when its name has every word of the item (or the `must` words). Some words stand in for each other:
bbq, barbecue and grill; tv and television; hoover and vacuum; jumper, sweater and knit. Accessories (a cover, a bag, spares) do not count unless the item asks for one: "Kamado BBQ" skips a
kamado grill cover, "Kamado cover" finds it. Tick an item off in KitchenOwl
once it is bought: what was seen is kept, and comes back if the item is added again.

## Prices at other shops

Every morning (about 08:13), and with **Check now**, World Assistant reads **each link** in a wish's description: the
shop's own product page. Paste one or more links into the item's description in KitchenOwl. A link to the product on
**PriceSpy** gives the lowest price across the shops it compares, the highest, and how many shops: often the single
most useful link. Without a link, a wish is only looked for at Aldi and Lidl: shops' own searches are not read (John
Lewis's robots.txt asks robots not to, and the others' carry no readable products).

### Suggestions from the shops' product lists

Most shops ask robots not to use their search, but publish a sitemap: the list of every product page, for search
engines. Every Sunday morning (and the first time prices are read after a shop is added) World Assistant reads those
of **John Lewis, Overclockers, Ebuyer, Box, M&S and Halfords** (John Lewis alone is about 250,000 links, 12 MB, half
a minute). Each wish then shows the products whose link has every word of its name, closest first, at most two a
shop and not from shops it already has a link to, each with **Track this**, which adds the link and reads its price
from then on. Ink, cartridges and other accessories are left out unless the wish asks for them.

Suggestions are only suggestions: nothing is tracked until you choose one, and a tracked product's own page is read
for its price, so if a sitemap ever fails, tracking carries on. Each shop's list is kept apart: a refresh that fails,
or finds under half as many products as that shop's last good list, keeps the last good one; the Wishlist page shows
each list's size, age and any failure, and you get a notification once one is over a week old.

    docker compose exec api python -m app.modules.wishlist.sources.wishlist.shop_index epson et 8500
    docker compose exec api python -m app.modules.wishlist.sources.wishlist.shop_index --refresh [johnlewis ebuyer …]

### The prices table

At the top of the Wishlist page, every product being tracked at a shop: the wish, the shop (with how many shops, for a
PriceSpy link), the price now (or out of stock), the change since a week ago (▼ down, ▲ up), the lowest seen and when,
and the last 30 days as a small line. One price a day is kept for each, from the morning check.

### Adding links without typing them

- **Ask the assistant:** "add the Epson ET-8500 to the wishlist with its John Lewis and PriceSpy links". It finds the
  product pages on the web and gives them to `wish_add`, which reads each before saving it (links it cannot price are
  said why) and adds them to the wish if it is already on the list.
- **Share from your phone:** make an iOS Shortcut once (below). Then, on a product's page in Safari, tap Share, then
  **Add to Wishlist**: the page is read, and its link added to the wish whose name it matches, or a new wish is made,
  named from the page.

The Shortcut (in the Shortcuts app; your phone needs to be on your tailnet):

1. New shortcut, named **Add to Wishlist**. In its details, turn on **Show in Share Sheet**, receiving **URLs** and
   **Safari web pages**.
2. Add **Get Contents of URL**: `https://<World Assistant's address>/v1/wishlist/share`, Method **POST**, Header
   `Authorization` = `Bearer <your API token>`, Request Body **JSON** with `url` = **Shortcut Input**.
3. Add **Get Dictionary Value** for `text` from **Contents of URL**, then **Show Notification** with it.

It answers "Added Epson EcoTank ET-8500 … to the wishlist: £599.99 at John Lewis." or why that page cannot be read.

Only these shops are read (tested from a home connection in December 2026: their product pages publish a
readable price, and robots.txt allows them), so a link can never make World Assistant ask anything else:

| Read | John Lewis, PriceSpy, EE, Cartridge Save, Epson UK, Overclockers, Ebuyer, Box, M&S, Sainsbury's, Waitrose, Halfords |
| --- | --- |
| Turn it away | Currys, Argos, Very, Ocado |
| No readable price | Wex, Scan, Fenwick, Tesco, Costco, Sigma Sports, Merlin Cycles |
| No usable sitemap or robots.txt | CEX, Chain Reaction, Wiggle, Evans Cycles, Tredz, Rutland Cycling, Leisure Lakes |

A link to any other shop is refused with that list. Adding a shop is a small change here, once it has been tested.
Pages are read with a plain request, robots.txt obeyed, a second apart.

You get a notification (kind **Wishlist prices**) when a wish's best price is at or under its `under £…` price, or
lower than any day before; each price once. The Wishlist page shows the best price now, each shop's price and stock.

To see what World Assistant reads from a page:

    docker compose exec api python -m app.modules.wishlist.sources.wishlist.pages https://www.johnlewis.com/-/p5552092

## When it checks

Wednesday and Saturday evening (about 18:40), before Aldi's new Specialbuys go on sale on Thursday and Sunday and
Lidl's on Thursday and Sunday too, and whenever you press **Check now** or add a wish. Each check is one search per
wish at each retailer, a second apart.

## What you see

- **Wishlist page:** each wish with what is coming (and from when) or on sale now, its price and a link; when it was
  last seen and last on sale; and every time it was seen.
- **Home Assistant:** `sensor.wa_wishlist_found` counts the wishes coming or on sale, with the details
  in its attributes, for an automation to tell you.
- **Assistant:** `wishlist`, `wish_add`, `wish_remove` (ticks it off in KitchenOwl) and `wishlist_check`.

"Last seen" can go back before the wishlist did: the retailers still list some past Specialbuys (sold out, with their
old on-sale date), and those count.

## How it works, and its limits

Neither Aldi nor Lidl has a public API. World Assistant reads the JSON searches their own websites use (Aldi's
in-store range, Lidl's whole range), gently and for personal use. They are unofficial, so when either changes its site
a check fails with a message saying so, and it needs fixing here. Nothing is ever bought or put in a basket.

To see exactly what each retailer sends:

    docker compose exec api python -m app.modules.wishlist.wishlist kamado bbq
