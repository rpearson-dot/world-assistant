# Products

World Assistant is one codebase, one image and one release, with several **products** built on a shared **core**. An
install chooses which products it runs; the rest are switched off.

| Product | What it is | Front door |
|---|---|---|
| **World Assistant** | The information that supports Home Assistant: energy, the car and charger, heating, the network, travel, the household | `/home` |
| **World Graph** | Who is behind a company, website or place, from public registers, and the graph of how it connects | `/graph` |
| **Bike Assistant** | Your bikes' parts, their wear from your rides, what is due | `/bikes` |

- **The core** is always on: people and sign-in, keys, settings and the module system, notifications, logs, updates and
  backups.
- **Shared modules** are outside data any product may use: postcodes and places, areas, stops, weather, floods, air
  quality and pollen, crime, food hygiene, what is on, routing, and the Here page. They are on wherever a product is.
- Which module is where: `app/products.py`.

## Choosing products
Set `WA_PRODUCTS` in `.env`, comma separated, then `docker compose up -d`:

```
WA_PRODUCTS=world-graph                    # World Graph on its own
WA_PRODUCTS=world-assistant,bike-assistant
```

Empty (the default) runs all of them, as every install did before products existed. The modules of a product that is
not installed are off whatever the Modules page says, and their pages leave the menu (so does any page whose module you
switch off at /modules). An install running one product shows that product's name in the bar, and one that does not run
World Assistant itself opens on its first product's front door. Their data stays in the database,
so adding the product back brings it back.

## How products stay apart
- A module may **need** (cannot work without) only the core, the shared modules, or its own product's modules. Another
  product's module it may only **use**: it copes without it, and hides what depends on it (`WA.has("enrich")` on a
  page). `tests/test_products.py` holds every module to this.
- A module calls another module's API only when it declares it, and reads another module's tables only when it declares
  it too, leaving out what is switched off (docs/module-sdk.md, `tests/test_module_tables.py`). `tests/test_module_cross_calls.py` checks the calls.
- So, for example, the Events page offers "Who is behind the venue" only with World Graph installed, Bike Assistant
  passes watched rides to World Assistant's road-event watching only when World Assistant is there, and the knowledge
  graph shows your home map only when World Assistant's modules are there to add it.

## Outside this repository
**Revision Assistant** and **Tariff Compare** are separate apps. Tariff Compare is the source of tariff data World
Assistant reads; Revision Assistant is to use the core's sign-in (Pocket ID, on trial: docs/pocket-id.md).
