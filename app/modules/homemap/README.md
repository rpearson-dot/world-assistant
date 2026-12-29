# Home map in the graph (`homemap`)

Your trips, vehicles and the places Home Assistant watches in the knowledge graph, with the road corridors and their events, fuel and charging, stations and stops, floods, power cuts and works, local events and the areas around them.

| | |
|---|---|
| Role | Output: gets things to you |
| Reads | Places, trips and vehicles; Road corridors and events; Fuel, charging, stations and stops; Floods, power cuts and works; Local events and areas |
| Gives | the knowledge graph: World Assistant's home map |
| Uses when there | [graph](../graph/), [nh](../nh/), [fuel](../fuel/), [tflstations](../tflstations/), [bus](../bus/), [ukpn](../ukpn/), [gridserve](../gridserve/), [floods](../floods/), [events](../events/), [boundary](../boundary/), [naptan](../naptan/), [vehicles](../vehicles/), [tflroads](../tflroads/) |
| Plugs into | `graph.rows`, `graph.tables` |

## Files

- `__init__.py`: World Assistant's home map in the knowledge graph (rows.py).
- `rows.py`: World Assistant's home map in the knowledge graph: your trips, vehicles and the places Home Assistant watches, and around them the road corridors and their...

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
