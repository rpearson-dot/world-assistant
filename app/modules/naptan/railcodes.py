"""National Rail stations by name, from the stored list of their three-letter codes (see sources/railcodes)."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.geoquery import haversine_km
from app.nearest import describe_where, norm, rank

log = logging.getLogger("wa.railcodes")


async def find(
    engine: AsyncEngine, query: str, ref: tuple[float, float] | None = None, limit: int = 8
) -> list[dict[str, Any]]:
    """Candidate stations for a name, best first. Reads `rail_station`; empty if it has not been loaded yet."""
    q = norm(query)
    if len(q) < 2:
        return []
    like = "%" + "%".join(q.split()) + "%"
    async with engine.connect() as conn:
        rows = (await conn.execute(
            text("SELECT crs, name, lat, lon FROM rail_station WHERE lower(name) LIKE :q LIMIT 200"), {"q": like}
        )).mappings().all()  # fmt: skip
    found = rank([dict(r) for r in rows], query, ref)[:limit]
    async with engine.connect() as conn:
        for r in found:
            r["where"] = await where(conn, r["name"], r["lat"], r["lon"])
    return found


async def near(
    engine: AsyncEngine, lat: float, lon: float, limit: int = 4, max_km: float = 15.0
) -> list[dict[str, Any]]:
    """The National Rail stations nearest a point, nearest first: [{"crs", "name", "lat", "lon", "km"}]. Reads
    `rail_station`; empty if it has not been loaded, or nothing is within `max_km`."""
    out: list[dict[str, Any]] = []
    for box in (0.15, 0.6):  # degrees: about 17 km, then 66 km; widen only when the first finds nothing
        async with engine.connect() as conn:
            rows = (await conn.execute(
                text("SELECT crs, name, lat, lon FROM rail_station WHERE lat BETWEEN :a AND :b AND lon BETWEEN :c AND :d"),
                {"a": lat - box, "b": lat + box, "c": lon - box * 1.7, "d": lon + box * 1.7},
            )).mappings().all()  # fmt: skip
        out = sorted(({**r, "km": round(haversine_km((lat, lon), (r["lat"], r["lon"])), 2)} for r in rows), key=lambda r: r["km"])
        if out and out[0]["km"] <= max_km:
            break
    return [r for r in out if r["km"] <= max_km][:limit]


LOCALITY_SQL = text(
    "SELECT locality FROM naptan_stop WHERE stop_type = 'RLY' AND locality IS NOT NULL "
    "AND ST_DWithin(geog, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography, 800) "
    "ORDER BY geog <-> ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography LIMIT 1"
)
AREAS_SQL = text(
    "SELECT kind, name FROM boundary WHERE kind IN ('district', 'county') "
    "AND ST_Intersects(geom, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326))"
)


async def where(conn: Any, name: str, lat: float, lon: float) -> str:
    """The town, council and county a station is in: the locality NaPTAN gives the station itself, and the council
    and county from the boundary areas when that data is loaded. Never raises: a missing part is just left out."""
    locality = district = county = None
    try:
        row = (await conn.execute(LOCALITY_SQL, {"lat": lat, "lon": lon})).first()
        locality = row[0] if row else None
    except Exception:
        log.debug("no NaPTAN locality for %s", name, exc_info=True)
        await (
            conn.rollback()
        )  # a failed statement poisons the transaction; the next lookup needs a clean one
    try:
        for kind, area in (await conn.execute(AREAS_SQL, {"lat": lat, "lon": lon})).all():
            if kind == "district":
                district = area
            else:
                county = area
    except Exception:
        log.debug("no boundary areas for %s", name, exc_info=True)
        await conn.rollback()
    return describe_where(name, locality, district, county)


async def loaded(engine: AsyncEngine) -> bool:
    async with engine.connect() as conn:
        return bool((await conn.execute(text("SELECT count(*) FROM rail_station"))).scalar())
