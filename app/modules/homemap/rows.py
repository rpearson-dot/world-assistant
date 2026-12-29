"""World Assistant's home map in the knowledge graph: your trips, vehicles and the places Home Assistant watches, and
around them the road corridors and their events, fuel and charging, stations and stops, floods, power cuts and works,
local events and venues, and the areas they fall in.

World Graph knows none of these tables: it asks at "graph.rows" for rows by kind (the keyword arguments of
app.modules.graph.model.build) and merges what each module gives. Installed without World Assistant, the graph simply
has none of this. Every part runs on its own, so a module that is not installed only drops its part.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app import db
from app.config import get_settings
from app.modules import gate
from app.modules.gridserve.sources.gridserve.normalise import summary

log = logging.getLogger(__name__)

# Only what the graph needs. The detail stays in Postgres, a join away by id.
QUERIES: dict[str, str] = {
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



# The tables read here: a change to any of them is a reason to rebuild the graph ("graph.tables").
TABLES = (
    "boundary", "bus_stop", "bus_tracker", "ev_evse", "ev_site", "event_venue", "flood_area", "flood_warning",
    "fuel_station", "ha_location", "local_event", "naptan_stop", "nh_corridor", "nh_event", "nh_event_corridor",
    "tfl_road_disruption", "tfl_station", "tfl_station_alert", "tfl_station_part", "trip", "ukpn_fault",
    "ukpn_place_area", "ukpn_works", "vehicle",
)  # fmt: skip


# Whose tables they are. The reference data (areas, stops, saved vehicles) stays true while its module is off; everything else
# is only kept up to date by its module, so with that switched off it is left out rather than shown as if it were current.
OWNER = {
    "bus_stop": "bus", "bus_tracker": "bus", "ev_evse": "gridserve", "ev_site": "gridserve", "event_venue": "events",
    "flood_area": "floods", "flood_warning": "floods", "fuel_station": "fuel", "local_event": "events", "nh_event": "nh",
    "nh_event_corridor": "nh", "tfl_road_disruption": "tflroads", "tfl_station": "tflstations",
    "tfl_station_alert": "tflstations", "tfl_station_part": "tflstations", "ukpn_fault": "ukpn",
    "ukpn_place_area": "ukpn", "ukpn_works": "ukpn",
}  # fmt: skip


def wanted(sql: str, on: set[str]) -> bool:
    """Whether every module whose tables a query reads is switched on. Pure."""
    return all(OWNER.get(t, "") in on | {""} for t in re.findall(r"\b(?:FROM|JOIN)\s+([a-z_]+)", sql))


def tables() -> tuple[str, ...]:
    return TABLES


async def rows(engine: AsyncEngine, ctx: dict[str, Any]) -> dict[str, Any]:
    """The home map's rows for the graph ("graph.rows"): ctx has near_km, along_km and area_kinds."""
    near_km, along_km = float(ctx.get("near_km") or 1.0), float(ctx.get("along_km") or 1.0)
    area_kinds = list(ctx.get("area_kinds") or ["region", "county", "district"])
    out: dict[str, Any] = {}
    on = await gate.enabled(engine)

    async def rows_if_present(conn: Any, sql: str, params: dict[str, Any] | None = None) -> list[Any]:
        return await db.rows_if_present(conn, sql, params) if wanted(sql, on) else []

    async def union_if_present(conn: Any, sql: str, params: dict[str, Any] | None = None) -> list[Any]:
        return [r for part in sql.split("\nUNION ALL\n") for r in await rows_if_present(conn, part, params)]

    async with engine.connect() as conn:
        for name, sql in QUERIES.items():
            out[name] = [dict(r._mapping) for r in await rows_if_present(conn, sql)]
        out["event_corridors"] = [tuple(r) for r in await rows_if_present(conn, EVENT_CORRIDORS)]
        out["flood_rows"] = [dict(r._mapping) for r in await rows_if_present(conn, FLOODS)]
        out["flood_covers"] = [tuple(r) for r in await rows_if_present(conn, FLOOD_COVERS)]
        out["flood_crosses"] = [tuple(r) for r in await rows_if_present(conn, FLOOD_CROSSES)]
        out["disruption_rows"] = [dict(r._mapping) for r in await rows_if_present(conn, DISRUPTIONS)]
        out["local_event_rows"] = [dict(r._mapping) for r in await rows_if_present(conn, LOCAL_EVENTS, {"tz": get_settings().local_tz})]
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
        out["venue_rows"] = [dict(r._mapping) for r in await rows_if_present(conn, VENUES)]
        kinds = {"kinds": area_kinds}
        out["area_rows"] = [dict(r._mapping) for r in await rows_if_present(conn, AREAS, kinds)]
        out["inside_pairs"] = [tuple(r) for r in await union_if_present(conn, INSIDE_PAIRS, kinds)]
        out["area_parents"] = [tuple(r) for r in await rows_if_present(conn, AREA_PARENTS, kinds)]
        out["disruption_corridors"] = [tuple(r) for r in await rows_if_present(conn, DISRUPTION_CORRIDORS, {"along_m": along_km * 1000.0})]  # fmt: skip
        out["calls_at"] = [tuple(r) for r in await rows_if_present(conn, CALLS_AT)]
        out["work_corridors"] = [tuple(r) for r in await rows_if_present(conn, WORK_CORRIDORS, {"along_m": along_km * 1000.0})]  # fmt: skip
        out["street_work_rows"] = [dict(r._mapping) for r in await rows_if_present(conn, STREET_WORKS, {"ids": [w for w, _ in out["work_corridors"]], "near_m": near_km * 1000.0})]  # fmt: skip
        out["near_pairs"] = [tuple(r) for r in await union_if_present(conn, NEAR_PAIRS, {"near_m": near_km * 1000.0})]  # fmt: skip
        out["along_pairs"] = [tuple(r) for r in await rows_if_present(conn, ALONG_PAIRS, {"along_m": along_km * 1000.0})]  # fmt: skip
        out["charge_along"] = [
            tuple(r) for r in await rows_if_present(conn, CHARGE_ALONG, {"along_m": along_km * 1000.0})
        ]
        charge_along_ids = sorted({s for s, _, _ in out["charge_along"]})
        out["charge_site_rows"] = [dict(r._mapping) for r in await rows_if_present(conn, CHARGE_SITES, {"along": charge_along_ids, "near_m": near_km * 1000.0})]  # fmt: skip
        chargers: dict[str, list[dict[str, Any]]] = {}
        for r in await rows_if_present(conn, CHARGERS, {"ids": [s["id"] for s in out["charge_site_rows"]]}
        ):
            chargers.setdefault(r.site_id, []).append({"id": r.id, "status": r.status, "connectors": r.connectors or [],
                                                       "max_kw": r.max_kw})  # fmt: skip
        for s in out[
            "charge_site_rows"
        ]:  # chargers counted as boxes in the car park, as the API does
            got = summary(chargers.get(s["id"], []), {})
            s.update({k: got[k] for k in ("total", "working", "free", "max_kw")})
        out["inside_pairs"] += [tuple(r) for r in await union_if_present(conn, INSIDE_MORE, {
            **kinds, "near_m": near_km * 1000.0, "stations": sorted({s for s, _, _ in out["along_pairs"]}),
            "works": [w["id"] for w in out["street_work_rows"]], "charge": charge_along_ids})]  # fmt: skip
    return out


