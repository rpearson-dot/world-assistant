# Recipes from scans

A recipe scanned from a cookbook, a magazine or a handwritten card becomes a KitchenOwl recipe that scales: every
amount in grams, oven temperatures in °C, kept as a draft beside the scan until you send it.

Needs: the Scanned post module (or any scanned document in the inbox), a model chosen in the Inbox's settings (one that reads
pictures, for handwriting), and KitchenOwl set up on the Shopping page ([shopping.md](shopping.md)).

## 1. Scan it

The quickest way: at the printer choose Scan, Computer (WSD), then **World Assistant (recipe)**, one page after another.
It is on the panel whenever Recipes from scans is on; untick it in the scanner's settings on the Scans page if you do not
want it. They go straight to the Recipes page: never read as post,
no File card. A page with hardly any print (a handwritten card) is read by the picture-reading model, if one is chosen.

By email: send or forward it to the shared address with **Recipe:** at the start of the subject ("Recipe: Fox sauce"),
or **recipe** alone on the first line of your note, or to the address with **+recipe** after its name
(`home+recipe@...`). Only your own words count, never the subject of what you forward. What becomes a recipe:

- each attached PDF or photo: one recipe each;
- with nothing attached, a recipe web page the email links to (up to three): read from the recipe the site marks up for
  search engines, without the model, when it does (most recipe sites), with robots.txt obeyed; its address is the
  recipe's source in KitchenOwl;
- otherwise the email's own words.

On the Inbox page, paste or drop it with **This is: a recipe**.

Or scan or email it as post and change it afterwards: on the **Scans** or **Inbox** page, set **What is this?** to
**A recipe** (crop it first if the page holds more than the recipe: **Pages**, then **Crop**), or choose **It's a
recipe** on its File suggestion. It then belongs to the Recipes page: it leaves the list, its post suggestions are set
aside, and its pages are kept while a draft is there. **Forget** puts it back. A page with hardly any print is read as
handwriting by the picture-reading model, if one is chosen; or tick **Handwritten** on the draft and **Read the scan
again**.

The **Recipes** page (Food) then shows one step at a time: **Reading**, **Check**, **Send**.

Reading takes a minute or several a page on a CPU, one recipe at a time. A notification says when it is ready to check.
A reading that is cut off (a restart, or too slow) starts again by itself once; if that fails too, the page says why and
offers **Try again** or **Type it in myself**.

## 2. Check the draft

The scan is beside the recipe (folded away on a phone). **Things to check** come first: a weight that is a guess, an amount
that could not be read, a missing number of servings, and amounts that differ between the method and the list.

- **Ingredients**: as written, then what goes to KitchenOwl. Type your own amount there (e.g. `7 g`) to keep it; clear it
  to convert again.
- The list is compared with the print on the page. An amount the model left out is taken from there, and an ingredient it
  missed is added and marked. A fraction the scan did not show clearly (a small ½ can look like "%") is left for you to
  type: it is never guessed.
- **Method**: one step a line; oven temperatures are converted on saving.
- **Book, introduction, notes and tags** are folded away. The page's own running head or footer is read where it shows
  the book ("The page says"); choose the book, or add it with its **measures**.

**It was read badly** has **Read the scan again** (which replaces the recipe; the book and pages stay) and **Not a
recipe** (the scan goes back to the Scans page).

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

Under Admin, Modules, Recipes from scans, or the link at the foot of the page.

- **Measures for a recipe from no book**: UK, US or metric.
- **Fan oven**: take 20 °C off oven temperatures where the recipe does not give one for a fan oven (off by default).
- **Link ingredients in the method** (on by default).

The model is given only the scan's text (or pictures, for handwriting); a hosted model is used only if you allowed it on
the Inbox page. Nothing is sent to KitchenOwl until you press Send.
