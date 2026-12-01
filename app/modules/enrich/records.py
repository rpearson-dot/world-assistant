"""Loading HM Land Registry's Registered Leases and Restrictive Covenants files (datasets `leases` and `res_cov`).

The same way as the company-ownership files (titles.py): the monthly FULL file replaces the dataset in one transaction, so a file
that fails halfway changes nothing, and every record is placed at the position of its postcode (the local Code-Point table).
Fetched with your Land Registry key each morning (landsync.py), or loaded by hand:

    docker compose exec api python -m app.modules.enrich.records /path/in/the/container/LEASES_FULL_2026_11.csv

These files are large (millions of rows). Only a title number, an address, its postcode and a few plain facts are kept.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.modules.enrich import titles as T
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
    """Replace a dataset's records with a FULL file's. Returns {dataset, records, positioned, seconds}."""
    p = Path(path)
    ds = dataset or LN.dataset_of(p.name)
    if ds not in DATASETS:
        raise ValueError("the dataset is leases or res_cov")
    started = time.monotonic()
    n = 0
    async with engine.begin() as conn:
        await conn.execute(text(f"DELETE FROM {TABLE[ds]}"))
        batch: list[dict[str, Any]] = []
        with p.open(encoding="utf-8-sig", newline="") as f:  # noqa: ASYNC230 - a local file read in small steps, with the loop yielded between batches
            for rec in R.parse_csv(f, ds):
                batch.append(rec)
                if len(batch) >= BATCH:
                    await _insert(conn, ds, batch)
                    n += len(batch)
                    batch = []
                    await asyncio.sleep(0)
        await _insert(conn, ds, batch)
        n += len(batch)
        if n == 0:
            raise ValueError(f"no records were read: is this a {'LEASES' if ds == 'leases' else 'RES_COV'} file with its heading row?")
        positioned = await _geocode(conn, ds)
        state = await T._state(conn)
        state[ds] = {"titles": n, "file": p.name, **({"source": source} if source else {}), "loaded": time.strftime("%Y-%m-%d %H:%M", time.gmtime())}
        await conn.execute(text("INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
                                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
                           {"k": T.KEY, "v": json.dumps(state)})  # fmt: skip
    return {"dataset": ds, "titles": n, "positioned": positioned, "seconds": round(time.monotonic() - started, 1)}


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


async def counts(conn: Any) -> dict[str, int]:
    return {t: int((await conn.execute(text(f"SELECT count(*) FROM {t}"))).scalar() or 0) for t in TABLE.values()}


async def _cli(argv: list[str]) -> int:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.config import get_settings

    if not argv:
        print("usage: python -m app.modules.enrich.records FILE.csv [leases|res_cov]")
        return 2
    engine = create_async_engine(get_settings().database_url)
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
