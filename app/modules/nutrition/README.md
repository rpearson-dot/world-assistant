# Nutrition (`nutrition`)

Energy, fat, saturates, carbohydrate, sugars, fibre, protein and salt for a serving of each KitchenOwl recipe, and for the meals planned over the coming week, from the UK's food tables (McCance and Widdowson's), kept and worked out here.

Needs KitchenOwl set up on the Shopping page. The food tables are fetched from GOV.UK within a few minutes of turning it on.

| | |
|---|---|
| Role | Processor: works from other data |
| Reads | GOV.UK: McCance and Widdowson's food tables (CoFID); KitchenOwl: your recipes and meal planner |
| Gives | the nutrition of a serving of each recipe, and of the coming week's planned meals |
| Needs | [shopping](../shopping/) |
| Uses when there | [recipes](../recipes/) |
| Endpoints | `/v1/nutrition`, `/nutrition` |
| Scheduled jobs | `nutrition_foods` |
| Assistant tools | `nutrition_week`, `recipe_nutrition` |
| Plugs into | `assistant.tools` |

## Files

- `api.py`: Nutrition (module "nutrition"; docs/nutrition.md): what a serving of each KitchenOwl recipe holds, and of the meals planned for the coming week, from the...
- `foods.py`: The UK's food tables, and which food in them an ingredient is.
- `page.py`: The Nutrition page (Food): the week's planned meals a day at a time, and one recipe with how each ingredient was counted. The page holds no data; it calls...
- `sums.py`: A recipe's nutrition from its ingredients, and a week's from its planned meals. Pure: no database, no KitchenOwl.
- `tools.py`: The assistant's Nutrition tools: the coming week's planned meals, and one recipe. Both only read.

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
