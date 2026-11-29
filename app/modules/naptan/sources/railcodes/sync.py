"""Rail station codes: download the list of National Rail stations (name, three-letter code, position) into Postgres.

The list is davwheat/uk-railway-stations, from Trainline EU's station list (Open Database Licence: the attribution is in
docs/data-sources.md). It is fetched, not copied into this repository, and refreshed weekly. As with NaPTAN, rows from an
earlier load are removed only when the file looked complete.

    python -m app.modules.naptan.sources.railcodes.sync
"""

from __future__ import annotations

import csv
import io
import logging
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.config import get_settings
from app.jobs import tracked

log = logging.getLogger("wa.railcodes")

MIN_STATIONS = 2000  # Great Britain has about 2,600; far fewer means a truncated file
REFRESH_DAYS = 7

UPSERT = text(
    "INSERT INTO rail_station (crs, name, lat, lon, country, seen) VALUES (:crs, :name, :lat, :lon, :country, :seen) "
    "ON CONFLICT (crs) DO UPDATE SET name = EXCLUDED.name, lat = EXCLUDED.lat, lon = EXCLUDED.lon, "
    "country = EXCLUDED.country, seen = EXCLUDED.seen"
)


def parse(body: str) -> list[dict[str, Any]]:
    """Stations from the CSV: stationName, lat, long, crsCode, ..., constituentCountry."""
    out: dict[str, dict[str, Any]] = {}
    for row in csv.DictReader(io.StringIO(body)):
        crs = (row.get("crsCode") or "").strip().upper()
        name = (row.get("stationName") or "").strip()
        try:
            lat, lon = float(row["lat"]), float(row["long"])
        except (KeyError, TypeError, ValueError):
            continue
        if len(crs) == 3 and crs.isalpha() and name and 49.5 <= lat <= 61.0 and -8.7 <= lon <= 2.0:
            out[crs] = {
                "crs": crs,
                "name": name,
                "lat": lat,
                "lon": lon,
                "country": (row.get("constituentCountry") or None),
            }
    return list(out.values())


async def load(engine: AsyncEngine, body: str) -> dict[str, int]:
    stations = parse(body)
    if len(stations) < MIN_STATIONS:
        raise ValueError(f"only {len(stations)} stations; kept what was there and removed nothing")
    started = datetime.now(UTC)
    async with engine.begin() as conn:
        await conn.execute(UPSERT, [{**s, "seen": started} for s in stations])
        removed = (
            await conn.execute(text("DELETE FROM rail_station WHERE seen < :s"), {"s": started})
        ).rowcount
    return {"stations": len(stations), "removed": removed}


async def due(engine: AsyncEngine) -> bool:
    async with engine.connect() as conn:
        newest = (await conn.execute(text("SELECT max(seen) FROM rail_station"))).scalar()
    return newest is None or (datetime.now(UTC) - newest).days >= REFRESH_DAYS


async def sync(
    engine: AsyncEngine, url: str, transport: httpx.AsyncBaseTransport | None = None
) -> dict[str, int]:
    async with httpx.AsyncClient(
        timeout=60.0, follow_redirects=True, transport=transport
    ) as client:
        resp = await client.get(url)
        resp.raise_for_status()
    return await load(engine, resp.text)


async def railcodes_sync(ctx: dict[str, Any]) -> Any:
    """arq job."""
    settings = get_settings()

    async def run() -> Any:
        if not settings.naptan_poll_enabled:
            return "disabled"
        if not await due(ctx["engine"]):
            return "up to date"
        return await sync(ctx["engine"], settings.rail_codes_url)

    return await tracked(ctx["engine"], "railcodes", run)
