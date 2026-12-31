"""A recipe's amounts in grams and its oven temperatures in °C, the way KitchenOwl can scale them.

KitchenOwl reads an ingredient's amount as a number and a metric unit ("200 g") or a plain count ("2"), and scales
those. So every weight and every measure becomes grams, liquids included, and counts (2 eggs, 1 onion) stay counts.

- Weights convert exactly: oz, lb, kg.
- Volumes (cups, pints, spoons, fl oz, ml) become millilitres by the book's measures (UK by default; US or metric if
  the book is), then grams by the ingredient's density from the table below. An ingredient not in the table takes the
  model's own estimate, or water's density for a liquid, and is marked *estimated* for you to check.
- Below 10 g nothing is rounded beyond 0.1 g (yeast, citric acid, rennet); then to 1 g, then 5 g from 100 g.
- Oven temperatures in the method (°F, gas marks) become °C, rounded to 5; with the fan option, 20 °C less where the
  recipe does not already say fan.
"""

from __future__ import annotations

import re
from fractions import Fraction
from typing import Any

# millilitres in each measure, by the book's measures
VOLUME = {
    "uk": {"tsp": 5.0, "tbsp": 15.0, "dsp": 10.0, "cup": 250.0, "fl oz": 28.41, "pint": 568.26, "quart": 1136.5,
           "gallon": 4546.1, "ml": 1.0, "cl": 10.0, "dl": 100.0, "l": 1000.0},
    "us": {"tsp": 4.93, "tbsp": 14.79, "dsp": 9.86, "cup": 236.59, "fl oz": 29.57, "pint": 473.18, "quart": 946.35,
           "gallon": 3785.4, "ml": 1.0, "cl": 10.0, "dl": 100.0, "l": 1000.0},
    "metric": {"tsp": 5.0, "tbsp": 15.0, "dsp": 10.0, "cup": 250.0, "fl oz": 28.41, "pint": 568.26, "quart": 1136.5,
               "gallon": 4546.1, "ml": 1.0, "cl": 10.0, "dl": 100.0, "l": 1000.0},
}  # fmt: skip
WEIGHT = {"g": 1.0, "kg": 1000.0, "mg": 0.001, "oz": 28.3495, "lb": 453.592}
# small measures with no exact volume, as millilitres
TINY = {"pinch": 0.31, "dash": 0.62, "smidgen": 0.16}
UNITS = {  # how a unit is written -> its name above
    "g": "g", "gram": "g", "grams": "g", "gr": "g", "gm": "g", "kg": "kg", "kilo": "kg", "kilos": "kg", "kilogram": "kg",
    "kilograms": "kg", "mg": "mg", "oz": "oz", "ounce": "oz", "ounces": "oz", "lb": "lb", "lbs": "lb", "pound": "lb",
    "pounds": "lb", "tsp": "tsp", "teaspoon": "tsp", "teaspoons": "tsp", "t": "tsp", "tbsp": "tbsp", "tbs": "tbsp",
    "tbl": "tbsp", "tablespoon": "tbsp", "tablespoons": "tbsp", "T": "tbsp", "dsp": "dsp", "dessertspoon": "dsp",
    "dessertspoons": "dsp", "cup": "cup", "cups": "cup", "c": "cup", "fl oz": "fl oz", "floz": "fl oz", "fl. oz": "fl oz",
    "fluid ounce": "fl oz", "fluid ounces": "fl oz", "pint": "pint", "pints": "pint", "pt": "pint", "quart": "quart",
    "quarts": "quart", "qt": "quart", "gallon": "gallon", "gallons": "gallon", "ml": "ml", "millilitre": "ml",
    "millilitres": "ml", "milliliter": "ml", "milliliters": "ml", "cl": "cl", "dl": "dl", "l": "l", "litre": "l",
    "litres": "l", "liter": "l", "liters": "l", "pinch": "pinch", "pinches": "pinch", "dash": "dash", "dashes": "dash",
    "smidgen": "smidgen", "stick": "stick", "sticks": "stick", "knob": "knob",
}  # fmt: skip
# grams per millilitre, by words in the ingredient's name (the first that fits; the more particular come first)
DENSITY = [
    ("icing sugar", 0.56), ("powdered sugar", 0.56), ("caster sugar", 0.85), ("brown sugar", 0.83), ("muscovado", 0.83),
    ("demerara", 0.9), ("granulated sugar", 0.85), ("sugar", 0.85), ("honey", 1.42), ("golden syrup", 1.4),
    ("maple syrup", 1.32), ("treacle", 1.4), ("molasses", 1.4), ("syrup", 1.35),
    ("self-raising flour", 0.53), ("self raising flour", 0.53), ("wholemeal flour", 0.55), ("bread flour", 0.55),
    ("strong flour", 0.55), ("cornflour", 0.54), ("cornstarch", 0.54), ("rice flour", 0.6), ("almond flour", 0.4),
    ("ground almonds", 0.4), ("flour", 0.53), ("cocoa", 0.42), ("oats", 0.38), ("porridge", 0.38), ("polenta", 0.68),
    ("semolina", 0.68), ("breadcrumbs", 0.25), ("desiccated coconut", 0.34), ("rice", 0.82), ("couscous", 0.73),
    ("lentils", 0.8), ("quinoa", 0.72),
    ("butter", 0.96), ("margarine", 0.96), ("lard", 0.92), ("ghee", 0.91), ("olive oil", 0.91), ("oil", 0.92),
    ("double cream", 1.0), ("single cream", 1.01), ("cream", 1.0), ("crème fraîche", 1.03), ("creme fraiche", 1.03),
    ("yoghurt", 1.03), ("yogurt", 1.03), ("buttermilk", 1.03), ("milk", 1.03), ("cheese", 0.45), ("parmesan", 0.4),
    ("water", 1.0), ("stock", 1.0), ("broth", 1.0), ("wine", 0.99), ("beer", 1.01), ("juice", 1.04), ("vinegar", 1.01),
    ("soy sauce", 1.15), ("ketchup", 1.14), ("mayonnaise", 0.95), ("tomato puree", 1.1), ("passata", 1.03),
    ("coconut milk", 0.97), ("egg", 1.03),
    ("table salt", 1.2), ("fine salt", 1.2), ("sea salt", 1.0), ("salt", 1.2), ("bicarbonate", 0.92), ("baking soda", 0.92),
    ("baking powder", 0.9), ("cream of tartar", 0.95), ("citric acid", 0.92), ("dried yeast", 0.62),
    ("fast-action yeast", 0.62), ("instant yeast", 0.62), ("yeast", 0.62), ("rennet", 1.03), ("gelatine", 0.7),
    ("cinnamon", 0.56), ("nutmeg", 0.47), ("paprika", 0.46), ("cumin", 0.48), ("turmeric", 0.6), ("ginger", 0.5),
    ("pepper", 0.5), ("mixed spice", 0.5), ("vanilla", 0.88), ("mustard", 1.05),
    ("chocolate chips", 0.6), ("raisins", 0.6), ("sultanas", 0.6), ("currants", 0.6), ("nuts", 0.55), ("peas", 0.6),
]  # fmt: skip
LIQUID = ("water", "stock", "broth", "wine", "beer", "juice", "milk", "cream", "vinegar", "rennet", "liquid")
STICK_G = 113.4  # a US stick of butter
VULGAR = {"½": "1/2", "⅓": "1/3", "⅔": "2/3", "¼": "1/4", "¾": "3/4", "⅛": "1/8", "⅜": "3/8", "⅝": "5/8", "⅞": "7/8",
          "⅕": "1/5", "⅙": "1/6"}  # fmt: skip
GAS = {"¼": 110, "1/4": 110, "½": 120, "1/2": 120, "1": 140, "2": 150, "3": 170, "4": 180, "5": 190, "6": 200,
       "7": 220, "8": 230, "9": 240, "10": 260}  # fmt: skip


def number(s: str) -> float | None:
    """'1½', '1 1/2', '0.5', '2,5', '¾' -> a number; a range '2-3' -> its first; None if there is none."""
    t = s.strip()
    for v, f in VULGAR.items():
        t = t.replace(v, " " + f)
    t = re.split(r"\s*(?:-|–|to)\s*(?=\d)", t, maxsplit=1)[0].strip().replace(",", ".")
    total = 0.0
    found = False
    for part in t.split():
        try:
            total += float(Fraction(part))
            found = True
        except (ValueError, ZeroDivisionError):
            break
    return total if found else None


def unit_of(u: str) -> str | None:
    u = (u or "").strip().rstrip(".")
    if not u:
        return None
    return UNITS.get(u) or UNITS.get(u.lower())


def density(name: str) -> float | None:
    n = (name or "").lower()
    return next((d for w, d in DENSITY if w in n), None)


def rounded(g: float) -> float:
    """Grams as a cook would weigh them: to 0.1 g below 10 g (never lose a gram of yeast or citric acid), 1 g below
    100 g, then 5 g."""
    if g < 10:
        return round(g, 1)
    if g < 100:
        return float(round(g))
    return float(round(g / 5) * 5)


def show(g: float) -> str:
    r = rounded(g)
    return f"{r:g} g" if r < 1000 else f"{r / 1000:g} kg" if r % 100 == 0 else f"{r:g} g"


def to_grams(quantity: str, unit: str, name: str, measures: str = "uk", model_grams: float | None = None) -> dict[str, Any]:
    """One ingredient: {grams, amount (KitchenOwl's description), estimated, how}. A count stays a count
    ({count: 2, amount: "2"}); with nothing to go on, the amount is kept as written for you to fix."""
    q = number(quantity) if quantity else None
    u = unit_of(unit)
    vol = VOLUME.get(measures, VOLUME["uk"])
    if u is None and not (unit or "").strip():
        if q is None:
            return {"grams": None, "amount": "", "estimated": False, "how": "no amount"}
        return {"grams": None, "count": q, "amount": f"{q:g}", "estimated": False, "how": "a count"}
    if q is None:
        q = 1.0 if u in TINY or u in ("knob",) else None
    if u in WEIGHT and q is not None:
        g = q * WEIGHT[u]
        return {"grams": g, "amount": show(g), "estimated": False, "how": f"{quantity} {unit}"}
    if u == "stick" and q is not None:
        g = q * STICK_G
        return {"grams": g, "amount": show(g), "estimated": "butter" not in name.lower(), "how": f"{quantity} stick (US)"}
    ml = None
    if q is not None and u in vol:
        ml = q * vol[u]
    elif q is not None and u in TINY:
        ml = q * TINY[u]
    if ml is not None:
        d = density(name)
        if d is not None:
            g = ml * d
            return {"grams": g, "amount": show(g), "estimated": False, "how": f"{quantity} {unit} ({measures.upper()}) of {name}"}
        if model_grams:
            return {"grams": model_grams, "amount": show(model_grams), "estimated": True, "how": "the model's estimate"}
        g = ml * 1.0
        return {"grams": g, "amount": show(g), "estimated": not any(w in name.lower() for w in LIQUID),
                "how": "as water (1 g a ml)"}  # fmt: skip
    if model_grams:
        return {"grams": model_grams, "amount": show(model_grams), "estimated": True, "how": "the model's estimate"}
    return {"grams": None, "amount": f"{quantity} {unit}".strip(), "estimated": True, "how": "not converted: please fix"}


TEMP_F = re.compile(r"(\d{3})\s*(?:°|º|deg(?:rees)?\.?)?\s*F\b(?:ahrenheit)?", re.IGNORECASE)
TEMP_C = re.compile(r"(\d{2,3})\s*(?:°|º|deg(?:rees)?\.?)\s*C\b(?:elsius|entigrade)?", re.IGNORECASE)
GAS_MARK = re.compile(r"gas(?:\s*mark)?\s*(\d{1,2}|¼|½|1/4|1/2)", re.IGNORECASE)
FAN = re.compile(r"\bfan\b", re.IGNORECASE)


def five(c: float) -> int:
    return int(round(c / 5) * 5)


def oven(text: str, fan: bool = False, says_fan: bool = False) -> str:
    """A method step with its oven temperatures in °C (°F and gas marks converted, rounded to 5). With fan, 20 °C less
    unless the recipe already says fan."""
    cut = 20 if fan and not says_fan else 0
    out = TEMP_F.sub(lambda m: f"{five((int(m.group(1)) - 32) * 5 / 9) - cut}°C", text)
    out = GAS_MARK.sub(lambda m: f"{GAS.get(m.group(1), 180) - cut}°C" if m.group(1) in GAS else m.group(0), out)
    if cut and out == text:  # already in °C
        out = TEMP_C.sub(lambda m: f"{int(m.group(1)) - cut}°C", out)
    elif cut:
        out = TEMP_C.sub(lambda m: m.group(0), out)
    return out + (" (fan)" if cut and out != text and "(fan)" not in out else "")


def pill(name: str) -> str:
    """KitchenOwl's reference to an ingredient in the method ("@plain_flour"): it shows the scaled amount."""
    return "@" + re.sub(r"\s+", "_", name.strip().lower())


def with_pills(step: str, names: list[str]) -> str:
    """A step with the first mention of each ingredient (four letters or more) linked as KitchenOwl does."""
    for n in sorted({n for n in names if len(n) >= 4}, key=len, reverse=True):
        m = re.search(rf"(?<![@\w]){re.escape(n)}(?!\w)", step, re.IGNORECASE)
        if m:
            step = step[: m.start()] + pill(n) + step[m.end():]
    return step


AMOUNT_IN_STEP = re.compile(r"(\d+(?:[.,]\d+)?|[½¼¾⅓⅔])\s*(g|kg|ml|l|oz|lb|tsp|tbsp|cups?|fl oz)\b\.?\s+(?:of\s+)?(?:the\s+)?", re.IGNORECASE)


def checks(ingredients: list[dict], steps: list[str], measures: str = "uk") -> list[str]:
    """Where the method gives an ingredient a different amount from the list ("30g of vegetable oil" against 50 g): the
    model may have put an amount on the wrong line, or the book differs. For you to check before sending."""
    out: list[str] = []
    for step in steps:
        for m in AMOUNT_IN_STEP.finditer(step):
            rest = step[m.end():].lower()
            ing = next((i for i in sorted(ingredients, key=lambda i: -len(i.get("name") or ""))
                        if i.get("name") and rest.startswith(i["name"].lower())), None)  # fmt: skip
            if ing is None or not isinstance(ing.get("grams"), int | float):
                continue
            said = to_grams(m.group(1), m.group(2), ing["name"], measures).get("grams")
            if said and abs(said - ing["grams"]) > max(1.0, 0.1 * max(said, ing["grams"])):
                line = f"{ing['name']}: {show(ing['grams'])} in the ingredients, {m.group(1)} {m.group(2)} in the method"
                if line not in out:
                    out.append(line)
    return out


_QTY = r"(?P<q>(?:\d+(?:[.,]\d+)?(?:\s*/\s*\d+)?|[½⅓⅔¼¾⅛⅜⅝⅞⅕⅙])(?:\s*(?:\d+\s*/\s*\d+|[½⅓⅔¼¾⅛⅜⅝⅞⅕⅙]))?(?:\s*(?:-|–|to)\s*\d+(?:[.,]\d+)?)?)"
_UNIT = "|".join(sorted((re.escape(u) for u in UNITS if len(u) > 1 or u in ("g", "l")), key=len, reverse=True))
_LINE = re.compile(rf"^\s*{_QTY}?\s*(?:(?P<u>{_UNIT})\b\.?)?\s*(?:of\s+)?(?P<rest>.+?)\s*$", re.IGNORECASE)


def parse_line(line: str) -> dict[str, Any]:
    """An ingredient as a recipe site writes it ("200g plain flour, sifted", "2 tbsp olive oil", "1 large onion") as
    quantity, unit, name and note."""
    s = re.sub(r"\s+", " ", line or "").strip()
    optional = bool(re.search(r"\(?\boptional\b\)?", s, re.IGNORECASE))
    s = re.sub(r"\s*\(?\boptional\b\)?", "", s, flags=re.IGNORECASE).strip(" ,")
    m = _LINE.match(s)
    if not m:
        return {"quantity": "", "unit": "", "name": s[:120], "note": "", "optional": optional}
    q, u, rest = (m.group("q") or "").strip(), (m.group("u") or "").strip(), m.group("rest")
    if u and not q:  # "pinch of salt" reads as a unit with no number: one of it
        q = "1"
    if not q:
        u = ""
        rest = s
    name, _, note = rest.partition(",")
    paren = re.search(r"\(([^)]*)\)", name)
    if paren:
        note = ", ".join(x for x in (paren.group(1).strip(), note.strip()) if x)
        name = (name[: paren.start()] + name[paren.end():]).strip()
    return {"quantity": q, "unit": u, "name": name.strip()[:120], "note": note.strip()[:200], "optional": optional}


# --- the model's list against the page ---------------------------------------------------------------------------------

EACH = ("each", "whole", "piece", "pieces", "no", "no.", "count", "unit", "units", "item", "items")  # units that are only a count
_MEASURED = re.compile(r"\b(level|rounded|heaped|scant|generous)\s+(?=(?:tsp|tbsp|tbs|dsp|cups?|teaspoons?|tablespoons?|dessertspoons?)\b)", re.IGNORECASE)
_SPOON = r"(?:tsp|tbsp|tbs|dsp|cups?|teaspoons?|tablespoons?|dessertspoons?|fl oz|pints?|oz|lb)\b"
# a fraction the scan did not show clearly: Tesseract writes a small ½ or ¾ as "%", so which it was is not known
_SMUDGED = re.compile(rf"^\W*(?:\d\s?)?%\W*(?=(?:(?:level|rounded|heaped|scant|generous)\s+)?{_SPOON})", re.IGNORECASE)
_NOT_ONE = re.compile(r"^\d+\s*(?:[.)]\s+[A-Z]|cm\b|mm\b|min|hour|hr|°|[x×]\s*\d+\s*cm|%\s)", re.IGNORECASE)
UNCLEAR = "the amount could not be read: see the scan"
ADDED = "added from the page: the model left it out"


def page_line(line: str) -> dict[str, Any] | None:
    """A line of the page as an ingredient ("1 level tbsp baking powder"), when it starts with an amount: `smudged`
    when that amount is a fraction the scan did not show clearly."""
    s = re.sub(r"\s+", " ", line).strip(" •*·-–|")
    if not 4 <= len(s) <= 120 or _NOT_ONE.match(s):
        return None
    smudged = bool(_SMUDGED.match(s))
    s = _SMUDGED.sub("", s)
    how = _MEASURED.search(s)
    p = parse_line(("1 " if smudged else "") + _MEASURED.sub("", s, count=1))
    if not p["quantity"] or not re.search(r"[A-Za-z]{3}", p["name"]):
        return None
    if how:
        p["note"] = ", ".join(x for x in (how.group(1).lower(), p["note"]) if x)
    return {**p, "quantity": "" if smudged else p["quantity"], "smudged": smudged}


def _stems(s: str) -> set[str]:
    return {w[:-1] if w.endswith("s") and len(w) > 4 else w for w in re.findall(r"[a-zà-ÿ]{3,}", (s or "").lower())} - {"for", "and", "the", "with", "from"}


def against_page(ings: list[dict[str, Any]], words: str) -> list[dict[str, Any]]:
    """The model's ingredients checked against the page's own lines. An amount it left out, or put in the wrong place, is
    taken from the line; a fraction that cannot be made out is left for you, never guessed; and a line of the list it
    missed altogether is added. Only for print: lines with an amount in front, beside others that matched."""
    lines = [(n, p) for n, ln in enumerate(x for x in (words or "").split("\n") if x.strip()) if (p := page_line(ln))]
    found: dict[int, int] = {}  # ingredient -> index in lines
    for need in (1.0, 0.5):
        for k, i in enumerate(ings):
            mine = _stems(i.get("name") or "")
            if k in found or not mine:
                continue
            best = None
            for j, (_, p) in enumerate(lines):
                if j in found.values():
                    continue
                theirs = _stems(p["name"] + " " + p["note"])
                share = len(mine & theirs) / len(mine)
                if share >= need and (best is None or share > best[0]):
                    best = (share, j)
            if best:
                found[k] = best[1]
    out = [dict(i) for i in ings]
    for k, j in found.items():
        i, p = out[k], lines[j][1]
        if p["smudged"]:
            i.update(quantity="", unit=p["unit"], grams_estimate=None, flag=UNCLEAR)
        elif not i.get("quantity"):
            i.update(quantity=p["quantity"], unit=p["unit"], grams_estimate=None)
        if p["note"] and not i.get("note") and p["note"].split(",")[0] in ("level", "rounded", "heaped", "scant", "generous"):
            i["note"] = p["note"].split(",")[0]
    # the list itself: the longest run of lines that matched, a few lines apart at most
    runs: list[list[int]] = []
    for j in sorted(found.values()):
        if runs and lines[j][0] - lines[runs[-1][-1]][0] <= 4:
            runs[-1].append(j)
        else:
            runs.append([j])
    run = max(runs, key=len, default=[])
    if len(run) < 3:
        return out
    first, last = run[0], run[-1]
    while last + 1 < len(lines) and lines[last + 1][0] == lines[last][0] + 1 and lines[last + 1][1]["unit"]:
        last += 1
    while first > 0 and lines[first - 1][0] == lines[first][0] - 1 and lines[first - 1][1]["unit"]:
        first -= 1
    place = {j: k for k, j in found.items()}
    add = []
    for j in range(first, last + 1):
        if j in place:
            continue
        p = lines[j][1]
        after = next((place[b] for b in range(j - 1, -1, -1) if b in place), -1)
        add.append((after, {"group": out[after]["group"] if after >= 0 else "", "quantity": p["quantity"], "unit": p["unit"], "name": p["name"], "note": p["note"],
                            "optional": p["optional"], "grams_estimate": None, "flag": f"{ADDED}, and {UNCLEAR}" if p["smudged"] else ADDED}))  # fmt: skip
    for after, i in reversed(add):
        out.insert(after + 1, i)
    return out


def _minutes(v: Any) -> int | None:
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:\d+S)?", str(v or "").strip(), re.IGNORECASE)
    if not m or not any(m.groups()):
        return None
    d, h, mi = (int(x or 0) for x in m.groups())
    return d * 1440 + h * 60 + mi


def _steps(v: Any) -> list[str]:
    out: list[str] = []
    for x in v if isinstance(v, list) else [v]:
        if isinstance(x, str):
            out += [t.strip() for t in re.split(r"\n+", x) if t.strip()]
        elif isinstance(x, dict) and x.get("@type") == "HowToSection":
            out += _steps(x.get("itemListElement") or [])
        elif isinstance(x, dict):
            t = str(x.get("text") or x.get("name") or "").strip()
            if t:
                out.append(t)
    return out


def schema_recipe(html: str) -> dict[str, Any] | None:
    """The schema.org Recipe a page carries in its JSON-LD (most recipe sites do), in the shape the model answers in, or
    None."""
    import html as h
    import json

    for block in re.findall(r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", html, re.IGNORECASE | re.DOTALL):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        stack = data if isinstance(data, list) else [data]
        while stack:
            d = stack.pop(0)
            if not isinstance(d, dict):
                continue
            t = d.get("@type")
            if t == "Recipe" or (isinstance(t, list) and "Recipe" in t):
                y = d.get("recipeYield")
                y = y[0] if isinstance(y, list) and y else y
                serves = re.search(r"\d+", str(y or ""))
                author = d.get("author")
                author = (author[0] if isinstance(author, list) and author else author) or {}
                tags = [x.strip() for x in str(d.get("keywords") or "").split(",") if x.strip()][:6]
                return {"title": h.unescape(str(d.get("name") or "")).strip(), "intro": h.unescape(str(d.get("description") or "")).strip()[:1500],
                        "servings": int(serves.group()) if serves else None, "servings_text": str(y or "")[:80],
                        "prep_minutes": _minutes(d.get("prepTime")), "cook_minutes": _minutes(d.get("cookTime")),
                        "total_minutes": _minutes(d.get("totalTime")),
                        "ingredients": [parse_line(h.unescape(str(x))) for x in d.get("recipeIngredient") or [] if str(x).strip()],
                        "steps": [h.unescape(x) for x in _steps(d.get("recipeInstructions"))],
                        "author": str(author.get("name") or "") if isinstance(author, dict) else str(author), "tags": tags}  # fmt: skip
            stack += d.get("@graph") or []
    return None
