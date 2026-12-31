# Nutrition

What a serving of each KitchenOwl recipe holds, and of the meals planned for the coming week: energy, fat, saturates,
carbohydrate, sugars, fibre, protein and salt.

Turn it on or off under **Admin → Modules** (group: Meals). It needs KitchenOwl, set up on the Shopping page. An
administrator has the **Nutrition** page under **Food** from the start; anyone else adds it to their own menu ([menu.md](menu.md)).

## Where the figures come from

McCance and Widdowson's *The Composition of Foods Integrated Dataset*, the UK's own food tables: about 2,900 foods, per
100 g. World Assistant fetches the spreadsheet from GOV.UK within a few minutes of the module being turned on, keeps it in
its database, and looks for a newer one every 90 days. Everything is worked out on your server: nothing about your meals
is sent anywhere.

Contains public sector information licensed under the
[Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/).

## The week

One serving of each meal on KitchenOwl's planner, for seven days from today, with the average of the days that have a
meal. It is what is **planned**: breakfasts, packed lunches and snacks are not in it, and it does not say what anyone ate.
"At least" means some ingredients of that day are not counted.

The percentages are of an adult's daily reference intake, as on the front of food packets (2,000 kcal, 70 g fat, 20 g
saturates, 260 g carbohydrate, 90 g sugars, 50 g protein, 6 g salt), and the UK's 30 g of fibre. They are a yardstick, not a
target, and do not suit children.

## A recipe

Search for one, or tap a meal in the week. It says how many of its ingredients are covered. Tap an ingredient to put it
right; the choice is kept for every recipe that has it.

| It says | What to do |
|---|---|
| matched by name | Check it. **These matches are right** accepts them all |
| Which food is it? | Choose one from the tables, or type the packet's figures per 100 g |
| What does one weigh? | Give the grams, for amounts such as "1 celeriac" or "2 tins" |
| No amount in the recipe | Give it an amount in KitchenOwl, or leave it out |
| too little to matter | Nothing: under 5 g of a spice or flavouring the tables have no energy figure for |

Only what is plainly the same food is matched for you. "Almond milk" is not matched to milk, and stock cubes have no
figures in the tables, so both ask.

## How near the truth it is

An estimate, not a label. Foods vary; a "typical weight" (50 g for an egg, 150 g for an onion) may not be yours; fat left
in the pan and marinade poured away still count. The tables give carbohydrate and sugars as monosaccharides, which reads a
little higher than a packet. Fibre is AOAC, or 1.33 times the older NSP figure where that is all there is. An ingredient
whose fibre or salt is not known is listed under the figures. Optional ingredients and water are left out.
