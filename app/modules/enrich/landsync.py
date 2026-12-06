"""Fetching the monthly Land Registry files (company ownership CCOD and OCOD, registered leases, restrictive covenants) with your key, and loading them.

Each morning the worker asks which full file each dataset now has (the datasets whose licence you have not agreed are reported, not fatal) (one small call each). A file already loaded is skipped; a new
month is downloaded (a zip, with no key sent to the storage address), unzipped and loaded the way a hand-loaded file is
(`titles.import_file`, in committed chunks that carry on after a restart and are swapped in at once, so a bad file changes nothing). One dataset failing, for instance because its licence has
not been agreed on your account, does not stop the other.
"""

from __future__ import annotations

import asyncio
import logging
import tempfile
from pathlib import Path
from typing import Any

from app import jobs
from app.modules.enrich import records as RC
from app.modules.enrich import titles as T
from app.modules.enrich.sources.landregistry import client as LC

log = logging.getLogger("wa.enrich")
DOWNLOAD_SECONDS = 1800  # the whole download, however slow (a stalled connection ends rather than waits for ever)
DATASETS = ("ccod", "ocod", "leases", "res_cov")


async def _gone(engine: Any, ds: str, record: dict[str, Any]) -> bool:
    """Whether a file recorded as loaded has lost its rows since (under half of them are there), so it is loaded again
    rather than skipped until next month. A load cut short by an unclean Postgres stop could empty a table while the
    record still said it was loaded (the restrictive covenants, 6 Dec). Only the leases and covenants have a table
    each; the two ownership files share one, so they are not checked this way."""
    if ds not in RC.DATASETS:
        return False
    async with engine.connect() as conn:
        held = await RC.size_of(conn, RC.TABLE[ds])
    want = int(record.get("titles") or 0)
    if want and held < want // 2:
        log.warning("land registry %s: %s rows were loaded but about %s are there: loading the file again", ds,
                    f"{want:,}", f"{held:,}")  # fmt: skip
        return True
    return False


async def sync(engine: Any, lr: LC.LandRegistry, datasets: tuple[str, ...] = DATASETS) -> dict[str, Any]:
    """{dataset: {"loaded": file, titles, seconds} | {"current": file} | {"problem": words}}."""
    out: dict[str, Any] = {}
    have = await T.loaded(engine)
    for ds in datasets:
        try:
            name = LC.full_file(await lr.dataset(ds))
            if not name:
                log.warning("land registry %s: the service lists no full file for it (is its licence agreed on your account?)", ds)
                out[ds] = {"problem": "the service lists no full file for it"}
                continue
            if (have.get(ds) or {}).get("source") == name and not await _gone(engine, ds, have[ds]):
                log.info("land registry %s: %s is already loaded", ds, name)
                out[ds] = {"current": name}
                continue
            with tempfile.TemporaryDirectory() as d:
                z = Path(d) / "download.zip"
                await jobs.say(engine, f"{ds}: downloading {name}")
                log.info("land registry %s: downloading %s", ds, name)
                async with asyncio.timeout(DOWNLOAD_SECONDS):
                    await lr.download(await lr.link(ds, name), z)
                log.info("land registry %s: downloaded %s MB", ds, z.stat().st_size // (1 << 20))
                await jobs.say(engine, f"{ds}: unpacking")
                csv = (await asyncio.to_thread(LC.unzip_csv, z, Path(d) / f"{ds.upper()}_FULL.csv")) if name.lower().endswith(".zip") else z
                done = await (RC.import_file if ds in RC.DATASETS else T.import_file)(engine, csv, ds, source=name)
            out[ds] = {"loaded": name, "titles": done["titles"], "positioned": done["positioned"], "seconds": done["seconds"]}
            if done.get("resumed"):
                out[ds]["resumed_from"] = done["resumed"]
        except (LC.LandRegistryError, ValueError, OSError, TimeoutError) as exc:
            log.warning("land registry %s: %s", ds, exc or type(exc).__name__)
            out[ds] = {"problem": str(exc) or f"{type(exc).__name__} (no further detail)"}
    return out
