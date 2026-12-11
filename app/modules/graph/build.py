"""Rebuild the knowledge graph from Postgres.

Postgres is the source of truth; this reads it and replaces what Neo4j holds. It never writes back,
so the graph can be dropped and rebuilt without losing anything. Run it from the worker on a
schedule, or by hand:

    docker compose exec worker python -m app.modules.graph.build
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine

from app.config import get_settings
from app.db import make_engine
from app.modules.graph import model, store
from app.modules.gridserve.sources.gridserve.normalise import summary

log = logging.getLogger(__name__)

# Only what the graph needs. The detail stays in Postgres, a join away by id.
QUERIES: dict[str, str] = {
    "place_rows": "SELECT id, name, kind, postcode, lat, lon, origin FROM place",
    "trip_rows": "SELECT id, name, from_place, to_place, enabled, corridor_id FROM trip",
    "corridor_rows": "SELECT id, name, centreline, buffer_m, roads FROM nh_corridor WHERE enabled",
    "event_rows": (
        "SELECT record_id, kind, status, cause, detail, limit_mph, roads FROM nh_event "
        "WHERE cleared_at IS NULL"
    ),
    "station_rows": (
        "SELECT node_id, trading_name, brand_name, postcode, lat, lon, is_motorway, is_supermarket "
        "FROM fuel_station WHERE coords_ok AND NOT permanent_closure"
    ),
    "location_rows": "SELECT id, name, lat, lon FROM ha_location",
    "vehicle_rows": "SELECT id, name, kind FROM vehicle",
    "tracker_rows": "SELECT id, config, enabled FROM bus_tracker",
    "rail_station_rows": "SELECT id, hub, name, modes, lines, zone, step_free, facilities, entrances, platforms, lat, lon FROM tfl_station",
    "rail_part_rows": "SELECT id, station_id, kind, name, lat, lon FROM tfl_station_part WHERE kind = 'entrance'",
    "rail_closure_rows": (
        "SELECT a.id, a.station_id, a.kind, a.description, coalesce(s.name, a.name) AS name FROM tfl_station_alert a "
        "LEFT JOIN tfl_station s ON s.id = a.station_id"
    ),
    "power_cut_rows": "SELECT id, planned, status, customers, restore_at FROM ukpn_fault",
    # Charging sites near a place or along a corridor (CHARGE_SITES, below), with their chargers counted
    "supply_rows": "SELECT place_id, kind, code, name FROM ukpn_place_area WHERE kind IN ('gsp', 'primary', 'secondary')",
    # Only the stops a tracker watches, with the position NaPTAN gives them.
    "bus_stop_rows": (
        "SELECT n.atco AS id, n.name, n.indicator, n.lat, n.lon FROM naptan_stop n "
        "WHERE n.atco IN (SELECT sid FROM bus_stop)"
    ),
}
CHARGE_SITES = """
SELECT s.id, s.name, s.network, s.postcode, s.lat, s.lon FROM ev_site s
WHERE s.id = ANY(:along) OR EXISTS (SELECT 1 FROM place p WHERE ST_DWithin(s.geog, p.geog, :near_m))
"""
CHARGERS = "SELECT id, site_id, status, connectors, max_kw FROM ev_evse WHERE site_id = ANY(:ids)"
CHARGE_ALONG = """
WITH lines AS (
  SELECT c.id, ST_MakeLine(ARRAY(
           SELECT ST_SetSRID(ST_MakePoint((pt->>1)::float8, (pt->>0)::float8), 4326)
           FROM jsonb_array_elements(c.centreline) AS pt
         ))::geography AS line
  FROM nh_corridor c
  WHERE c.enabled AND jsonb_array_length(c.centreline) > 1
)
SELECT s.id, l.id, ST_Distance(s.geog, l.line) / 1000.0 FROM ev_site s JOIN lines l ON ST_DWithin(s.geog, l.line, :along_m)
"""
FLOODS = (
    "SELECT w.id, a.label AS name, w.severity_level AS level, w.severity, a.county, a.river_or_sea "
    "FROM flood_warning w JOIN flood_area a ON a.notation = w.area WHERE w.severity_level <= 3"
)
DISRUPTIONS = (
    "SELECT id, category, severity, scope, status, location, has_closures FROM tfl_road_disruption "
    "WHERE geom IS NOT NULL AND (ends_at IS NULL OR ends_at > now())"
)
# An event is in the graph only while it is on: today (in the household's zone, WA_LOCAL_TZ), from its start time (all day without one) until it
# ends (the end of the day without an end). The graph is rebuilt every half hour, so it comes and goes within that.
LIVE_EVENT = """
e.day = (now() AT TIME ZONE :tz)::date
AND (e.starts IS NULL OR e.starts !~ '^[0-9]{1,2}:[0-9]{2}'
     OR e.day + e.starts::time <= (now() AT TIME ZONE :tz))
AND (e.ends IS NULL OR e.ends > now())
"""
LOCAL_EVENTS = (
    "SELECT e.id, e.source, e.name, e.day, e.starts, e.ends, e.type, e.venue, e.venue_id, e.town, e.url, e.lat, e.lon "
    "FROM local_event e WHERE " + LIVE_EVENT
)
VENUES = "SELECT id, name, town, postcode, lat, lon FROM event_venue"
AREAS = "SELECT id, kind, name, code FROM boundary WHERE kind = ANY(:kinds)"
EVENT_CORRIDORS = "SELECT record_id, corridor_id FROM nh_event_corridor"
CALLS_AT = "SELECT DISTINCT tracker, sid FROM bus_stop"

# Proximity is PostGIS's job: ST_DWithin on the geography columns from migration 0018, index
# assisted, rather than measuring every pair of things in Python.
NEAR_PAIRS = """
SELECT 'Station' AS label, s.node_id AS thing, p.id AS place,
       ST_Distance(s.geog, p.geog) / 1000.0 AS km
FROM fuel_station s JOIN place p ON ST_DWithin(s.geog, p.geog, :near_m)
WHERE s.coords_ok AND NOT s.permanent_closure
UNION ALL
SELECT 'Location', l.id, p.id, ST_Distance(l.geog, p.geog) / 1000.0
FROM ha_location l JOIN place p ON ST_DWithin(l.geog, p.geog, :near_m)
UNION ALL
SELECT 'BusStop', n.atco, p.id, ST_Distance(n.geog, p.geog) / 1000.0
FROM naptan_stop n JOIN place p ON ST_DWithin(n.geog, p.geog, :near_m)
WHERE n.atco IN (SELECT sid FROM bus_stop)
UNION ALL
SELECT 'RailStation', s.id, p.id, ST_Distance(s.geog, p.geog) / 1000.0
FROM tfl_station s JOIN place p ON ST_DWithin(s.geog, p.geog, :near_m)
UNION ALL
SELECT 'PowerCut', f.id, p.id, ST_Distance(f.geog, p.geog) / 1000.0
FROM ukpn_fault f JOIN place p ON ST_DWithin(f.geog, p.geog, :near_m)
UNION ALL
SELECT 'StreetWork', w.id, p.id, ST_Distance(w.geog, p.geog) / 1000.0
FROM ukpn_works w JOIN place p ON ST_DWithin(w.geog, p.geog, :near_m)
WHERE w.stage = 'open' OR w.ends_at IS NULL OR w.ends_at > now()
UNION ALL
SELECT 'Venue', v.id, p.id, ST_Distance(v.geog, p.geog) / 1000.0
FROM event_venue v JOIN place p ON ST_DWithin(v.geog, p.geog, :near_m)
UNION ALL
SELECT 'Disruption', d.id, p.id, ST_Distance(d.geom, p.geog) / 1000.0
FROM tfl_road_disruption d JOIN place p ON ST_DWithin(d.geom, p.geog, :near_m)
WHERE d.geom IS NOT NULL AND (d.ends_at IS NULL OR d.ends_at > now())
UNION ALL
SELECT 'ChargeSite', s.id, p.id, ST_Distance(s.geog, p.geog) / 1000.0
FROM ev_site s JOIN place p ON ST_DWithin(s.geog, p.geog, :near_m)
"""

# Which disruptions lie along a watched corridor (same buffer as fuel stations).
DISRUPTION_CORRIDORS = """
WITH lines AS (
  SELECT c.id, ST_MakeLine(ARRAY(
           SELECT ST_SetSRID(ST_MakePoint((pt->>1)::float8, (pt->>0)::float8), 4326)
           FROM jsonb_array_elements(c.centreline) AS pt
         ))::geography AS line
  FROM nh_corridor c
  WHERE c.enabled AND jsonb_array_length(c.centreline) > 1
)
SELECT d.id, l.id FROM tfl_road_disruption d JOIN lines l ON ST_DWithin(d.geom, l.line, :along_m)
WHERE d.geom IS NOT NULL AND (d.ends_at IS NULL OR d.ends_at > now())
"""

# What lies inside which administrative area (Boundary-Line, kinds chosen in settings). Fuel stations are in
# INSIDE_MORE, only those near you: all of Britain's would bury the areas.
INSIDE_PAIRS = """
SELECT 'Place' AS label, p.id AS thing, b.id AS area
FROM place p JOIN boundary b ON b.kind = ANY(:kinds) AND ST_Intersects(b.geom, p.geog::geometry)
UNION ALL
SELECT 'BusStop', n.atco, b.id
FROM naptan_stop n JOIN boundary b ON b.kind = ANY(:kinds) AND ST_Intersects(b.geom, n.geog::geometry)
WHERE n.atco IN (SELECT sid FROM bus_stop)
UNION ALL
SELECT 'RailStation', s.id, b.id
FROM tfl_station s JOIN boundary b ON b.kind = ANY(:kinds) AND ST_Intersects(b.geom, s.geog::geometry)
UNION ALL
SELECT 'Venue', v.id, b.id
FROM event_venue v JOIN boundary b ON b.kind = ANY(:kinds) AND ST_Intersects(b.geom, v.geog::geometry)
UNION ALL
SELECT 'Disruption', d.id, b.id
FROM tfl_road_disruption d JOIN boundary b ON b.kind = ANY(:kinds) AND ST_Intersects(b.geom, d.geom::geometry)
WHERE d.geom IS NOT NULL AND (d.ends_at IS NULL OR d.ends_at > now())
"""

# The rest of what has a position, once what the graph holds of it is known: fuel stations near a place or along a
# corridor (not all of Britain's), Home Assistant's zones, power cuts, the street works in the graph, and live flood
# warnings (each area the warning's area reaches into).
INSIDE_MORE = """
SELECT 'Station' AS label, s.node_id AS thing, b.id AS area
FROM fuel_station s JOIN boundary b ON b.kind = ANY(:kinds) AND ST_Intersects(b.geom, s.geog::geometry)
WHERE s.coords_ok AND NOT s.permanent_closure
  AND (s.node_id = ANY(:stations) OR EXISTS (SELECT 1 FROM place p WHERE ST_DWithin(s.geog, p.geog, :near_m)))
UNION ALL
SELECT 'Location', l.id, b.id
FROM ha_location l JOIN boundary b ON b.kind = ANY(:kinds) AND ST_Intersects(b.geom, l.geog::geometry)
UNION ALL
SELECT 'PowerCut', f.id, b.id
FROM ukpn_fault f JOIN boundary b ON b.kind = ANY(:kinds) AND ST_Intersects(b.geom, f.geog::geometry)
UNION ALL
SELECT 'StreetWork', w.id, b.id
FROM ukpn_works w JOIN boundary b ON b.kind = ANY(:kinds) AND ST_Intersects(b.geom, w.geog::geometry)
WHERE w.id = ANY(:works)
UNION ALL
SELECT 'ChargeSite', s.id, b.id
FROM ev_site s JOIN boundary b ON b.kind = ANY(:kinds) AND ST_Intersects(b.geom, s.geog::geometry)
WHERE s.id = ANY(:charge) OR EXISTS (SELECT 1 FROM place p WHERE ST_DWithin(s.geog, p.geog, :near_m))
UNION ALL
SELECT 'FloodWarning', w.id, b.id
FROM flood_warning w JOIN flood_area a ON a.notation = w.area AND a.geom IS NOT NULL
JOIN boundary b ON b.kind = ANY(:kinds) AND ST_Intersects(b.geom, a.geom::geometry)
WHERE w.severity_level <= 3
"""

# The next wider area each area sits in (a ward in a district, a district in a county, a county in a region).
AREA_PARENTS = """
WITH ranked AS (
  SELECT id, geom, CASE kind WHEN 'region' THEN 3 WHEN 'county' THEN 2 WHEN 'district' THEN 1 ELSE 0 END AS rank
  FROM boundary WHERE kind = ANY(:kinds)
)
SELECT DISTINCT ON (c.id) c.id, p.id
FROM ranked c JOIN ranked p ON p.rank > c.rank AND ST_Intersects(p.geom, ST_PointOnSurface(c.geom))
ORDER BY c.id, p.rank
"""

# Which saved places a live warning's area contains, and which corridors it crosses.
FLOOD_COVERS = """
SELECT w.id, p.id FROM flood_warning w
JOIN flood_area a ON a.notation = w.area AND a.geom IS NOT NULL
JOIN place p ON ST_DWithin(a.geom, p.geog, 0)
WHERE w.severity_level <= 3
"""

FLOOD_CROSSES = """
WITH lines AS (
  SELECT c.id, ST_MakeLine(ARRAY(
           SELECT ST_SetSRID(ST_MakePoint((pt->>1)::float8, (pt->>0)::float8), 4326)
           FROM jsonb_array_elements(c.centreline) AS pt
         ))::geography AS line
  FROM nh_corridor c
  WHERE c.enabled AND jsonb_array_length(c.centreline) > 1
)
SELECT w.id, l.id FROM flood_warning w
JOIN flood_area a ON a.notation = w.area AND a.geom IS NOT NULL
JOIN lines l ON ST_DWithin(a.geom, l.line, 0)
WHERE w.severity_level <= 3
"""

# UK Power Networks' street works near a place or along a watched corridor (thousands exist; only these go in).
WORK_CORRIDORS = """
WITH lines AS (
  SELECT c.id, ST_MakeLine(ARRAY(
           SELECT ST_SetSRID(ST_MakePoint((pt->>1)::float8, (pt->>0)::float8), 4326)
           FROM jsonb_array_elements(c.centreline) AS pt
         ))::geography AS line
  FROM nh_corridor c
  WHERE c.enabled AND jsonb_array_length(c.centreline) > 1
)
SELECT w.id, l.id FROM ukpn_works w JOIN lines l ON ST_DWithin(w.geog, l.line, :along_m)
WHERE w.stage = 'open' OR w.ends_at IS NULL OR w.ends_at > now()
"""
STREET_WORKS = """
SELECT w.id, w.stage, w.street, w.traffic, w.starts_at, w.ends_at FROM ukpn_works w
WHERE (w.stage = 'open' OR w.ends_at IS NULL OR w.ends_at > now()) AND (w.id = ANY(:ids)
  OR EXISTS (SELECT 1 FROM place p WHERE ST_DWithin(w.geog, p.geog, :near_m)))
"""

ALONG_PAIRS = """
WITH lines AS (
  SELECT c.id, ST_MakeLine(ARRAY(
           SELECT ST_SetSRID(ST_MakePoint((pt->>1)::float8, (pt->>0)::float8), 4326)
           FROM jsonb_array_elements(c.centreline) AS pt
         ))::geography AS line
  FROM nh_corridor c
  WHERE c.enabled AND jsonb_array_length(c.centreline) > 1
)
SELECT s.node_id AS station, l.id AS corridor, ST_Distance(s.geog, l.line) / 1000.0 AS km
FROM fuel_station s JOIN lines l ON ST_DWithin(s.geog, l.line, :along_m)
WHERE s.coords_ok AND NOT s.permanent_closure
"""


async def _rows(conn: Any, sql: str, params: dict[str, Any] | None = None) -> list[Any]:
    """One query, in a savepoint. A table that does not exist (its module is not installed, as when World Graph runs on
    its own) gives no rows rather than spoiling the rebuild; any other error still stops it."""
    try:
        async with conn.begin_nested():
            return list(await conn.execute(text(sql), params or {}))
    except ProgrammingError as exc:
        if "does not exist" not in str(exc.orig if getattr(exc, "orig", None) else exc):
            raise
        logging.getLogger(__name__).debug("graph: skipped a part whose table is not here: %s", str(exc).splitlines()[0])
        return []


async def _union(conn: Any, sql: str, params: dict[str, Any] | None = None) -> list[Any]:
    """A UNION ALL of parts, each run on its own, so a missing table drops only its part."""
    out: list[Any] = []
    for part in sql.split("\nUNION ALL\n"):
        out += await _rows(conn, part, params)
    return out


async def read(
    engine: AsyncEngine, near_km: float, along_km: float, area_kinds: list[str] | None = None
) -> dict[str, Any]:
    """One read of everything the graph is made from, proximity included."""
    out: dict[str, Any] = {}
    area_kinds = area_kinds or ["region", "county", "district"]
    async with engine.connect() as conn:
        for name, sql in QUERIES.items():
            out[name] = [dict(r._mapping) for r in await _rows(conn, sql)]
        out["event_corridors"] = [tuple(r) for r in await _rows(conn, EVENT_CORRIDORS)]
        out["flood_rows"] = [dict(r._mapping) for r in await _rows(conn, FLOODS)]
        out["flood_covers"] = [tuple(r) for r in await _rows(conn, FLOOD_COVERS)]
        out["flood_crosses"] = [tuple(r) for r in await _rows(conn, FLOOD_CROSSES)]
        out["disruption_rows"] = [dict(r._mapping) for r in await _rows(conn, DISRUPTIONS)]
        out["local_event_rows"] = [dict(r._mapping) for r in await _rows(conn, LOCAL_EVENTS, {"tz": get_settings().local_tz})]
        try:  # muted events (by name or word, set on the Events page) are left out here too
            from app.modules.events.mute import is_muted

            async with conn.begin_nested():  # a savepoint: a missing table must not spoil the rest
                row = (
                    await conn.execute(
                        text("SELECT value FROM app_setting WHERE key = 'events_mute'")
                    )
                ).first()
            m = (json.loads(row[0]) if isinstance(row[0], str) else row[0]) if row else None
            if m:
                out["local_event_rows"] = [e for e in out["local_event_rows"] if not is_muted(e, m)]
        except Exception:
            logging.getLogger(__name__).debug("no event mutes", exc_info=True)
        out["venue_rows"] = [dict(r._mapping) for r in await _rows(conn, VENUES)]
        kinds = {"kinds": area_kinds}
        out["area_rows"] = [dict(r._mapping) for r in await _rows(conn, AREAS, kinds)]
        out["inside_pairs"] = [tuple(r) for r in await _union(conn, INSIDE_PAIRS, kinds)]
        out["area_parents"] = [tuple(r) for r in await _rows(conn, AREA_PARENTS, kinds)]
        out["disruption_corridors"] = [tuple(r) for r in await _rows(conn, DISRUPTION_CORRIDORS, {"along_m": along_km * 1000.0})]  # fmt: skip
        out["calls_at"] = [tuple(r) for r in await _rows(conn, CALLS_AT)]
        out["work_corridors"] = [tuple(r) for r in await _rows(conn, WORK_CORRIDORS, {"along_m": along_km * 1000.0})]  # fmt: skip
        out["street_work_rows"] = [dict(r._mapping) for r in await _rows(conn, STREET_WORKS, {"ids": [w for w, _ in out["work_corridors"]], "near_m": near_km * 1000.0})]  # fmt: skip
        out["near_pairs"] = [tuple(r) for r in await _union(conn, NEAR_PAIRS, {"near_m": near_km * 1000.0})]  # fmt: skip
        out["along_pairs"] = [tuple(r) for r in await _rows(conn, ALONG_PAIRS, {"along_m": along_km * 1000.0})]  # fmt: skip
        out["charge_along"] = [
            tuple(r) for r in await _rows(conn, CHARGE_ALONG, {"along_m": along_km * 1000.0})
        ]
        charge_along_ids = sorted({s for s, _, _ in out["charge_along"]})
        out["charge_site_rows"] = [dict(r._mapping) for r in await _rows(conn, CHARGE_SITES, {"along": charge_along_ids, "near_m": near_km * 1000.0})]  # fmt: skip
        chargers: dict[str, list[dict[str, Any]]] = {}
        for r in await _rows(conn, CHARGERS, {"ids": [s["id"] for s in out["charge_site_rows"]]}
        ):
            chargers.setdefault(r.site_id, []).append({"id": r.id, "status": r.status, "connectors": r.connectors or [],
                                                       "max_kw": r.max_kw})  # fmt: skip
        for s in out[
            "charge_site_rows"
        ]:  # chargers counted as boxes in the car park, as the API does
            got = summary(chargers.get(s["id"], []), {})
            s.update({k: got[k] for k in ("total", "working", "free", "max_kw")})
        out["inside_pairs"] += [tuple(r) for r in await _union(conn, INSIDE_MORE, {
            **kinds, "near_m": near_km * 1000.0, "stations": sorted({s for s, _, _ in out["along_pairs"]}),
            "works": [w["id"] for w in out["street_work_rows"]], "charge": charge_along_ids})]  # fmt: skip
    return out


async def merge_contributions(engine: AsyncEngine, graph: model.Graph, near_m: float) -> model.Graph:
    """Add what other modules contribute at "graph.contribute" (nodes and relationships as plain dicts). A relationship is
    kept only when both ends are in the graph, a node of an unknown label is dropped, and a module that fails is logged and
    left out: one module cannot spoil the rebuild."""
    from app.modules import registry

    nodes, rels = list(graph.nodes), list(graph.rels)
    have = {n.key() for n in nodes}
    extra_nodes: list[model.Node] = []
    extra_rels: list[tuple[model.Rel, tuple[str, str], tuple[str, str]]] = []
    for module_id, fn in registry.provided("graph.contribute"):
        try:
            got = await fn(engine, {"near_m": near_m})
            for n in got.get("nodes") or []:
                if n["label"] in model.LABELS:
                    node = model.Node(n["label"], str(n["id"]), dict(n.get("props") or {}))
                    if node.key() not in have:
                        have.add(node.key())
                        extra_nodes.append(node)
            for r in got.get("rels") or []:
                if r["type"] in model.TYPES:
                    a, b = (r["start"][0], str(r["start"][1])), (r["end"][0], str(r["end"][1]))
                    extra_rels.append((model.Rel(r["type"], a, b, dict(r.get("props") or {})), a, b))
        except Exception:
            log.warning("graph: %s could not contribute", module_id, exc_info=True)
    nodes += extra_nodes
    rels += [r for r, a, b in extra_rels if a in have and b in have]
    return model.Graph(nodes, rels)


async def rebuild(engine: AsyncEngine) -> dict[str, Any]:
    """Read Postgres, derive the graph, replace what Neo4j holds. Returns what it wrote."""
    s = get_settings()
    started = time.monotonic()
    kinds = [k.strip() for k in s.boundary_kinds.split(",") if k.strip()]
    rows = await read(engine, s.graph_near_km, s.graph_along_km, kinds)
    graph = model.build(**rows)
    graph = await merge_contributions(engine, graph, s.graph_near_km * 1000.0)
    built = uuid.uuid4().hex
    counts = await store.write(graph, built)
    took = round(time.monotonic() - started, 2)
    log.info("graph rebuilt: %s in %ss", counts, took)
    return {"ok": True, "built": built, "seconds": took, **counts}


# The tables the graph is read from (QUERIES and the statements above). Other modules' contributions
# (graph.contribute) are picked up by the full rebuild at least every FULL_EVERY_S.
SOURCE_TABLES = (
    "boundary", "bus_stop", "bus_tracker", "ev_evse", "ev_site", "event_venue", "flood_area", "flood_warning",
    "fuel_station", "ha_location", "local_event", "naptan_stop", "nh_corridor", "nh_event", "nh_event_corridor",
    "place", "tfl_road_disruption", "tfl_station", "tfl_station_alert", "tfl_station_part", "trip", "ukpn_fault",
    "ukpn_place_area", "ukpn_works", "vehicle",
)  # fmt: skip
FULL_EVERY_S = 6 * 3600.0


async def sources_written(engine: AsyncEngine) -> int:
    """How many rows have been written (inserted, updated or deleted) in the source tables, by Postgres's own counters.
    Unchanged between two runs means nothing the graph is made from has changed."""
    async with engine.connect() as conn:
        n = (
            await conn.execute(
                text(
                    "SELECT coalesce(sum(n_tup_ins + n_tup_upd + n_tup_del), 0) FROM pg_stat_user_tables "
                    "WHERE relname = ANY(:t)"
                ),
                {"t": list(SOURCE_TABLES)},
            )
        ).scalar()
    return int(n or 0)


async def graph_build(ctx: dict[str, Any]) -> dict[str, Any]:
    """arq job. Rebuilds only when a source table has been written since the last build, or FULL_EVERY_S has passed:
    it used to read about twenty spatial joins and rewrite the whole graph every half hour regardless."""
    if not get_settings().graph_enabled:
        return {"ok": False, "message": "the knowledge graph is switched off"}
    try:
        written = await sources_written(ctx["engine"])
        last = ctx.get("graph_last")
        if last and last[0] == written and time.monotonic() - last[1] < FULL_EVERY_S:
            return {"ok": True, "message": "up to date: nothing it is built from has changed"}
        out = await rebuild(ctx["engine"])
        ctx["graph_last"] = (written, time.monotonic())
        return out
    except store.GraphUnavailable as exc:
        log.warning("graph not rebuilt: %s", exc)
        return {"ok": False, "message": str(exc)}
    except Exception as exc:
        log.exception("graph build failed")
        return {"ok": False, "message": f"the graph build failed: {exc}"}


async def _cli() -> int:
    logging.basicConfig(level=logging.INFO)
    engine = make_engine(get_settings().database_url)
    try:
        print(await rebuild(engine))
        return 0
    except store.GraphUnavailable as exc:
        print(f"not built: {exc}")
        return 1
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(_cli()))
