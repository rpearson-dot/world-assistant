"""A menu's amounts for its guests, and its cooking schedule, worked back from when the first course is served.

- Each course is served when the one before has been eaten (its eating time, 30 minutes unless you say).
- A dish is cooked so it is ready when its course is served: it goes in its cooking time before.
- Its preparation is done ahead (the day before or that morning: mise en place) unless you say it cannot be, when it is
  done just before it cooks.
- Warnings: preparation that falls while an earlier course is being eaten (cooking that needs no hands is fine), two
  things to prepare at once, and the oven wanted at two temperatures at once.

KitchenOwl keeps a recipe's preparation and cooking time but not each step's, so this works from those two.
"""

from __future__ import annotations

import math
import re
from datetime import UTC, datetime, timedelta
from typing import Any

PORTIONS = (0.25, 1 / 3, 0.5, 2 / 3, 0.75, 1.0)
_AMOUNT = re.compile(r"^\s*(\d+(?:[.,]\d+)?)\s*(kg|g|mg|l|ml)?\b(.*)$", re.IGNORECASE)


def rounded(g: float) -> float:
    """As a cook weighs (the Recipes module's rule): to 0.1 g below 10 g, 1 g below 100 g, then 5 g."""
    if g < 10:
        return round(g, 1)
    if g < 100:
        return float(round(g))
    return float(round(g / 5) * 5)


def show(g: float) -> str:
    r = rounded(g)
    return f"{r / 1000:g} kg" if r >= 1000 and r % 100 == 0 else f"{r:g} g"


def servings(guests: int, portion: float) -> int:
    """KitchenOwl's servings for a dish: whole servings, rounded up (half portions for 5 is 3)."""
    return max(1, math.ceil(guests * portion - 1e-9))


def factor(guests: int, portion: float, yields: int) -> float:
    return guests * portion / (yields or 1)


def scaled(description: str, f: float) -> str:
    """An ingredient's KitchenOwl amount ("200 g", "2", "1.5 kg peeled") times f, rounded as a cook weighs: a count
    rounded up to a whole one, grams as the recipes are (0.1 g below 10 g)."""
    m = _AMOUNT.match(description or "")
    if not m:
        return description
    n, unit, rest = float(m.group(1).replace(",", ".")), (m.group(2) or "").lower(), m.group(3)
    if not unit:
        return f"{math.ceil(n * f - 1e-9):g}{rest}"
    if unit in ("ml", "l"):
        ml = n * f * (1000 if unit == "l" else 1)
        return (f"{rounded(ml) / 1000:g} l" if ml >= 1000 else f"{rounded(ml):g} ml") + rest
    g = n * f * {"kg": 1000.0, "g": 1.0, "mg": 0.001}[unit]
    return show(g) + rest


def oven_of(text: str) -> int | None:
    """The oven temperature a method gives, in °C (100 to 260), if it gives one."""
    for m in re.finditer(r"(\d{2,3})\s*°?\s*C\b", text or ""):
        c = int(m.group(1))
        if 100 <= c <= 260:
            return c
    return None


def _hm(t: datetime) -> str:
    return t.strftime("%H:%M")


def schedule(menu: dict[str, Any], courses: list[dict[str, Any]]) -> dict[str, Any]:
    """{ahead, timeline, serve, warnings, start} for a menu (its date and serving time) and its courses in order, each
    with its dishes."""
    day = menu.get("on_date") or datetime.now(UTC).date()
    at = datetime.combine(day, menu["serve_at"])
    serve: list[dict[str, Any]] = []
    for c in courses:
        if not c["dishes"]:
            continue
        serve.append({"course": c, "at": at})
        at = at + timedelta(minutes=int(c.get("eat_minutes") or 0))
    eating = [(s["at"], s["at"] + timedelta(minutes=int(s["course"].get("eat_minutes") or 0)), s["course"]) for s in serve[:-1]]
    ahead: list[dict[str, Any]] = []
    tasks: list[dict[str, Any]] = []
    for s in serve:
        cname = s["course"].get("name") or ""
        for d in s["course"]["dishes"]:
            cook = timedelta(minutes=int(d.get("cook_minutes") or 0))
            prep = timedelta(minutes=int(d.get("prep_minutes") or 0))
            cook_from = s["at"] - cook
            if cook:
                tasks.append({"start": cook_from, "end": s["at"], "dish": d["name"], "course": cname, "what": "cook",
                              "hands": False, "oven": d.get("oven_c")})  # fmt: skip
            if prep and d.get("ahead", True):
                ahead.append({"dish": d["name"], "course": cname, "minutes": int(prep.total_seconds() // 60)})
            elif prep:
                tasks.append({"start": cook_from - prep, "end": cook_from, "dish": d["name"], "course": cname, "what": "prepare",
                              "hands": True, "oven": None})  # fmt: skip
    tasks.sort(key=lambda t: (t["start"], t["what"] != "prepare"))
    warnings: list[str] = []
    for t in tasks:
        if not t["hands"]:
            continue
        for a, b, c in eating:
            if t["start"] < b and t["end"] > a:
                warnings.append(f"{t['dish']}: preparing it {_hm(t['start'])} to {_hm(t['end'])} falls while {c.get('name') or 'a course'} "
                                "is eaten. Tick “can be prepared ahead”, or give that course longer to eat.")  # fmt: skip
    hands = [t for t in tasks if t["hands"]]
    for i, x in enumerate(hands):
        for y in hands[i + 1:]:
            if x["start"] < y["end"] and y["start"] < x["end"]:
                warnings.append(f"{x['dish']} and {y['dish']} are both being prepared at {_hm(max(x['start'], y['start']))}.")
    ovens = [t for t in tasks if t["oven"]]
    for i, x in enumerate(ovens):
        for y in ovens[i + 1:]:
            if x["start"] < y["end"] and y["start"] < x["end"] and abs(x["oven"] - y["oven"]) > 10:
                warnings.append(f"The oven is wanted at {x['oven']}°C for {x['dish']} and {y['oven']}°C for {y['dish']} "
                                f"from {_hm(max(x['start'], y['start']))}.")  # fmt: skip
    ahead.sort(key=lambda a: -a["minutes"])
    timeline = [{"at": _hm(t["start"]), "until": _hm(t["end"]), "dish": t["dish"], "course": t["course"],
                 "what": ("Put in to cook" if t["oven"] else "Start cooking") if t["what"] == "cook" else "Prepare",
                 "minutes": int((t["end"] - t["start"]).total_seconds() // 60), "oven": t["oven"]} for t in tasks]  # fmt: skip
    timeline += [{"at": _hm(s["at"]), "until": "", "dish": "", "course": s["course"].get("name") or "", "what": "Serve", "minutes": 0,
                  "oven": None} for s in serve]  # fmt: skip
    timeline.sort(key=lambda t: (t["at"], t["what"] != "Serve"))
    first = min([t["start"] for t in tasks] + [s["at"] for s in serve], default=None)
    return {"ahead": ahead, "ahead_minutes": sum(a["minutes"] for a in ahead), "timeline": timeline,
            "serve": [{"course": s["course"].get("name") or "", "at": _hm(s["at"])} for s in serve],
            "start": _hm(first) if first else None, "warnings": list(dict.fromkeys(warnings))}  # fmt: skip
