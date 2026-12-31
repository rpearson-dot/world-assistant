"""The week's menu, from KitchenOwl's own meal planner (recipes given a cooking date there).

KitchenOwl already plans meals: choose a recipe, give it a day, and its ingredients are offered on the shopping list.
So nothing is planned here: World Assistant reads what is planned, to show the menu beside the household's jobs and
to tell the "Plan the menu" job when the coming days are covered.

    GET /v1/shopping/menu?days=7   each day from today with its planned recipes, and where to plan in KitchenOwl

KitchenOwl (`/api/household/{id}/planner`) gives each planned recipe a `cooking_date` in milliseconds since 1970 (UTC);
one planned "some day" has the earliest date there is, and counts for no day.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import text

from app.auth import require_token
from app.config import get_settings
from app.modules.shopping.shopping import SETTINGS_KEY, kitchenowl_get

router = APIRouter(prefix="/v1/shopping", tags=["shopping"], dependencies=[Depends(require_token)])


async def _household(engine: Any) -> int | None:
    async with engine.connect() as conn:
        v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": SETTINGS_KEY})).scalar()
    v = json.loads(v) if isinstance(v, str) else v
    return (v or {}).get("household_id")


def planned(rows: list[dict[str, Any]]) -> dict[date, list[dict[str, Any]]]:
    """KitchenOwl's planner as {day: [{id, name}]}; a recipe planned for no day is left out."""
    out: dict[date, list[dict[str, Any]]] = {}
    for r in rows or []:
        ms, recipe = r.get("cooking_date"), r.get("recipe") or {}
        if not isinstance(ms, (int, float)) or ms < 86_400_000:  # "some day" (the earliest date there is)
            continue
        day = datetime.fromtimestamp(ms / 1000, UTC).date()
        out.setdefault(day, []).append({"id": recipe.get("id"), "name": str(recipe.get("name") or "a recipe")})
    return out


def planner_url(household: int | None) -> str | None:
    base = get_settings().kitchenowl_public_url.rstrip("/")
    return f"{base}/household/{household}/planner" if base and household else None


async def menu_days(engine: Any, start: date, days: int, transport: httpx.AsyncBaseTransport | None = None) -> dict[str, Any]:
    hh = await _household(engine)
    if not hh:
        raise HTTPException(409, "Choose the KitchenOwl household and list first (Shopping page)")
    by_day = planned(await kitchenowl_get(f"/api/household/{hh}/planner", transport))
    out = [{"date": (start + timedelta(days=i)).isoformat(), "recipes": by_day.get(start + timedelta(days=i), [])} for i in range(days)]
    return {"days": out, "planner": planner_url(hh), "empty": [d["date"] for d in out if not d["recipes"]]}


@router.get("/menu")
async def get_menu(request: Request, days: int = Query(7, ge=1, le=21)) -> dict[str, Any]:
    from app.clock import today

    return await menu_days(request.app.state.engine, today(), days)


async def menu_planned(engine: Any, start: date, end: date) -> dict[str, Any]:
    """For Home and life (the household.checks point): whether every day from start to end has a recipe planned."""
    d = await menu_days(engine, start, (end - start).days + 1)
    missing = d["empty"]
    words = ("every day has a recipe in KitchenOwl" if not missing
             else f"{len(missing)} day(s) with nothing planned in KitchenOwl")  # fmt: skip
    return {"done": not missing, "words": words, "link": d["planner"]}


CHECKS = {"menu": ("the menu is planned in KitchenOwl for the days until the next one", menu_planned)}


async def home_today(engine: Any, who: str | None, start: date, days: int) -> list[dict[str, Any]]:
    """For Home: the meals planned in KitchenOwl."""
    if not get_settings().kitchenowl_url or not await _household(engine):
        return []  # not set up: nothing is missing
    d = await menu_days(engine, start, days)
    return [{"day": x["date"], "what": r["name"], "note": "on the menu", "link": d["planner"]} for x in d["days"] for r in x["recipes"]]
