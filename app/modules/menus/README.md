# Menus (`menus`)

A meal of courses for a number of guests, made of your KitchenOwl recipes (any of them a side at a smaller portion): a menu card and a cooking schedule to print, worked back from when the first course is served, with preparation done ahead and time to eat each course; and its dishes on KitchenOwl's planner and shopping list.

Needs KitchenOwl set up on the Shopping page.

| | |
|---|---|
| Role | Processor: works from other data |
| Reads | KitchenOwl: your recipes |
| Gives | menus of courses for a number of guests, a menu card and a cooking schedule to print |
| **Controls** | KitchenOwl: the meal planner and shopping list, when you put a menu there |
| Needs | [shopping](../shopping/) |
| Endpoints | `/v1/menus`, `/menus` |
| Assistant tools | `menu` |
| Plugs into | `assistant.tools` |

## Files

- `api.py`: Menus (module "menus"; docs/menus.md): a meal of courses for a number of guests, made of your KitchenOwl recipes, any of them a side at a smaller portion....
- `page.py`: The Menus page (Home and life), laid out like KitchenOwl: a menu's courses as rows of dish cards, each a KitchenOwl recipe at the servings the guests need;...
- `plan.py`: A menu's amounts for its guests, and its cooking schedule, worked back from when the first course is served.
- `tools.py`: The assistant's Menus tool: what a menu is and when to start cooking. It only reads.

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
