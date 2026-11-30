"""Loading HM Land Registry's company-ownership file (CCOD for UK companies, OCOD for overseas ones).

You download the monthly FULL file from use-land-property-data.service.gov.uk (you agree its licence there), then give it
to World Assistant either way:

    curl -X PUT --data-binary @CCOD_FULL_2026_11.csv -H "Authorization: Bearer $TOKEN" https://.../v1/enrich/titles/ccod
    docker compose exec api python -m app.modules.enrich.titles /path/in/the/container/CCOD_FULL_2026_11.csv

The file is read in batches and put in one transaction, so a file that fails halfway changes nothing. Positions come from
the local Code-Point table (the postcode module), so the file's titles can be found near a point.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import text

from app.modules.enrich import store as S
from app.modules.enrich.sources.landregistry import normalise as LN

log = logging.getLogger("wa.enrich")
BATCH = 2000
KEY = "enrich_titles"  # app_setting: when each dataset was loaded, and how many titles


async def import_file(engine: Any, path: str | Path, dataset: str | None = None, source: str | None = None) -> dict[str, Any]:
    """Replace a dataset's titles with a FULL file's. `source` is the name of the file as the Land Registry service gave it
    (kept, so the same month is not fetched twice). Returns {dataset, titles, positioned, seconds}."""
    import time

    p = Path(path)
    ds = dataset or LN.dataset_of(p.name)
    if ds not in ("ccod", "ocod"):
        raise ValueError("the dataset is ccod or ocod")
    started = time.monotonic()
    n = 0
    async with engine.begin() as conn:
        await S.clear_titles(conn, ds)
        batch: list[dict[str, Any]] = []
        with p.open(encoding="utf-8-sig", newline="") as f:  # noqa: ASYNC230 - a local file read in small steps, with the loop yielded between batches
            for t in LN.parse_csv(f, ds):
                batch.append(t)
                if len(batch) >= BATCH:
                    await S.replace_titles(conn, ds, batch)
                    n += len(batch)
                    batch = []
                    await asyncio.sleep(0)  # the rest of the server gets its turn between batches
        await S.replace_titles(conn, ds, batch)
        n += len(batch)
        if n == 0:
            raise ValueError("no titles were read: is this a CCOD or OCOD file with its heading row?")
        positioned = await S.geocode_titles(conn)
        state = await _state(conn)
        state[ds] = {"titles": n, "file": p.name, **({"source": source} if source else {}), "loaded": time.strftime("%Y-%m-%d %H:%M", time.gmtime())}
        await conn.execute(text("INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
                                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
                           {"k": KEY, "v": json.dumps(state)})  # fmt: skip
    return {"dataset": ds, "titles": n, "positioned": positioned, "seconds": round(time.monotonic() - started, 1)}


async def _state(conn: Any) -> dict[str, Any]:
    row = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": KEY})).first()
    if not row:
        return {}
    v = json.loads(row[0]) if isinstance(row[0], str) else row[0]
    return v if isinstance(v, dict) else {}


async def loaded(engine: Any) -> dict[str, Any]:
    """When each dataset was loaded, for the status page."""
    async with engine.connect() as conn:
        return await _state(conn)


async def _cli(argv: list[str]) -> int:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.config import get_settings

    if not argv:
        print("usage: python -m app.modules.enrich.titles FILE.csv [ccod|ocod]")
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
