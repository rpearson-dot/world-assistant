"""Nutrition (module "nutrition"; docs/nutrition.md): what a serving of each KitchenOwl recipe holds, and of the meals
planned for the coming week, from the UK's food tables. Worked out here: nothing about your meals leaves the house.

    GET    /v1/nutrition                      the food tables' state, and your recipes to choose from
    GET    /v1/nutrition/week?start=&days=7   each day's planned meals, one serving of each, and the daily average
    GET    /v1/nutrition/recipe/{id}          a recipe: a serving, the whole, and how each ingredient was counted
    POST   /v1/nutrition/recipe/{id}/confirm  the foods matched by name in it are right
    GET    /v1/nutrition/foods?q=             foods in the tables with these words
    PUT    /v1/nutrition/choice               what an ingredient is, for every recipe {name, code | own | leave_out, grams_each}
    DELETE /v1/nutrition/choice?name=         forget it, and go back to matching it by name
    POST   /v1/nutrition/load                 get the food tables from GOV.UK now
"""

from __future__ import annotations

import asyncio
import json
import logging
import zipfile
from datetime import UTC, date, datetime, timedelta
from typing import Any
from xml.etree import ElementTree as ET  # nosec B405 - only for the error it raises

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.auth import require_token
from app.modules.nutrition import foods as F
from app.modules.nutrition import sums
from app.modules.nutrition.page import PAGE
from app.pagestyle import themed

log = logging.getLogger(__name__)
router = APIRouter(prefix="/v1/nutrition", tags=["nutrition"], dependencies=[Depends(require_token)])
page_router = APIRouter()
STATE_KEY = "nutrition.tables"
REFRESH = timedelta(days=90)  # the tables change every few years
RETRY = timedelta(hours=1)


@page_router.get("/nutrition", response_class=HTMLResponse, include_in_schema=False)
async def nutrition_page(request: Request) -> str:
    """The Nutrition page (Food). It calls /v1/nutrition."""
    return themed(PAGE, "nutrition", request)


async def _state(conn: Any) -> dict[str, Any]:
    v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": STATE_KEY})).scalar()
    v = json.loads(v) if isinstance(v, str) else v
    return v if isinstance(v, dict) else {}


async def _keep(conn: Any, v: dict[str, Any]) -> None:
    await conn.execute(text("INSERT INTO app_setting (key, value) VALUES (:k, CAST(:v AS jsonb)) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value"),
                       {"k": STATE_KEY, "v": json.dumps(v)})  # fmt: skip


async def load(engine: Any, client: httpx.AsyncClient | None = None) -> dict[str, Any]:
    """Get the food tables from GOV.UK and keep them. If that fails, what is here stays, and why is kept to be shown."""
    now = datetime.now(UTC)
    own = client is None
    client = client or httpx.AsyncClient(timeout=60, follow_redirects=False, headers={"User-Agent": "world-assistant"})
    try:
        url, foods = await F.fetch(client)
    except (httpx.HTTPError, ValueError, KeyError, OSError, zipfile.BadZipFile, ET.ParseError) as exc:  # the network, GOV.UK, or a file that is not what it was
        why = str(exc) if isinstance(exc, ValueError) else f"GOV.UK could not be read ({type(exc).__name__})"
        async with engine.begin() as conn:
            await _keep(conn, {**await _state(conn), "tried": now.isoformat(), "error": why[:300]})
        log.warning("nutrition: the food tables were not loaded: %s", exc)
        return {"foods": 0, "error": why}
    finally:
        if own:
            await client.aclose()
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM nutrition_food"))
        await conn.execute(text("INSERT INTO nutrition_food (code, name, grp, kcal, fat, saturates, carbs, sugars, fibre, protein, salt) "
                                "VALUES (:code, :name, :grp, :kcal, :fat, :saturates, :carbs, :sugars, :fibre, :protein, :salt)"), foods)  # fmt: skip
        await _keep(conn, {"tried": now.isoformat(), "loaded": now.isoformat(), "url": url, "foods": len(foods), "error": None})
    return {"foods": len(foods), "error": None}


async def load_if_due(engine: Any) -> dict[str, Any]:
    now = datetime.now(UTC)
    async with engine.connect() as conn:
        st = await _state(conn)

    def ago(k: str) -> timedelta:
        return now - datetime.fromisoformat(st[k]) if st.get(k) else timedelta(days=9999)

    if ago("loaded") < REFRESH or ago("tried") < RETRY:
        return {"skipped": "up to date" if not st.get("error") else "tried within the hour"}
    return await load(engine)


async def nutrition_foods(ctx: dict[str, Any]) -> Any:
    """The food tables: fetched soon after the module is turned on, then looked at again every 90 days."""
    from app.jobs import QUIET, tracked

    return await tracked(ctx["engine"], "nutrition_foods", lambda: load_if_due(ctx["engine"]), record_every=QUIET)


async def _known(engine: Any) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """(the foods by code, your choices by ingredient)."""
    async with engine.connect() as conn:
        foods = {r["code"]: dict(r) for r in (await conn.execute(text("SELECT code, name, grp, kcal, fat, saturates, carbs, sugars, fibre, protein, salt FROM nutrition_food"))).mappings()}  # fmt: skip
        choices = {r["name"]: dict(r) for r in (await conn.execute(text("SELECT name, code, own, leave_out, grams_each FROM nutrition_choice"))).mappings()}
    if not foods:
        raise HTTPException(409, "The food tables are not here yet: they are fetched from GOV.UK within a few minutes of turning Nutrition on")
    return foods, choices


async def _household(request: Request) -> int:
    from app.modules.shopping import shopping as S

    hh = (await S.load_settings(request)).get("household_id")
    if not hh:
        raise HTTPException(409, "choose your KitchenOwl household on the Shopping page first")
    return int(hh)


async def _recipe(rid: int) -> dict[str, Any]:
    from app.modules.shopping import shopping as S

    r = await S.kitchenowl_get(f"/api/recipe/{rid}")
    if not isinstance(r, dict) or not r.get("name"):
        raise HTTPException(404, "KitchenOwl has no such recipe")
    return r


@router.get("")
async def overview(request: Request) -> dict[str, Any]:
    from app.modules.shopping import shopping as S

    async with request.app.state.engine.connect() as conn:
        st = await _state(conn)
        n = (await conn.execute(text("SELECT count(*) FROM nutrition_food"))).scalar()
    out: dict[str, Any] = {"foods": n, "loaded": st.get("loaded"), "error": st.get("error"), "guide": sums.GUIDE, "recipes": [], "kitchenowl": None}
    try:
        got = await S.kitchenowl_get(f"/api/household/{await _household(request)}/recipe") or []
        out["recipes"] = sorted(({"id": r["id"], "name": str(r.get("name") or "")} for r in got if isinstance(r, dict) and isinstance(r.get("id"), int)),
                                key=lambda r: r["name"].lower())  # fmt: skip
    except HTTPException as exc:
        out["kitchenowl"] = exc.detail
    return out


@router.get("/recipe/{rid:int}")
async def one(request: Request, rid: int) -> dict[str, Any]:
    foods, choices = await _known(request.app.state.engine)
    return sums.recipe(await _recipe(rid), choices, foods)


@router.get("/week")
async def week(request: Request, start: date | None = None, days: int = Query(7, ge=1, le=14)) -> dict[str, Any]:
    """One serving of each meal KitchenOwl's planner has. Only what is planned: not breakfasts, packed lunches or snacks, and
    not what anyone ate."""
    from app.clock import today
    from app.modules.shopping import menu
    from app.modules.shopping import shopping as S

    foods, choices = await _known(request.app.state.engine)
    hh = await _household(request)
    first = start or today()
    planned = menu.planned(await S.kitchenowl_get(f"/api/household/{hh}/planner"))
    ids = {p["id"] for k in range(days) for p in planned.get(first + timedelta(days=k), []) if isinstance(p["id"], int)}
    few = asyncio.Semaphore(4)

    async def read(i: int) -> tuple[int, dict[str, Any] | None]:
        async with few:
            try:
                return i, sums.recipe(await _recipe(i), choices, foods)
            except HTTPException:
                return i, None

    return {**sums.week(first, days, planned, dict(await asyncio.gather(*(read(i) for i in ids)))), "planner": menu.planner_url(hh)}


@router.get("/foods")
async def foods_like(request: Request, q: str = Query(..., min_length=2, max_length=100)) -> dict[str, Any]:
    foods, _ = await _known(request.app.state.engine)
    return {"foods": F.search(q, foods.values())}


class Own(BaseModel):
    """Per 100 g, as on the packet. What is left empty is not known."""

    kcal: float = Field(..., ge=0, le=900)
    fat: float | None = Field(None, ge=0, le=100)
    saturates: float | None = Field(None, ge=0, le=100)
    carbs: float | None = Field(None, ge=0, le=100)
    sugars: float | None = Field(None, ge=0, le=100)
    fibre: float | None = Field(None, ge=0, le=100)
    protein: float | None = Field(None, ge=0, le=100)
    salt: float | None = Field(None, ge=0, le=100)


class ChoiceIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    code: str | None = Field(None, max_length=12, description="a food in the tables")
    own: Own | None = None
    leave_out: bool = False
    grams_each: float | None = Field(None, gt=0, le=5000, description="what one weighs, for amounts that are a count")


async def _choose(conn: Any, name: str, code: str | None, own: str | None, leave_out: bool, each: float | None) -> None:
    await conn.execute(text("INSERT INTO nutrition_choice (name, code, own, leave_out, grams_each) VALUES (:n, :c, CAST(:o AS jsonb), :l, :g) "
                            "ON CONFLICT (name) DO UPDATE SET code = EXCLUDED.code, own = EXCLUDED.own, leave_out = EXCLUDED.leave_out, "
                            "grams_each = EXCLUDED.grams_each, updated_at = now()"), {"n": F.key(name), "c": code, "o": own, "l": leave_out, "g": each})  # fmt: skip


@router.put("/choice")
async def choose(request: Request, body: ChoiceIn) -> dict[str, Any]:
    """What an ingredient is, remembered for every recipe that has it."""
    if sum((body.code is not None, body.own is not None, body.leave_out)) > 1:
        raise HTTPException(422, "a food, the packet's figures, or left out: only one of them")
    async with request.app.state.engine.begin() as conn:
        if body.code and not (await conn.execute(text("SELECT 1 FROM nutrition_food WHERE code = :c"), {"c": body.code})).scalar():
            raise HTTPException(422, "the tables have no such food")
        await _choose(conn, body.name, body.code, body.own.model_dump_json() if body.own else None, body.leave_out, body.grams_each)
    return {"saved": F.key(body.name)}


@router.delete("/choice")
async def forget(request: Request, name: str = Query(..., min_length=1, max_length=200)) -> dict[str, Any]:
    async with request.app.state.engine.begin() as conn:
        n = (await conn.execute(text("DELETE FROM nutrition_choice WHERE name = :n"), {"n": F.key(name)})).rowcount
    return {"forgotten": bool(n)}


@router.post("/recipe/{rid:int}/confirm")
async def confirm(request: Request, rid: int) -> dict[str, Any]:
    engine = request.app.state.engine
    foods, choices = await _known(engine)
    r = await _recipe(rid)
    async with engine.begin() as conn:
        for i in sums.recipe(r, choices, foods)["ingredients"]:
            if i["state"] == "counted" and not i["sure"]:
                await _choose(conn, i["name"], i["food"]["code"], None, False, i["grams_each"])
    foods, choices = await _known(engine)
    return sums.recipe(r, choices, foods)


@router.post("/load")
async def load_now(request: Request) -> dict[str, Any]:
    got = await load(request.app.state.engine)
    if got["error"]:
        raise HTTPException(502, got["error"])
    return got
