"""What the enrich module adds to the knowledge graph: the organisations behind your places and venues, who owns land
there, and what has changed. The graph module asks for it at the extension point "graph.contribute" and merges it in; this
module never imports the graph, and the graph never imports this.

Organisation   a company or charity (id "ch:01234567"): name, status, kind
OrgChange      a recorded change in one (a new controller, a possible change of ownership, a failure): kind, date, summary
Organisation -[OWNS]-> Place | Venue       it holds a title at that postcode (Land Registry)
Organisation -[OPERATES]-> Place | Venue   a name-and-postcode match to it, with how sure (exact, likely, possible)
Organisation -[NEAR]-> Place               its registered office is within the graph's near distance of the place
OrgChange -[AFFECTS]-> Organisation

Only organisations that touch something in the graph are included, so the graph does not fill with the whole register.
Everything is derived from what enrich keeps in Postgres, so the graph can still be dropped and rebuilt at any time.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from app.confidence import from_match
from sqlalchemy.exc import DBAPIError

ORG, CHANGE = "Organisation", "OrgChange"
GRAPH_KINDS = ("control_began", "control_ceased", "ownership_signal", "status", "insolvency", "gazette", "officer_resigned", "officer_appointed")

OWNS_SQL = """
SELECT DISTINCT 'ch:' || t.company_no AS org, 'Place' AS label, p.id AS thing, t.tenure, t.added_on
FROM enrich_title t JOIN place p ON t.pc = replace(upper(p.postcode), ' ', '') WHERE t.company_no IS NOT NULL
UNION
SELECT DISTINCT 'ch:' || t.company_no, 'Venue', v.id, t.tenure, t.added_on
FROM enrich_title t JOIN event_venue v ON t.pc = replace(upper(v.postcode), ' ', '') WHERE t.company_no IS NOT NULL
"""
OPERATES_SQL = """
SELECT l.org_id AS org, CASE l.subject_kind WHEN 'venue' THEN 'Venue' ELSE 'Place' END AS label, l.subject_id AS thing, l.confidence
FROM enrich_link l WHERE l.subject_kind IN ('venue', 'place') AND l.relation = 'operates'
"""
NEAR_SQL = """
SELECT o.id AS org, p.id AS place, ST_Distance(o.geog, p.geog) / 1000.0 AS km
FROM enrich_org o JOIN place p ON ST_DWithin(o.geog, p.geog, :m)
WHERE o.geog IS NOT NULL AND (EXISTS (SELECT 1 FROM enrich_link l WHERE l.org_id = o.id) OR EXISTS (SELECT 1 FROM enrich_change c WHERE c.org_id = o.id))
"""
ORGS_SQL = "SELECT id, name, kind, status, source, postcode, facts FROM enrich_org WHERE id = ANY(:ids)"
CHANGES_SQL = ("SELECT id, org_id, kind, happened_on, summary FROM enrich_change WHERE org_id = ANY(:ids) AND kind = ANY(:kinds) "
               "AND happened_on >= CURRENT_DATE - 180")  # fmt: skip


def shape(owns: list[Any], operates: list[Any], near: list[Any], orgs: list[Any], changes: list[Any]) -> dict[str, Any]:
    """Rows to nodes and relationships. Pure, so the shape is tested without a database."""
    nodes: list[dict[str, Any]] = []
    rels: list[dict[str, Any]] = []
    have: set[str] = set()
    for o in orgs:
        have.add(o["id"])
        facts = o["facts"] if isinstance(o["facts"], dict) else {}
        card = facts.get("card") or {}
        nodes.append({"label": ORG, "id": o["id"], "props": {"name": o["name"], "kind": o["kind"], "status": o["status"], "source": o["source"],
                                                                "postcode": o["postcode"], "troubled": bool(card.get("troubled"))}})  # fmt: skip
    for r in owns:
        if r["org"] in have:
            rels.append({"type": "OWNS", "start": (ORG, r["org"]), "end": (r["label"], r["thing"]),
                         "props": {"tenure": r["tenure"], "since": r["added_on"].isoformat() if r["added_on"] else None, "level": "medium"}})  # fmt: skip
    for r in operates:
        if r["org"] in have:
            rels.append({"type": "OPERATES", "start": (ORG, r["org"]), "end": (r["label"], r["thing"]), "props": {"confidence": r["confidence"], "level": from_match(r["confidence"])["level"]}})
    for r in near:
        if r["org"] in have:
            rels.append({"type": "NEAR", "start": (ORG, r["org"]), "end": ("Place", r["place"]), "props": {"km": round(float(r["km"]), 2)}})
    for c in changes:
        if c["org_id"] in have:
            nodes.append({"label": CHANGE, "id": c["id"], "props": {"kind": c["kind"], "on": c["happened_on"].isoformat() if c["happened_on"] else None,
                                                                    "summary": c["summary"], "level": "medium" if c["kind"] == "ownership_signal" else "high"}})  # fmt: skip
            rels.append({"type": "AFFECTS", "start": (CHANGE, c["id"]), "end": (ORG, c["org_id"]), "props": {}})
    return {"nodes": nodes, "rels": rels}


async def contribute(engine: Any, ctx: dict[str, Any]) -> dict[str, Any]:
    """async (engine, ctx) -> {"nodes": [...], "rels": [...]}; ctx has near_m (the graph's near distance in metres)."""
    near_m = float(ctx.get("near_m") or 3000.0)
    try:
        async with engine.connect() as conn:
            owns = [r._mapping for r in await conn.execute(text(OWNS_SQL))]
            operates = [r._mapping for r in await conn.execute(text(OPERATES_SQL))]
            near = [r._mapping for r in await conn.execute(text(NEAR_SQL), {"m": near_m})]
            ids = sorted({r["org"] for r in (*owns, *operates, *near)})
            orgs = [r._mapping for r in await conn.execute(text(ORGS_SQL), {"ids": ids})] if ids else []
            changes = ([r._mapping for r in await conn.execute(text(CHANGES_SQL), {"ids": ids, "kinds": list(GRAPH_KINDS)})] if ids else [])
    except DBAPIError:  # the event_venue table or the module's own tables are not there: contribute nothing
        return {"nodes": [], "rels": []}
    return shape([dict(r) for r in owns], [dict(r) for r in operates], [dict(r) for r in near], [dict(r) for r in orgs], [dict(r) for r in changes])
