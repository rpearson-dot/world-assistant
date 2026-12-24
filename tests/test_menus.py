"""Menus: courses from the dishes added, sides at smaller portions, amounts scaled for the guests, a cooking schedule
worked back from the first course with time to eat each, and the day's dishes put on a pretend KitchenOwl."""

from __future__ import annotations

import asyncio
import importlib
import os
import re
import subprocess
from datetime import date, time
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from app.modules.menus import plan as M


def test_amounts_scale_for_the_guests() -> None:
    assert M.servings(6, 0.5) == 3 and M.servings(5, 0.5) == 3 and M.servings(4, 1) == 4
    assert M.factor(6, 1, 4) == 1.5
    assert M.scaled("200 g", 1.5) == "300 g" and M.scaled("7 g", 0.5) == "3.5 g" and M.scaled("1 kg", 0.5) == "500 g"
    assert M.scaled("2", 1.25) == "3" and M.scaled("500 ml milk", 3) == "1.5 l milk" and M.scaled("a pinch", 2) == "a pinch"
    assert M.oven_of("Heat the oven to 180°C (160°C fan).") == 180 and M.oven_of("Simmer for 5 minutes") is None


def _menu() -> tuple[dict[str, Any], list[dict[str, Any]]]:
    courses = [
        {"name": "Starter", "eat_minutes": 30, "dishes": [{"name": "Gravadlax", "prep_minutes": 20, "cook_minutes": 0, "ahead": True}]},
        {"name": "Main", "eat_minutes": 45, "dishes": [
            {"name": "Beef", "prep_minutes": 15, "cook_minutes": 90, "ahead": True, "oven_c": 180},
            {"name": "Roast potatoes", "prep_minutes": 20, "cook_minutes": 50, "ahead": False, "oven_c": 200}]},
        {"name": "Dessert", "eat_minutes": 0, "dishes": [{"name": "Soufflé", "prep_minutes": 15, "cook_minutes": 12, "ahead": False, "oven_c": 190}]},
    ]  # fmt: skip
    return {"on_date": date(2026, 12, 31), "serve_at": time(19, 30)}, courses


def test_the_schedule_works_back_from_the_first_course() -> None:
    s = M.schedule(*_menu())
    assert s["serve"] == [{"course": "Starter", "at": "19:30"}, {"course": "Main", "at": "20:00"}, {"course": "Dessert", "at": "20:45"}]
    assert [a["dish"] for a in s["ahead"]] == ["Gravadlax", "Beef"] and s["ahead_minutes"] == 35  # mise en place
    assert s["start"] == "18:30"  # the beef goes in 90 minutes before the main
    beef = next(t for t in s["timeline"] if t["dish"] == "Beef")
    assert (beef["at"], beef["until"], beef["oven"]) == ("18:30", "20:00", 180)
    assert any("Soufflé: preparing it 20:18 to 20:33 falls while Main is eaten" in w for w in s["warnings"])
    assert any("180°C for Beef and 200°C for Roast potatoes" in w for w in s["warnings"])


def test_preparation_ahead_leaves_the_meal_free() -> None:
    m, cs = _menu()
    cs[2]["dishes"][0]["ahead"] = True
    cs[1]["dishes"][1]["oven_c"] = 180
    assert M.schedule(m, cs)["warnings"] == []


def test_an_empty_course_is_not_served() -> None:
    m, cs = _menu()
    cs.insert(1, {"name": "Sorbet", "eat_minutes": 10, "dishes": []})
    assert [s["course"] for s in M.schedule(m, cs)["serve"]] == ["Starter", "Main", "Dessert"]


def test_the_page_scripts_compile(tmp_path: Any) -> None:
    from app.modules.menus.page import CARD, PAGE, SCHEDULE

    for n, p in enumerate((PAGE, CARD, SCHEDULE)):
        f = tmp_path / f"p{n}.js"
        f.write_text(p.split("<script>")[-1].split("</script>")[0].replace("\\\\u2019", "\\u2019"))
        subprocess.run(["node", "--check", str(f)], check=True)


def test_the_page_calls_real_routes() -> None:
    from app.main import app
    from app.modules.menus.page import PAGE

    paths = set(app.openapi()["paths"])
    for p in set(re.findall(r"'(/v1/menus[^'?]*)'", PAGE)):
        p = p.rstrip("/")
        assert any(x == p or x.startswith(p + "/") for x in paths), p


@pytest.fixture
def db() -> Any:
    url = os.environ.get("WA_TEST_DATABASE_URL")
    if not url:
        pytest.skip("WA_TEST_DATABASE_URL not set")
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    sync = sa.create_engine(url)
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS menu_dish, menu_course, menu CASCADE"))
        with Operations.context(MigrationContext.configure(conn)):
            importlib.import_module("migrations.versions.0112_menus").upgrade()
    yield url
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS menu_dish, menu_course, menu CASCADE"))
    sync.dispose()


RECIPES = {
    1: {"id": 1, "name": "Beef Wellington", "yields": 4, "prep_time": 30, "cook_time": 60, "description": "Bake at 200°C.",
        "items": [{"id": 11, "name": "beef fillet", "description": "800 g"}, {"id": 12, "name": "eggs", "description": "2"}]},
    2: {"id": 2, "name": "Green beans", "yields": 4, "prep_time": 10, "cook_time": 5, "description": "",
        "items": [{"id": 13, "name": "green beans", "description": "400 g"}]},
}  # fmt: skip


def test_a_menu_is_made_changed_and_put_on_kitchenowl(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.auth import require_token
    from app.modules.menus import api as MA
    from app.modules.shopping import shopping as S

    posted: list[tuple[str, Any]] = []

    async def get(path: str, transport: Any = None) -> Any:
        if path.endswith("/recipe"):
            return [{"id": r["id"], "name": r["name"], "yields": r["yields"]} for r in RECIPES.values()]
        return RECIPES[int(path.rsplit("/", 1)[1])]

    async def post(path: str, body: Any, transport: Any = None) -> Any:
        posted.append((path, body))
        return {}

    async def ko(request: Any) -> dict[str, Any]:
        return {"household_id": 3, "list_id": 5}

    monkeypatch.setattr(S, "kitchenowl_get", get)
    monkeypatch.setattr(S, "kitchenowl_post", post)
    monkeypatch.setattr(S, "load_settings", ko)

    async def go() -> None:
        engine = create_async_engine(db)
        app = FastAPI()
        app.state.engine = engine
        app.include_router(MA.router)
        app.dependency_overrides[require_token] = lambda: None
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
                assert [r["name"] for r in (await c.get("/v1/menus/recipes?q=bea")).json()["recipes"]] == ["Green beans"]
                mid = (await c.post("/v1/menus", json={"title": "New Year", "on_date": "2026-12-31", "serve_at": "19:30", "guests": 6})).json()["id"]
                m = (await c.post(f"/v1/menus/{mid}/dishes", json={"recipe_id": 1, "course_name": "Main"})).json()["menu"]
                main = m["courses"][0]
                assert main["label"] == "Main" and main["dishes"][0]["servings"] == 6 and main["dishes"][0]["oven_c"] == 200
                assert main["dishes"][0]["scaled"][0] == {"name": "beef fillet", "amount": "1.2 kg", "optional": False}
                m = (await c.post(f"/v1/menus/{mid}/dishes", json={"recipe_id": 2, "course_id": main["id"], "side": True})).json()["menu"]
                beans = m["courses"][0]["dishes"][1]
                assert beans["side"] and beans["portion"] == 0.5 and beans["servings"] == 3 and beans["scaled"][0]["amount"] == "300 g"
                m = (await c.post(f"/v1/menus/{mid}/dishes", json={"recipe_id": 2, "course_name": ""})).json()["menu"]  # a new course
                assert [x["label"] for x in m["courses"]] == ["Main", "Course 2"]
                second = m["courses"][1]
                m = (await c.put(f"/v1/menus/{mid}/courses/{second['id']}", json={"name": "Starter", "move": -1})).json()
                assert [x["label"] for x in m["courses"]] == ["Starter", "Main"]
                m = (await c.delete(f"/v1/menus/{mid}/dishes/{second['dishes'][0]['id']}")).json()
                assert [x["label"] for x in m["courses"]] == ["Main"]  # an emptied course goes
                m = (await c.put(f"/v1/menus/{mid}/dishes/{beans['id']}", json={"side": False})).json()
                assert m["courses"][0]["dishes"][1]["portion"] == 1.0
                assert m["schedule"]["serve"] == [{"course": "Main", "at": "19:30"}]
                r = (await c.post(f"/v1/menus/{mid}/kitchenowl")).json()
                assert r == {"planned": 2, "items": 3}
                plans = [b for p, b in posted if p == "/api/household/3/planner/recipe"]
                assert {b["recipe_id"]: b["yields"] for b in plans} == {1: 6, 2: 6}
                shop = [i for p, b in posted if p == "/api/shoppinglist/5/recipeitems" for i in b["items"]]
                assert {"id": 11, "name": "beef fillet", "description": "1.2 kg", "optional": False} in shop
                assert (await c.delete(f"/v1/menus/{mid}")).status_code == 200
        finally:
            await engine.dispose()

    asyncio.run(go())
