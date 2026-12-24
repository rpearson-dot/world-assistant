"""Menus (module "menus"; docs/menus.md): a meal of courses for a number of guests, made of your KitchenOwl recipes,
any of them a side at a smaller portion. Courses come from the dishes you add; a menu card and a cooking schedule to
print; and the day's dishes put on KitchenOwl's planner with their ingredients on the shopping list.

    GET    /v1/menus                         the menus
    POST   /v1/menus                         a new menu {title, on_date, serve_at, guests}
    GET    /v1/menus/recipes?q=              KitchenOwl's recipes, to add
    GET    /v1/menus/{id}                    one menu: its courses and dishes, scaled, and its schedule
    PUT    /v1/menus/{id}                    change its title, date, serving time, guests or notes
    DELETE /v1/menus/{id}                    forget it (KitchenOwl keeps anything put there)
    POST   /v1/menus/{id}/dishes             add a recipe {recipe_id, course_id or course_name, side}
    PUT    /v1/menus/{id}/dishes/{dish}      change a dish: side, portion, ahead, oven, course, minutes
    DELETE /v1/menus/{id}/dishes/{dish}      take it off (an emptied course goes too)
    PUT    /v1/menus/{id}/courses/{course}   rename a course, its eating time, or move it {name, eat_minutes, move: -1|1}
    POST   /v1/menus/{id}/kitchenowl         put its dishes on KitchenOwl's planner for the day, their ingredients on the list
"""

from __future__ import annotations

import json
from datetime import date, datetime, time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.auth import require_token
from app.modules.menus import plan as M
from app.modules.menus.page import CARD, PAGE, SCHEDULE
from app.pagestyle import themed

router = APIRouter(prefix="/v1/menus", tags=["menus"], dependencies=[Depends(require_token)])
page_router = APIRouter()


@page_router.get("/menus", response_class=HTMLResponse, include_in_schema=False)
async def menus_page(request: Request) -> str:
    """The Menus page (Home and life). It calls /v1/menus."""
    return themed(PAGE, "menus", request)


@page_router.get("/menus/{mid}/card", response_class=HTMLResponse, include_in_schema=False)
async def card_page(request: Request, mid: int) -> str:
    """A menu card to print or save as PDF."""
    return themed(CARD, "menus", request)


@page_router.get("/menus/{mid}/schedule", response_class=HTMLResponse, include_in_schema=False)
async def schedule_page(request: Request, mid: int) -> str:
    """The cooking schedule to print or save as PDF."""
    return themed(SCHEDULE, "menus", request)


class MenuIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    on_date: date | None = None
    serve_at: time = time(19, 30)
    guests: int = Field(4, ge=1, le=200)
    notes: str = Field("", max_length=4000)


def _iso(v: Any) -> Any:
    return v.isoformat() if isinstance(v, date | datetime | time) else v


@router.get("")
async def menus(request: Request) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT m.id, m.title, m.on_date, m.serve_at, m.guests, m.planned_at, "
            "(SELECT count(*) FROM menu_dish d JOIN menu_course c ON c.id = d.course_id WHERE c.menu_id = m.id) AS dishes "
            "FROM menu m ORDER BY m.on_date DESC NULLS FIRST, m.id DESC LIMIT 200"))).mappings().all()  # fmt: skip
    return {"menus": [{k: _iso(v) for k, v in dict(r).items()} for r in rows]}


@router.post("", status_code=201)
async def add_menu(request: Request, body: MenuIn) -> dict[str, Any]:
    async with request.app.state.engine.begin() as conn:
        mid = (await conn.execute(text("INSERT INTO menu (title, on_date, serve_at, guests, notes) VALUES (:t, :d, :s, :g, NULLIF(:n, '')) "
                                       "RETURNING id"), {"t": body.title.strip(), "d": body.on_date, "s": body.serve_at, "g": body.guests,
                                                         "n": body.notes})).scalar()  # fmt: skip
    return {"id": mid}


@router.get("/recipes")
async def recipes(request: Request, q: str = "") -> dict[str, Any]:
    """KitchenOwl's recipes (name, servings, times), those whose name holds q first."""
    from app.modules.shopping import shopping as S

    st = await S.load_settings(request)
    if not st.get("household_id"):
        raise HTTPException(409, "choose your KitchenOwl household on the Shopping page first")
    got = await S.kitchenowl_get(f"/api/household/{int(st['household_id'])}/recipe") or []
    want = q.strip().lower()
    out = [{"id": r["id"], "name": r.get("name") or "", "yields": r.get("yields") or 0, "prep": r.get("prep_time") or 0,
            "cook": r.get("cook_time") or 0, "time": r.get("time") or 0} for r in got if isinstance(r, dict) and isinstance(r.get("id"), int)]  # fmt: skip
    out = [r for r in out if not want or want in r["name"].lower()]
    out.sort(key=lambda r: (not r["name"].lower().startswith(want), r["name"].lower()))
    return {"recipes": out[:200]}


async def _menu(engine: Any, mid: int) -> dict[str, Any]:
    async with engine.connect() as conn:
        m = (await conn.execute(text("SELECT * FROM menu WHERE id = :i"), {"i": mid})).mappings().first()
        if m is None:
            raise HTTPException(404, "no such menu")
        cs = [dict(c) for c in (await conn.execute(text("SELECT * FROM menu_course WHERE menu_id = :i ORDER BY position, id"), {"i": mid})).mappings()]
        ds = [dict(d) for d in (await conn.execute(text("SELECT d.* FROM menu_dish d JOIN menu_course c ON c.id = d.course_id "
                                                        "WHERE c.menu_id = :i ORDER BY d.side, d.position, d.id"), {"i": mid})).mappings()]  # fmt: skip
    m = dict(m)
    for n, c in enumerate(cs, 1):
        c["label"] = c["name"] or f"Course {n}"
        c["dishes"] = []
        for d in (d for d in ds if d["course_id"] == c["id"]):
            f = M.factor(m["guests"], d["portion"], d["yields"])
            d["servings"] = M.servings(m["guests"], d["portion"])
            d["scaled"] = [{"name": i.get("name"), "amount": M.scaled(i.get("description") or "", f), "optional": bool(i.get("optional"))}
                           for i in d["items"] or []]  # fmt: skip
            c["dishes"].append(d)
    sched = M.schedule(m, [{**c, "name": c["label"]} for c in cs])
    return {**{k: _iso(v) for k, v in m.items()}, "courses": [{**c, "dishes": [{k: v for k, v in d.items() if k != "items"} for d in c["dishes"]]}
                                                                for c in cs], "schedule": sched}  # fmt: skip


@router.get("/{mid:int}")
async def one(request: Request, mid: int) -> dict[str, Any]:
    return await _menu(request.app.state.engine, mid)


@router.put("/{mid:int}")
async def change(request: Request, mid: int, body: MenuIn) -> dict[str, Any]:
    async with request.app.state.engine.begin() as conn:
        n = (await conn.execute(text("UPDATE menu SET title = :t, on_date = :d, serve_at = :s, guests = :g, notes = NULLIF(:n, ''), "
                                     "updated_at = now() WHERE id = :i"), {"t": body.title.strip(), "d": body.on_date, "s": body.serve_at,
                                                                           "g": body.guests, "n": body.notes, "i": mid})).rowcount  # fmt: skip
    if not n:
        raise HTTPException(404, "no such menu")
    return await _menu(request.app.state.engine, mid)


@router.delete("/{mid:int}")
async def forget(request: Request, mid: int) -> dict[str, Any]:
    async with request.app.state.engine.begin() as conn:
        if not (await conn.execute(text("DELETE FROM menu WHERE id = :i"), {"i": mid})).rowcount:
            raise HTTPException(404, "no such menu")
    return {"deleted": mid}


class DishIn(BaseModel):
    recipe_id: int
    course_id: int | None = Field(None, description="the course to add it to; none: a new course")
    course_name: str = Field("", max_length=80, description="the new course's name (Starter, Fish); empty: Course n")
    side: bool = False


@router.post("/{mid:int}/dishes", status_code=201)
async def add_dish(request: Request, mid: int, body: DishIn) -> dict[str, Any]:
    """A KitchenOwl recipe on the menu: its servings, times and ingredients as KitchenOwl has them now; a side at half a
    portion."""
    from app.modules.shopping import shopping as S

    engine = request.app.state.engine
    await _menu(engine, mid)
    r = await S.kitchenowl_get(f"/api/recipe/{int(body.recipe_id)}")
    if not isinstance(r, dict) or not r.get("name"):
        raise HTTPException(404, "KitchenOwl has no such recipe")
    items = [{"id": i.get("id"), "name": i.get("name"), "description": i.get("description") or "", "optional": bool(i.get("optional"))}
             for i in r.get("items") or [] if isinstance(i, dict)]  # fmt: skip
    async with engine.begin() as conn:
        cid = body.course_id
        if cid is not None and not (await conn.execute(text("SELECT 1 FROM menu_course WHERE id = :c AND menu_id = :m"), {"c": cid, "m": mid})).scalar():
            raise HTTPException(422, "no such course on this menu")
        if cid is None:
            pos = (await conn.execute(text("SELECT coalesce(max(position), 0) + 1 FROM menu_course WHERE menu_id = :m"), {"m": mid})).scalar()
            cid = (await conn.execute(text("INSERT INTO menu_course (menu_id, position, name) VALUES (:m, :p, NULLIF(:n, '')) RETURNING id"),
                                      {"m": mid, "p": pos, "n": body.course_name.strip()})).scalar()  # fmt: skip
        pos = (await conn.execute(text("SELECT coalesce(max(position), 0) + 1 FROM menu_dish WHERE course_id = :c"), {"c": cid})).scalar()
        did = (await conn.execute(text(
            "INSERT INTO menu_dish (course_id, position, recipe_id, name, yields, prep_minutes, cook_minutes, side, portion, oven_c, items) "
            "VALUES (:c, :p, :r, :n, :y, :pr, :ck, :s, :po, :o, CAST(:it AS jsonb)) RETURNING id"),
            {"c": cid, "p": pos, "r": int(body.recipe_id), "n": str(r["name"])[:200], "y": int(r.get("yields") or 0),
             "pr": int(r.get("prep_time") or 0), "ck": int(r.get("cook_time") or 0), "s": body.side, "po": 0.5 if body.side else 1.0,
             "o": M.oven_of(str(r.get("description") or "")), "it": json.dumps(items)})).scalar()  # fmt: skip
    return {"id": did, "menu": await _menu(engine, mid)}


class DishChange(BaseModel):
    side: bool | None = None
    portion: float | None = Field(None, gt=0, le=4)
    ahead: bool | None = Field(None, description="its preparation can be done ahead (mise en place)")
    oven_c: int | None = Field(None, ge=0, le=300, description="its oven temperature (0: none)")
    prep_minutes: int | None = Field(None, ge=0, le=2880)
    cook_minutes: int | None = Field(None, ge=0, le=2880)
    course_id: int | None = None
    move: int | None = Field(None, ge=-1, le=1)


@router.put("/{mid:int}/dishes/{did:int}")
async def change_dish(request: Request, mid: int, did: int, body: DishChange) -> dict[str, Any]:
    engine = request.app.state.engine
    sets: dict[str, Any] = {}
    if body.side is not None:
        sets["side"] = body.side
        if body.portion is None:
            sets["portion"] = 0.5 if body.side else 1.0
    for k in ("portion", "ahead", "prep_minutes", "cook_minutes"):
        if getattr(body, k) is not None:
            sets[k] = getattr(body, k)
    if body.oven_c is not None:
        sets["oven_c"] = body.oven_c or None
    async with engine.begin() as conn:
        d = (await conn.execute(text("SELECT d.id, d.course_id, d.position FROM menu_dish d JOIN menu_course c ON c.id = d.course_id "
                                     "WHERE d.id = :d AND c.menu_id = :m"), {"d": did, "m": mid})).mappings().first()  # fmt: skip
        if d is None:
            raise HTTPException(404, "no such dish on this menu")
        if body.course_id is not None and body.course_id != d["course_id"]:
            if not (await conn.execute(text("SELECT 1 FROM menu_course WHERE id = :c AND menu_id = :m"), {"c": body.course_id, "m": mid})).scalar():
                raise HTTPException(422, "no such course on this menu")
            sets["course_id"] = body.course_id
        for k, v in sets.items():  # each a fixed column name from above
            await conn.execute(text(f"UPDATE menu_dish SET {k} = :v WHERE id = :d"), {"v": v, "d": did})  # nosec B608 - fixed column names
        if body.move:
            earlier = "SELECT id, position FROM menu_dish WHERE course_id = :c AND id <> :d AND position < :p ORDER BY position DESC, id DESC LIMIT 1"
            later = "SELECT id, position FROM menu_dish WHERE course_id = :c AND id <> :d AND position > :p ORDER BY position, id LIMIT 1"
            other = (await conn.execute(text(earlier if body.move < 0 else later), {"c": d["course_id"], "d": did, "p": d["position"]})).mappings().first()
            if other:
                await conn.execute(text("UPDATE menu_dish SET position = :p WHERE id = :d"), {"p": other["position"], "d": did})
                await conn.execute(text("UPDATE menu_dish SET position = :p WHERE id = :d"), {"p": d["position"], "d": other["id"]})
        await _drop_empty(conn, mid)
    return await _menu(engine, mid)


async def _drop_empty(conn: Any, mid: int) -> None:
    await conn.execute(text("DELETE FROM menu_course c WHERE c.menu_id = :m AND NOT EXISTS (SELECT 1 FROM menu_dish d WHERE d.course_id = c.id)"),
                       {"m": mid})  # fmt: skip


@router.delete("/{mid:int}/dishes/{did:int}")
async def drop_dish(request: Request, mid: int, did: int) -> dict[str, Any]:
    engine = request.app.state.engine
    async with engine.begin() as conn:
        n = (await conn.execute(text("DELETE FROM menu_dish d USING menu_course c WHERE c.id = d.course_id AND d.id = :d AND c.menu_id = :m"),
                                {"d": did, "m": mid})).rowcount  # fmt: skip
        if not n:
            raise HTTPException(404, "no such dish on this menu")
        await _drop_empty(conn, mid)
    return await _menu(engine, mid)


class CourseChange(BaseModel):
    name: str | None = Field(None, max_length=80)
    eat_minutes: int | None = Field(None, ge=0, le=600)
    move: int | None = Field(None, ge=-1, le=1)


@router.put("/{mid:int}/courses/{cid:int}")
async def change_course(request: Request, mid: int, cid: int, body: CourseChange) -> dict[str, Any]:
    engine = request.app.state.engine
    async with engine.begin() as conn:
        c = (await conn.execute(text("SELECT id, position FROM menu_course WHERE id = :c AND menu_id = :m"), {"c": cid, "m": mid})).mappings().first()
        if c is None:
            raise HTTPException(404, "no such course on this menu")
        if body.name is not None:
            await conn.execute(text("UPDATE menu_course SET name = NULLIF(:n, '') WHERE id = :c"), {"n": body.name.strip(), "c": cid})
        if body.eat_minutes is not None:
            await conn.execute(text("UPDATE menu_course SET eat_minutes = :e WHERE id = :c"), {"e": body.eat_minutes, "c": cid})
        if body.move:
            ids = (await conn.execute(text("SELECT id FROM menu_course WHERE menu_id = :m ORDER BY position, id"), {"m": mid})).scalars().all()
            i = ids.index(cid)
            j = i + body.move
            if 0 <= j < len(ids):
                ids[i], ids[j] = ids[j], ids[i]
                for n, x in enumerate(ids, 1):
                    await conn.execute(text("UPDATE menu_course SET position = :p WHERE id = :c"), {"p": n, "c": x})
    return await _menu(engine, mid)


@router.post("/{mid:int}/kitchenowl")
async def to_kitchenowl(request: Request, mid: int) -> dict[str, Any]:
    """Each dish on KitchenOwl's planner for the menu's day, at the servings it needs for the guests, and every
    ingredient on the shopping list scaled (KitchenOwl adds amounts already there together)."""
    from app.modules.shopping import shopping as S

    engine = request.app.state.engine
    m = await _menu(engine, mid)
    st = await S.load_settings(request)
    if not st.get("household_id") or not st.get("list_id"):
        raise HTTPException(409, "choose your KitchenOwl household and list on the Shopping page first")
    if not m["on_date"]:
        raise HTTPException(422, "give the menu a date first")
    when = int(datetime.combine(date.fromisoformat(m["on_date"]), time(12)).timestamp() * 1000)
    async with engine.connect() as conn:
        raw = {d["id"]: d["items"] for d in (await conn.execute(text(
            "SELECT d.id, d.items FROM menu_dish d JOIN menu_course c ON c.id = d.course_id WHERE c.menu_id = :m"), {"m": mid})).mappings()}  # fmt: skip
    planned, items = 0, 0
    for c in m["courses"]:
        for d in c["dishes"]:
            await S.kitchenowl_post(f"/api/household/{int(st['household_id'])}/planner/recipe",
                                    {"recipe_id": int(d["recipe_id"]), "cooking_date": when, "yields": int(d["servings"])})  # fmt: skip
            planned += 1
            f = M.factor(m["guests"], d["portion"], d["yields"])
            add = [{"id": int(i["id"]), "name": i["name"], "description": M.scaled(i.get("description") or "", f), "optional": bool(i.get("optional"))}
                   for i in raw.get(d["id"]) or [] if isinstance(i.get("id"), int) and not i.get("optional")]  # fmt: skip
            if add:
                await S.kitchenowl_post(f"/api/shoppinglist/{int(st['list_id'])}/recipeitems", {"items": add})
                items += len(add)
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE menu SET planned_at = now() WHERE id = :i"), {"i": mid})
    return {"planned": planned, "items": items}
