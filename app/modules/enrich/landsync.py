"""Fetching the monthly Land Registry files (company ownership CCOD and OCOD, registered leases, restrictive covenants) with your key, and loading them.

Each morning the worker asks which full file each dataset now has (the datasets whose licence you have not agreed are reported, not fatal) (one small call each). A file already loaded is skipped; a new
month is downloaded (a zip, with no key sent to the storage address), unzipped and loaded the way a hand-loaded file is
(`titles.import_file`, in one transaction, so a bad file changes nothing). One dataset failing, for instance because its licence has
not been agreed on your account, does not stop the other.
"""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Any

from app.modules.enrich import records as RC
from app.modules.enrich import titles as T
from app.modules.enrich.sources.landregistry import client as LC

log = logging.getLogger("wa.enrich")
DATASETS = ("ccod", "ocod", "leases", "res_cov")


async def sync(engine: Any, lr: LC.LandRegistry, datasets: tuple[str, ...] = DATASETS) -> dict[str, Any]:
    """{dataset: {"loaded": file, titles, seconds} | {"current": file} | {"problem": words}}."""
    out: dict[str, Any] = {}
    have = await T.loaded(engine)
    for ds in datasets:
        try:
            name = LC.full_file(await lr.dataset(ds))
            if not name:
                out[ds] = {"problem": "the service lists no full file for it"}
                continue
            if (have.get(ds) or {}).get("source") == name:
                out[ds] = {"current": name}
                continue
            with tempfile.TemporaryDirectory() as d:
                z = Path(d) / "download.zip"
                await lr.download(await lr.link(ds, name), z)
                csv = LC.unzip_csv(z, Path(d) / f"{ds.upper()}_FULL.csv") if name.lower().endswith(".zip") else z
                done = await (RC.import_file if ds in RC.DATASETS else T.import_file)(engine, csv, ds, source=name)
            out[ds] = {"loaded": name, "titles": done["titles"], "positioned": done["positioned"], "seconds": done["seconds"]}
        except (LC.LandRegistryError, ValueError, OSError) as exc:
            log.warning("land registry %s: %s", ds, exc)
            out[ds] = {"problem": str(exc)}
    return out
