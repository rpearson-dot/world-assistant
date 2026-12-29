"""Rebuild the knowledge graph from Postgres.

Postgres is the source of truth; this reads it and replaces what Neo4j holds. It never writes back,
so the graph can be dropped and rebuilt without losing anything. Run it from the worker on a
schedule, or by hand:

    docker compose exec worker python -m app.modules.graph.build
"""

from __future__ import annotations

import asyncio
import inspect
import logging
import sys
import time
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.config import get_settings
from app.db import make_engine, rows_if_present
from app.modules.graph import model, store

log = logging.getLogger(__name__)

PLACES = "SELECT id, name, kind, postcode, lat, lon, origin FROM place"
# The kinds of rows the graph is built from: the keyword arguments of model.build.
KINDS = frozenset(inspect.signature(model.build).parameters)


async def read(
    engine: AsyncEngine, near_km: float, along_km: float, area_kinds: list[str] | None = None
) -> dict[str, Any]:
    """One read of everything the graph is made from: your places, then the rows other modules give at "graph.rows"
    (World Assistant's home map: app/modules/homemap). The graph itself names no other module's table."""
    from app.modules import registry

    out: dict[str, Any] = {}
    async with engine.connect() as conn:
        out["place_rows"] = [dict(r._mapping) for r in await rows_if_present(conn, PLACES)]
    ctx = {"near_km": near_km, "along_km": along_km, "area_kinds": area_kinds or ["region", "county", "district"]}
    for module_id, fn in registry.provided_on("graph.rows"):
        try:
            got = await fn(engine, ctx)
        except Exception:
            log.warning("graph: %s could not give its rows", module_id, exc_info=True)
            continue
        for kind, rows in (got or {}).items():
            if kind in KINDS and kind != "place_rows":
                out.setdefault(kind, []).extend(rows)
    out.setdefault("place_rows", [])
    for kind in ("trip_rows", "corridor_rows", "event_rows", "event_corridors", "station_rows", "location_rows",
                 "vehicle_rows", "tracker_rows"):  # fmt: skip
        out.setdefault(kind, [])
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


# The tables the graph is read from: places here, and those the modules giving rows name ("graph.tables"). Other
# modules' contributions (graph.contribute) are picked up by the full rebuild at least every FULL_EVERY_S.
def source_tables() -> list[str]:
    from app.modules import registry

    out = {"place"}
    for module_id, fn in registry.provided_on("graph.tables"):
        try:
            out.update(fn())
        except Exception:
            log.warning("graph: %s could not name its tables", module_id, exc_info=True)
    return sorted(out)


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
                {"t": source_tables()},
            )
        ).scalar()
    return int(n or 0)


async def graph_build(ctx: dict[str, Any]) -> dict[str, Any]:
    """arq job. Rebuilds only when a source table has been written since the last build, or FULL_EVERY_S has passed:
    it used to read about twenty spatial joins and rewrite the whole graph every half hour regardless."""
    if not get_settings().graph_enabled:
        return {"ok": False, "message": "the knowledge graph is switched off"}
    try:
        from app.modules import gate

        # What is switched on counts as well: a module switched off takes its things out of the graph
        written = (await sources_written(ctx["engine"]), frozenset(await gate.enabled(ctx["engine"])))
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
