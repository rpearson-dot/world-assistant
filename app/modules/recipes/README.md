# Recipes from scans (`recipes`)

A recipe scanned from a book or a handwritten card read into a KitchenOwl recipe: every amount in grams (liquids too, by the book's UK, US or metric measures) so it scales, oven temperatures in °C, kept as a draft with its book and pages to check beside the scan before you send it.

Scan to World Assistant (recipe) at the printer, or set What is this? to A recipe on the Scans page. Needs a model chosen in the Inbox's settings (one that reads pictures for handwriting) and KitchenOwl set up on the Shopping page.

| | |
|---|---|
| Role | Processor: works from other data |
| Reads | scanned pages you mark as a recipe; a model, the one chosen on the Inbox page |
| Gives | recipe drafts in grams and °C, with their book and pages, to check on the Recipes page; notifications: a recipe ready to check, or not read |
| **Controls** | KitchenOwl: recipes you send (private to your household) |
| Needs | [inbox](../inbox/), [shopping](../shopping/) |
| Uses when there | [scans](../scans/) |
| Endpoints | `/v1/recipes`, `/recipes` |
| Scheduled jobs | `recipes_read` |
| Assistant tools | `recipes_to_check` |
| Plugs into | `home.today`, `assistant.tools` |

## Files

- `api.py`: Recipes from scans (module "recipes"; docs/recipes.md): a scanned document marked "This is a recipe" is read by the model, its amounts converted to grams...
- `convert.py`: A recipe's amounts in grams and its oven temperatures in °C, the way KitchenOwl can scale them.
- `page.py`: The Recipes page (Home and life): recipes read from scans, kept as drafts to check beside the scan and change, then sent to KitchenOwl. The page holds no...
- `read.py`: A recipe read from a scanned document, by the model chosen on the Inbox page, then converted (convert.py).
- `tools.py`: The assistant's Recipes tool: scanned recipes still to be read, checked or sent. It only reads.

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
