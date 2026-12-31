"""The UK's food tables, and which food in them an ingredient is.

McCance and Widdowson's Composition of Foods Integrated Dataset (CoFID; Crown copyright, Open Government Licence v3.0) is
a spreadsheet on GOV.UK: some 2,900 foods, each per 100 g. It is downloaded from there and kept in the database, so
nothing about your meals goes anywhere. In it "Tr" is a trace (nothing here) and "N" is an amount that matters but is
not known, which is kept as not known, never as nothing. Carbohydrate and sugars are as monosaccharides, so they are a
little higher than on a packet. Fibre is AOAC; where only the older NSP figure is given, 1.33 times that. Salt is 2.5
times the sodium.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlparse

import httpx

from app import xlsx as X

CONTENT = "https://www.gov.uk/api/content/government/publications/composition-of-foods-integrated-dataset-cofid"
MAX_BYTES = 20 << 20
# name -> (sheet, the header without spaces or signs)
COLUMNS = {
    "kcal": ("prox", ("energykcalkcal", "energykcal")), "protein": ("prox", ("proteing",)), "fat": ("prox", ("fatg",)),
    "saturates": ("prox", ("satdfa100gfdg", "satdfa100gfoodg")), "carbs": ("prox", ("carbohydrateg",)),
    "sugars": ("prox", ("totalsugarsg",)), "fibre": ("prox", ("aoacfibreg",)), "nsp": ("prox", ("nspg",)), "sodium": ("inorg", ("sodiummg",)),
}  # fmt: skip
NUTRIENTS = ("kcal", "fat", "saturates", "carbs", "sugars", "fibre", "protein", "salt")


def value(s: str) -> float | None:
    """A figure in the tables: "Tr" is 0, "N" and an empty cell are not known, "(0.5)" is an estimate and used."""
    t = (s or "").strip().strip("()").lstrip("<").strip()
    if t.lower() == "tr":
        return 0.0
    try:
        v = float(t)
    except ValueError:
        return None
    return v if 0 <= v < 100_000 else None


def parse(data: bytes) -> list[dict[str, Any]]:
    """The foods in the spreadsheet: {code, name, grp, and each of NUTRIENTS per 100 g or None}. Raises ValueError when it
    does not look like the tables, so a changed file never half loads."""
    tables: dict[str, list[dict[str, str]]] = {}
    for name, rows in X.sheets(data).items():
        for want in ("prox", "inorg"):
            if want in name.lower() and want not in tables:
                tables[want] = X.table(rows, ("foodcode", "foodname"))
    if not tables.get("prox") or not tables.get("inorg"):
        raise ValueError("the spreadsheet has no Proximates and Inorganics sheets")
    cols: dict[str, str] = {}
    for k, (sheet, heads) in COLUMNS.items():
        got = next((h for h in heads if h in tables[sheet][0]), None)
        if got is None:
            raise ValueError(f"the spreadsheet has no column for {k}")
        cols[k] = got
    code = re.compile(r"\d{2}-\d{3,4}")
    sodium = {r["foodcode"]: value(r.get(cols["sodium"], "")) for r in tables["inorg"] if code.fullmatch(r.get("foodcode", ""))}
    out: dict[str, dict[str, Any]] = {}
    for r in tables["prox"]:
        c = r.get("foodcode", "")
        if not code.fullmatch(c) or not r.get("foodname"):
            continue
        v = {k: value(r.get(cols[k], "")) for k in COLUMNS if k != "sodium"}
        nsp = v.pop("nsp")
        if v["fibre"] is None and nsp is not None:
            v["fibre"] = round(nsp * 1.33, 2)
        na = sodium.get(c)
        out[c] = {"code": c, "name": r["foodname"][:300], "grp": r.get("group", "")[:8], **v, "salt": None if na is None else round(na * 2.5 / 1000, 3)}
    if len(out) < 1000:
        raise ValueError(f"only {len(out)} foods were found in the spreadsheet")
    return list(out.values())


async def fetch(client: httpx.AsyncClient) -> tuple[str, list[dict[str, Any]]]:
    """The tables as GOV.UK publishes them now: (the file's address, its foods)."""
    r = await client.get(CONTENT)
    r.raise_for_status()
    for a in (r.json().get("details") or {}).get("attachments") or []:
        url, title = str(a.get("url") or ""), str(a.get("title") or "").lower()
        if not url.lower().endswith(".xlsx") or "old" in title or "oldfoods" in url.lower():
            continue
        u = urlparse(url)
        if u.scheme != "https" or not (u.hostname or "").endswith((".gov.uk",)):
            continue
        async with client.stream("GET", url) as f:
            f.raise_for_status()
            data = bytearray()
            async for b in f.aiter_bytes():
                data += b
                if len(data) > MAX_BYTES:
                    raise ValueError("the spreadsheet is larger than expected")
        return url, parse(bytes(data))
    raise ValueError("GOV.UK's page has no spreadsheet of the food tables")


# --- which food an ingredient is ---------------------------------------------------------------------------------------

# how a cook writes it -> how the tables do (the start of the food's name). Only what is plainly the same food.
SAME = {
    "plain flour": "Flour, wheat, white, plain", "flour": "Flour, wheat, white, plain", "self raising flour": "Flour, wheat, white, self raising",
    "bread flour": "Flour, wheat, bread/strong, white", "strong white flour": "Flour, wheat, bread/strong, white", "strong white bread flour": "Flour, wheat, bread/strong, white",
    "white bread flour": "Flour, wheat, bread/strong, white", "wholemeal flour": "Flour, wheat, wholemeal", "cornflour": "Flour, corn", "rice flour": "Flour, rice",
    "gram flour": "Flour, gram", "rye flour": "Flour, rye", "butter": "Butter, salted", "salted butter": "Butter, salted", "unsalted butter": "Butter, unsalted",
    "caster sugar": "Sugar, white", "sugar": "Sugar, white", "white sugar": "Sugar, white", "granulated sugar": "Sugar, white", "golden caster sugar": "Sugar, white",
    "icing sugar": "Sugar, icing", "brown sugar": "Sugar, brown", "light brown sugar": "Sugar, brown", "dark brown sugar": "Sugar, brown",
    "soft light brown sugar": "Sugar, brown", "soft dark brown sugar": "Sugar, brown", "soft brown sugar": "Sugar, brown", "muscovado sugar": "Sugar, brown",
    "light muscovado sugar": "Sugar, brown", "dark muscovado sugar": "Sugar, brown", "demerara sugar": "Sugar, Demerara", "golden syrup": "Syrup, golden",
    "black treacle": "Treacle, black", "treacle": "Treacle, black", "honey": "Honey", "egg": "Eggs, chicken, whole, raw", "egg yolk": "Eggs, chicken, yolk, raw",
    "egg white": "Eggs, chicken, white, raw", "milk": "Milk, semi-skimmed, pasteurised, average", "semi skimmed milk": "Milk, semi-skimmed, pasteurised, average",
    "whole milk": "Milk, whole, pasteurised, average", "full fat milk": "Milk, whole, pasteurised, average", "skimmed milk": "Milk, skimmed, pasteurised, average",
    "condensed milk": "Milk, condensed, whole, sweetened", "evaporated milk": "Milk, evaporated, whole", "double cream": "Cream, fresh, double",
    "single cream": "Cream, fresh, single", "whipping cream": "Cream, fresh, whipping", "clotted cream": "Cream, fresh, clotted", "creme fraiche": "Creme fraiche, full fat",
    "half fat creme fraiche": "Creme fraiche, half fat", "greek yogurt": "Yogurt, Greek style, plain", "natural yogurt": "Yogurt, whole milk, plain",
    "plain yogurt": "Yogurt, whole milk, plain", "cheddar": "Cheese, Cheddar, English", "cheddar cheese": "Cheese, Cheddar, English", "mature cheddar": "Cheese, Cheddar, English", "cocoa": "Cocoa powder", "cocoa powder": "Cocoa powder", "dark chocolate": "Chocolate, plain",
    "plain chocolate": "Chocolate, plain", "milk chocolate": "Chocolate, milk", "white chocolate": "Chocolate, white", "baking powder": "Baking powder",
    "bicarbonate of soda": "Bicarbonate of soda", "salt": "Salt", "sea salt": "Salt", "table salt": "Salt", "olive oil": "Oil, olive", "extra virgin olive oil": "Oil, olive",
    "vegetable oil": "Oil, vegetable", "neutral oil": "Oil, vegetable", "oil": "Oil, vegetable", "sunflower oil": "Oil, sunflower", "rapeseed oil": "Oil, rapeseed",
    "sesame oil": "Oil, sesame", "coconut oil": "Oil, coconut", "groundnut oil": "Oil, peanut", "vinegar": "Vinegar", "white wine vinegar": "Vinegar", "red wine vinegar": "Vinegar",
    "cider vinegar": "Vinegar", "malt vinegar": "Vinegar", "onion": "Onions, raw", "red onion": "Onions, raw", "white onion": "Onions, raw", "shallot": "Onions, raw",
    "garlic": "Garlic, raw", "garlic clove": "Garlic, raw", "clove garlic": "Garlic, raw", "clove of garlic": "Garlic, raw", "carrot": "Carrots, old, raw",
    "potato": "Potatoes, old, raw", "new potato": "Potatoes, new and salad", "sweet potato": "Sweet potato, raw", "tomato": "Tomatoes, standard, raw",
    "cherry tomato": "Tomatoes, cherry, raw", "chopped tomato": "Tomatoes, canned, whole contents", "tinned tomato": "Tomatoes, canned, whole contents",
    "canned tomato": "Tomatoes, canned, whole contents", "plum tomato": "Tomatoes, canned, whole contents", "tomato puree": "Tomato puree", "tomato paste": "Tomato puree",
    "tomato ketchup": "Tomato ketchup", "ketchup": "Tomato ketchup", "red pepper": "Pepper, capsicum, red, raw", "yellow pepper": "Pepper, capsicum, yellow, raw",
    "green pepper": "Peppers, capsicum, green, raw", "red chilli": "Peppers, capsicum, chilli, red, raw", "green chilli": "Peppers, capsicum, chilli, green, raw",
    "courgette": "Courgette, raw", "aubergine": "Aubergine, raw", "leek": "Leeks, raw", "celery": "Celery, raw", "celery stick": "Celery, raw", "stick celery": "Celery, raw",
    "cucumber": "Cucumber, raw", "broccoli": "Broccoli, green, raw", "cauliflower": "Cauliflower, raw", "spinach": "Spinach, mature, raw", "baby spinach": "Spinach, baby, raw",
    "white cabbage": "Cabbage, white, raw", "red cabbage": "Cabbage, red, raw", "cabbage": "Cabbage, average, raw", "mushroom": "Mushrooms, white, raw",
    "button mushroom": "Mushrooms, white, raw", "chestnut mushroom": "Mushrooms, white, raw", "frozen pea": "Peas, frozen, raw", "pea": "Peas, frozen, raw",
    "mangetout": "Peas, mange-tout, raw", "sweetcorn": "Sweetcorn, kernels, raw", "avocado": "Avocado, Hass, flesh only", "red lentil": "Lentils, red, split, dried, raw",
    "chickpea": "Beans, chick peas, canned", "kidney bean": "Beans, red kidney, canned", "red kidney bean": "Beans, red kidney, canned", "butter bean": "Beans, butter, canned",
    "cannellini bean": "Beans, cannellini, canned", "beef mince": "Beef, mince, raw", "minced beef": "Beef, mince, raw", "lean beef mince": "Beef, mince, raw, extra lean",
    "braising steak": "Beef, braising steak, raw, lean and fat", "stewing steak": "Beef, braising steak, raw, lean and fat", "beef brisket": "Beef, brisket, raw, lean and fat",
    "beef fillet": "Beef, fillet steak, raw, lean", "rump steak": "Beef, rump steak, raw, lean and fat", "lamb mince": "Lamb, mince, raw", "pork mince": "Pork, mince, raw",
    "pork belly": "Pork, belly joint/slices, raw, lean and fat", "pork fillet": "Pork, fillet medallions, raw, lean", "chicken breast": "Chicken, light meat, raw",
    "skinless chicken breast": "Chicken, light meat, raw", "chicken breast fillet": "Chicken, light meat, raw", "chicken thigh fillet": "Chicken, dark meat, raw",
    "boneless skinless chicken thigh": "Chicken, dark meat, raw", "skinless boneless chicken thigh": "Chicken, dark meat, raw", "back bacon": "Bacon rashers, back, raw",
    "bacon": "Bacon rashers, back, raw", "streaky bacon": "Bacon rashers, streaky, raw", "ham": "Ham", "pork sausage": "Sausages, pork, raw", "sausage": "Sausages, pork, raw",
    "salmon fillet": "Salmon, farmed, flesh only, raw", "salmon": "Salmon, farmed, flesh only, raw", "cod fillet": "Cod, flesh only, raw", "cod": "Cod, flesh only, raw",
    "raw king prawn": "Prawns, king, raw", "king prawn": "Prawns, king, raw", "smoked salmon": "Salmon, smoked (cold-smoked)", "basmati rice": "Rice, white, basmati, raw",
    "long grain rice": "Rice, white, long grain, raw", "rice": "Rice, white, long grain, raw", "brown rice": "Rice, brown, wholegrain, raw",
    "arborio rice": "Rice, white, Italian Arborio risotto, raw", "risotto rice": "Rice, white, Italian Arborio risotto, raw", "pasta": "Pasta, white, dried, raw",
    "spaghetti": "Pasta, white, dried, raw", "penne": "Pasta, white, dried, raw", "fusilli": "Pasta, white, dried, raw", "macaroni": "Pasta, white, dried, raw",
    "linguine": "Pasta, white, dried, raw", "dried pasta": "Pasta, white, dried, raw", "egg noodle": "Noodles, egg, dried, raw", "couscous": "Couscous, plain, raw",
    "bulgur wheat": "Wheat, bulgur, raw", "quinoa": "Quinoa, raw", "porridge oat": "Porridge oats, unfortified", "rolled oat": "Porridge oats, unfortified", "oat": "Porridge oats, unfortified",
    "ground almond": "Almonds, flaked and ground", "flaked almond": "Almonds, flaked and ground", "almond": "Almonds, whole kernels", "walnut": "Walnuts, kernel only",
    "pecan": "Pecan nuts, kernel only", "hazelnut": "Hazelnuts, kernel only", "cashew nut": "Cashew nuts, kernel only, plain", "pine nut": "Pine nuts, kernel only",
    "peanut butter": "Peanut butter, smooth", "coconut milk": "Coconut milk, retail", "tinned coconut milk": "Coconut milk, retail", "light coconut milk": "Coconut milk, reduced fat, retail", "reduced fat coconut milk": "Coconut milk, reduced fat, retail",
    "desiccated coconut": "Coconut, desiccated", "raisin": "Raisins, dried", "sultana": "Sultanas", "dried apricot": "Apricots, dried",
    "banana": "Bananas, flesh only", "eating apple": "Apples, eating, raw, flesh and skin", "apple": "Apples, eating, raw, flesh and skin",
    "cooking apple": "Apples, cooking, raw, flesh only, peeled", "bramley apple": "Apples, cooking, raw, flesh only, peeled", "strawberry": "Strawberries, raw",
    "raspberry": "Raspberries, raw", "blueberry": "Blueberries", "lemon juice": "Lemon juice, fresh", "orange": "Oranges, flesh only", "parmesan": "Cheese, Parmesan, fresh",
    "parmesan cheese": "Cheese, Parmesan, fresh", "mozzarella": "Cheese, Mozzarella, fresh", "feta": "Cheese, Feta", "feta cheese": "Cheese, Feta", "halloumi": "Cheese, Halloumi",
    "ricotta": "Cheese, Ricotta", "mascarpone": "Cheese, Mascarpone", "gruyere": "Cheese, Gruyere", "stilton": "Cheese, Stilton, blue", "cream cheese": "Cheese, spreadable, full fat, soft, white",
    "full fat cream cheese": "Cheese, spreadable, full fat, soft, white", "soy sauce": "Soy sauce", "light soy sauce": "Soy sauce", "dark soy sauce": "Soy sauce",
    "worcestershire sauce": "Worcestershire sauce", "tahini": "Tahini paste", "dijon mustard": "Mustard, smooth", "english mustard": "Mustard, smooth", "wholegrain mustard": "Mustard, wholegrain",
    "mustard powder": "Mustard powder", "green pesto": "Pesto, green", "pesto": "Pesto, green", "red wine": "Wine, red", "white wine": "Wine, white, dry", "dry white wine": "Wine, white, dry",
    "root ginger": "Ginger, fresh", "ginger": "Ginger, fresh", "ground ginger": "Ginger, ground", "ground cinnamon": "Cinnamon, ground", "cinnamon": "Cinnamon, ground",
    "paprika": "Paprika", "smoked paprika": "Paprika", "ground turmeric": "Turmeric, ground", "turmeric": "Turmeric, ground", "cumin seed": "Cumin seeds", "ground cumin": "Cumin seeds",
    "ground coriander": "Coriander seeds", "coriander seed": "Coriander seeds", "coriander": "Coriander leaves, fresh", "parsley": "Parsley, fresh", "basil": "Basil, fresh",
    "thyme": "Thyme, fresh", "dried thyme": "Thyme, dried, ground", "dried oregano": "Oregano, dried, ground", "chilli powder": "Chilli powder", "curry powder": "Curry powder",
    "black pepper": "Pepper, black", "white pepper": "Pepper, white", "gelatine": "Gelatine", "yeast": "Yeast, dried", "dried yeast": "Yeast, dried", "fast action yeast": "Yeast, dried",
    "fast action dried yeast": "Yeast, dried", "instant yeast": "Yeast, dried", "easy bake yeast": "Yeast, dried", "fresh yeast": "Yeast, bakers, compressed", "marmalade": "Marmalade",
    "custard powder": "Custard powder", "chicken stock": "Stock, chicken, ready made",
}  # fmt: skip
NOTHING = {"water", "cold water", "warm water", "boiling water", "hot water", "ice", "ice cube", "tepid water", "lukewarm water"}
# in the tables but not what a cook means, or so varied that a guess would mislead: never matched for you
NOT_SAME = {
    "stock cube": "the tables have no figures for stock cubes: use the packet's",
    "vegetable stock": "made from a cube or bought, stocks differ: use the packet's figures",
    "beef stock": "made from a cube or bought, stocks differ: use the packet's figures",
}
# what one weighs in grams, the part eaten: typical, for you to correct
EACH = {
    "egg": 50, "egg yolk": 18, "egg white": 32, "onion": 150, "red onion": 150, "shallot": 30, "garlic clove": 4, "clove garlic": 4, "clove of garlic": 4, "garlic": 4,
    "carrot": 80, "potato": 175, "sweet potato": 200, "tomato": 85, "cherry tomato": 15, "red pepper": 160, "green pepper": 160, "yellow pepper": 160, "pepper": 160,
    "red chilli": 13, "green chilli": 13, "chilli": 13, "courgette": 200, "aubergine": 300, "leek": 160, "celery": 40, "celery stick": 40, "stick celery": 40, "cucumber": 350, "mushroom": 15,
    "spring onion": 15, "avocado": 145, "apple": 110, "eating apple": 110, "cooking apple": 180, "bramley apple": 180, "banana": 100, "orange": 130, "lemon": 60, "lime": 45,
    "chicken breast": 160, "skinless chicken breast": 160, "chicken breast fillet": 160, "chicken thigh fillet": 90, "boneless skinless chicken thigh": 90, "salmon fillet": 130, "cod fillet": 140,
    "sausage": 57, "pork sausage": 57, "bacon": 30, "back bacon": 30, "streaky bacon": 18,
}  # fmt: skip
_ASIDE = frozenset(
    ["fresh", "freshly", "large", "medium", "small", "big", "finely", "roughly", "coarsely", "thinly", "thickly", "chopped", "sliced", "diced", "crushed", "grated", "peeled", "trimmed", "ripe", "free", "range", "freerange", "organic", "plump", "good", "quality", "softened", "melted", "cold", "warm", "cubed", "halved", "quartered", "beaten", "sifted", "whole", "raw", "cooked", "rinsed", "drained", "washed", "extra", "heaped", "level", "rounded", "flat", "leaf", "british", "of", "the", "a", "an", "room", "temperature", "unwaxed", "firm", "lightly", "minced", "shredded", "deseeded", "seeded", "cored", "toasted", "finest", "piece", "rasher", "fillet"]
)


def _one(w: str) -> str:
    """A word in the singular, near enough to compare: tomatoes, berries, leaves, onions."""
    for a, b in (("ies", "y"), ("oes", "o"), ("ches", "ch"), ("shes", "sh")):
        if w.endswith(a) and len(w) > len(a) + 2:
            return w[: -len(a)] + b
    return w[:-1] if w.endswith("s") and not w.endswith(("ss", "us", "is")) and len(w) > 3 else w


def key(name: str) -> str:
    """The name a choice is remembered under."""
    return re.sub(r"\s+", " ", (name or "").strip().lower())[:200]


def words(name: str) -> list[str]:
    s = re.sub(r"\([^()]*\)", " ", (name or "")[:200].lower()).split(",")[0].replace("è", "e").replace("é", "e").replace("û", "u").replace("yoghurt", "yogurt")
    s = re.sub(r"\bsoda bicarbonate\b", "bicarbonate of soda", s)
    return [_one(w) for w in re.findall(r"[a-z]+", s)]


def _plain(name: str) -> list[str]:
    """The ways to look it up, as written first and then without how it is cut or how fresh it is."""
    ws = words(name)
    full = " ".join(ws)
    short = " ".join(w for w in ws if w not in _ASIDE)
    return [full, *([] if full == short or not short else [short])]


_SAME = {" ".join(words(k)): v for k, v in SAME.items()}
_EACH = {" ".join(words(k)): v for k, v in EACH.items()}
_NOT = {" ".join(words(k)): v for k, v in NOT_SAME.items()}


def nothing(name: str) -> bool:
    return any(p in NOTHING for p in _plain(name))


def each(name: str) -> int | None:
    return next((_EACH[p] for p in _plain(name) if p in _EACH), None)


def warning(name: str) -> str | None:
    full = " ".join(words(name))
    return next((why for k, why in _NOT.items() if re.search(rf"\b{re.escape(k)}\b", full)), None)


def same(name: str, foods: Iterable[dict[str, Any]]) -> dict[str, Any] | None:
    """The food it plainly is, or None: a guess is never made here ("almond milk" is not milk)."""
    if warning(name):
        return None
    for p in _plain(name):
        want = _SAME.get(p)
        if want:
            w = want.lower()
            fits = [f for f in foods if f["name"].lower().startswith(w)]
            if fits:
                return min(fits, key=lambda f: (len(f["name"]), f["name"]))
    return None


_COOKED = frozenset(["boiled", "fried", "grilled", "baked", "roasted", "roast", "stewed", "microwaved", "poached", "scrambled", "braised", "steamed", "barbecued", "casseroled", "toasted", "pickled"])
_DISH = frozenset(["homemade", "retail", "takeaway", "soup", "sandwich", "curry", "pie", "cake", "biscuit", "casserole", "bhaji", "stuffed", "quiche", "sauce", "salad", "fishcake", "weighed", "infant", "reheated"])


def search(q: str, foods: Iterable[dict[str, Any]], n: int = 12) -> list[dict[str, Any]]:
    """Foods with the words asked for, the plain raw ones first."""
    want = {w for w in words(q) if w not in _ASIDE or w in ("raw", "whole", "cooked")} or set(words(q))
    if not want:
        return []
    out = []
    for f in foods:
        have = [_one(w) for w in re.findall(r"[a-z]+", f["name"].lower())]
        got = {w for w in want if any(h == w or (len(w) > 3 and h.startswith(w)) for h in have)}
        if not got:
            continue
        s = len(got) / len(want) + (0.3 if have and have[0] in want else 0) + (0.12 if "raw" in have else 0)
        s -= 0.015 * len(have) + 0.25 * bool((_COOKED & set(have)) - want) + 0.3 * bool((_DISH & set(have)) - want)
        if f.get("kcal") is None:
            s -= 0.1
        out.append((s, f))
    out.sort(key=lambda x: (-x[0], x[1]["name"]))
    return [f for s, f in out[:n] if s > 0.2]
