"""The big Land Registry files: loaded in committed chunks, carried on after an interruption, swapped in at once
(needs the test database; positions need only the plain postcode table)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.modules.enrich import bulk
from tests import test_enrich_store as base

pytestmark = base.needs_db
postgis, schema, engine = base.postgis, base.schema, base.engine  # the same fixtures: a test database with the module's tables


def _title(n: int, pc: str = "KT174AA", ds: str = "ccod") -> dict[str, Any]:
    return {"title_no": f"T{n:05d}", "dataset": ds, "tenure": "Freehold", "address": f"{n} High Street", "postcode": "KT17 4AA",
            "pc": pc, "owners": [{"name": f"OWNER {n} LTD", "company_no": f"{n:08d}"}], "company_no": f"{n:08d}",
            "price": 1000 + n, "added_on": "2026-01-02"}  # fmt: skip


class Interrupted(Exception):
    pass


async def _count(engine: AsyncEngine, ds: str = "ccod") -> int:
    async with engine.connect() as conn:
        return int((await conn.execute(text("SELECT count(*) FROM enrich_title WHERE dataset = :d"), {"d": ds})).scalar())


async def test_a_load_goes_in_by_chunks_and_replaces_what_was_there(engine: AsyncEngine) -> None:
    got = await bulk.load(engine, "ccod", lambda: iter([_title(i) for i in range(7)]), file="CCOD_FULL.csv", source="CCOD_2026_11.zip", chunk=3)
    assert got["titles"] == 7 and got["resumed"] == 0
    assert await _count(engine) == 7
    again = await bulk.load(engine, "ccod", lambda: iter([_title(i) for i in range(4)]), file="CCOD_FULL.csv", chunk=3)
    assert again["titles"] == 4 and await _count(engine) == 4  # a title the new file no longer lists is gone
    async with engine.connect() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM enrich_stage_ccod"))).scalar() == 0  # the staging table is emptied
        assert (await conn.execute(text("SELECT value FROM app_setting WHERE key = 'enrich_load'"))).scalar() in ({}, None)


async def test_each_title_is_placed_at_its_postcode(engine: AsyncEngine) -> None:
    got = await bulk.load(engine, "ccod", lambda: iter([_title(1), _title(2, pc="ZZ99ZZ")]), file="f.csv")
    assert got["positioned"] == 1
    async with engine.connect() as conn:
        lat = (await conn.execute(text("SELECT lat FROM enrich_title WHERE title_no = 'T00001'"))).scalar()
        none = (await conn.execute(text("SELECT lat FROM enrich_title WHERE title_no = 'T00002'"))).scalar()
    assert round(lat, 3) == 51.334 and none is None


async def test_an_interrupted_load_carries_on_from_the_last_chunk_and_changes_nothing_until_it_is_done(engine: AsyncEngine) -> None:
    await bulk.load(engine, "ccod", lambda: iter([_title(i) for i in range(2)]), file="old.csv", chunk=10)
    rows = [_title(i) for i in range(100, 108)]

    def dies() -> Iterator[dict[str, Any]]:
        for i, r in enumerate(rows):
            if i == 5:
                raise Interrupted
            yield r

    with pytest.raises(Interrupted):
        await bulk.load(engine, "ccod", dies, file="new.csv", source="CCOD_2026_12.zip", chunk=2)
    assert await _count(engine) == 2  # the live data is untouched while a load is half done
    async with engine.connect() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM enrich_stage_ccod"))).scalar() == 4  # two whole chunks are kept
    seen: list[int] = []

    def whole() -> Iterator[dict[str, Any]]:
        for r in rows:
            seen.append(1)
            yield r

    got = await bulk.load(engine, "ccod", whole, file="new.csv", source="CCOD_2026_12.zip", chunk=2)
    assert got["resumed"] == 4 and got["titles"] == 8 and await _count(engine) == 8
    async with engine.connect() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM enrich_title WHERE title_no = 'T00000'"))).scalar() == 0


async def test_a_different_months_file_starts_again_instead_of_mixing(engine: AsyncEngine) -> None:
    def dies() -> Iterator[dict[str, Any]]:
        yield _title(1)
        yield _title(2)
        raise Interrupted

    with pytest.raises(Interrupted):
        await bulk.load(engine, "ccod", dies, file="a.csv", source="CCOD_2026_11.zip", chunk=1)
    got = await bulk.load(engine, "ccod", lambda: iter([_title(i) for i in range(10, 13)]), file="b.csv", source="CCOD_2026_12.zip", chunk=1)
    assert got["resumed"] == 0 and got["titles"] == 3 and await _count(engine) == 3


async def test_the_newest_row_of_a_title_wins_and_the_other_dataset_is_left_alone(engine: AsyncEngine) -> None:
    await bulk.load(engine, "ocod", lambda: iter([_title(900, ds="ocod")]), file="o.csv")
    a, b = _title(1), {**_title(1), "address": "NEWER"}
    await bulk.load(engine, "ccod", lambda: iter([a, b]), file="c.csv")
    async with engine.connect() as conn:
        assert (await conn.execute(text("SELECT address FROM enrich_title WHERE title_no = 'T00001'"))).scalar() == "NEWER"
    assert await _count(engine, "ocod") == 1


async def test_an_empty_file_is_refused_and_a_second_load_of_the_same_dataset_is_too(engine: AsyncEngine) -> None:
    with pytest.raises(ValueError, match="no titles were read"):
        await bulk.load(engine, "ccod", lambda: iter([]), file="empty.csv")
    async with engine.connect() as lock:
        await lock.execute(text("SELECT pg_advisory_lock(hashtext('enrich_load:ccod'))"))
        with pytest.raises(ValueError, match="already running"):
            await bulk.load(engine, "ccod", lambda: iter([_title(1)]), file="x.csv")
        await lock.execute(text("SELECT pg_advisory_unlock(hashtext('enrich_load:ccod'))"))


async def test_leases_and_covenants_load_the_same_way(engine: AsyncEngine) -> None:
    lease = {"title_no": "L1", "reg_order": 1, "address": "1 Mill Lane", "pc": "KT174AA", "uprn": "100", "tenure": "Leasehold",
             "dated": "2020-05-01", "term": "125 years", "alienation": True, "price": 5000}  # fmt: skip
    cov = {"title_no": "C1", "address": "2 Mill Lane", "pc": "KT171AA", "tenure": "Freehold"}
    a = await bulk.load(engine, "leases", lambda: iter([lease, {**lease, "reg_order": 2}]), file="LEASES_FULL.csv")
    b = await bulk.load(engine, "res_cov", lambda: iter([cov]), file="RES_COV_FULL.csv")
    assert a["titles"] == 2 and a["positioned"] == 2 and b["titles"] == 1
    async with engine.connect() as conn:
        assert (await conn.execute(text("SELECT alienation, dated FROM enrich_lease LIMIT 1"))).first() is not None


async def test_after_a_load_the_planner_knows_how_many_rows_there_are(engine: AsyncEngine) -> None:
    """6 Dec: enrich_covenant held millions of rows while Postgres still believed it held none, so a lookup of a few metres
    read the whole table. A load ends with VACUUM ANALYZE."""
    await bulk.load(engine, "ccod", lambda: iter([_title(i) for i in range(25)]), file="CCOD_FULL.csv", chunk=10)
    async with engine.connect() as conn:
        n, analysed = (await conn.execute(text(
            "SELECT c.reltuples, s.last_analyze IS NOT NULL OR s.last_autoanalyze IS NOT NULL "
            "FROM pg_class c JOIN pg_stat_user_tables s ON s.relid = c.oid WHERE c.relname = 'enrich_title'"))).one()  # fmt: skip
    assert n == 25 and analysed


async def test_a_staging_table_emptied_by_an_unclean_stop_starts_the_file_again(engine: AsyncEngine) -> None:
    """The staging table is UNLOGGED, so Postgres empties it after any unclean stop while the progress record survives.
    Carrying on past rows that were no longer there replaced the live covenants with nothing (6 Dec)."""
    await bulk.load(engine, "ccod", lambda: iter([_title(i) for i in range(2)]), file="old.csv", chunk=10)
    rows = [_title(i) for i in range(100, 108)]

    def dies() -> Iterator[dict[str, Any]]:
        for i, r in enumerate(rows):
            if i == 6:
                raise Interrupted
            yield r

    with pytest.raises(Interrupted):
        await bulk.load(engine, "ccod", dies, file="new.csv", source="CCOD_2026_12.zip", chunk=2)
    async with engine.begin() as conn:
        await conn.execute(text("TRUNCATE enrich_stage_ccod"))  # what crash recovery does to an unlogged table
    got = await bulk.load(engine, "ccod", lambda: iter(rows), file="new.csv", source="CCOD_2026_12.zip", chunk=2)
    assert got["resumed"] == 0 and got["titles"] == 8 and await _count(engine) == 8


async def test_the_live_rows_are_never_replaced_by_fewer_than_were_read(engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    await bulk.load(engine, "ccod", lambda: iter([_title(i) for i in range(5)]), file="old.csv", chunk=10)
    real = bulk._copy
    calls = {"n": 0}

    async def loses_one(conn: Any, spec: Any, dataset: str, rows: list[dict[str, Any]]) -> None:
        calls["n"] += 1
        if calls["n"] != 2:  # the second chunk vanishes, as an unclean stop would make it
            await real(conn, spec, dataset, rows)

    monkeypatch.setattr(bulk, "_copy", loses_one)
    with pytest.raises(ValueError, match="nothing was changed"):
        await bulk.load(engine, "ccod", lambda: iter([_title(i) for i in range(100, 106)]), file="new.csv", chunk=2)
    assert await _count(engine) == 5  # the live rows are as they were
