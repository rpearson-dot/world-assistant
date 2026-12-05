"""Loading HM Land Registry's Registered Leases and Restrictive Covenants files (datasets `leases` and `res_cov`).

The same way as the company-ownership files (titles.py): the monthly FULL file is loaded in chunks and swapped in at once, so a file
that fails halfway changes nothing, and every record is placed at the position of its postcode (the local Code-Point table).
Fetched with your Land Registry key each morning (landsync.py), or loaded by hand:

    docker compose exec api python -m app.modules.enrich.records /path/in/the/container/LEASES_FULL_2026_11.csv

These files are large (millions of rows). Only a title number, an address, its postcode and a few plain facts are kept.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.modules.enrich import bulk
from app.modules.enrich.sources.landregistry import normalise as LN
from app.modules.enrich.sources.landregistry import records as R

log = logging.getLogger("wa.enrich")
DATASETS = ("leases", "res_cov")
TABLE = {"leases": "enrich_lease", "res_cov": "enrich_covenant"}
BATCH = 5000
LEASE_COLS = ("title_no", "reg_order", "address", "pc", "uprn", "tenure", "dated", "term", "alienation", "price")
COV_COLS = ("title_no", "address", "pc", "tenure")


async def _insert(conn: Any, dataset: str, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    if dataset == "leases":
        await conn.execute(
            text("""INSERT INTO enrich_lease (title_no, reg_order, address, pc, uprn, tenure, dated, term, alienation, price)
                    VALUES (:title_no, :reg_order, :address, :pc, :uprn, :tenure, CAST(:dated AS date), :term, :alienation, :price)"""),
            [{k: r.get(k) for k in LEASE_COLS} for r in rows])  # fmt: skip
    else:
        await conn.execute(text("INSERT INTO enrich_covenant (title_no, address, pc, tenure) VALUES (:title_no, :address, :pc, :tenure)"),
                           [{k: r.get(k) for k in COV_COLS} for r in rows])  # fmt: skip


async def _geocode(conn: Any, dataset: str) -> int:
    table = TABLE[dataset]
    try:
        async with conn.begin_nested():
            r = await conn.execute(text(f"UPDATE {table} t SET lat = p.lat, lon = p.lon FROM postcode p WHERE t.pc = p.pc AND t.lat IS NULL"))
    except DBAPIError:
        log.warning("the postcode table is not available: %s are kept without positions", dataset)
        return 0
    return r.rowcount or 0


async def import_file(engine: Any, path: str | Path, dataset: str | None = None, source: str | None = None) -> dict[str, Any]:
    """Replace a dataset's records with a FULL file's: loaded in committed chunks that carry on after a restart, then
    swapped in at once (bulk.py). Returns {dataset, titles, positioned, seconds, resumed}."""
    p = Path(path)
    ds = dataset or LN.dataset_of(p.name)
    if ds not in DATASETS:
        raise ValueError("the dataset is leases or res_cov")

    def rows() -> Iterator[dict[str, Any]]:
        with p.open(encoding="utf-8-sig", newline="") as f:
            yield from R.parse_csv(f, ds)

    return await bulk.load(engine, ds, rows, file=p.name, source=source)


# --- what is near a point ---------------------------------------------------------------------------------------------
def _pt() -> str:
    return "ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography"


async def leases_near(conn: Any, lat: float, lon: float, m: float, limit: int = 8) -> tuple[int, list[dict[str, Any]]]:
    """How many registered leases are within m metres of a point, and the newest few."""
    args = {"lat": lat, "lon": lon, "m": m, "n": limit}
    n = int((await conn.execute(text(f"SELECT count(*) FROM enrich_lease WHERE geog IS NOT NULL AND ST_DWithin(geog, {_pt()}, :m)"), args)).scalar() or 0)
    rows = await conn.execute(text(f"""SELECT title_no, reg_order, address, pc, tenure, dated, term, alienation, price FROM enrich_lease
                                       WHERE geog IS NOT NULL AND ST_DWithin(geog, {_pt()}, :m) ORDER BY dated DESC NULLS LAST LIMIT :n"""), args)
    out = []
    for r in rows:
        d = dict(r._mapping)
        d["dated"] = d["dated"].isoformat() if d.get("dated") else None
        out.append(d)
    return n, out


async def covenants_near(conn: Any, lat: float, lon: float, m: float, limit: int = 8) -> tuple[int, list[dict[str, Any]]]:
    """How many titles with a restrictive covenant are within m metres of a point, and a few of their addresses."""
    args = {"lat": lat, "lon": lon, "m": m, "n": limit}
    n = int((await conn.execute(text(f"SELECT count(DISTINCT title_no) FROM enrich_covenant WHERE geog IS NOT NULL AND ST_DWithin(geog, {_pt()}, :m)"), args)).scalar() or 0)
    rows = await conn.execute(text(f"""SELECT DISTINCT ON (title_no) title_no, address, pc, tenure FROM enrich_covenant
                                       WHERE geog IS NOT NULL AND ST_DWithin(geog, {_pt()}, :m) ORDER BY title_no LIMIT :n"""), args)
    return n, [dict(r._mapping) for r in rows]


BIG_TABLES = frozenset({"enrich_lease", "enrich_covenant", "enrich_sale", "enrich_title"})  # the national files: millions of rows


async def size_of(conn: Any, table: str) -> int:
    """How many rows a table holds, to within a few per cent, without reading it. Counting the national files took 40 seconds
    each time; Postgres already keeps an estimate (pg_class.reltuples). A table it has never analysed shows -1: that is
    analysed once (a sample, a few seconds) and the estimate read again. Only names from BIG_TABLES are used."""
    if table not in BIG_TABLES:
        return int((await conn.execute(text(f"SELECT count(*) FROM {table}"))).scalar() or 0)
    q = text("SELECT reltuples::bigint FROM pg_class WHERE oid = to_regclass(:t)")
    n = int((await conn.execute(q, {"t": table})).scalar() or 0)
    if n < 0 and (await conn.execute(text(f"SELECT EXISTS (SELECT 1 FROM {table})"))).scalar():
        await conn.execute(text(f"ANALYZE {table}"))
        n = int((await conn.execute(q, {"t": table})).scalar() or 0)
    return max(n, 0) or int(bool((await conn.execute(text(f"SELECT EXISTS (SELECT 1 FROM {table})"))).scalar()))


async def counts(conn: Any) -> dict[str, int]:
    return {t: await size_of(conn, t) for t in TABLE.values()}


async def _cli(argv: list[str]) -> int:
    from app.config import get_settings
    from app.db import make_engine

    if not argv:
        print("usage: python -m app.modules.enrich.records FILE.csv [leases|res_cov]")
        return 2
    engine = make_engine(get_settings().database_url)
    try:
        print(await import_file(engine, argv[0], argv[1] if len(argv) > 1 else None))
        return 0
    except (OSError, ValueError) as exc:
        print(f"not loaded: {exc}")
        return 1
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(_cli(sys.argv[1:])))
