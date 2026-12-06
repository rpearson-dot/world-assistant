"""Enrich: what is kept in Postgres and how the pieces fit together (needs the test database; the position queries also need PostGIS)."""

from __future__ import annotations

import importlib.util
import os
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from alembic import op as real_op
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.modules.enrich import graphpart, records, sales, titles
from app.modules.enrich import profile as P
from app.modules.enrich import store as S
from app.modules.enrich.sources.companieshouse import normalise as N
from app.modules.enrich.sources.press import normalise as RN
from tests.test_enrich_sources import CSV, GUARDIAN, OFFICERS, PROFILE, PSCS

URL = os.environ.get("WA_TEST_DATABASE_URL")
VERSIONS = Path(__file__).parent.parent / "migrations" / "versions"
needs_db = pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
TABLES = ("enrich_cache", "enrich_press", "enrich_sale", "enrich_lease", "enrich_covenant", "enrich_title", "enrich_change", "enrich_link", "enrich_org")
SIDE = {"postcode": "(pc text PRIMARY KEY, lat double precision, lon double precision)",
        "app_setting": "(key text PRIMARY KEY, value jsonb, updated_at timestamptz)"}  # fmt: skip
TODAY = date(2026, 11, 30)


class _NoGist:
    """alembic's op, except that it leaves out the GiST indexes when PostGIS is not there."""

    def execute(self, sql: Any) -> None:
        if "GIST" not in str(sql):
            real_op.execute(sql)


def _has_postgis(conn: sa.Connection) -> bool:
    try:
        with conn.begin_nested():
            conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
        return True
    except sa.exc.DBAPIError:
        return False


@pytest.fixture
def postgis() -> bool:
    engine = sa.create_engine(URL)  # type: ignore[arg-type]
    try:
        with engine.begin() as conn:
            return _has_postgis(conn)
    finally:
        engine.dispose()


@pytest.fixture
def schema(postgis: bool) -> Iterator[None]:
    """The module's own tables from its migration (without the position column when PostGIS is not installed), and the
    two tables of other modules it reads."""
    engine = sa.create_engine(URL)  # type: ignore[arg-type]
    made: list[str] = []
    with engine.begin() as conn:
        for t in TABLES:
            conn.execute(text(f"DROP TABLE IF EXISTS {t} CASCADE"))
        for t, cols in SIDE.items():
            if not sa.inspect(conn).has_table(t):
                conn.execute(text(f"CREATE TABLE {t} {cols}"))
                made.append(t)
        with Operations.context(MigrationContext.configure(conn)):
            for name, file in (("m0077", "0077_enrich.py"), ("m0081", "0081_enrich_sale.py"), ("m0082", "0082_enrich_property_records.py")):
                spec = importlib.util.spec_from_file_location(name, VERSIONS / file)
                assert spec and spec.loader
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                if not postgis:
                    module.GEOG = "geog text"
                    module.op = _NoGist()
                module.upgrade()
    yield
    with engine.begin() as conn:
        for t in TABLES:
            conn.execute(text(f"DROP TABLE IF EXISTS {t} CASCADE"))
        for t in made:
            conn.execute(text(f"DROP TABLE IF EXISTS {t} CASCADE"))
    engine.dispose()


@pytest.fixture
async def engine(schema: None) -> AsyncIterator[AsyncEngine]:
    e = create_async_engine(URL)  # type: ignore[arg-type]
    async with e.begin() as conn:
        await conn.execute(text("INSERT INTO postcode (pc, lat, lon) VALUES ('KT174AA', 51.3340, -0.2690), ('KT171AA', 51.3350, -0.2700) ON CONFLICT DO NOTHING"))
    yield e
    async with e.begin() as conn:
        await conn.execute(text("DELETE FROM postcode WHERE pc IN ('KT174AA', 'KT171AA')"))
    await e.dispose()


class FakeCH:
    """Companies House, answering from the same fixtures the parsers are tested with."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def search(self, q: str, limit: int = 20) -> list[dict[str, Any]]:
        self.calls.append("search")
        return [{"number": "01234567", "name": "THE CROWN INN (EPSOM) LTD", "postcode": "KT17 4AA"}]

    async def profile(self, n: str) -> dict[str, Any]:
        self.calls.append("profile")
        return N.parse_profile(PROFILE)

    async def officers(self, n: str) -> list[dict[str, Any]]:
        self.calls.append("officers")
        return N.parse_officers(OFFICERS)

    async def pscs(self, n: str) -> list[dict[str, Any]]:
        self.calls.append("pscs")
        return N.parse_pscs(PSCS)

    async def filings(self, n: str) -> list[dict[str, Any]]:
        self.calls.append("filings")
        return []

    async def charges(self, n: str) -> list[dict[str, Any]]:
        self.calls.append("charges")
        return []


class FakePress:
    def __init__(self) -> None:
        self.calls = 0

    async def guardian(self, name: str, town: str | None, subject: str, limit: int = 8) -> list[dict[str, Any]]:
        self.calls += 1
        return RN.parse_guardian(GUARDIAN, subject)

    async def gdelt(self, name: str, town: str | None, subject: str, limit: int = 8) -> list[dict[str, Any]]:
        self.calls += 1
        raise RuntimeError("GDELT could not be reached (ConnectError)")


# --- the store -------------------------------------------------------------------------------------------------------
@needs_db
async def test_an_answer_is_kept_until_it_is_too_old(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await S.cache_put(conn, "k", {"a": [1, 2]})
        assert await S.cache_get(conn, "k", 60) == {"a": [1, 2]}
        assert await S.cache_get(conn, "k", 0) is None and await S.cache_get(conn, "other", 60) is None
        await S.cache_put(conn, "k", {"a": 3})
        assert await S.cache_get(conn, "k", 60) == {"a": 3}


@needs_db
async def test_an_organisation_takes_the_position_of_its_postcode(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await S.upsert_org(conn, {"id": "ch:01234567", "source": "companieshouse", "ref": "01234567", "name": "CROWN INN LTD", "status": "active", "postcode": "KT17 4AA", "facts": {"x": 1}})
        await S.upsert_org(conn, {"id": "ch:01234567", "source": "companieshouse", "ref": "01234567", "name": "CROWN INN LTD (RENAMED)", "status": "liquidation", "postcode": "ZZ9 9ZZ"})
        got = await S.org(conn, "ch:01234567")
    assert got and got["name"] == "CROWN INN LTD (RENAMED)" and got["status"] == "liquidation" and got["lat"] is None  # an unknown postcode: no position


@needs_db
async def test_a_change_is_kept_once_and_links_are_updated_in_place(engine: AsyncEngine) -> None:
    ch = {"id": "abc", "org_id": "ch:1", "kind": "control_began", "happened_on": "2026-10-05", "summary": "X recorded as in control", "source": "companieshouse", "url": None, "detail": {"who": "X"}}
    async with engine.begin() as conn:
        await S.upsert_org(conn, {"id": "ch:1", "source": "companieshouse", "ref": "1", "name": "A LTD"})
        assert await S.save_changes(conn, [ch]) == 1 and await S.save_changes(conn, [ch]) == 0
        await S.link(conn, "ch:1", "venue", "v1", "operates", "possible")
        await S.link(conn, "ch:1", "venue", "v1", "operates", "exact")
        got = await S.changes_for(conn, "ch:1")
        conf = (await conn.execute(text("SELECT confidence FROM enrich_link"))).scalar_one()
    assert got[0]["happened_on"] == "2026-10-05" and got[0]["detail"] == {"who": "X"} and conf == "exact"


@needs_db
async def test_press_is_replaced_not_added_to(engine: AsyncEngine) -> None:
    items = RN.parse_guardian(GUARDIAN, "s")
    async with engine.begin() as conn:
        await S.press_replace(conn, "s", items)
        await S.press_replace(conn, "s", items[:1])
        got = await S.press_for(conn, "s")
    assert len(got) == 1 and got[0]["kind"] == "review" and got[0]["published"] == "2026-11-22"


@needs_db
async def test_a_land_registry_file_replaces_the_dataset_and_a_bad_one_changes_nothing(engine: AsyncEngine, tmp_path: Path) -> None:
    f = tmp_path / "CCOD_FULL_2026_11.csv"
    f.write_text(CSV)
    done = await titles.import_file(engine, f)
    assert done["dataset"] == "ccod" and done["titles"] == 2 and done["positioned"] >= 1
    async with engine.connect() as conn:
        at = await S.titles_at(conn, "kt17 4aa")
        assert [t["title_no"] for t in at] == ["SY123456"] and at[0]["owners"][1]["company_no"] == "SC123456" and at[0]["added_on"] == "2021-03-04"
        assert (await conn.execute(text("SELECT lat FROM enrich_title WHERE title_no = 'SY123456'"))).scalar_one() == pytest.approx(51.334)
    bad = tmp_path / "CCOD_BAD.csv"
    bad.write_text("not,a,land registry file\n1,2,3\n")
    with pytest.raises(ValueError, match="no titles"):
        await titles.import_file(engine, bad, "ccod")
    async with engine.connect() as conn:
        assert await S.title_count(conn) == 2  # the failed file left what was there
    assert (await titles.loaded(engine))["ccod"]["titles"] == 2
    await titles.import_file(engine, f, "ccod", source="CCOD_FULL_2026_11.zip")
    assert (await titles.loaded(engine))["ccod"]["source"] == "CCOD_FULL_2026_11.zip"  # kept, so the same month is not fetched twice


PRICE_PAID = (
    '"{AAAA-1}","350000","2025-03-14 00:00","KT17 4AA","D","N","F","12","","HIGH STREET","","EPSOM","EPSOM AND EWELL","SURREY","A","A"\n'
    '"{AAAA-2}","180000","2024-06-01 00:00","KT17 4AA","F","Y","L","3","FLAT 2","HIGH STREET","","EPSOM","EPSOM AND EWELL","SURREY","A","A"\n'
    '"{AAAA-3}","99000","2012-01-01 00:00","KT17 4AA","T","N","F","5","","HIGH STREET","","EPSOM","EPSOM AND EWELL","SURREY","A","A"\n'
    '"{AAAA-4}","500000","2025-05-02 00:00","ZZ9 9ZZ","D","N","F","1","","ELSEWHERE ROAD","","NOWHERE","X","Y","A","A"\n'
)


@needs_db
async def test_price_paid_files_add_change_and_delete_sales_and_load_again_safely(engine: AsyncEngine, tmp_path: Path) -> None:
    f = tmp_path / "pp-2025.csv"
    f.write_text(PRICE_PAID)
    done = await sales.import_file(engine, f)
    assert done["added"] == 4 and done["positioned"] == 3  # the postcode that is not in the table stays without a position
    again = await sales.import_file(engine, f)
    assert again["added"] == 4
    upd = tmp_path / "pp-monthly.csv"  # a changed price, and a deletion
    upd.write_text('"{AAAA-1}","360000","2025-03-14 00:00","KT17 4AA","D","N","F","12","","HIGH STREET","","EPSOM","E","S","A","C"\n'
                   '"{AAAA-2}","180000","2024-06-01 00:00","KT17 4AA","F","Y","L","3","FLAT 2","HIGH STREET","","EPSOM","E","S","A","D"\n')
    got = await sales.import_file(engine, upd)
    assert got["added"] == 1 and got["deleted"] == 1
    async with engine.connect() as conn:
        assert await S.sale_count(conn) == 3
        assert (await conn.execute(text("SELECT price FROM enrich_sale WHERE tx_id = 'AAAA-1'"))).scalar_one() == 360000
        assert (await conn.execute(text("SELECT lat FROM enrich_sale WHERE tx_id = 'AAAA-1'"))).scalar_one() == pytest.approx(51.334)  # a changed record is placed again
    assert [x["file"] for x in (await sales.loaded(engine))["files"]] == ["pp-2025.csv", "pp-2025.csv", "pp-monthly.csv"]
    bad = tmp_path / "bad.csv"
    bad.write_text("not,a,price paid file\n")
    with pytest.raises(ValueError, match="no sales"):
        await sales.import_file(engine, bad)


@needs_db
async def test_sales_near_a_point_are_listed_newest_first_with_their_median(engine: AsyncEngine, tmp_path: Path, postgis: bool) -> None:
    if not postgis:
        pytest.skip("needs PostGIS")
    f = tmp_path / "pp.csv"
    f.write_text(PRICE_PAID)
    await sales.import_file(engine, f)
    async with engine.connect() as conn:
        near = await S.sales_near(conn, 51.3340, -0.2690, 0.15, 3650, 10)
        sm = await S.sales_summary(conn, 51.3340, -0.2690, 0.15, 3650)
    assert [x["tx_id"] for x in near] == ["AAAA-1", "AAAA-2"]  # the 2012 sale is older than the ten years asked for
    assert sm == {"n": 2, "median": 265000, "low": 180000, "high": 350000}


# --- putting the sources together ----------------------------------------------------------------------------------
@needs_db
async def test_a_company_card_is_read_kept_and_then_served_from_what_was_kept(engine: AsyncEngine) -> None:
    ch = FakeCH()
    c = P.Clients(ch=ch)
    card = await P.company_card(engine, c, "01234567", today=TODAY)
    assert card["name"] == "THE CROWN INN (EPSOM) LTD" and [p["name"] for p in card["in_control"]] == ["Ms Jane Smith"]
    assert [p["name"] for p in card["no_longer_in_control"]] == ["Acme Holdings Ltd"] and [o["name"] for o in card["officers"]] == ["SMITH, Jane"]
    assert any(x["kind"] == "ownership_signal" for x in card["changes"]) is False  # the same party began and ceased: not a handover
    assert len(ch.calls) == 5
    again = await P.company_card(engine, c, "01234567", today=TODAY)
    assert again["cached"] and len(ch.calls) == 5  # no second round of calls
    async with engine.connect() as conn:
        org = await S.org(conn, "ch:01234567")
        assert org and org["postcode"] == "KT17 4AA" and org["lat"] == pytest.approx(51.334)
    off = await P.company_card(engine, P.Clients(), "01234567", force=True)  # not set up: what was kept, said to be stale
    assert off["stale"] and off["name"] == "THE CROWN INN (EPSOM) LTD" and off["problems"]
    nothing = await P.company_card(engine, P.Clients(), "09999999")
    assert nothing["problems"] and "name" not in nothing


@needs_db
async def test_who_is_behind_a_business_matches_links_and_reads_the_press(engine: AsyncEngine, tmp_path: Path) -> None:
    f = tmp_path / "CCOD_FULL_2026_11.csv"
    f.write_text(CSV)
    await titles.import_file(engine, f)
    press = FakePress()
    c = P.Clients(ch=FakeCH(), press=press)
    got = await P.business_lookup(engine, c, "The Crown Inn", "KT17 4AA", subject=("business", "555"), town="Epsom")
    assert got["matches"][0]["confidence"] == "exact" and got["card"]["name"] == "THE CROWN INN (EPSOM) LTD"
    assert got["owners"][0]["title_no"] == "SY123456" and [p["kind"] for p in got["press"]] == ["review"]
    assert any("GDELT" in p for p in got["problems"]) and "Restaurant review" in got["text"]  # a source failing is named, the rest still answer
    titles_ = [s["title"] for s in got["sections"]]
    assert titles_[0].startswith("Register entry") and "Who owns the premises (Land Registry)" in titles_ and "In the press" in titles_
    async with engine.connect() as conn:
        link = (await conn.execute(text("SELECT org_id, subject_kind, subject_id, confidence FROM enrich_link"))).one()
    assert tuple(link) == ("ch:01234567", "business", "555", "exact")
    calls = press.calls
    await P.business_lookup(engine, c, "The Crown Inn", "KT17 4AA", town="Epsom")
    assert press.calls == calls  # the press is asked once a week, not every time


@needs_db
async def test_a_business_nobody_matches_says_so_and_without_a_key_says_what_is_missing(engine: AsyncEngine) -> None:
    got = await P.business_lookup(engine, P.Clients(), "Zzz Unknown Cafe", "KT17 4AA", with_press=False)
    assert got["card"] is None and "No register entry matches" in got["text"] and any("not set up" in p for p in got["problems"])
    empty = await P.business_lookup(engine, P.Clients(), " ", None)
    assert empty["text"] == "Give the business's name."


# --- by position (PostGIS) --------------------------------------------------------------------------------------------
@needs_db
async def test_changes_and_titles_are_found_by_distance(engine: AsyncEngine, postgis: bool, tmp_path: Path) -> None:
    if not postgis:
        pytest.skip("PostGIS is not installed here")
    f = tmp_path / "CCOD_FULL_2026_11.csv"
    f.write_text(CSV)
    await titles.import_file(engine, f)
    async with engine.begin() as conn:
        await S.upsert_org(conn, {"id": "ch:01234567", "source": "companieshouse", "ref": "01234567", "name": "CROWN INN LTD", "postcode": "KT17 4AA"})
        await S.save_changes(conn, [{"id": "c1", "org_id": "ch:01234567", "kind": "ownership_signal", "happened_on": datetime.now(UTC).date().isoformat(), "summary": "Possible change of ownership", "source": "companieshouse", "detail": {}}])
    async with engine.connect() as conn:
        near = await S.changes_near(conn, 51.334, -0.269, 0.5, 30, 10)
        far = await S.changes_near(conn, 52.0, -1.0, 0.5, 30, 10)
        sigs = await S.changes_near(conn, 51.334, -0.269, 0.5, 30, 10, ["status"])
        t = await S.titles_near(conn, 51.334, -0.269, 0.1)
    assert [c["org_name"] for c in near] == ["CROWN INN LTD"] and near[0]["km"] < 0.05 and far == [] and sigs == []
    assert [x["title_no"] for x in t] == ["SY123456"]


@needs_db
async def test_the_graph_part_joins_owners_and_operators_to_places_and_venues(engine: AsyncEngine, postgis: bool, tmp_path: Path) -> None:
    if not postgis:
        pytest.skip("PostGIS is not installed here")
    async with engine.begin() as conn:
        await conn.execute(text("CREATE TABLE IF NOT EXISTS place (id text PRIMARY KEY, name text, kind text, postcode text, lat double precision, lon double precision, "
                                "geog geography(Point, 4326) GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(lon, lat), 4326)::geography) STORED)"))
        await conn.execute(text("CREATE TABLE IF NOT EXISTS event_venue (id text PRIMARY KEY, name text, town text, postcode text, lat double precision, lon double precision)"))
        await conn.execute(text("INSERT INTO place (id, name, kind, postcode, lat, lon) VALUES ('home', 'Home', 'home', 'KT17 4AA', 51.334, -0.269) ON CONFLICT DO NOTHING"))
        await conn.execute(text("INSERT INTO event_venue (id, name, town, postcode) VALUES ('v1', 'The Crown', 'Epsom', 'KT17 1AA') ON CONFLICT DO NOTHING"))
    try:
        f = tmp_path / "CCOD_FULL_2026_11.csv"
        f.write_text(CSV)
        await titles.import_file(engine, f)
        async with engine.begin() as conn:
            await S.upsert_org(conn, {"id": "ch:01234567", "source": "companieshouse", "ref": "01234567", "name": "CROWN INN LTD", "postcode": "KT17 4AA", "facts": {"card": {"troubled": False}}})
            await S.link(conn, "ch:01234567", "venue", "v1", "operates", "likely")
            await S.save_changes(conn, [{"id": "c1", "org_id": "ch:01234567", "kind": "control_began", "happened_on": datetime.now(UTC).date().isoformat(), "summary": "X recorded as in control", "source": "companieshouse", "detail": {}}])
        got = await graphpart.contribute(engine, {"near_m": 3000})
    finally:
        async with engine.begin() as conn:
            await conn.execute(text("DROP TABLE IF EXISTS place, event_venue CASCADE"))
    rels = {(r["type"], r["start"], r["end"]) for r in got["rels"]}
    assert ("OPERATES", ("Organisation", "ch:01234567"), ("Venue", "v1")) in rels
    assert ("NEAR", ("Organisation", "ch:01234567"), ("Place", "home")) in rels and ("AFFECTS", ("OrgChange", "c1"), ("Organisation", "ch:01234567")) in rels
    assert {n["label"] for n in got["nodes"]} == {"Organisation", "OrgChange"}


@needs_db
async def test_leases_and_covenants_files_replace_their_dataset_are_placed_and_are_found_near_a_point(engine: AsyncEngine, tmp_path: Path, postgis: bool) -> None:
    from tests.test_land_registry_records import COVENANTS, LEASES

    lf, cf = tmp_path / "LEASES_FULL_2026_11.csv", tmp_path / "RES_COV_FULL_2026_11.csv"
    lf.write_text(LEASES)
    cf.write_text(COVENANTS)
    got = await records.import_file(engine, lf, source="LEASES_FULL_2026_11.zip")
    assert got["dataset"] == "leases" and got["titles"] == 2 and got["positioned"] == 2  # both rows are on KT17 4AA, which the postcode table knows
    assert (await records.import_file(engine, cf))["titles"] == 2
    again = await records.import_file(engine, lf)  # a second FULL file replaces, never doubles
    assert again["titles"] == 2
    async with engine.connect() as conn:
        assert await records.counts(conn) == {"enrich_lease": 2, "enrich_covenant": 2}
        assert (await conn.execute(text("SELECT lat FROM enrich_lease WHERE reg_order = 1"))).scalar_one() == pytest.approx(51.334)
    bad = tmp_path / "LEASES_BAD.csv"
    bad.write_text("not,a,leases file\n1,2,3\n")
    with pytest.raises(ValueError, match="no records"):
        await records.import_file(engine, bad, "leases")
    assert (await titles.loaded(engine))["leases"]["titles"] == 2
    if postgis:
        async with engine.connect() as conn:
            n, rows = await records.leases_near(conn, 51.334, -0.269, 120)
            assert n == 2 and rows[0]["dated"] == "2016-01-01"
            cn, cov = await records.covenants_near(conn, 51.334, -0.269, 120)
            assert cn == 0 and cov == []  # KT18 5BB is not in the test postcode table


async def test_a_slow_outside_source_does_not_hold_up_the_land_registry_part(
    engine: AsyncEngine, postgis: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    """6 Dec: Here gave up on "Who is behind this place" after 45 s, so none of the Land Registry figures showed."""
    import asyncio
    from types import SimpleNamespace

    from app.modules.enrich import profile as P

    if not postgis:
        pytest.skip("needs PostGIS")

    async def never(*a: Any, **k: Any) -> list[dict[str, Any]]:
        await asyncio.sleep(30)
        return []

    monkeypatch.setattr(P, "nearby_businesses", never)
    monkeypatch.setattr(P, "SOURCE_S", 0.2)
    clients: Any = SimpleNamespace(planning=None)
    d = await asyncio.wait_for(P.place_profile(engine, clients, 51.3343, -0.2678, "KT17 4AA"), 5)
    assert any("food hygiene" in p for p in d["problems"]) and "text" in d
