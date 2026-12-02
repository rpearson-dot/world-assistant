"""Loading HM Land Registry's Price Paid Data (what each property sold for).

Download from gov.uk "Price paid data downloads" (Open Government Licence): a file for each year (115 to 230 MB each), the
monthly update (changes and deletions to earlier months), or the complete file since 1995. Then give World Assistant the file
either way:

    curl -X PUT --data-binary @pp-2025.csv -H "Authorization: Bearer $TOKEN" https://.../v1/enrich/sales
    docker compose exec api python -m app.modules.enrich.sales /path/in/the/container/pp-2025.csv

The complete file is far larger than the 2 GB the upload accepts: load it with the second way, or load the yearly files.
Loading never empties what is already held: a sale is added, replaced when its record changed or removed when the file
says it was deleted, so yearly files and monthly updates build up the same table. Each batch of 5,000 is its own
transaction, with its positions (the local Code-Point table), so a file that stops halfway keeps what it had loaded and
loading it again simply carries on: nothing is counted twice.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any

from sqlalchemy import text

from app import jobs
from app.modules.enrich import store as S
from app.modules.enrich.sources.landregistry import pricepaid as PP

BATCH = 5000
KEY = "enrich_sales"  # app_setting: the files loaded, newest last


async def _flush(engine: Any, batch: list[dict[str, Any]], gone: list[str]) -> tuple[int, int, int]:
    """One batch in its own transaction: (added, deleted, positioned)."""
    async with engine.begin() as conn:
        await S.replace_sales(conn, batch)
        deleted = await S.delete_sales(conn, gone)
        positioned = await S.geocode_sales(conn, sorted({b["pc"] for b in batch if b.get("pc")})) if batch else 0
    return len(batch), deleted, positioned


async def import_file(engine: Any, path: str | Path) -> dict[str, Any]:
    """Add one file's sales. Returns {added, deleted, positioned, seconds}."""
    p = Path(path)
    started = time.monotonic()
    added = deleted = positioned = 0
    batch: list[dict[str, Any]] = []
    gone: list[str] = []
    with p.open(encoding="utf-8-sig", newline="") as f:  # noqa: ASYNC230 - a local file read in small steps, with the loop yielded between batches
        for action, sale in PP.parse_csv(f):
            if action == "D":
                gone.append(sale["tx_id"])
            else:
                batch.append(sale)
            if len(batch) >= BATCH or len(gone) >= BATCH:
                a, d, g = await _flush(engine, batch, gone)
                added, deleted, positioned, batch, gone = added + a, deleted + d, positioned + g, [], []
                await jobs.say(engine, f"{p.name}: {added:,} sales read")
                await asyncio.sleep(0)  # the rest of the server gets its turn between batches
    a, d, g = await _flush(engine, batch, gone)
    added, deleted, positioned = added + a, deleted + d, positioned + g
    if added == 0 and deleted == 0:
        raise ValueError("no sales were read: is this a Price Paid file (a CSV with no heading row)?")
    async with engine.begin() as conn:
        state = await _state(conn)
        files = [x for x in state.get("files", []) if isinstance(x, dict)][-9:]
        files.append({"file": p.name, "added": added, "deleted": deleted, "loaded": time.strftime("%Y-%m-%d %H:%M", time.gmtime())})
        await _put(conn, {**state, "files": files})  # what else the state holds (the years fetched) is kept
    return {"added": added, "deleted": deleted, "positioned": positioned, "seconds": round(time.monotonic() - started, 1)}


async def _state(conn: Any) -> dict[str, Any]:
    row = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": KEY})).first()
    if not row:
        return {}
    v = json.loads(row[0]) if isinstance(row[0], str) else row[0]
    return v if isinstance(v, dict) else {}


async def _put(conn: Any, state: dict[str, Any]) -> None:
    await conn.execute(text("INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
                            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
                       {"k": KEY, "v": json.dumps(state)})  # fmt: skip


async def loaded(engine: Any) -> dict[str, Any]:
    """The files loaded so far, for the status page."""
    async with engine.connect() as conn:
        return await _state(conn)


async def _cli(argv: list[str]) -> int:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.config import get_settings

    if not argv:
        print("usage: python -m app.modules.enrich.sales FILE.csv")
        return 2
    engine = create_async_engine(get_settings().database_url)
    try:
        print(await import_file(engine, argv[0]))
        return 0
    except (OSError, ValueError) as exc:
        print(f"not loaded: {exc}")
        return 1
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(_cli(sys.argv[1:])))
