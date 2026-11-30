"""What the knowledge graph is made of, and how it is derived from what Postgres already holds.

Everything here is pure: rows in, nodes and relationships out. Nothing touches Neo4j or the
database, so the shape of the graph can be tested without either.

The graph owns nothing. Every node carries the id of the record it stands for, and the builder
recreates the lot from Postgres, so the graph can be dropped and rebuilt at any time. Properties
are kept to what a traversal needs for a decision or a label; the detail stays in Postgres.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

# Labels, so a typo is a NameError rather than a quietly empty graph.
PLACE, TRIP, CORRIDOR, ROAD_EVENT, STATION, LOCATION, VEHICLE, TRACKER, BUS_STOP, FLOOD = (
    "Place", "Trip", "Corridor", "RoadEvent", "Station", "Location", "Vehicle", "BusTracker", "BusStop",
    "FloodWarning",
)  # fmt: skip
AREA, DISRUPTION, LOCAL_EVENT = "Area", "Disruption", "LocalEvent"
# TfL stations (Station is a fuel station), their entrances, the lines serving them and what is closed there now
RAIL_STATION, ENTRANCE, LINE, CLOSURE = "RailStation", "Entrance", "Line", "StationClosure"
# UK Power Networks: power cuts, their street works, and the substations that feed your places
POWER_CUT, STREET_WORK, SUBSTATION = "PowerCut", "StreetWork", "Substation"
# EV charging sites (GRIDSERVE): only those near a place or along a corridor
CHARGE_SITE = "ChargeSite"
# Where events are held: kept after their events end (the events themselves are in only while they are on)
VENUE = "Venue"
# Organisations behind your places (the enrich module adds them through "graph.contribute"), and what has changed in them
ORGANISATION, ORG_CHANGE = "Organisation", "OrgChange"
LABELS = (
    PLACE,
    TRIP,
    CORRIDOR,
    ROAD_EVENT,
    STATION,
    LOCATION,
    VEHICLE,
    TRACKER,
    BUS_STOP,
    FLOOD,
    AREA,
    DISRUPTION,
    LOCAL_EVENT,
    RAIL_STATION,
    ENTRANCE,
    LINE,
    CLOSURE,
    POWER_CUT,
    STREET_WORK,
    SUBSTATION,
    CHARGE_SITE,
    VENUE,
    ORGANISATION,
    ORG_CHANGE,
)

# Relationship types.
FROM, TO, USES, AFFECTS, ALONG, NEAR, DRIVES, CALLS_AT, COVERS, CROSSES = (
    "FROM", "TO", "USES", "AFFECTS", "ALONG", "NEAR", "DRIVES", "CALLS_AT", "COVERS", "CROSSES",
)  # fmt: skip
IN = "IN"
SERVES, HAS, AT, INTERCHANGE = "SERVES", "HAS", "AT", "INTERCHANGE"
FEEDS = "FEEDS"
# An organisation holds a title at a place or venue, or runs it
OWNS, OPERATES = "OWNS", "OPERATES"
TYPES = (
    FROM,
    TO,
    USES,
    AFFECTS,
    ALONG,
    NEAR,
    DRIVES,
    CALLS_AT,
    COVERS,
    CROSSES,
    IN,
    SERVES,
    HAS,
    AT,
    INTERCHANGE,
    FEEDS,
    OWNS,
    OPERATES,
)


@dataclass(frozen=True)
class Node:
    label: str
    id: str
    props: dict[str, Any] = field(default_factory=dict)

    def key(self) -> tuple[str, str]:
        return self.label, self.id


@dataclass(frozen=True)
class Rel:
    type: str
    start: tuple[str, str]  # (label, id)
    end: tuple[str, str]
    props: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Graph:
    nodes: list[Node]
    rels: list[Rel]

    def counts(self) -> dict[str, int]:
        return {"nodes": len(self.nodes), "relationships": len(self.rels)}


def places(rows: Iterable[dict[str, Any]]) -> list[Node]:
    return [Node(PLACE, r["id"], {"name": r["name"], "kind": r.get("kind"),
                                  "postcode": r.get("postcode"), "lat": r.get("lat"), "lon": r.get("lon"),
                                  "origin": r.get("origin")})
            for r in rows]  # fmt: skip


def trips(rows: Iterable[dict[str, Any]]) -> tuple[list[Node], list[Rel]]:
    """A trip, and the places it runs between. A corridor is attached when one has been built."""
    nodes, rels = [], []
    for r in rows:
        tid = r["id"]
        nodes.append(Node(TRIP, tid, {"name": r["name"], "enabled": r.get("enabled", True)}))
        rels.append(Rel(FROM, (TRIP, tid), (PLACE, r["from_place"])))
        rels.append(Rel(TO, (TRIP, tid), (PLACE, r["to_place"])))
        if r.get("corridor_id"):
            rels.append(Rel(USES, (TRIP, tid), (CORRIDOR, r["corridor_id"])))
    return nodes, rels


def corridors(rows: Iterable[dict[str, Any]]) -> list[Node]:
    return [Node(CORRIDOR, r["id"], {"name": r["name"], "roads": list(r.get("roads") or []),
                                     "buffer_m": r.get("buffer_m")})
            for r in rows]  # fmt: skip


def road_events(
    rows: Iterable[dict[str, Any]], affects: Iterable[tuple[str, str]]
) -> tuple[list[Node], list[Rel]]:
    """Open closures and speed limits, and the corridors they fall on.

    `affects` is (record_id, corridor_id) from nh_event_corridor: the one relationship Postgres
    already works out for itself.
    """  # fmt: skip
    nodes = [Node(ROAD_EVENT, r["record_id"], {"kind": r["kind"], "status": r.get("status"),
                                               "cause": r.get("cause"), "detail": r.get("detail"),
                                               "limit_mph": r.get("limit_mph"),
                                               "roads": list(r.get("roads") or [])})
             for r in rows]  # fmt: skip
    known = {n.id for n in nodes}
    rels = [Rel(AFFECTS, (ROAD_EVENT, e), (CORRIDOR, c)) for e, c in affects if e in known]
    return nodes, rels


def stations(rows: Iterable[dict[str, Any]]) -> list[Node]:
    return [Node(STATION, r["node_id"], {"name": r.get("trading_name"), "brand": r.get("brand_name"),
                                         "postcode": r.get("postcode"), "lat": r.get("lat"), "lon": r.get("lon"),
                                         "motorway": r.get("is_motorway"), "supermarket": r.get("is_supermarket")})
            for r in rows]  # fmt: skip


def locations(rows: Iterable[dict[str, Any]]) -> list[Node]:
    return [Node(LOCATION, r["id"], {"name": r["name"], "lat": r.get("lat"), "lon": r.get("lon")})
            for r in rows]  # fmt: skip


def vehicles(rows: Iterable[dict[str, Any]]) -> list[Node]:
    return [Node(VEHICLE, r["id"], {"name": r.get("name"), "kind": r.get("kind")}) for r in rows]


def trackers(rows: Iterable[dict[str, Any]]) -> list[Node]:
    out = []
    for r in rows:
        cfg = r.get("config") or {}
        out.append(
            Node(TRACKER, r["id"], {"line": cfg.get("line"), "enabled": r.get("enabled", True)})
        )
    return out


def bus_stops(
    rows: Iterable[dict[str, Any]], calls_at: Iterable[tuple[str, str]]
) -> tuple[list[Node], list[Rel]]:
    """The stops a bus tracker watches, with positions from NaPTAN. Only these: the register holds
    400,000 stops, and the graph is for how things join up, not for a copy of the register."""
    nodes = [Node(BUS_STOP, r["id"], {"name": r["name"], "indicator": r.get("indicator"),
                                      "lat": r.get("lat"), "lon": r.get("lon")})
             for r in rows]  # fmt: skip
    rels = [Rel(CALLS_AT, (TRACKER, tracker), (BUS_STOP, stop)) for tracker, stop in calls_at]
    return nodes, rels


def floods(rows: Iterable[dict[str, Any]]) -> list[Node]:
    """Live flood warnings (alert, warning, severe). Their shapes stay in Postgres."""
    return [Node(FLOOD, r["id"], {"name": r.get("name"), "level": r.get("level"), "severity": r.get("severity"),
                                  "county": r.get("county"), "river_or_sea": r.get("river_or_sea")})
            for r in rows]  # fmt: skip


def flood_reach(covers: Iterable[tuple[str, str]], crosses: Iterable[tuple[str, str]]) -> list[Rel]:
    """COVERS: a warning's area contains a saved place. CROSSES: it crosses a watched corridor.
    Both are tested by PostGIS against the stored boundary."""
    return [*(Rel(COVERS, (FLOOD, w), (PLACE, p)) for w, p in covers),
            *(Rel(CROSSES, (FLOOD, w), (CORRIDOR, c)) for w, c in crosses)]  # fmt: skip


def disruptions(
    rows: Iterable[dict[str, Any]], affects: Iterable[tuple[str, str]]
) -> tuple[list[Node], list[Rel]]:
    """Live TfL road disruptions (roadworks, collisions, closures) and the corridors they fall on."""
    nodes = [Node(DISRUPTION, r["id"], {"name": r.get("location") or r["id"], "category": r.get("category"),
                                        "severity": r.get("severity"), "scope": r.get("scope"),
                                        "status": r.get("status"), "closure": r.get("has_closures")})
             for r in rows]  # fmt: skip
    known = {n.id for n in nodes}
    return nodes, [Rel(AFFECTS, (DISRUPTION, d), (CORRIDOR, c)) for d, c in affects if d in known]


def venues(rows: Iterable[dict[str, Any]]) -> list[Node]:
    """The places events are held (Skiddle, Ticketmaster), kept for a year after an event there was last listed."""
    return [Node(VENUE, r["id"], {"name": r["name"], "town": r.get("town"), "postcode": r.get("postcode"),
                                  "lat": r.get("lat"), "lon": r.get("lon")})
            for r in rows]  # fmt: skip


def local_events(
    rows: Iterable[dict[str, Any]], venue_ids: Iterable[str] = ()
) -> tuple[list[Node], list[Rel]]:
    """What is on now (the rows are only events that are live: started, and not yet ended), each AT its venue. One
    whose venue is not in the graph is left out: the graph is how things join up, and it would join nothing."""
    known = set(venue_ids)
    rows = [r for r in rows if r.get("venue_id") in known]
    nodes = [Node(LOCAL_EVENT, r["id"], {"name": r["name"], "source": r.get("source"), "type": r.get("type"),
                                         "day": str(r["day"]) if r.get("day") else None, "starts": r.get("starts"),
                                         "ends": r["ends"].isoformat() if hasattr(r.get("ends"), "isoformat") else r.get("ends"),
                                         "venue": r.get("venue"), "town": r.get("town"), "url": r.get("url"),
                                         "lat": r.get("lat"), "lon": r.get("lon")})
             for r in rows]  # fmt: skip
    rels = [Rel(AT, (LOCAL_EVENT, r["id"]), (VENUE, r["venue_id"])) for r in rows]
    return nodes, rels


def areas(
    rows: Iterable[dict[str, Any]],
    inside: Iterable[tuple[str, str, str]],
    parents: Iterable[tuple[str, str]],
) -> tuple[list[Node], list[Rel]]:
    """Administrative areas (Boundary-Line) and what sits in them.

    `inside` is (label, thing id, area id) and `parents` is (area id, wider area id), both worked out
    by PostGIS. Only areas something is in, and the wider areas above those, are kept: the graph is for
    how things join up, not a copy of every district in Britain.
    """
    by_id = {r["id"]: r for r in rows}
    up = dict(parents)
    keep: set[str] = set()
    for _, _, a in inside:
        while a in by_id and a not in keep:
            keep.add(a)
            a = up.get(a, "")
    nodes = [Node(AREA, a, {"name": by_id[a]["name"], "kind": by_id[a]["kind"], "code": by_id[a].get("code")})
             for a in sorted(keep)]  # fmt: skip
    rels = [Rel(IN, (label, thing), (AREA, a)) for label, thing, a in inside if a in keep]
    rels += [Rel(IN, (AREA, c), (AREA, p)) for c, p in parents if c in keep and p in keep]
    return nodes, rels


def near_places(pairs: Iterable[tuple[str, str, str, float]]) -> list[Rel]:
    """NEAR relationships from (label, thing id, place id, km) measured by PostGIS."""
    return [Rel(NEAR, (label, thing), (PLACE, place), {"km": round(float(km), 3)})
            for label, thing, place, km in pairs]  # fmt: skip


def along_corridors(pairs: Iterable[tuple[str, str, float]]) -> list[Rel]:
    """ALONG relationships from (station id, corridor id, km) measured by PostGIS."""
    return [Rel(ALONG, (STATION, station), (CORRIDOR, corridor), {"km": round(float(km), 3)})
            for station, corridor, km in pairs]  # fmt: skip


def rail_stations(
    rows: Iterable[dict[str, Any]],
    part_rows: Iterable[dict[str, Any]],
    closure_rows: Iterable[dict[str, Any]],
) -> tuple[list[Node], list[Rel]]:
    """TfL stations with the lines that serve them, their entrances, what is closed there now, and the other
    stations in the same building (a hub: Wimbledon's District line, tram and rail stations)."""
    nodes: list[Node] = []
    rels: list[Rel] = []
    lines: set[str] = set()
    hubs: dict[str, list[str]] = {}
    for r in rows:
        facilities = (r.get("facilities") or {}).get("Facility", {})
        nodes.append(
            Node(
                RAIL_STATION,
                r["id"],
                {
                    "name": r["name"],
                    "zone": r.get("zone"),
                    "modes": list(r.get("modes") or []),
                    "lines": list(r.get("lines") or []),
                    "step_free": r.get("step_free"),
                    "lifts": facilities.get("Lifts"),
                    "toilets": facilities.get("Toilets"),
                    "entrances": r.get("entrances"),
                    "platforms": r.get("platforms"),
                    "lat": r.get("lat"),
                    "lon": r.get("lon"),
                },
            )
        )
        for ln in r.get("lines") or []:
            lines.add(ln)
            rels.append(Rel(SERVES, (LINE, ln), (RAIL_STATION, r["id"])))
        if r.get("hub"):
            hubs.setdefault(r["hub"], []).append(r["id"])
    nodes += [Node(LINE, ln, {"name": ln}) for ln in sorted(lines)]
    for ids in hubs.values():
        ids = sorted(ids)
        rels += [
            Rel(INTERCHANGE, (RAIL_STATION, a), (RAIL_STATION, b))
            for i, a in enumerate(ids)
            for b in ids[i + 1 :]
        ]
    for p in part_rows:
        if p.get("kind") == "entrance":
            nodes.append(
                Node(
                    ENTRANCE, p["id"], {"name": p["name"], "lat": p.get("lat"), "lon": p.get("lon")}
                )
            )
            rels.append(Rel(HAS, (RAIL_STATION, p["station_id"]), (ENTRANCE, p["id"])))
    for c in closure_rows:
        nodes.append(Node(CLOSURE, c["id"], {"name": (c.get("name") or "") + f" ({c['kind']})", "kind": c["kind"],
                                             "description": c["description"]}))  # fmt: skip
        rels.append(Rel(AT, (CLOSURE, c["id"]), (RAIL_STATION, c["station_id"])))
    return nodes, rels


def power(
    cut_rows: Iterable[dict[str, Any]],
    work_rows: Iterable[dict[str, Any]],
    work_corridors: Iterable[tuple[str, str]],
    supply_rows: Iterable[dict[str, Any]],
) -> tuple[list[Node], list[Rel]]:
    """Power cuts and street works (UK Power Networks), the corridors works lie on, and for each place the chain of
    substations feeding it: grid supply point FEEDS primary FEEDS local (secondary) substation FEEDS the place."""
    nodes = [Node(POWER_CUT, r["id"], {"name": ("Planned power cut" if r.get("planned") else "Power cut") + (
        f" ({r['customers']} homes)" if r.get("customers") else ""), "planned": r.get("planned"), "status": r.get("status"),
        "customers": r.get("customers"), "restore_by": r.get("restore_at")}) for r in cut_rows]  # fmt: skip
    nodes += [Node(STREET_WORK, r["id"], {"name": "Electricity works" + (f", {r['street']}" if r.get("street") else ""),
                                          "stage": r.get("stage"), "traffic": r.get("traffic"), "starts": r.get("starts_at"),
                                          "ends": r.get("ends_at")}) for r in work_rows]  # fmt: skip
    rels = [Rel(AFFECTS, (STREET_WORK, w), (CORRIDOR, c)) for w, c in work_corridors]
    chains: dict[str, dict[str, dict[str, Any]]] = {}
    for r in supply_rows:
        chains.setdefault(r["place_id"], {})[r["kind"]] = r
    seen: set[str] = set()
    for place, chain in chains.items():
        below: tuple[str, str] = (PLACE, place)
        for kind in ("secondary", "primary", "gsp"):  # from the place upwards
            a = chain.get(kind)
            if not a:
                continue
            sid = f"{kind}:{a['code']}"
            if sid not in seen:
                seen.add(sid)
                nodes.append(
                    Node(SUBSTATION, sid, {"name": a.get("name") or a["code"], "level": kind})
                )
            rels.append(Rel(FEEDS, (SUBSTATION, sid), below))
            below = (SUBSTATION, sid)
    return nodes, rels


def charge_sites(
    rows: Iterable[dict[str, Any]], along: Iterable[tuple[str, str, float]]
) -> tuple[list[Node], list[Rel]]:
    """EV charging sites with how many chargers work and are free, and ALONG the corridors they are by."""
    nodes = [Node(CHARGE_SITE, r["id"], {"name": r["name"], "network": r.get("network"), "postcode": r.get("postcode"),
                                         "chargers": r.get("total"), "working": r.get("working"), "free": r.get("free"),
                                         "max_kw": r.get("max_kw"), "lat": r.get("lat"), "lon": r.get("lon")})
             for r in rows]  # fmt: skip
    return nodes, [
        Rel(ALONG, (CHARGE_SITE, s), (CORRIDOR, c), {"km": round(float(km), 3)})
        for s, c, km in along
    ]


def drives(vehicle_nodes: Sequence[Node], trip_nodes: Sequence[Node]) -> list[Rel]:
    """Every vehicle can make every trip. Stated once so a traversal can cost a trip per vehicle."""
    return [Rel(DRIVES, v.key(), t.key()) for v in vehicle_nodes for t in trip_nodes]


def build(
    *,
    place_rows: Sequence[dict[str, Any]],
    trip_rows: Sequence[dict[str, Any]],
    corridor_rows: Sequence[dict[str, Any]],
    event_rows: Sequence[dict[str, Any]],
    event_corridors: Sequence[tuple[str, str]],
    station_rows: Sequence[dict[str, Any]],
    location_rows: Sequence[dict[str, Any]],
    vehicle_rows: Sequence[dict[str, Any]],
    tracker_rows: Sequence[dict[str, Any]],
    bus_stop_rows: Sequence[dict[str, Any]] = (),
    calls_at: Sequence[tuple[str, str]] = (),
    flood_rows: Sequence[dict[str, Any]] = (),
    flood_covers: Sequence[tuple[str, str]] = (),
    flood_crosses: Sequence[tuple[str, str]] = (),
    disruption_rows: Sequence[dict[str, Any]] = (),
    disruption_corridors: Sequence[tuple[str, str]] = (),
    local_event_rows: Sequence[dict[str, Any]] = (),
    venue_rows: Sequence[dict[str, Any]] = (),
    area_rows: Sequence[dict[str, Any]] = (),
    inside_pairs: Sequence[tuple[str, str, str]] = (),
    area_parents: Sequence[tuple[str, str]] = (),
    near_pairs: Sequence[tuple[str, str, str, float]] = (),
    along_pairs: Sequence[tuple[str, str, float]] = (),
    rail_station_rows: Sequence[dict[str, Any]] = (),
    rail_part_rows: Sequence[dict[str, Any]] = (),
    rail_closure_rows: Sequence[dict[str, Any]] = (),
    power_cut_rows: Sequence[dict[str, Any]] = (),
    street_work_rows: Sequence[dict[str, Any]] = (),
    work_corridors: Sequence[tuple[str, str]] = (),
    supply_rows: Sequence[dict[str, Any]] = (),
    charge_site_rows: Sequence[dict[str, Any]] = (),
    charge_along: Sequence[tuple[str, str, float]] = (),
) -> Graph:
    """The whole graph, from one read of Postgres. Pure, so the shape is testable on its own."""
    place_nodes = places(place_rows)
    trip_nodes, trip_rels = trips(trip_rows)
    corridor_nodes = corridors(corridor_rows)
    event_nodes, event_rels = road_events(event_rows, event_corridors)
    station_nodes = stations(station_rows)
    location_nodes = locations(location_rows)
    vehicle_nodes = vehicles(vehicle_rows)
    tracker_nodes = trackers(tracker_rows)
    stop_nodes, stop_rels = bus_stops(bus_stop_rows, calls_at)
    flood_nodes = floods(flood_rows)
    disruption_nodes, disruption_rels = disruptions(disruption_rows, disruption_corridors)
    venue_nodes = venues(venue_rows)
    event_here, event_at = local_events(local_event_rows, (v.id for v in venue_nodes))
    area_nodes, area_rels = areas(area_rows, inside_pairs, area_parents)
    rail_nodes, rail_rels = rail_stations(rail_station_rows, rail_part_rows, rail_closure_rows)
    power_nodes, power_rels = power(power_cut_rows, street_work_rows, work_corridors, supply_rows)
    charge_nodes, charge_rels = charge_sites(charge_site_rows, charge_along)

    nodes = [*place_nodes, *trip_nodes, *corridor_nodes, *event_nodes, *station_nodes,
             *location_nodes, *vehicle_nodes, *tracker_nodes, *stop_nodes, *flood_nodes,
             *disruption_nodes, *event_here, *venue_nodes, *area_nodes, *rail_nodes, *power_nodes, *charge_nodes]  # fmt: skip
    rels = [
        *trip_rels,
        *event_rels,
        *stop_rels,
        *disruption_rels,
        *area_rels,
        *rail_rels,
        *power_rels,
        *charge_rels,
        *event_at,
        *flood_reach(flood_covers, flood_crosses),
        *near_places(near_pairs),
        *along_corridors(along_pairs),
        *drives(vehicle_nodes, trip_nodes),
    ]
    known = {n.key() for n in nodes}
    rels = [r for r in rels if r.start in known and r.end in known]  # never point at nothing
    return Graph(nodes, rels)
