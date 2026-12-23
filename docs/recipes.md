# Recipes from scans

A recipe scanned from a cookbook, a magazine or a handwritten card becomes a KitchenOwl recipe that scales: every
amount in grams, oven temperatures in °C, kept as a draft beside the scan until you send it.

Needs: the Scanned post module (or any scanned document in the inbox), a model chosen on the Inbox page (one that reads
pictures, for handwriting), and KitchenOwl set up on the Shopping page ([shopping.md](shopping.md)).

## 1. Scan it

The quickest way: tick **Offer "World Assistant (recipe)" on the printer** on the Scans page once, then scan recipes to
that name on the printer's panel (Scan, then Computer (WSD)). They go straight to the Recipes page: never read as post,
no File card. A page with hardly any print (a handwritten card) is read by the picture-reading model, if one is chosen.

Or scan to World Assistant as post and mark it afterwards:

Scan the page on the printer as usual (World Assistant, or World Assistant (high resolution)). On the **Scans** page,
crop it first if the page holds more than the recipe (**Pages**, then **Crop**), then choose **This is a recipe** on it (or **It's a recipe** on
its File suggestion). The scan then belongs to the Recipes page: it leaves Scanned documents, its post suggestions are
set aside, and its pages are kept while the draft is there. **Forget** puts it back on the Scans page. Tick **Handwritten** first for a card in someone's hand: each page is then read by the
vision model, as Tesseract reads handwriting badly. A page takes a minute or several on a CPU; the draft appears on the
**Recipes** page (Home and life) when it is read.

## 2. Check the draft

The scan is on the left, the recipe on the right:

- **Ingredients**: the amount and unit as written, and what goes to KitchenOwl. Type your own amount (e.g. `7 g`) to keep
  it; clear it to convert again. **Check** marks a weight that came from the model's estimate, or from water's density,
  because the ingredient is not in the table.
- **Where it is from**: the book and pages. The page's own running head or footer is read where it shows them
  ("The page says"); choose the book, or add it (title, author, publisher, year, ISBN and its **measures**).
- **Method**: one step a line as written; oven temperatures are converted on saving. **As KitchenOwl will show it** is
  below.

**Read the scan again** replaces the recipe (the book and pages stay). **Forget** drops the draft, not the scan.

## 3. Send it

**Send to KitchenOwl** makes a recipe private to your household (an ingredient listed twice, such as flour for the dough
and for dusting, is one item with the grams added up, as KitchenOwl holds each once): servings as its yield (KitchenOwl scales by it), the
times, the book, author and page as its source, the ingredients with their grams, and the method as a numbered list with
each ingredient linked, so KitchenOwl shows its scaled amount there too. Sending again updates the same recipe.

## How amounts are converted

| | |
|---|---|
| Weights | oz 28.35 g, lb 453.6 g, exactly |
| Volumes (UK, the default) | tsp 5 ml, tbsp 15 ml, dsp 10 ml, cup 250 ml, fl oz 28.4 ml, pint 568 ml |
| Volumes (US) | tsp 4.93 ml, tbsp 14.8 ml, cup 237 ml, fl oz 29.6 ml, pint 473 ml, stick of butter 113 g |
| Volumes (metric) | as UK; a cup is 250 ml |
| Millilitres to grams | by the ingredient (flour 0.53 g a ml, caster sugar 0.85, milk 1.03, oil 0.92, salt 1.2, yeast 0.62 and so on); liquids too |
| Pinch, dash | 0.31 ml, 0.62 ml |
| Counts | 2 eggs, 1 onion: stay counts |
| Rounding | to 0.1 g below 10 g (yeast, citric acid, rennet are never lost), 1 g below 100 g, then 5 g |
| Ovens | °F and gas marks to °C, to the nearest 5 |

A book's measures decide what its cups, pints and spoons weigh. A recipe from no book uses the setting (UK unless you
change it). Changing either converts the drafts again.

## Settings

- **Measures for a recipe from no book**: UK, US or metric.
- **Fan oven**: take 20 °C off oven temperatures where the recipe does not give one for a fan oven (off by default).
- **Link ingredients in the method** (on by default).

The model is given only the scan's text (or pictures, for handwriting); a hosted model is used only if you allowed it on
the Inbox page. Nothing is sent to KitchenOwl until you press Send.
