"""The assistant's tools for Activity, Nutrition, Menus and scanned recipes."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

from app import actions
from app.assistant import TOOLS
from app.assistant_base import ToolError
from app.modules.nutrition import api as N

REQ: Any = SimpleNamespace()


def say(name: str, **args: Any) -> str:
    return str(asyncio.run(TOOLS[name].run(REQ, args))["text"])


def test_they_only_read() -> None:
    assert all(TOOLS[n].kind == "query" for n in ("what_it_did", "nutrition_week", "recipe_nutrition", "menu", "recipes_to_check"))


def test_what_it_did_and_why(monkeypatch: pytest.MonkeyPatch) -> None:
    now = datetime.now(UTC)
    row = lambda h, what, why, who=None, ok=True, detail=None: {"at": now - timedelta(hours=h), "module": "ocpp", "name": "Car charger", "what": what, "why": why, "who": who, "ok": ok, "detail": detail}
    pages = {None: {"actions": [row(1, "Started charging the car", "the cheap hours began"), {**row(2, "Opened the kitchen valve", "", "Person A"), "module": "rooms", "name": "Rooms"}], "next": "p2"},
             "p2": {"actions": [row(3, "Stopped the car", "it is full", ok=False, detail="no answer"), row(90, "Started charging the car", "old")], "next": "p3"}}  # fmt: skip
    asked: list[Any] = []

    async def listing(_r: Any, by_itself: bool, limit: int, before: Any) -> dict[str, Any]:
        asked.append((by_itself, before))
        return pages[before]

    monkeypatch.setattr(actions, "list_actions", listing)
    said = say("what_it_did")
    assert "Started charging the car, because the cheap hours began" in said and "(asked by Person A)" in said and "did not work: Stopped the car" in said and "[no answer]" in said
    assert "old" not in said and [b for _, b in asked] == [None, "p2"]  # no further back than was asked
    assert say("what_it_did", about="the car").count("\n") == 1 and "kitchen" in say("what_it_did", about="kitchen")
    assert say("what_it_did", about="boiler").startswith("Nothing about boiler")


FIG = {"kcal": 500.0, "fat": 10.0, "saturates": 2.0, "carbs": 60.0, "sugars": 5.0, "fibre": 6.0, "protein": 20.0, "salt": 1.2}


def test_nutrition_says_what_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    meal = {"id": 1, "name": "Pasta", "why": "without 1 of its 5 ingredients", "serving": FIG}
    week: dict[str, Any] = {"meals": 1, "days": [{"date": "2027-01-04", "meals": [meal], "total": FIG, "short": True}, {"date": "2027-01-05", "meals": [], "total": None, "short": False}],
                            "average": FIG, "days_with_meals": 1, "short": True}  # fmt: skip

    async def get_week(_r: Any, start: Any = None, days: int = 7) -> dict[str, Any]:
        if days == 14:
            raise HTTPException(409, "The food tables are not here yet")
        return week

    async def overview(_r: Any) -> dict[str, Any]:
        return {"kitchenowl": None, "recipes": [{"id": 1, "name": "Tomato pasta"}, {"id": 2, "name": "Pasta bake"}, {"id": 3, "name": "Pasta"}]}

    async def one(_r: Any, rid: int) -> dict[str, Any]:
        return {"name": "Pasta", "serving": FIG if rid == 3 else None, "servings": 4, "total": FIG, "counted": 4 if rid == 3 else 0, "of": 5, "missing": ["salt"], "ingredients": []}

    monkeypatch.setattr(N, "week", get_week)
    monkeypatch.setattr(N, "overview", overview)
    monkeypatch.setattr(N, "one", one)
    said = say("nutrition_week")
    assert "Mon 4 Jan: Pasta (without 1 of its 5 ingredients), at least 500 kcal" in said and "6 g fibre" in said and "true figures are higher" in said
    with pytest.raises(ToolError, match="not here yet"):
        say("nutrition_week", days=30)
    assert "one of 4 servings: 500 kcal" in say("recipe_nutrition", recipe="pasta") and "not counted: salt" in say("recipe_nutrition", recipe="Pasta")
    assert "none of its ingredients" in say("recipe_nutrition", recipe="bake")
    with pytest.raises(ToolError, match="Which recipe"):
        say("recipe_nutrition", recipe="past")


def test_a_menu_and_recipes_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    import contextlib

    from app.modules.menus import api as M

    async def menus(_r: Any) -> dict[str, Any]:
        return {"menus": [{"id": 1, "title": "New Year", "on_date": "2026-12-31", "guests": 6, "dishes": 2}]}

    async def one(_r: Any, _i: int) -> dict[str, Any]:
        return {"title": "New Year", "on_date": "2026-12-31", "serve_at": "19:30:00", "guests": 6, "schedule": {"warnings": ["two things at once"]},
                "courses": [{"label": "Main", "dishes": [{"name": "Beef", "side": False}, {"name": "Beans", "side": True}]}]}  # fmt: skip

    monkeypatch.setattr(M, "menus", menus)
    monkeypatch.setattr(M, "one", one)
    assert "New Year, 2026-12-31, for 6, 2 dishes" in say("menu")
    assert "first course at 19:30, for 6" in say("menu", menu="new") and "Main: Beef, Beans (side)" in say("menu", menu="new") and "two things at once" in say("menu", menu="new")
    with pytest.raises(ToolError, match="no menu"):
        say("menu", menu="easter")

    rows = [{"id": 2, "state": "draft", "title": "Sponge", "error": None}, {"id": 1, "state": "failed", "title": None, "error": "too slow"}]

    @contextlib.asynccontextmanager
    async def connect() -> Any:
        async def execute(*_a: Any) -> Any:
            return SimpleNamespace(mappings=lambda: rows)

        yield SimpleNamespace(execute=execute)

    monkeypatch.setattr(REQ, "app", SimpleNamespace(state=SimpleNamespace(engine=SimpleNamespace(connect=connect))), raising=False)
    said = say("recipes_to_check")
    assert "2 scanned recipes" in said and "Sponge: ready to check" in said and "A scan: could not be read (too slow)" in said
