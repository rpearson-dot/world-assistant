"""Loading one of the Land Registry's big monthly files (millions of rows) in steps that survive a restart.

The old way read the whole file in one database transaction: a restart or a dropped connection after an hour threw it all
away, and the live table was locked into that one long step. This way:

1. The rows go into a staging table (one per dataset) with COPY, in committed chunks of CHUNK rows. After each chunk the
   count is saved, so a restart carries on from the last chunk instead of starting again. (The file is fetched again,
   which takes a minute; the rows already staged are skipped, as long as it is the same month's file.)
2. When the last chunk is in, one short transaction replaces the live rows with the staged ones, placing each by its
   postcode on the way. Nothing reads a half-loaded dataset, and a failure before this step changes nothing.
3. Progress is told as it goes (the Modules page and the log).

A lock stops the worker's morning run and a manual run loading the same dataset at once.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import deque
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from itertools import islice
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app import jobs

log = logging.getLogger("wa.enrich")
CHUNK = 50_000
PROGRESS_KEY = (
    "enrich_load"  # app_setting: {dataset: {source, phase, rows}} while a load is under way
)
TITLES_KEY = "enrich_titles"  # app_setting: when each dataset was loaded (read by titles.loaded)


@dataclass(frozen=True)
class Spec:
    live: str  # the table the dataset lives in
    stage: str  # its staging table
    cols: tuple[tuple[str, str], ...]  # (column, type) of what the file gives
    scope: str  # which live rows the dataset owns (replaced when it is swapped in)
    key: str | None = None  # a column that must be unique in the live table (the newest row wins)
    empty: str = "no rows were read: is this the right file, with its heading row?"


_TITLE_COLS = (
    ("title_no", "text"), ("dataset", "text"), ("tenure", "text"), ("address", "text"), ("postcode", "text"),
    ("pc", "text"), ("owners", "jsonb"), ("company_no", "text"), ("price", "bigint"), ("added_on", "date"),
)  # fmt: skip
_LEASE_COLS = (
    ("title_no", "text"), ("reg_order", "integer"), ("address", "text"), ("pc", "text"), ("uprn", "text"),
    ("tenure", "text"), ("dated", "date"), ("term", "text"), ("alienation", "boolean"), ("price", "bigint"),
)  # fmt: skip
_COV_COLS = (("title_no", "text"), ("address", "text"), ("pc", "text"), ("tenure", "text"))

SPECS: dict[str, Spec] = {
    "ccod": Spec("enrich_title", "enrich_stage_ccod", _TITLE_COLS, "dataset = 'ccod'", "title_no",
                 "no titles were read: is this a CCOD or OCOD file with its heading row?"),
    "ocod": Spec("enrich_title", "enrich_stage_ocod", _TITLE_COLS, "dataset = 'ocod'", "title_no",
                 "no titles were read: is this a CCOD or OCOD file with its heading row?"),
    "leases": Spec("enrich_lease", "enrich_stage_leases", _LEASE_COLS, "true", None,
                   "no records were read: is this a LEASES file with its heading row?"),
    "res_cov": Spec("enrich_covenant", "enrich_stage_res_cov", _COV_COLS, "true", None,
                    "no records were read: is this a RES_COV file with its heading row?"),
}  # fmt: skip


def _names(spec: Spec) -> str:
    return ", ".join(c for c, _ in spec.cols)


def _sql(template: str, spec: Spec, **more: str) -> Any:
    """A statement with {live}, {stage}, {scope}, {cols} and anything in `more` filled in. Only table and column names from
    SPECS above go in (never a value, never anything from a request), so this is not the injection the scanner looks for;
    values are always bound parameters."""
    fills = {
        "live": spec.live,
        "stage": spec.stage,
        "scope": spec.scope,
        "cols": _names(spec),
        **more,
    }
    for _ in range(3):  # a filled-in piece may hold placeholders of its own
        for k, v in fills.items():
            template = template.replace("{" + k + "}", v)
    return text(template)


async def _create_stage(conn: Any, spec: Spec) -> None:
    cols = ", ".join(c + " " + t for c, t in spec.cols)
    await conn.execute(
        _sql(
            "CREATE UNLOGGED TABLE IF NOT EXISTS {stage} (seq bigint GENERATED ALWAYS AS IDENTITY, {defs})",
            spec,
            defs=cols,
        )
    )


async def _get(conn: Any, key: str) -> dict[str, Any]:
    row = (
        await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": key})
    ).first()
    if not row:
        return {}
    v = json.loads(row[0]) if isinstance(row[0], str) else row[0]
    return v if isinstance(v, dict) else {}


async def _put(conn: Any, key: str, value: dict[str, Any]) -> None:
    await conn.execute(
        text("INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
             "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
        {"k": key, "v": json.dumps(value)},
    )  # fmt: skip


def _row(spec: Spec, dataset: str, r: dict[str, Any]) -> tuple[Any, ...]:
    out: list[Any] = []
    for c, _ in spec.cols:
        v = dataset if c == "dataset" else r.get(c)
        if c == "owners":
            v = json.dumps(v or [])
        out.append(v)
    return tuple(out)


async def _copy(conn: Any, spec: Spec, dataset: str, rows: list[dict[str, Any]]) -> None:
    """One chunk into the staging table with COPY (many times faster than INSERT)."""
    raw = await conn.get_raw_connection()
    async with (
        raw.driver_connection.cursor() as cur,  # psycopg 3's own connection, inside this transaction
        cur.copy("COPY " + spec.stage + " (" + _names(spec) + ") FROM STDIN") as cp,
    ):
        for r in rows:
            await cp.write_row(_row(spec, dataset, r))


_INSERT = "INSERT INTO {live} ({into}) {src}{upsert}"
_SRC_KEYED = (
    "SELECT DISTINCT ON (s.{key}) {pick}{pos} FROM {stage} s{join} ORDER BY s.{key}, s.seq DESC"
)
_SRC_PLAIN = "SELECT {pick}{pos} FROM {stage} s{join}"
_UPSERT = " ON CONFLICT ({key}) DO UPDATE SET {sets}{setpos}"


async def _swap(conn: Any, spec: Spec, dataset: str) -> int:
    """Replace the live rows with the staged ones, each placed at its postcode. One transaction. Returns how many were
    placed."""
    await conn.execute(_sql("DELETE FROM {live} WHERE {scope}", spec))  # (only after _load has checked the stage)
    # the newest row of a title (the last in the file) wins; a dataset with no key keeps every row
    base = {
        "pick": ", ".join("s." + c for c, _ in spec.cols),
        "key": spec.key or "",
        "sets": ", ".join(c + " = EXCLUDED." + c for c, _ in spec.cols if c != spec.key),
        "src": _SRC_KEYED if spec.key else _SRC_PLAIN,
        "upsert": _UPSERT if spec.key else "",
    }
    placed = {
        "pos": ", p.lat, p.lon",
        "join": " LEFT JOIN postcode p ON p.pc = s.pc",
        "setpos": ", lat = EXCLUDED.lat, lon = EXCLUDED.lon",
    }
    plain = {"pos": "", "join": "", "setpos": ""}
    try:
        async with conn.begin_nested():
            await conn.execute(
                _sql(_INSERT, spec, into=_names(spec) + ", lat, lon", **base, **placed)
            )
    except (
        DBAPIError
    ):  # no postcode table (the postcode module is off): keep the rows, without positions
        log.warning("the postcode table is not available: %s is kept without positions", dataset)
        await conn.execute(_sql(_INSERT, spec, into=_names(spec), **base, **plain))
    n = await conn.execute(
        _sql("SELECT count(*) FROM {live} WHERE {scope} AND lat IS NOT NULL", spec)
    )
    return int(n.scalar() or 0)


async def _tidy(engine: Any, spec: Spec, dataset: str) -> None:
    """After a swap: clear away the old rows and refresh Postgres's statistics for the table. The swap deletes every row
    of the dataset and inserts the new file, millions of rows; until VACUUM ANALYZE the dead rows stay on disk and the
    planner still believes the old row count (0 for a first load), so it can choose to read the whole table for a
    lookup of a few metres instead of using the position index (6 Dec: 3 minutes 24 seconds for one point)."""
    try:
        async with engine.connect() as conn:
            conn = await conn.execution_options(isolation_level="AUTOCOMMIT")  # VACUUM cannot run in a transaction
            await conn.execute(_sql("VACUUM (ANALYZE) {live}", spec))
    except Exception:  # the data is in; autovacuum gets to it in the end
        log.warning("land registry %s: VACUUM ANALYZE after the load failed", dataset, exc_info=True)


async def load(
    engine: Any,
    dataset: str,
    rows: Callable[[], Iterable[dict[str, Any]]],
    *,
    file: str,
    source: str | None = None,
    chunk: int = CHUNK,
) -> dict[str, Any]:
    """Load a dataset from `rows()` (a function giving the parsed rows of the file, in order). Returns
    {dataset, titles, positioned, seconds, resumed}. A second call for the same `source` after an interruption carries
    on from the last committed chunk."""
    spec = SPECS[dataset]
    started = time.monotonic()
    async with (
        engine.connect() as lock
    ):  # held to the end: a second load of this dataset is refused
        got = (
            await lock.execute(
                text("SELECT pg_try_advisory_lock(hashtext(:k))"), {"k": f"enrich_load:{dataset}"}
            )
        ).scalar()
        if not got:
            raise ValueError(f"another load of {dataset} is already running")
        try:
            return await _load(engine, spec, dataset, rows, file, source, chunk, started)
        finally:
            await lock.execute(
                text("SELECT pg_advisory_unlock(hashtext(:k))"), {"k": f"enrich_load:{dataset}"}
            )


async def _load(
    engine: Any, spec: Spec, dataset: str, rows: Callable[[], Iterable[dict[str, Any]]], file: str,
    source: str | None, chunk: int, started: float,
) -> dict[str, Any]:  # fmt: skip
    async with engine.begin() as conn:
        await _create_stage(conn, spec)
        prog = (await _get(conn, PROGRESS_KEY)).get(dataset) or {}
        resume = (
            int(prog.get("rows") or 0)
            if prog.get("source") == (source or file) and prog.get("phase") == "staging"
            else 0
        )
        if resume:
            # The staging table is UNLOGGED (fast to fill), and Postgres empties unlogged tables after any unclean stop.
            # The progress record survives that, so check the rows are really there before skipping past them.
            staged = int((await conn.execute(_sql("SELECT count(*) FROM {stage}", spec))).scalar() or 0)
            if staged != resume:
                log.warning("land registry %s: %s rows were staged but %s are there (Postgres stopped uncleanly?): "
                            "starting the file again", dataset, f"{resume:,}", f"{staged:,}")  # fmt: skip
                resume = 0
        if not resume:
            await conn.execute(_sql("TRUNCATE {stage}", spec))
    it = iter(rows())
    n = resume
    if resume:
        log.info(
            "land registry %s: carrying on from row %s of the staged file", dataset, f"{resume:,}"
        )
        await jobs.say(engine, f"{dataset}: carrying on from row {resume:,}")
        await asyncio.to_thread(lambda: deque(islice(it, resume), maxlen=0))
    while True:
        batch = await asyncio.to_thread(
            lambda: list(islice(it, chunk))
        )  # parsing is CPU work: off the event loop
        if not batch:
            break
        async with engine.begin() as conn:
            await _copy(conn, spec, dataset, batch)
            n += len(batch)
            allp = await _get(conn, PROGRESS_KEY)
            allp[dataset] = {
                "source": source or file,
                "phase": "staging",
                "rows": n,
                "at": time.strftime("%Y-%m-%d %H:%M", time.gmtime()),
            }
            await _put(conn, PROGRESS_KEY, allp)
        words = f"{dataset}: {n:,} rows read, {round(time.monotonic() - started)} s"
        log.info("land registry %s", words)
        await jobs.say(engine, words)
    if n == 0:
        raise ValueError(spec.empty)
    log.info("land registry %s: %s rows staged; placing them and swapping in", dataset, f"{n:,}")
    await jobs.say(engine, f"{dataset}: {n:,} rows read; placing and swapping in")
    async with engine.begin() as conn:
        staged = int((await conn.execute(_sql("SELECT count(*) FROM {stage}", spec))).scalar() or 0)
        if staged != n:  # never replace the live rows with fewer than the file had: that is how covenants were wiped
            allp = await _get(conn, PROGRESS_KEY)
            allp.pop(dataset, None)
            await _put(conn, PROGRESS_KEY, allp)
            await conn.execute(_sql("TRUNCATE {stage}", spec))
            raise ValueError(f"{dataset}: {n:,} rows were read but {staged:,} are staged (Postgres stopped uncleanly "
                             "during the load?); nothing was changed, load it again")  # fmt: skip
        placed = await _swap(conn, spec, dataset)
        state = await _get(conn, TITLES_KEY)
        state[dataset] = {
            "titles": n,
            "file": file,
            **({"source": source} if source else {}),
            "loaded": time.strftime("%Y-%m-%d %H:%M", time.gmtime()),
        }
        await _put(conn, TITLES_KEY, state)
        allp = await _get(conn, PROGRESS_KEY)
        allp.pop(dataset, None)
        await _put(conn, PROGRESS_KEY, allp)
        await conn.execute(_sql("TRUNCATE {stage}", spec))
    await _tidy(engine, spec, dataset)
    seconds = round(time.monotonic() - started, 1)
    log.info(
        "land registry %s: loaded %s rows (%s placed) in %s s",
        dataset,
        f"{n:,}",
        f"{placed:,}",
        seconds,
    )
    return {
        "dataset": dataset,
        "titles": n,
        "positioned": placed,
        "seconds": seconds,
        "resumed": resume,
    }
