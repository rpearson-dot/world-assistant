"""Properties: a house's details read off its bill, its documents tied to it by postcode or meter number (never by a
name), by hand, and kept apart from other houses'. All addresses and numbers here are made up."""

from __future__ import annotations

import asyncio
import importlib
import re
import subprocess
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from app.modules.properties import match as M
from tests.test_inbox import PA, _people
from tests.test_inbox import db as inbox_db  # noqa: F401 - a fixture

BILL = """From: Supplier <bills@example.test>
Subject: Your energy bill

For your electricity (on meter point 1412345678901)
Supply address: 1 Example Road, Sometown,
Anyshire, ZZ9 9ZZ
Gas Meter point reference 9876543210
About your tariff
"""


def test_a_bill_gives_the_property() -> None:
    got = M.from_bill(BILL)
    assert got == {"address": "1 Example Road, Sometown, Anyshire, ZZ9 9ZZ", "postcode": "ZZ9 9ZZ", "mpan": "1412345678901",
                   "mprn": "9876543210", "region": "E"}  # fmt: skip


def test_documents_are_tied_by_meter_then_postcode() -> None:
    props = [{"id": 1, "postcode": "AA1 1AA", "mpan": "", "mprn": ""}, {"id": 2, "postcode": "ZZ9 9ZZ", "mpan": "1412345678901", "mprn": "9876543210"}]
    assert M.which("Your MPAN: 14 1234 5678 901", props) == (2, "meter")
    assert M.which("Council tax for zz99zz", props) == (2, "postcode")
    assert M.which("Letter to AA1 1AA", props) == (1, "postcode")
    assert M.which("AA1 1AA and ZZ9 9ZZ", props) is None  # both named: neither
    assert M.which("Nothing here, AA1 1AAB", props) is None
    assert M.postcode("b11aa") == "B1 1AA" and M.region_of("2312345678901") == "M"


def test_the_page_script_compiles(tmp_path: Any) -> None:
    from app.modules.properties.page import PAGE

    f = tmp_path / "p.js"
    f.write_text(PAGE.split("<script>")[-1].split("</script>")[0])
    subprocess.run(["node", "--check", str(f)], check=True)


def test_the_page_calls_real_routes() -> None:
    from app.main import app
    from app.modules.properties.page import PAGE

    paths = set(app.openapi()["paths"])
    for p in set(re.findall(r"'(/v1/properties[^'?]*)'", PAGE)):
        p = p.rstrip("/")
        assert any(x == p or x.startswith(p + "/") for x in paths), p


@pytest.fixture
def db(inbox_db: str) -> Any:  # noqa: F811
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    sync = sa.create_engine(inbox_db)
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS property_doc, property CASCADE"))
        with Operations.context(MigrationContext.configure(conn)):
            importlib.import_module("migrations.versions.0113_properties").upgrade()
    yield inbox_db
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS property_doc, property CASCADE"))
    sync.dispose()


def test_a_property_from_its_bill_gathers_its_post(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.auth import require_token
    from app.modules.inbox import pipeline as P
    from app.modules.properties import api as PA_

    async def tell(*a: Any, **k: Any) -> None:
        return None

    async def off(name: str, engine: Any = None) -> bool:
        return False

    monkeypatch.setattr(P, "_tell", tell)
    monkeypatch.setattr("app.modules.gate.is_enabled", off)

    async def go() -> None:
        engine = create_async_engine(db)
        app = FastAPI()
        app.state.engine = engine
        app.include_router(PA_.router)
        app.dependency_overrides[require_token] = lambda: None
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
            await P.save_settings(engine, {**P.DEFAULTS})
            bill = (await P.paste(engine, PA, BILL))["id"]
            tax = (await P.paste(engine, PA, "From: Council <tax@example.test>\nSubject: Council tax\n\nThe property at ZZ9 9ZZ, band C."))["id"]
            other = (await P.paste(engine, PA, "From: School <office@example.test>\nSubject: Trip\n\nThe trip is on Friday."))["id"]
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
                r = (await c.post(f"/v1/properties/from-message/{bill}")).json()
                assert r["read"]["postcode"] == "ZZ9 9ZZ"
                assert (await c.post(f"/v1/properties/from-message/{bill}")).status_code == 409  # already a property
                pid = r["id"]
                p = (await c.get(f"/v1/properties/{pid}")).json()
                assert p["name"] == "1 Example Road" and p["region"] == "E"
                assert {d["id"]: d["how"] for d in p["documents"]} == {bill: "meter", tax: "postcode"}
                home = (await c.post("/v1/properties", json={"name": "Here", "postcode": "AA1 1AA", "home": True})).json()["id"]
                assert (await c.put(f"/v1/properties/docs/{other}", json={"property_id": home})).status_code == 200
                await PA_.rematch(engine)  # tied by hand: it stays
                of = (await c.get(f"/v1/properties/of?ids={bill},{tax},{other}")).json()["of"]
                assert of[str(other)] == {"id": home, "name": "Here", "home": True, "how": "you"} and of[str(tax)]["id"] == pid
                lst = {x["name"]: x for x in (await c.get("/v1/properties")).json()["properties"]}
                assert lst["Here"]["home"] and lst["1 Example Road"]["documents"] == 2
                assert (await c.post("/v1/properties", json={"name": "Bad", "postcode": "nope"})).status_code == 422
                assert (await c.delete(f"/v1/properties/{pid}")).status_code == 200
                assert str(tax) not in (await c.get(f"/v1/properties/of?ids={tax}")).json()["of"]
        finally:
            await engine.dispose()

    asyncio.run(go())
