"""Nutrition: reading the UK food tables, telling which food an ingredient is, and the sums. The foods here are made up in
the tables' own layout."""

from __future__ import annotations

import asyncio
import importlib
import io
import os
import re
import subprocess
import zipfile
from datetime import date
from typing import Any
from xml.sax.saxutils import escape

import httpx
import pytest
from sqlalchemy import text

from app.modules.nutrition import foods as F
from app.modules.nutrition import sums as S

PROX = ["Food Code", "Food Name", "Description", "Group", "Previous", "Main data references", "Footnote", "Water (g)", "Total nitrogen (g)", "Protein (g)", "Fat (g)",
        "Carbohydrate (g)", "Energy (kcal) (kcal)", "Energy (kJ) (kJ)", "Starch (g)", "Total sugars (g)", "NSP (g)", "AOAC fibre (g)", "Satd FA /100g FA (g)", "Satd FA /100g fd (g)"]  # fmt: skip
INORG = [*PROX[:7], "Sodium (mg)", "Potassium (mg)"]
#         code, name, protein, fat, carbs, kcal, sugars, nsp, fibre, sat, sodium
FOODS = [("11-001", "Flour, wheat, white, plain, soft", "10", "1", "80", "350", "1", "3", "4", "0.2", "2"),
         ("12-001", "Eggs, chicken, whole, raw", "12", "9", "Tr", "130", "Tr", "0.0", "0.0", "2.5", "150"),
         ("12-002", "Butter, unsalted", "0.6", "82", "0.6", "744", "0.6", "0", "", "52", "9"),
         ("13-001", "Cinnamon, ground", "4", "3", "N", "N", "N", "N", "N", "0.6", "10"),
         ("13-002", "Cocoa powder", "18", "21", "11", "312", "Tr", "10", "N", "12", "N"),
         ("13-003", "Chicken, dark meat, raw", "21", "3", "0", "109", "0", "0", "0", "0.8", "90"),
         ("13-004", "Chicken pie, homemade", "10", "15", "20", "250", "1", "1", "1", "5", "300"),
         ("13-005", "Salt", "0", "0", "0", "0", "0", "0", "0", "0", "39300")]  # fmt: skip


def workbook(extra: int = 1200, prox: list[str] = PROX) -> bytes:
    """A spreadsheet laid out like the published one: a header row, two rows of codes and names, then the foods."""
    more = [(f"20-{n:04d}"[:7], f"Filler {n}", *["1"] * 9) for n in range(1000, 1000 + extra)]
    p = [prox, ["", "", "", "", "", "", "", "WATER", "TOTNIT", "PROT"], ["", "", "", "", "", "", "", "Water"]]
    i = [INORG, ["", "", "", "", "", "", "", "NA"], []]
    for c, n, pr, fa, ca, k, su, nsp, ao, sat, na in [*FOODS, *more]:
        p.append([c, n, "x", "A", "", "ref", "", "10", "1", pr, fa, ca, k, "1", "1", su, nsp, ao, "1", sat])
        i.append([c, n, "x", "A", "", "ref", "", na, "1"])

    def sheet(rows: list[list[str]]) -> str:
        col = lambda k: chr(65 + k)
        return ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>' + "".join(
            "<row>" + "".join(f'<c r="{col(k)}{r}" t="inlineStr"><is><t>{escape(v)}</t></is></c>' for k, v in enumerate(row) if v) + "</row>"
            for r, row in enumerate(rows, 1)) + "</sheetData></worksheet>")  # fmt: skip

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                   '<sheets><sheet name="1.1 Notes" r:id="r0"/><sheet name="1.3 Proximates" r:id="r1"/><sheet name="1.4 Inorganics" r:id="r2"/></sheets></workbook>')  # fmt: skip
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="r{n}" Target="worksheets/s{n}.xml"/>' for n in range(3)) + "</Relationships>")  # fmt: skip
        for n, rows in enumerate(([["Notes"]], p, i)):
            z.writestr(f"xl/worksheets/s{n}.xml", sheet(rows))
    return buf.getvalue()


ALL = {f["code"]: f for f in F.parse(workbook())}


def test_the_tables_are_read_with_traces_as_nothing_and_not_known_as_not_known() -> None:
    egg, cinnamon, butter, cocoa = (ALL[c] for c in ("12-001", "13-001", "12-002", "13-002"))
    assert egg["kcal"] == 130 and egg["carbs"] == 0 and egg["salt"] == 0.375 and egg["saturates"] == 2.5
    assert cinnamon["kcal"] is None and cinnamon["carbs"] is None and cinnamon["protein"] == 4
    assert butter["fibre"] == 0 and cocoa["fibre"] == 13.3 and cocoa["salt"] is None  # NSP where there is no AOAC figure
    assert F.value("(0.5)") == 0.5 and F.value("N") is None and F.value("") is None and F.value("Tr") == 0 and F.value("-3") is None


def test_a_file_that_is_not_the_tables_loads_nothing() -> None:
    with pytest.raises(ValueError, match="only 8 foods"):
        F.parse(workbook(extra=0))
    with pytest.raises(ValueError, match="no column for kcal"):
        F.parse(workbook(prox=[h.replace("kcal", "cals") for h in PROX]))


def test_only_what_is_plainly_the_same_food_is_matched() -> None:
    same = lambda n: (F.same(n, ALL.values()) or {}).get("code")
    assert same("plain flour") == "11-001" and same("large free-range eggs, beaten") == "12-001" and same("Unsalted butter, softened") == "12-002"
    assert same("peanut butter") is None and same("egg noodles") is None and same("chicken") is None  # not in these tables, or a choice
    assert same("chicken stock cube") is None and "packet" in str(F.warning("beef stock cubes"))
    assert F.nothing("boiling water") and not F.nothing("rose water")
    assert F.each("medium eggs") == 50 and F.each("garlic cloves") == 4 and F.each("celeriac") is None
    assert F.search("chicken thighs", ALL.values())[0]["code"] == "13-003"  # raw meat before a pie


def test_amounts_become_grams_or_say_what_is_missing() -> None:
    assert S.grams("200 g", "x")[0] == 200 and S.grams("1.5 kg", "x")[0] == 1500 and S.grams("2 x 400g tins", "tomatoes")[0] == 800
    assert S.grams("2 tbsp", "olive oil")[0] == pytest.approx(27.3) and S.grams("3", "eggs") == (150, "3 at 50 g each", True)
    assert S.grams("3", "eggs", 60) == (180, "3 at 60 g each", False)
    assert S.grams("2 tins", "chopped tomatoes")[:2] == (None, "weight") and S.grams("1", "celeriac")[:2] == (None, "weight")
    assert S.grams("", "salt")[:2] == (None, "amount") and S.grams("to taste", "salt")[:2] == (None, "amount")


RECIPE = {"id": 1, "name": "Test cake", "yields": 4, "items": [
    {"name": "plain flour", "description": "200 g"}, {"name": "eggs", "description": "2"}, {"name": "cocoa", "description": "100 g"},
    {"name": "ground cinnamon", "description": "2 g"}, {"name": "celeriac", "description": "1"}, {"name": "dragon fruit", "description": "100 g"},
    {"name": "salt", "description": ""}, {"name": "water", "description": "50 g"}, {"name": "icing", "description": "20 g", "optional": True}]}  # fmt: skip


def test_a_recipe_says_what_it_covers_and_never_hides_a_gap() -> None:
    r = S.recipe(RECIPE, {}, ALL)
    state = {i["name"]: i["state"] for i in r["ingredients"]}
    assert state == {"plain flour": "counted", "eggs": "counted", "cocoa": "counted", "ground cinnamon": "small", "celeriac": "weight", "dragon fruit": "food",
                     "salt": "amount", "water": "left out", "icing": "left out"}  # fmt: skip
    assert r["total"]["kcal"] == 700 + 130 + 312 and r["serving"]["kcal"] == round((700 + 130 + 312) / 4)
    assert (r["counted"], r["of"]) == (4, 7) and r["missing"] == ["celeriac", "dragon fruit", "salt"] and r["to_confirm"] == 3
    assert r["unknown"]["salt"] == ["cocoa"]
    assert S.recipe({**RECIPE, "yields": 0}, {}, ALL)["serving"] is None  # how many it makes is not known


def test_your_choices_come_first() -> None:
    ch = {"dragon fruit": {"own": {"kcal": 60.0, "salt": 0.1}}, "celeriac": {"code": "11-001", "grams_each": 600}, "eggs": {"code": "12-001", "grams_each": 60}, "cocoa": {"leave_out": True}}
    r = S.recipe(RECIPE, ch, ALL)
    by = {i["name"]: i for i in r["ingredients"]}
    assert by["dragon fruit"]["values"]["kcal"] == 60 and by["dragon fruit"]["values"]["fat"] is None and "dragon fruit" in r["unknown"]["fat"]
    assert by["celeriac"]["grams"] == 600 and by["eggs"]["grams"] == 120 and by["cocoa"]["state"] == "left out" and r["to_confirm"] == 1


def test_a_week_is_one_serving_of_each_planned_meal() -> None:
    d = date(2027, 1, 4)
    r = S.recipe(RECIPE, {}, ALL)
    none = S.recipe({**RECIPE, "yields": 0}, {}, ALL)
    w = S.week(d, 7, {d: [{"id": 1, "name": "Test cake"}, {"id": 1, "name": "Test cake"}], date(2027, 1, 6): [{"id": 2, "name": "B"}, {"id": 3, "name": "C"}]}, {1: r, 2: none, 3: None})
    assert w["days"][0]["total"]["kcal"] == 2 * r["serving"]["kcal"] and w["days"][0]["short"] and w["days"][1]["total"] is None and not w["days"][1]["short"]
    assert w["days_with_meals"] == 1 and w["average"] == w["days"][0]["total"]
    assert [m["why"] for m in w["days"][2]["meals"]] == ["KitchenOwl has no number of servings for it", "the recipe could not be read"]


def test_the_page_compiles_and_calls_real_routes(tmp_path: Any) -> None:
    from app.main import app
    from app.modules.nutrition.page import PAGE

    f = tmp_path / "p.js"
    f.write_text(PAGE.split("<script>")[-1].split("</script>")[0])
    subprocess.run(["node", "--check", str(f)], check=True)
    paths = set(app.openapi()["paths"])
    for p in set(re.findall(r"'(/v1/nutrition[^'?]*)", PAGE)):
        assert any(x == p.rstrip("/") or x.startswith(p.rstrip("/") + "/") for x in paths), p


def test_the_module_can_be_turned_off_and_is_a_page_each_person_adds() -> None:
    from app import pagestyle
    from app.modules import registry

    m = registry.get("nutrition")
    assert m and not m.core and m.needs == ("shopping",) and "nutrition" in pagestyle.EXTRAS


@pytest.fixture
def db() -> Any:
    url = os.environ.get("WA_TEST_DATABASE_URL")
    if not url:
        pytest.skip("WA_TEST_DATABASE_URL not set")
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    sync = sa.create_engine(url)
    drop = "DROP TABLE IF EXISTS nutrition_food, nutrition_choice CASCADE"
    with sync.begin() as conn:
        conn.execute(text(drop))
        conn.execute(text("CREATE TABLE IF NOT EXISTS app_setting (key text PRIMARY KEY, value jsonb NOT NULL, updated_at timestamptz NOT NULL DEFAULT now())"))
        conn.execute(text("DELETE FROM app_setting WHERE key IN ('nutrition.tables', 'shopping')"))
        with Operations.context(MigrationContext.configure(conn)):
            importlib.import_module("migrations.versions.0118_nutrition").upgrade()
    yield url
    with sync.begin() as conn:
        conn.execute(text(drop))
        conn.execute(text("DELETE FROM app_setting WHERE key IN ('nutrition.tables', 'shopping')"))
    sync.dispose()


def test_the_tables_are_fetched_kept_and_used(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.auth import require_token
    from app.clock import today
    from app.modules.nutrition import api as N
    from app.modules.shopping import shopping as SH

    site = {"file": workbook(), "asked": []}
    book = "https://assets.publishing.service.gov.uk/media/1/CoFID_2021..xlsx"

    def govuk(req: httpx.Request) -> httpx.Response:
        site["asked"].append(str(req.url))
        if req.url.host == "www.gov.uk":
            return httpx.Response(200, json={"details": {"attachments": [
                {"url": "https://assets.publishing.service.gov.uk/media/1/guide.pdf", "title": "User guide"},
                {"url": "https://assets.publishing.service.gov.uk/media/1/CoFID_oldFoods.xlsx", "title": "old foods"},
                {"url": "https://elsewhere.example/CoFID.xlsx", "title": "not GOV.UK"}, {"url": book, "title": "dataset"}]}})  # fmt: skip
        return httpx.Response(200, content=site["file"])

    async def owl(path: str, *_a: Any) -> Any:
        if path.endswith("/planner"):
            import datetime as dt

            ms = dt.datetime.combine(today(), dt.time(12), dt.UTC).timestamp() * 1000
            return [{"cooking_date": ms, "recipe": {"id": 1, "name": "Test cake"}}]
        return [{"id": 1, "name": "Test cake"}] if path.endswith("/recipe") else RECIPE

    monkeypatch.setattr(SH, "kitchenowl_get", owl)

    async def go() -> None:
        engine = create_async_engine(db)
        app = FastAPI()
        app.state.engine = engine
        app.include_router(N.router)
        app.dependency_overrides[require_token] = lambda: None
        try:
            async with engine.begin() as conn:
                await conn.execute(text("INSERT INTO app_setting (key, value) VALUES ('shopping', '{\"household_id\": 1}')"))
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c, httpx.AsyncClient(transport=httpx.MockTransport(govuk)) as g:
                assert (await c.get("/v1/nutrition/recipe/1")).status_code == 409  # no tables yet
                assert (await N.load(engine, g))["foods"] == 1208 and site["asked"][-1] == book and len(site["asked"]) == 2
                assert (await N.load_if_due(engine))["skipped"] == "up to date"
                site["file"] = b"not a spreadsheet"
                assert (await N.load(engine, g))["error"]
                o = (await c.get("/v1/nutrition")).json()
                assert o["foods"] == 1208 and o["error"] and o["recipes"] == [{"id": 1, "name": "Test cake"}]  # what was here stays

                assert (await c.get("/v1/nutrition/recipe/1")).json()["counted"] == 4
                assert (await c.put("/v1/nutrition/choice", json={"name": "Dragon Fruit", "own": {"kcal": 60, "fat": 0.4}})).status_code == 200
                assert (await c.put("/v1/nutrition/choice", json={"name": "x", "code": "99-999"})).status_code == 422
                assert (await c.put("/v1/nutrition/choice", json={"name": "x", "code": "12-001", "leave_out": True})).status_code == 422
                r = (await c.post("/v1/nutrition/recipe/1/confirm")).json()
                assert r["counted"] == 5 and r["to_confirm"] == 0
                w = (await c.get("/v1/nutrition/week")).json()
                assert w["days"][0]["meals"][0]["serving"] == r["serving"] and w["meals"] == 1 and len(w["days"]) == 7
                assert (await c.get("/v1/nutrition/foods?q=butter")).json()["foods"][0]["code"] == "12-002"
                assert (await c.delete("/v1/nutrition/choice", params={"name": "dragon fruit"})).json() == {"forgotten": True}
                assert (await c.get("/v1/nutrition/recipe/1")).json()["counted"] == 4
        finally:
            await engine.dispose()

    asyncio.run(go())
