"""Loading HM Land Registry's company-ownership file (CCOD for UK companies, OCOD for overseas ones).

You download the monthly FULL file from use-land-property-data.service.gov.uk (you agree its licence there), then give it
to World Assistant either way:

    curl -X PUT --data-binary @CCOD_FULL_2026_11.csv -H "Authorization: Bearer $TOKEN" https://.../v1/enrich/titles/ccod
    docker compose exec api python -m app.modules.enrich.titles /path/in/the/container/CCOD_FULL_2026_11.csv

The file is read in chunks into a staging table (carrying on after a restart) and swapped in at once, so a file that fails halfway changes nothing. Positions come from
the local Code-Point table (the postcode module), so the file's titles can be found near a point.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from sqlalchemy import text

from app.modules.enrich import bulk
from app.modules.enrich.sources.landregistry import normalise as LN

log = logging.getLogger("wa.enrich")
BATCH = 2000
KEY = "enrich_titles"  # app_setting: when each dataset was loaded, and how many titles


async def import_file(engine: Any, path: str | Path, dataset: str | None = None, source: str | None = None) -> dict[str, Any]:
    """Replace a dataset's titles with a FULL file's. `source` is the name of the file as the Land Registry service gave it
    (kept, so the same month is not fetched twice). Loaded in committed chunks that carry on after a restart, then swapped
    in at once (bulk.py). Returns {dataset, titles, positioned, seconds, resumed}."""
    p = Path(path)
    ds = dataset or LN.dataset_of(p.name)
    if ds not in ("ccod", "ocod"):
        raise ValueError("the dataset is ccod or ocod")

    def rows() -> Iterator[dict[str, Any]]:
        with p.open(encoding="utf-8-sig", newline="") as f:
            yield from LN.parse_csv(f, ds)

    return await bulk.load(engine, ds, rows, file=p.name, source=source)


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
