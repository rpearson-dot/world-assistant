"""The assistant's Nutrition tools: the coming week's planned meals, and one recipe. Both only read."""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import HTTPException, Request

from app.assistant_base import Tool, ToolError, _need, _props, call_route
from app.modules.nutrition import api as N

SAY = (("kcal", "kcal"), ("protein", "g protein"), ("carbs", "g carbohydrate"), ("sugars", "g sugars"), ("fat", "g fat"), ("saturates", "g saturates"),
       ("fibre", "g fibre"), ("salt", "g salt"))  # fmt: skip


def _figures(v: dict[str, float]) -> str:
    return ", ".join(f"{v[k]:g} {unit}" for k, unit in SAY)


async def nutrition_week_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    days = max(1, min(int(args.get("days") or 7), 14))
    try:
        w = await call_route(N.week, request, days=days)
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from exc
    if not w["meals"]:
        return {"text": f"No meals are planned in KitchenOwl for the next {days} days.", "data": w}
    lines = []
    for d in w["days"]:
        if d["meals"]:
            day = date.fromisoformat(d["date"])
            names = ", ".join(m["name"] + (f" ({m['why']})" if m["why"] else "") for m in d["meals"])
            lines.append(f"{day:%a} {day.day} {day:%b}: {names}" + (f", {'at least ' if d['short'] else ''}{d['total']['kcal']:g} kcal" if d["total"] else ""))
    text = "One serving of each planned meal (not breakfasts, snacks or anything unplanned):\n" + "\n".join(lines)
    if w["average"]:
        text += f"\nAverage of the {w['days_with_meals']} day{'s' if w['days_with_meals'] != 1 else ''} with a meal: {_figures(w['average'])}."
    if w["short"]:
        text += " Some ingredients are not counted, so the true figures are higher."
    return {"text": text, "data": w}


async def recipe_nutrition_tool(request: Request, args: dict[str, Any]) -> dict[str, Any]:
    want = _need(args, "recipe").lower()
    try:
        o = await N.overview(request)
        if o["kitchenowl"]:
            raise ToolError(str(o["kitchenowl"]))
        hits = [r for r in o["recipes"] if r["name"].lower() == want] or [r for r in o["recipes"] if want in r["name"].lower()]
        if len(hits) != 1:
            raise ToolError("Which recipe? " + ", ".join(r["name"] for r in hits[:8]) + "." if hits else "KitchenOwl has no recipe with that in its name.")
        r = await N.one(request, hits[0]["id"])
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from exc
    if r["serving"]:
        text = f"{r['name']}, one of {r['servings']} servings: {_figures(r['serving'])}."
    elif r["counted"]:
        text = f"{r['name']}, the whole recipe (KitchenOwl has no number of servings for it): {_figures(r['total'])}."
    else:
        text = f"{r['name']}: none of its ingredients could be counted."
    text += f" Covers {r['counted']} of {r['of']} ingredients" + (f"; not counted: {', '.join(r['missing'])}." if r["missing"] else ".")
    return {"text": text, "data": {k: v for k, v in r.items() if k != "ingredients"}}


TOOLS: list[Tool] = [
    Tool("nutrition_week",
         "The meals planned in KitchenOwl for the coming days, each day's energy, and the average energy, protein, carbohydrate, sugars, fat, saturates, fibre and "
         "salt, for one serving of each meal. Estimates from the UK food tables, of what is planned, not what anyone ate.",
         {"type": "object", "properties": _props(days=("integer", "how many days from today, default 7, at most 14"))}, nutrition_week_tool,
         title="Nutrition of the week's meals", summary="The coming days' planned meals with their energy, and the average day's nutrition",
         phrases=("what's the nutrition of this week's meals", "how much fibre is in the meals planned this week", "calories in this week's menu")),
    Tool("recipe_nutrition",
         "A KitchenOwl recipe's energy, protein, carbohydrate, sugars, fat, saturates, fibre and salt for one serving, and which ingredients are not counted. "
         "Estimates from the UK food tables.",
         {"type": "object", "properties": _props(recipe=("string", "the recipe's name, or part of it")), "required": ["recipe"]}, recipe_nutrition_tool,
         title="A recipe's nutrition", summary="One serving of a KitchenOwl recipe: energy, protein, fat, sugars, fibre and salt",
         phrases=("how many calories are in {recipe}", "nutrition of {recipe}", "how much salt is in {recipe}")),
]  # fmt: skip
