"""Recipes from scans: amounts to grams by the book's measures (liquids too), small amounts kept to 0.1 g, oven
temperatures to °C with the fan option, and a scan read by a pretend model into a draft that is changed and sent to a
pretend KitchenOwl."""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from app.modules.recipes import convert as K
from app.modules.recipes import read as R
from tests.test_inbox import PA, _people
from tests.test_inbox import db as inbox_db  # noqa: F401 - a fixture


@pytest.fixture
def db(inbox_db: str) -> Any:  # noqa: F811
    import importlib

    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    sync = sa.create_engine(inbox_db)
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS recipe_draft, recipe_book CASCADE"))
        conn.execute(text("DELETE FROM app_setting WHERE key LIKE 'recipes.%'"))
        with Operations.context(MigrationContext.configure(conn)):
            importlib.import_module("migrations.versions.0108_recipes").upgrade()
            importlib.import_module("migrations.versions.0111_recipe_parts").upgrade()
            importlib.import_module("migrations.versions.0117_recipe_tries").upgrade()
    R._started = False
    yield inbox_db
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS recipe_draft, recipe_book CASCADE"))
    sync.dispose()


def g(q: str, u: str, name: str, m: str = "uk", est: float | None = None) -> dict[str, Any]:
    return K.to_grams(q, u, name, m, est)


def test_quantities_as_written() -> None:
    assert K.number("1½") == 1.5 and K.number("1 1/2") == 1.5 and K.number("¾") == 0.75
    assert K.number("2-3") == 2 and K.number("2 to 3") == 2 and K.number("0,5") == 0.5 and K.number("a few") is None


def test_everything_becomes_grams_by_the_books_measures() -> None:
    assert g("1", "cup", "plain flour")["amount"] == "130 g"  # a UK cup is 250 ml
    assert g("1", "cup", "plain flour", "us")["amount"] == "125 g"
    assert g("1", "pint", "milk")["amount"] == "585 g"  # UK pint, 568 ml
    assert g("1", "pint", "milk", "us")["amount"] == "485 g"
    assert g("8", "oz", "butter")["amount"] == "225 g" and g("2", "lb", "potatoes")["amount"] == "905 g"
    assert g("3", "fl oz", "water")["amount"] == "85 g" and g("1", "l", "stock")["amount"] == "1 kg"
    assert g("1", "stick", "butter", "us")["amount"] == "115 g"


def test_small_amounts_are_not_rounded() -> None:
    assert g("1/4", "tsp", "citric acid")["amount"] == "1.2 g"
    assert g("1", "tsp", "rennet")["amount"] == "5.2 g"
    assert g("7", "g", "fast-action yeast")["amount"] == "7 g" and g("2.5", "g", "salt")["amount"] == "2.5 g"
    assert g("1", "pinch", "salt")["amount"] == "0.4 g"
    assert K.rounded(9.96) == 10.0 and K.rounded(12.4) == 12 and K.rounded(123) == 125


def test_counts_stay_counts_and_unknowns_are_marked() -> None:
    eggs = g("2", "", "eggs")
    assert eggs["amount"] == "2" and eggs["grams"] is None and not eggs["estimated"]
    odd = g("1", "cup", "mystery crumble")
    assert odd["estimated"] and odd["amount"] == "250 g"
    told = g("1", "cup", "mystery crumble", est=110)
    assert told["estimated"] and told["amount"] == "110 g" and "model" in told["how"]
    assert g("1", "handful", "parsley")["amount"] == "1 handful" and g("1", "handful", "parsley")["estimated"]
    assert not g("1", "cup", "water")["estimated"]


def test_oven_temperatures_and_the_fan() -> None:
    assert K.oven("Heat the oven to 350°F.") == "Heat the oven to 175°C."
    assert K.oven("Bake at gas mark 4") == "Bake at 180°C"
    assert K.oven("Bake at gas mark 4", fan=True) == "Bake at 160°C (fan)"
    assert K.oven("Bake at 180°C for 20 minutes", fan=True) == "Bake at 160°C for 20 minutes (fan)"
    assert K.oven("Bake at 160°C fan", fan=True, says_fan=True) == "Bake at 160°C fan"
    assert K.oven("Stir well", fan=True) == "Stir well"


def test_ingredients_are_linked_in_the_method() -> None:
    s = K.with_pills("Rub the butter into the plain flour, then the flour into the milk.", ["plain flour", "butter", "milk", "egg"])
    assert s == "Rub the @butter into the @plain_flour, then the flour into the @milk."


def test_what_kitchenowl_is_sent() -> None:
    from app.modules.recipes.api import to_kitchenowl

    r = R.convert_recipe(R.from_answer({"title": "Scones", "servings": 8, "servings_text": "Makes 8", "prep_minutes": 15, "cook_minutes": 12,
        "ingredients": [{"quantity": "8", "unit": "oz", "name": "self-raising flour"}, {"quantity": "1", "unit": "", "name": "egg", "note": "beaten"},
                        {"quantity": "1", "unit": "tsp", "name": "baking powder", "group": "Dry"}],
        "steps": ["Heat the oven to gas mark 7.", "Rub the self-raising flour together."]}), "uk", fan=True)  # fmt: skip
    body = to_kitchenowl(r, {"title": "A Baking Book", "author": "A Baker"}, "42")
    assert body["yields"] == 8 and body["time"] == 27 and body["cook_time"] == 12 and body["visibility"] == 0
    assert body["source"] == "A Baking Book, A Baker, p. 42"
    assert body["items"] == [{"name": "self-raising flour", "description": "225 g", "optional": False},
                             {"name": "egg", "description": "1 beaten", "optional": False},
                             {"name": "baking powder", "description": "4.5 g dry", "optional": False}]  # fmt: skip
    assert "1. Heat the oven to 200°C. (fan)" in body["description"] and "@self-raising_flour" in body["description"]
    assert body["description"].startswith("*Makes 8*")


def test_an_ingredient_twice_is_sent_once() -> None:
    from app.modules.recipes.api import to_kitchenowl

    r = R.convert_recipe(R.from_answer({"title": "Bread", "tags": ["Baking", "baking"], "ingredients": [
        {"quantity": "300", "unit": "g", "name": "Plain flour", "group": "Dough"}, {"quantity": "1", "unit": "tbsp", "name": "plain flour"},
        {"quantity": "1", "unit": "", "name": "egg"}, {"quantity": "1", "unit": "", "name": "Egg", "note": "to glaze"}], "steps": []}))  # fmt: skip
    body = to_kitchenowl(r, None, None)
    assert body["items"] == [{"name": "Plain flour", "description": "310 g", "optional": False},
                             {"name": "egg", "description": "1 + 1 to glaze", "optional": False}]  # fmt: skip
    assert body["tags"] == ["baking"] or body["tags"] == ["Baking"]


def test_the_page_script_compiles(tmp_path: Any) -> None:
    from app.modules.recipes.page import PAGE

    f = tmp_path / "r.js"
    f.write_text(PAGE.split("<script>")[-1].split("</script>")[0].replace("\\\\n", "\\n"))
    subprocess.run(["node", "--check", str(f)], check=True)


def test_the_page_calls_real_routes() -> None:
    from app.main import app
    from app.modules.recipes.page import PAGE

    paths = set(app.openapi()["paths"])
    for p in set(re.findall(r"'(/v1/recipes[^']*)'", PAGE)):
        p = p.rstrip("/")
        assert any(x == p or x.startswith(p + "/") for x in paths), p


READ = {"title": "Victoria sponge", "servings": 8, "servings_text": "Serves 8", "cook_minutes": 25,
        "ingredients": [{"quantity": "8", "unit": "oz", "name": "caster sugar"}, {"quantity": "4", "unit": "", "name": "eggs"},
                        {"quantity": "½", "unit": "tsp", "name": "fast-action yeast"}, {"quantity": "2", "unit": "tbsp", "name": "milk"}],
        "steps": ["Heat the oven to 350°F.", "Beat the caster sugar and eggs."], "book_title": "A Baking Book", "author": "A Baker",
        "page": "42", "says_fan": False}  # fmt: skip


@pytest.mark.skipif(not os.environ.get("WA_TEST_DATABASE_URL"), reason="WA_TEST_DATABASE_URL not set")
def test_a_scan_is_read_changed_and_sent(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.auth import require_token
    from app.modules.inbox import llm
    from app.modules.inbox import pipeline as P
    from app.modules.recipes import api as RA
    from app.modules.shopping import shopping as S

    asked: list[str] = []

    async def answer(cfg: Any, key: Any, system: str, prompt: str, schema: Any, name: str, client: Any = None) -> dict[str, Any]:
        asked.append(prompt)
        return READ

    async def tell(*a: Any, **k: Any) -> None:
        return None

    sent: list[tuple[str, Any]] = []

    async def post(path: str, body: Any, transport: Any = None) -> Any:
        sent.append((path, body))
        return {"id": 321}

    async def ko_settings(request: Any) -> dict[str, Any]:
        return {"household_id": 3}

    monkeypatch.setattr(llm, "answer", answer)
    monkeypatch.setattr(P, "_tell", tell)
    monkeypatch.setattr(S, "kitchenowl_post", post)
    monkeypatch.setattr(S, "load_settings", ko_settings)

    async def go() -> None:
        engine = create_async_engine(db)
        app = FastAPI()
        app.state.engine = engine
        app.include_router(RA.router)
        app.dependency_overrides[require_token] = lambda: None
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
            await P.save_settings(engine, {**P.DEFAULTS})
            mid = (await P.paste(engine, PA, "From: A <a@example.test>\nSubject: Sponge\n\nA recipe"))["id"]
            parts = [{"name": "scan.pdf", "pages": 1, "texts": ["VICTORIA SPONGE  Serves 8\n8oz caster sugar ... 350F"]}]
            async with engine.begin() as conn:
                await conn.execute(text("UPDATE inbox_message SET parts = CAST(:p AS jsonb) WHERE id = :i"), {"p": json.dumps(parts), "i": mid})
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
                did = (await c.post(f"/v1/recipes/from-message/{mid}", json={})).json()["id"]
                assert (await c.post(f"/v1/recipes/from-message/{mid}", json={"handwritten": True})).json()["id"] == did  # marked twice: one draft
                async with engine.connect() as conn:  # handed on: off the inbox's lists, its post suggestions set aside
                    assert (await conn.execute(text("SELECT handed_to FROM inbox_message WHERE id = :i"), {"i": mid})).scalar() == "recipes"
                    assert not (await conn.execute(text("SELECT count(*) FROM inbox_proposal WHERE message_id = :i AND state = 'proposed'"), {"i": mid})).scalar()
                assert (await c.post("/v1/recipes/from-message/999999", json={})).status_code == 404
                assert (await R.read_waiting(engine))["read"] == 1
                assert "VICTORIA SPONGE" in asked[0]
                d = (await c.get(f"/v1/recipes/{did}")).json()
                assert d["state"] == "draft" and d["pages"] == "42" and d["book_id"] is None
                ings = {i["name"]: i for i in d["recipe"]["ingredients"]}
                assert ings["caster sugar"]["amount"] == "225 g" and ings["eggs"]["amount"] == "4"
                assert ings["fast-action yeast"]["amount"] == "1.6 g"
                assert d["recipe"]["method"][0] == "Heat the oven to 175°C."

                # a book in US measures: its spoons and cups weigh less
                b = (await c.post("/v1/recipes/books", json={"title": "A Baking Book", "author": "A Baker", "measures": "us"})).json()
                r = (await c.put(f"/v1/recipes/{did}", json={"book_id": b["id"]})).json()
                assert {i["name"]: i for i in r["recipe"]["ingredients"]}["milk"]["amount"] == "30 g"
                assert (await c.put(f"/v1/recipes/{did}", json={"book_id": 99999})).status_code == 422

                # your own amount is kept; the fan setting changes the method
                rec = {**r["recipe"], "ingredients": [{**i, "amount": "2 g" if i["name"] == "fast-action yeast" else ""} for i in r["recipe"]["ingredients"]]}
                rec = {k: rec[k] for k in ("title", "servings", "servings_text", "prep", "cook", "total", "ingredients", "steps", "notes", "says_fan", "tags", "intro")}
                rec["ingredients"] = [{k: i.get(k) for k in ("group", "quantity", "unit", "name", "note", "optional", "amount")} for i in rec["ingredients"]]
                assert (await c.put("/v1/recipes/settings", json={"measures": "uk", "fan": True, "pills": True})).status_code == 200
                r = (await c.put(f"/v1/recipes/{did}", json={"recipe": rec})).json()
                assert {i["name"]: i for i in r["recipe"]["ingredients"]}["fast-action yeast"]["amount"] == "2 g"
                assert r["recipe"]["method"][0] == "Heat the oven to 155°C. (fan)"

                s = (await c.post(f"/v1/recipes/{did}/send")).json()
                assert s == {"sent": True, "kitchenowl_id": 321, "updated": False}
                path, body = sent[0]
                assert path == "/api/household/3/recipe" and body["source"] == "A Baking Book, A Baker, p. 42" and body["yields"] == 8
                assert {"name": "fast-action yeast", "description": "2 g", "optional": False} in body["items"]
                assert (await c.post(f"/v1/recipes/{did}/send")).json()["updated"] and sent[1][0] == "/api/recipe/321"
                o = (await c.get("/v1/recipes")).json()
                assert o["drafts"][0]["state"] == "sent" and o["drafts"][0]["book"] == "A Baking Book" and o["settings"]["fan"]
                assert (await c.post(f"/v1/recipes/{did}/again", json={"handwritten": False})).json()["state"] == "queued"
                assert (await c.delete(f"/v1/recipes/{did}")).status_code == 200
                async with engine.connect() as conn:  # forgotten: the scan is the inbox's again
                    assert (await conn.execute(text("SELECT handed_to FROM inbox_message WHERE id = :i"), {"i": mid})).scalar() is None
        finally:
            await engine.dispose()

    asyncio.run(go())


@pytest.mark.skipif(not os.environ.get("WA_TEST_DATABASE_URL"), reason="WA_TEST_DATABASE_URL not set")
def test_a_recipe_scanned_at_the_panel_skips_the_post(db: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    import time

    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.inbox import llm
    from app.modules.inbox import pipeline as P
    from app.modules.scans import letters as scans
    from tests.test_records import _jpeg

    told: list[str] = []

    async def tell(engine: Any, key: str, title: str, *a: Any, **k: Any) -> None:
        told.append(title)

    async def answer(*a: Any, **k: Any) -> dict[str, Any]:
        return READ

    async def texts(engine: Any, mid: int, handwritten: bool, part: int | None = None) -> str:  # the page's print (Tesseract is not everywhere tests run)
        return "VICTORIA SPONGE  8oz caster sugar  4 eggs  Heat the oven to 350F and bake for 25 minutes"

    monkeypatch.setattr(P, "_tell", tell)
    monkeypatch.setattr(llm, "answer", answer)
    monkeypatch.setattr(R, "page_texts", texts)
    monkeypatch.setattr(scans, "folder", lambda: tmp_path)
    inc = tmp_path / "incoming"
    inc.mkdir()
    old = time.time() - 600
    for name, words in (("20261223-100000-000000-001-recipe.jpg", "VICTORIA SPONGE\n8oz caster sugar\n4 eggs"),
                        ("20261223-100010-000000-001.jpg", "Anytown Council\nCouncil Tax Bill")):  # fmt: skip
        (inc / name).write_bytes(_jpeg(words))
        os.utime(inc / name, (old, old))

    async def go() -> None:
        engine = create_async_engine(db)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
            await P.save_settings(engine, {**P.DEFAULTS, "ai": {**P.DEFAULTS["ai"], "kind": "ollama", "url": "http://ollama.invalid"}})
            got = await scans.take(engine)
            assert got["letters"] == 2  # scanned seconds apart, but a recipe is never one letter with post
            async with engine.connect() as conn:
                rows = {r["handed_to"]: r for r in (await conn.execute(text("SELECT id, handed_to, status FROM inbox_message"))).mappings()}
            assert rows["recipes"]["status"] == "read" and rows[None]["status"] in ("queued", "looking")  # only the post waits for the model
            assert "Recipe scanned" in told and "Post scanned" in told
            assert (await R.read_waiting(engine))["read"] == 1
            async with engine.connect() as conn:
                d = (await conn.execute(text("SELECT message_id, state, recipe->>'title' AS t FROM recipe_draft"))).mappings().one()
            assert d["message_id"] == rows["recipes"]["id"] and d["state"] == "draft" and d["t"] == "Victoria sponge"
            # forgotten: back to the Scans page, and read as post after all
            await P.hand_on(engine, d["message_id"], None)
            async with engine.connect() as conn:
                st = (await conn.execute(text("SELECT status, handed_to FROM inbox_message WHERE id = :i"), {"i": d["message_id"]})).mappings().one()
            assert st["status"] == "queued" and st["handed_to"] is None
        finally:
            await engine.dispose()

    asyncio.run(go())


def test_the_method_and_the_ingredients_are_checked_against_each_other() -> None:
    from app.modules.recipes.api import to_kitchenowl

    r = R.convert_recipe(R.from_answer({"title": "Sauce", "servings_text": "2", "ingredients": [
        {"quantity": "50", "unit": "g", "name": "honey"}, {"quantity": "30", "unit": "g", "name": "Dijon mustard"},
        {"quantity": "50", "unit": "g", "name": "vegetable oil"}, {"quantity": "1", "unit": "tbsp", "name": "olive oil"}],
        "steps": ["Put 50g of honey, 50g of Dijon mustard and 30g of vegetable oil into a blender.", "Add 15 ml olive oil."]}))  # fmt: skip
    assert r["checks"] == ["Dijon mustard: 30 g in the ingredients, 50 g in the method", "vegetable oil: 50 g in the ingredients, 30 g in the method"]
    assert r["servings"] == 2  # from "2", as the model gave no number
    body = to_kitchenowl(r, None, None)
    assert body["yields"] == 2 and not body["description"].startswith("*2*")  # a bare number says no more than the yield
    r = R.convert_recipe(R.from_answer({"title": "Scones", "servings_text": "Makes 12 scones", "ingredients": [], "steps": []}))
    assert to_kitchenowl(r, None, None)["description"].startswith("*Makes 12 scones*") and r["servings"] == 12


@pytest.mark.skipif(not os.environ.get("WA_TEST_DATABASE_URL"), reason="WA_TEST_DATABASE_URL not set")
def test_a_failed_send_is_finished_not_repeated(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import FastAPI, HTTPException
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.auth import require_token
    from app.modules.recipes import api as RA
    from app.modules.shopping import shopping as S

    posts: list[str] = []

    async def post(path: str, body: Any, transport: Any = None) -> Any:
        posts.append(path)
        if len(posts) == 1:
            raise HTTPException(502, "KitchenOwl answered HTTP 500")
        return {"id": 77}

    async def get(path: str, transport: Any = None) -> Any:
        return [{"id": 70, "name": "Other"}, {"id": 77, "name": "Victoria sponge"}]

    async def ko_settings(request: Any) -> dict[str, Any]:
        return {"household_id": 3}

    monkeypatch.setattr(S, "kitchenowl_post", post)
    monkeypatch.setattr(S, "kitchenowl_get", get)
    monkeypatch.setattr(S, "load_settings", ko_settings)

    async def go() -> None:
        engine = create_async_engine(db)
        app = FastAPI()
        app.state.engine = engine
        app.include_router(RA.router)
        app.dependency_overrides[require_token] = lambda: None
        try:
            r = R.convert_recipe(R.from_answer(READ))
            async with engine.begin() as conn:
                did = (await conn.execute(text("INSERT INTO recipe_draft (state, recipe) VALUES ('draft', CAST(:r AS jsonb)) RETURNING id"),
                                          {"r": json.dumps(r)})).scalar()  # fmt: skip
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
                assert (await c.post(f"/v1/recipes/{did}/send")).status_code == 502
                assert (await c.post(f"/v1/recipes/{did}/send")).json() == {"sent": True, "kitchenowl_id": 77, "updated": True}
            assert posts == ["/api/household/3/recipe", "/api/recipe/77"]
        finally:
            await engine.dispose()

    asyncio.run(go())


def test_an_amount_in_grams_read_as_an_estimate_is_the_amount() -> None:
    r = R.convert_recipe(R.from_answer({"title": "S", "ingredients": [{"quantity": "", "unit": "g", "name": "cider vinegar", "grams_estimate": 50}], "steps": []}))
    i = r["ingredients"][0]
    assert i["quantity"] == "50" and i["amount"] == "50 g" and not i["estimated"]


def test_a_recipe_sites_own_markup_is_read_without_the_model() -> None:
    page = ('<html><script type="application/ld+json">{"@context": "https://schema.org", "@graph": [{"@type": "WebPage"}, '
            '{"@type": "Recipe", "name": "Scones &amp; jam", "recipeYield": ["8", "8 scones"], "prepTime": "PT15M", "cookTime": "PT12M", '
            '"author": {"@type": "Person", "name": "A Baker"}, "recipeIngredient": ["225g self-raising flour", "1 egg, beaten", '
            '"½ tsp salt", "Pinch of sugar (optional)"], "recipeInstructions": [{"@type": "HowToStep", "text": "Heat the oven to 220C."}, '
            '{"@type": "HowToSection", "itemListElement": [{"@type": "HowToStep", "text": "Mix."}]}]}]}</script></html>')  # fmt: skip
    r = K.schema_recipe(page)
    assert r is not None and r["title"] == "Scones & jam" and r["servings"] == 8 and (r["prep_minutes"], r["cook_minutes"]) == (15, 12)
    assert r["steps"] == ["Heat the oven to 220C.", "Mix."] and r["author"] == "A Baker"
    assert r["ingredients"][0] == {"quantity": "225", "unit": "g", "name": "self-raising flour", "note": "", "optional": False}
    assert r["ingredients"][1]["name"] == "egg" and r["ingredients"][1]["note"] == "beaten"
    assert r["ingredients"][3] == {"quantity": "1", "unit": "Pinch", "name": "sugar", "note": "", "optional": True}
    assert K.schema_recipe("<html><p>No recipe here</p></html>") is None
    assert K.parse_line("1 tsp fast-action dried yeast (7g)") == {"quantity": "1", "unit": "tsp", "name": "fast-action dried yeast", "note": "7g", "optional": False}
    assert K.parse_line("salt and pepper")["quantity"] == ""


@pytest.mark.skipif(not os.environ.get("WA_TEST_DATABASE_URL"), reason="WA_TEST_DATABASE_URL not set")
def test_an_emailed_recipe_is_one_draft_per_attachment_or_link(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from email.message import EmailMessage

    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.inbox import links
    from app.modules.inbox import pipeline as P
    from tests.test_records import _jpeg

    async def tell(*a: Any, **k: Any) -> None:
        return None

    async def answer(*a: Any, **k: Any) -> dict[str, Any]:
        return READ

    class Site:  # a recipe page with its schema.org markup
        def __init__(self, *a: Any, **k: Any) -> None:
            pass

        async def get(self, url: str) -> tuple[str, bytes, str]:
            body = '<script type="application/ld+json">{"@type": "Recipe", "name": "Scones", "recipeYield": "8", "recipeIngredient": ["225g self-raising flour"], "recipeInstructions": "Bake."}</script>'
            return "text/html", body.encode(), url

        async def aclose(self) -> None:
            pass

    monkeypatch.setattr(P, "_tell", tell)
    monkeypatch.setattr(llm_mod(), "answer", answer)
    monkeypatch.setattr(links, "Reader", Site)
    import shutil as _sh

    real_which = _sh.which
    monkeypatch.setattr(_sh, "which", lambda n, *a, **k: None if n == "tesseract" else real_which(n, *a, **k))  # as in CI

    async def go() -> None:
        engine = create_async_engine(db)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
            await P.save_settings(engine, {**P.DEFAULTS})
            m = EmailMessage()
            m["From"], m["To"], m["Subject"] = "Person A <a@example.test>", "family@example.test", "Recipe: two from the book"
            m.set_content("Two recipes")
            for n in (1, 2):
                m.add_attachment(_jpeg(f"Recipe {n}"), maintype="image", subtype="jpeg", filename=f"r{n}.jpg")
            got = await P.paste(engine, PA, raw=bytes(m))
            assert got["status"] == "read"  # handed on: never read as post
            await R.read_waiting(engine, most=0)
            async with engine.connect() as conn:
                parts = (await conn.execute(text("SELECT part FROM recipe_draft WHERE message_id = :m ORDER BY part"), {"m": got["id"]})).scalars().all()
                kind = (await conn.execute(text("SELECT kind FROM inbox_message WHERE id = :m"), {"m": got["id"]})).scalar()
            assert parts == [0, 1] and kind == "recipe"
            linked = await P.paste(engine, PA, "Look at this one https://www.example.com/scones", kind="recipe")
            await R.read_waiting(engine, most=0)
            async with engine.connect() as conn:
                d = (await conn.execute(text("SELECT id, url FROM recipe_draft WHERE message_id = :m"), {"m": linked["id"]})).mappings().one()
            assert d["url"] == "https://www.example.com/scones"
            assert (await R.read_one(engine, d["id"]))["read"]
            async with engine.connect() as conn:
                r = (await conn.execute(text("SELECT recipe FROM recipe_draft WHERE id = :i"), {"i": d["id"]})).scalar()
            assert r["title"] == "Scones" and r["source_url"] == "https://www.example.com/scones" and r["ingredients"][0]["amount"] == "225 g"
        finally:
            await engine.dispose()

    asyncio.run(go())


def llm_mod() -> Any:
    from app.modules.inbox import llm

    return llm


@pytest.mark.skipif(not os.environ.get("WA_TEST_DATABASE_URL"), reason="WA_TEST_DATABASE_URL not set")
def test_a_reading_that_is_cut_off_is_never_left_being_read(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import notify
    from app.auth import require_token
    from app.modules.inbox import llm
    from app.modules.inbox import pipeline as P
    from app.modules.recipes import api as RA

    told: list[tuple[str, str]] = []
    how: dict[str, Any] = {"do": None}

    async def answer(*a: Any, **k: Any) -> dict[str, Any]:
        if how["do"] == "hang":
            await asyncio.sleep(60)
        if isinstance(how["do"], Exception):
            raise how["do"]
        return READ

    async def send(_e: Any, _kind: str, _key: str, title: str, body: str, **k: Any) -> dict[str, Any]:
        told.append((title, body))
        return {"sent": True}

    async def texts(*a: Any, **k: Any) -> str:
        return "VICTORIA SPONGE  8oz caster sugar  4 eggs  Heat the oven to 350F and bake for 25 minutes, then cool on a rack"

    monkeypatch.setattr(llm, "answer", answer)
    monkeypatch.setattr(notify, "send", send)
    monkeypatch.setattr(R, "page_texts", texts)

    async def go() -> None:
        engine = create_async_engine(db)
        app = FastAPI()
        app.state.engine = engine
        app.include_router(RA.router)
        app.dependency_overrides[require_token] = lambda: None

        async def state(i: int) -> tuple[str, int, str | None]:
            async with engine.connect() as conn:
                return tuple((await conn.execute(text("SELECT state, tries, error FROM recipe_draft WHERE id = :i"), {"i": i})).one())  # type: ignore[return-value]

        async def age(i: int, s: int) -> None:
            async with engine.begin() as conn:
                await conn.execute(text("UPDATE recipe_draft SET updated_at = now() - make_interval(secs => :s) WHERE id = :i"), {"s": s, "i": i})

        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
            await P.save_settings(engine, {**P.DEFAULTS})
            mid = (await P.paste(engine, PA, "From: A <a@example.test>\nSubject: Sponge\n\nA recipe"))["id"]
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
                did = (await c.post(f"/v1/recipes/from-message/{mid}", json={})).json()["id"]
                # the job runs out of time (or the worker stops): queued again, then given up, and said so
                how["do"] = "hang"
                for want in ("queued", "failed"):
                    with pytest.raises(asyncio.TimeoutError):
                        await asyncio.wait_for(R.read_waiting(engine), 1)
                    assert (await state(did))[0] == want
                assert "cut off twice" in str((await state(did))[2]) and told[-1][0] == "Recipe not read"

                # one left "being read" by an update or a crash, however long ago
                assert (await c.post(f"/v1/recipes/{did}/again", json={})).json()["state"] == "queued"
                async with engine.begin() as conn:
                    await conn.execute(text("UPDATE recipe_draft SET state = 'reading' WHERE id = :i"), {"i": did})
                assert (await c.post(f"/v1/recipes/{did}/again", json={})).status_code == 409  # it may well be being read
                how["do"] = None
                assert await R.read_waiting(engine) == {"read": 0, "failed": 0}  # nothing else starts meanwhile
                await age(did, R.STALE_S + 5)
                d = (await c.get(f"/v1/recipes/{did}")).json()
                assert d["seconds"] > R.STALE_S
                assert (await R.read_waiting(engine))["read"] == 1 and (await state(did))[0] == "draft"
                assert told[-1] == ("Recipe ready to check", "Victoria sponge")

                # an unexpected error is a failure that says so, not a recipe stuck
                await c.post(f"/v1/recipes/{did}/again", json={})
                how["do"] = AttributeError("x")
                assert (await R.read_waiting(engine))["failed"] == 1
                assert "AttributeError" in str((await state(did))[2])

                # typed in instead, with only its title so far
                assert (await c.post(f"/v1/recipes/{did}/by-hand")).json()["state"] == "draft"
                assert (await c.post(f"/v1/recipes/{did}/by-hand")).status_code == 409
                got = (await c.put(f"/v1/recipes/{did}", json={"recipe": {"title": "Nan's sponge"}})).json()
                assert got["recipe"]["title"] == "Nan's sponge"

                # when the worker has just started nobody is reading: read again at once
                await c.post(f"/v1/recipes/{did}/again", json={})
                async with engine.begin() as conn:
                    await conn.execute(text("UPDATE recipe_draft SET state = 'reading' WHERE id = :i"), {"i": did})
                how["do"], R._started = None, False
                assert (await R.read_waiting(engine))["read"] == 1
        finally:
            await engine.dispose()

    asyncio.run(go())


def test_recipe_is_offered_on_the_printer_until_it_is_turned_off(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules import gate
    from app.modules.scans import api as SA
    from app.modules.scans import letters, listener

    on = {"v": False}

    async def enabled(_m: str, _e: Any) -> bool:
        return on["v"]

    async def tracked(*a: Any, **k: Any) -> str:
        return "ok"

    monkeypatch.setattr(letters, "folder", lambda: tmp_path)
    monkeypatch.setattr(gate, "is_enabled", enabled)
    monkeypatch.setattr(SA, "tracked", tracked, raising=False)
    monkeypatch.setattr("app.jobs.tracked", tracked)
    ctx = {"engine": None}
    letters.choose(high_dpi=600)
    asyncio.run(SA.scans_take(ctx))
    assert not listener.recipe_offered(tmp_path)  # no Recipes page
    on["v"] = True
    asyncio.run(SA.scans_take(ctx))
    assert listener.recipe_offered(tmp_path) and letters.scan_settings()["high_dpi"] == 600
    letters.choose(recipe=False)
    asyncio.run(SA.scans_take(ctx))
    assert not listener.recipe_offered(tmp_path)  # your choice is kept


def test_the_models_ingredients_are_checked_against_the_page() -> None:
    page = """Test brownies
Makes: 24
neutral oil, for greasing the tin
175g plain flour
50g cocoa, plus extra for dusting
% rounded tbsp baking powder
% level tsp salt
300g dark chocolate, with a minimum of 70% cocoa solids, broken into pieces
4 medium eggs
1 tsp vanilla extract or paste
2 level tsp mixed spice

Equipment
3 kitchen rubbish bowls: 1 for recycling
30cm x 21cm x 4cm deep baking tin

2. Sieve the flour, cocoa, baking powder and salt into a bowl.
6. Place the eggs and vanilla into the bowl and whisk for 3-5 minutes.
"""
    # what a small model made of it: two left out, a "%" for a fraction, amounts read into the estimate
    got = R.from_answer({"title": "Test brownies", "steps": ["Mix."], "ingredients": [
        {"name": "neutral oil"}, {"quantity": "175", "unit": "g", "name": "plain flour"}, {"quantity": "50", "unit": "g", "name": "cocoa"},
        {"unit": "%", "name": "salt"}, {"quantity": "300", "unit": "g", "name": "dark chocolate"},
        {"unit": "each", "name": "eggs", "grams_estimate": 4}, {"unit": "tsp", "name": "vanilla extract", "grams_estimate": 1}]})  # fmt: skip
    r = R.convert_recipe({**got, "ingredients": K.against_page(got["ingredients"], page)})
    by = {i["name"]: i for i in r["ingredients"]}
    assert [i["name"] for i in r["ingredients"]] == ["neutral oil", "plain flour", "cocoa", "baking powder", "salt", "dark chocolate", "eggs", "vanilla extract", "mixed spice"]
    assert by["eggs"]["amount"] == "4" and not by["eggs"]["estimated"]
    assert by["vanilla extract"]["amount"] == "4.4 g" and not by["vanilla extract"]["estimated"]
    assert by["salt"]["unit"] == "tsp" and by["salt"]["amount"] == "" and by["salt"]["how"] == K.UNCLEAR  # never guessed
    assert by["baking powder"]["unit"] == "tbsp" and by["baking powder"]["note"] == "rounded" and by["baking powder"]["estimated"]
    assert by["mixed spice"]["amount"] == "5 g" and by["mixed spice"]["how"] == K.ADDED
    assert by["plain flour"]["amount"] == "175 g" and by["neutral oil"]["amount"] == ""


def test_the_page_never_adds_what_is_not_in_the_list() -> None:
    ings = [{"group": "", "quantity": "2", "unit": "", "name": "onions", "note": ""}]
    assert K.against_page(ings, "2 onions\n3 bowls\n1 tsp of patience") == ings  # too little to know where the list is
    assert K.against_page(ings, "") == ings
