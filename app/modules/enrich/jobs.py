"""The worker job: read the companies World Assistant has met again, and look into new ones near your places.

Each morning it (1) reads the companies not read for 20 hours, oldest first, up to enrich_refresh_limit, saving what has
changed since; then (2) looks into a few new ones near your saved places, up to enrich_seed_limit: the companies that own
land there (Land Registry), the event venues, and the food businesses. Each look-up costs about six Companies House
calls, and Companies House allows 600 in five minutes, so the shared limiter paces it and it never rushes.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.config import get_settings
from app.modules.enrich import profile as P
from app.modules.enrich import store as S

log = logging.getLogger("wa.enrich")


async def _places(engine: Any) -> list[dict[str, Any]]:
    async with engine.connect() as conn:
        return [dict(r._mapping) for r in await conn.execute(text("SELECT id, name, lat, lon FROM place WHERE lat IS NOT NULL ORDER BY name LIMIT 8"))]


async def _unmet_companies(engine: Any, places: list[dict[str, Any]], limit: int) -> list[str]:
    """Company numbers that own land near your places and have not been read."""
    out: list[str] = []
    async with engine.connect() as conn:
        for p in places:
            for t in await S.titles_near(conn, float(p["lat"]), float(p["lon"]), 0.5, 40):
                n = t.get("company_no")
                if n and n not in out and not await S.org(conn, f"ch:{n}"):
                    out.append(n)
                if len(out) >= limit:
                    return out
    return out


async def _unlinked_venues(engine: Any, limit: int) -> list[dict[str, Any]]:
    """Event venues near your places that no organisation has been linked to yet (the events module's table, read only)."""
    try:
        async with engine.connect() as conn:
            rows = await conn.execute(
                text("""SELECT DISTINCT v.id, v.name, v.town, v.postcode, v.lat, v.lon FROM event_venue v
                        JOIN place p ON ST_DWithin(v.geog, p.geog, :m)
                        WHERE NOT EXISTS (SELECT 1 FROM enrich_link l WHERE l.subject_kind = 'venue' AND l.subject_id = v.id)
                          AND NOT EXISTS (SELECT 1 FROM enrich_cache c WHERE c.key = 'venue-tried:' || v.id
                                          AND c.fetched_at > now() - interval '30 days')
                        ORDER BY v.name LIMIT :n"""), {"m": get_settings().graph_near_km * 1000.0, "n": limit})  # fmt: skip
            return [dict(r._mapping) for r in rows]
    except DBAPIError:
        return []


async def refresh(engine: Any, clients: P.Clients, *, limit: int, seed: int) -> dict[str, Any]:
    """Returns {read, new_changes, signals, seeded, problems}."""
    if clients.ch is None:
        return {"not_set_up": True, "message": "Companies House is not set up: add companies_house_api_key"}
    problems: list[str] = []
    read = seeded = 0
    async with engine.connect() as conn:
        before = int((await conn.execute(text("SELECT count(*) FROM enrich_change"))).scalar() or 0)
        stale = await S.stale_orgs(conn, 20, limit)
    for o in stale:
        try:
            await P.company_card(engine, clients, o["ref"], force=True)
            read += 1
        except Exception as exc:  # noqa: BLE001 - one company failing must not stop the rest
            log.warning("enrich: a company could not be read again: %s", exc)
            problems.append(f"{o['ref']}: {exc}")
            if "refused" in str(exc) or "too many" in str(exc):
                break  # the key or the limit: more calls will not help
    places = await _places(engine)
    budget = seed
    for n in await _unmet_companies(engine, places, budget):
        try:
            await P.company_card(engine, clients, n)
            seeded += 1
            budget -= 1
        except Exception as exc:  # noqa: BLE001
            log.warning("enrich: a company could not be read: %s", exc)
            problems.append(f"{n}: {exc}")
    for v in await _unlinked_venues(engine, max(budget, 0)):
        try:
            await P.business_lookup(engine, clients, v["name"], v.get("postcode"), v.get("lat"), v.get("lon"), v.get("town"), ("venue", v["id"]))
            async with engine.begin() as conn:  # a venue with no match is marked, so it is not asked again every day
                await S.cache_put(conn, f"venue-tried:{v['id']}", {"ok": True})
            seeded += 1
            budget -= 1
        except Exception as exc:  # noqa: BLE001
            log.warning("enrich: a venue lookup failed: %s", exc)
            problems.append(f"{v['name']}: {exc}")
    for p in places[:3]:
        if budget <= 0:
            break
        for b in await P.nearby_businesses(float(p["lat"]), float(p["lon"]), 0.3, 10):
            if budget <= 0:
                break
            async with engine.connect() as conn:
                met = await conn.execute(text("SELECT 1 FROM enrich_link WHERE subject_kind = 'business' AND subject_id = :i"), {"i": str(b.get("id"))})
                tried = await S.cache_get(conn, f"business-tried:{b.get('id')}", 30 * 86400)
                if met.first() or tried:
                    continue
            try:
                await P.business_lookup(engine, clients, b.get("name") or "", b.get("postcode"), b.get("lat"), b.get("lon"), None,
                                        ("business", str(b.get("id"))), with_press=False)  # fmt: skip
                async with engine.begin() as conn:
                    await S.cache_put(conn, f"business-tried:{b.get('id')}", {"ok": True})
                seeded += 1
                budget -= 1
            except Exception as exc:  # noqa: BLE001
                log.warning("enrich: a business lookup failed: %s", exc)
                problems.append(f"{b.get('name')}: {exc}")
    async with engine.connect() as conn:
        after = int((await conn.execute(text("SELECT count(*) FROM enrich_change"))).scalar() or 0)
        signals = int((await conn.execute(text("SELECT count(*) FROM enrich_change WHERE kind = 'ownership_signal' AND seen_at > now() - interval '1 day'"))).scalar() or 0)
    async with engine.begin() as conn:
        await S.cache_sweep(conn)
    return {"read": read, "seeded": seeded, "new_changes": after - before, "new_signals": signals, "problems": problems[:10]}


async def enrich_refresh(ctx: dict[str, Any]) -> Any:
    """arq job."""
    from app.jobs import tracked
    from app.modules.enrich.enrich import open_clients

    async def run() -> Any:
        s = get_settings()
        async with open_clients(ctx.get("redis"), s) as clients:
            return await refresh(ctx["engine"], clients, limit=s.enrich_refresh_limit, seed=s.enrich_seed_limit)

    return await tracked(ctx["engine"], "enrich_refresh", run)


async def land_registry_sync(ctx: dict[str, Any]) -> Any:
    """arq job: fetch a new month of the company-ownership files, if the Land Registry service has one."""
    from app.jobs import tracked
    from app.modules.enrich import landsync
    from app.modules.enrich.sources.landregistry.client import LandRegistry

    async def run() -> Any:
        key = get_settings().land_registry_api_key
        if not key:
            return {"not_set_up": True, "message": "land_registry_api_key is not set"}
        async with LandRegistry(key) as lr:
            return await landsync.sync(ctx["engine"], lr)

    return await tracked(ctx["engine"], "land_registry_sync", run)


async def price_paid_sync(ctx: dict[str, Any]) -> Any:
    """arq job: fetch the Price Paid yearly files that are missing or old (no key needed)."""
    from app.jobs import tracked
    from app.modules.enrich import salesync

    async def run() -> Any:
        return await salesync.sync(ctx["engine"])

    return await tracked(ctx["engine"], "price_paid_sync", run)
