"""Loading the UK's schools: England from GIAS, Wales, Scotland and Northern Ireland from their own lists, each in its
own transaction so one nation failing leaves the rest (and its own previous rows) as they were.

Rows are copied into a temporary table and merged; a position is taken from latitude and longitude when the list gives
them, from British National Grid when it gives that, and otherwise from the postcode (Code-Point Open, for Great
Britain). A nation's schools no longer listed are removed only when its list is plainly whole.
"""

from __future__ import annotations

import asyncio
import logging
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import text

log = logging.getLogger("wa.schools")

COLS = ("id", "nation", "ref", "urn", "name", "kind", "type_group", "status", "phase", "low_age", "high_age", "gender",
        "religion", "admissions", "sixth_form", "nursery", "language", "capacity", "pupils", "fsm_pct", "trust",
        "trust_code", "la", "la_code", "address", "town", "postcode", "website", "phone", "ofsted", "ofsted_date", "ukprn",
        "opened", "closed", "urban_rural", "constituency", "ward", "easting", "northing", "lat", "lon")  # fmt: skip
REFRESH_DAYS = 7
YIELD_EVERY = 5000
NATIONS = ("eng", "wal", "sco", "ni")
NATION_NAMES = {"eng": "England", "wal": "Wales", "sco": "Scotland", "ni": "Northern Ireland"}

_COLS = ", ".join(COLS)
_SET = ", ".join(f"{c} = EXCLUDED.{c}" for c in COLS if c != "id")  # fixed names, not input
_GRID = "ST_Transform(ST_SetSRID(ST_MakePoint(easting, northing), 27700), 4326)"
STAGE = text("CREATE TEMP TABLE school_stage (LIKE school INCLUDING DEFAULTS) ON COMMIT DROP")
POSITION = text(f"UPDATE school_stage SET lat = ST_Y({_GRID}), lon = ST_X({_GRID}) WHERE lat IS NULL AND easting > 0 AND northing > 0")  # nosec B608
BY_POSTCODE = text(  # Code-Point Open: Great Britain's postcodes, when that module has loaded them
    "UPDATE school_stage s SET lat = ST_Y(ST_Transform(ST_SetSRID(ST_MakePoint(p.easting, p.northing), 27700), 4326)), "
    "lon = ST_X(ST_Transform(ST_SetSRID(ST_MakePoint(p.easting, p.northing), 27700), 4326)) "
    "FROM postcode p WHERE s.lat IS NULL AND s.postcode IS NOT NULL AND p.pc = upper(replace(s.postcode, ' ', ''))")  # fmt: skip
MERGE = text(f"INSERT INTO school ({_COLS}, seen) SELECT {_COLS}, :seen FROM school_stage ON CONFLICT (id) DO UPDATE SET {_SET}, seen = EXCLUDED.seen")  # nosec B608


async def load(engine: Any, nation: str, rows: Any, min_rows: int, started: datetime | None = None) -> dict[str, Any]:
    """One nation's schools, in one transaction."""
    started = started or datetime.now(UTC)
    seen: set[str] = set()
    async with engine.begin() as conn:
        await conn.execute(STAGE)
        raw = await conn.get_raw_connection()
        async with raw.driver_connection.cursor() as cur, cur.copy(f"COPY school_stage ({_COLS}) FROM STDIN") as cp:
            for r in rows:
                if r["id"] in seen or r.get("nation") != nation:
                    continue
                seen.add(r["id"])
                await cp.write_row(tuple(r.get(c) for c in COLS))
                if len(seen) % YIELD_EVERY == 0:
                    await asyncio.sleep(0)
        await conn.execute(POSITION)
        try:
            async with conn.begin_nested():
                await conn.execute(BY_POSTCODE)
        except Exception as exc:  # noqa: BLE001 - no postcode table (Code-Point not loaded): those schools have no position yet
            log.info("schools: positions by postcode skipped: %s", exc)
        placed = (await conn.execute(text("SELECT count(*) FROM school_stage WHERE lat IS NOT NULL"))).scalar() or 0
        await conn.execute(MERGE, {"seen": started})
        removed = 0
        if len(seen) >= min_rows:
            removed = (await conn.execute(text("DELETE FROM school WHERE nation = :n AND seen < :s"), {"n": nation, "s": started})).rowcount
    return {"schools": len(seen), "placed": int(placed), "removed": removed, "whole": len(seen) >= min_rows}


async def due(engine: Any, nation: str) -> bool:
    async with engine.connect() as conn:
        newest = (await conn.execute(text("SELECT max(seen) FROM school WHERE nation = :n"), {"n": nation})).scalar()
    return newest is None or (datetime.now(UTC) - newest).days >= REFRESH_DAYS


async def sync_nation(engine: Any, nation: str, client: Any = None) -> dict[str, Any]:
    from app.modules.schools import gias as G
    from app.modules.schools import nations as N

    if nation == "eng":
        with tempfile.TemporaryDirectory(prefix="gias-") as tmp:
            path = Path(tmp) / "gias.csv"
            url, size = await G.download(path)
            out = await load(engine, "eng", G.read_rows(path), N.MIN_ROWS["eng"])
        out = {"file": url.rsplit("/", 1)[-1], "megabytes": round(size / 1e6, 1), **out}
    else:
        own = client is None
        client = client or N.client()
        try:
            rows = await N.READERS[nation](client)
            if nation == "ni":
                await N.geocode_ni(client, rows)
        finally:
            if own:
                await client.aclose()
        out = await load(engine, nation, rows, N.MIN_ROWS[nation])
    if not out["whole"]:
        out["note"] = f"only {out['schools']} schools in the list: added what came, removed nothing"
    return out


async def sync_all(engine: Any, force: bool = False) -> dict[str, Any]:
    """Each nation whose list is a week old (or all, with force); one failing does not stop the others."""
    from app.modules.schools import gias as G
    from app.modules.schools import nations as N

    out: dict[str, Any] = {}
    for nation in NATIONS:
        if not force and not await due(engine, nation):
            out[NATION_NAMES[nation]] = "up to date"
            continue
        try:
            out[NATION_NAMES[nation]] = await sync_nation(engine, nation)
        except (G.GiasError, N.NationError) as exc:
            out[NATION_NAMES[nation]] = {"problem": str(exc)}
        except Exception as exc:  # noqa: BLE001 - one nation's list failing must not stop the others
            log.warning("schools: %s failed: %s", nation, exc)
            out[NATION_NAMES[nation]] = {"problem": f"{type(exc).__name__}: {exc}"[:300]}
    return out
