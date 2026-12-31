"""A recipe's nutrition from its ingredients, and a week's from its planned meals. Pure: no database, no KitchenOwl.

Every ingredient ends up one of:

  counted    its weight and its food are known (`sure` when you chose the food, else matched by its name)
  small      under 5 g of something with no energy figure (spices, vanilla): too little to matter
  left out   you said it does not count, it is water, or it is optional
  food       which food it is has to be chosen
  weight     its amount is not a weight ("2 tins", "1 celeriac"): what one weighs has to be given
  amount     the recipe gives no amount ("to taste")

The last three are not in the figures, and are always said, so a gap is never taken for a small number. A nutrient the
tables do not know for an ingredient is listed too.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

from app.modules.nutrition import foods as F
from app.modules.recipes import convert as K

SMALL_G = 5.0
# an adult's daily reference intakes, as on the front of UK packets, and the UK's 30 g a day of fibre: a yardstick, not a target
GUIDE = {"kcal": 2000, "fat": 70, "saturates": 20, "carbs": 260, "sugars": 90, "fibre": 30, "protein": 50, "salt": 6}
MISSING = ("food", "weight", "amount")
_TIMES = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)\s*(g|kg|ml|l)\b", re.IGNORECASE)
_PACK = re.compile(r"\b(tins?|cans?|jars?|packs?|packets?|bunch(?:es)?|handfuls?|bags?|sachets?|blocks?|balls?|tubs?|bottles?|cartons?|heads?|slices?|cubes?|sheets?)\b", re.IGNORECASE)


def grams(amount: str, name: str, each: float | None = None) -> tuple[float | None, str, bool]:
    """(grams, how, typical) for an amount as KitchenOwl has it: "200 g", "2 tbsp", "2 x 400g tins", "3" (three of them).
    None with "weight" when what one weighs is not known, and with "amount" when there is none."""
    a = (amount or "").strip()
    m = _TIMES.match(a)
    if m:
        one = K.to_grams(m.group(2), m.group(3), name).get("grams")
        return (one * float(m.group(1)), a, False) if one else (None, "weight", False)
    p = K.parse_line(a + " item") if a else {"quantity": "", "unit": ""}
    q = K.number(p["quantity"]) if p["quantity"] else None
    if q is None or q <= 0:
        return None, "amount", False
    if p["unit"]:
        got = K.to_grams(p["quantity"], p["unit"], name)
        if got.get("grams") is not None:
            return got["grams"], a, bool(got.get("estimated"))
        return None, "weight", False
    typical = None if _PACK.search(a) else F.each(name)
    w = each or typical
    if not w:
        return None, "weight", False
    return q * w, f"{q:g} at {w:g} g each", not each


def ingredient(item: dict[str, Any], choices: dict[str, dict[str, Any]], by_code: dict[str, dict[str, Any]]) -> dict[str, Any]:
    name = str(item.get("name") or "")
    c = choices.get(F.key(name)) or {}
    out: dict[str, Any] = {"name": name, "amount": str(item.get("description") or ""), "grams": None, "how": "", "typical": False, "food": None, "sure": False,
                           "values": None, "note": None, "grams_each": c.get("grams_each")}  # fmt: skip
    if item.get("optional"):
        return {**out, "state": "left out", "note": "optional"}
    if c.get("leave_out") or F.nothing(name):
        return {**out, "state": "left out", "sure": bool(c.get("leave_out"))}
    if c.get("own"):
        food: dict[str, Any] | None = {**dict.fromkeys(F.NUTRIENTS), **c["own"], "code": None, "name": "From the packet"}
    elif c.get("code"):
        food = by_code.get(c["code"])
    else:
        food = F.same(name, by_code.values())
    out["sure"] = bool(food and (c.get("own") or c.get("code")))
    out["food"] = {"code": food["code"], "name": food["name"]} if food else None
    g, how, typical = grams(out["amount"], name, c.get("grams_each"))
    out.update(grams=None if g is None else round(g, 1), how=how if g is not None else "", typical=typical)
    if g is None:
        return {**out, "state": how}
    if food is None or food.get("kcal") is None:
        salty = food is not None and (food.get("salt") or 0) > 5
        if g <= SMALL_G and not F.warning(name) and not salty:
            return {**out, "state": "small"}
        return {**out, "state": "food", "note": F.warning(name) or ("the tables have no energy figure for it: use the packet's" if food else None)}
    out["values"] = {n: None if food.get(n) is None else food[n] * g / 100 for n in F.NUTRIENTS}
    return {**out, "state": "counted"}


def _add(rows: Iterable[dict[str, Any]]) -> dict[str, float]:
    t = dict.fromkeys(F.NUTRIENTS, 0.0)
    for v in rows:
        for n in F.NUTRIENTS:
            t[n] += v.get(n) or 0
    return t


def _round(v: dict[str, float]) -> dict[str, float]:
    return {n: float(round(x)) if n == "kcal" else round(x, 2 if n == "salt" else 1) for n, x in v.items()}


def recipe(r: dict[str, Any], choices: dict[str, dict[str, Any]], foods: Iterable[dict[str, Any]] | dict[str, dict[str, Any]]) -> dict[str, Any]:
    """A KitchenOwl recipe's nutrition: each ingredient, the whole recipe, and one serving (None until KitchenOwl knows how
    many it makes)."""
    by_code = foods if isinstance(foods, dict) else {f["code"]: f for f in foods}
    items = [ingredient(i, choices, by_code) for i in r.get("items") or [] if isinstance(i, dict)]
    counted = [i for i in items if i["state"] == "counted"]
    of = [i for i in items if i["state"] != "left out"]
    total = _add(i["values"] for i in counted)
    makes = int(r.get("yields") or 0)
    unknown = {n: [i["name"] for i in counted if i["values"][n] is None and i["grams"] > SMALL_G] for n in F.NUTRIENTS}
    return {"id": r.get("id"), "name": str(r.get("name") or "a recipe"), "servings": makes or None, "ingredients": items, "total": _round(total),
            "serving": _round({n: v / makes for n, v in total.items()}) if makes and counted else None,
            "counted": sum(i["state"] in ("counted", "small") for i in of), "of": len(of), "missing": [i["name"] for i in of if i["state"] in MISSING],
            "to_confirm": sum(i["state"] == "counted" and not i["sure"] for i in items), "unknown": {n: v for n, v in unknown.items() if v}}  # fmt: skip


def week(start: date, days: int, planned: dict[date, list[dict[str, Any]]], recipes: dict[int, dict[str, Any] | None]) -> dict[str, Any]:
    """Each day's planned meals, one serving of each, and the average of the days that have any. A meal whose recipe could
    not be read, or has no servings, is shown without figures and its day is said to be short of it."""
    out = []
    for k in range(days):
        d = start + timedelta(days=k)
        meals = []
        for p in planned.get(d, []):
            r = recipes.get(p["id"])
            m = {"id": p["id"], "name": p["name"], "serving": (r or {}).get("serving"), "counted": (r or {}).get("counted"), "of": (r or {}).get("of"), "why": None}
            if r is None:
                m["why"] = "the recipe could not be read"
            elif r["serving"] is None:
                m["why"] = "KitchenOwl has no number of servings for it" if not r["servings"] else "none of its ingredients could be counted"
            elif r["missing"]:
                m["why"] = f"without {len(r['missing'])} of its {r['of']} ingredients"
            meals.append(m)
        known = [m["serving"] for m in meals if m["serving"]]
        out.append({"date": d.isoformat(), "meals": meals, "total": _round(_add(known)) if known else None, "short": any(m["why"] for m in meals)})
    have = [d["total"] for d in out if d["total"]]
    return {"days": out, "average": _round({n: v / len(have) for n, v in _add(have).items()}) if have else None, "days_with_meals": len(have),
            "meals": sum(len(d["meals"]) for d in out), "short": any(d["short"] for d in out), "guide": GUIDE}  # fmt: skip
