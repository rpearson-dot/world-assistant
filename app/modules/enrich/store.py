"""The SQL for the enrich module: what it keeps, in one place. Everything takes an open connection."""

from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.modules.enrich.match import compact_pc

log = logging.getLogger("wa.enrich")


# --- answers from outside sources, kept so the same question is not asked twice ---------------------------------------
async def cache_get(conn: Any, key: str, ttl_s: float) -> Any | None:
    row = (await conn.execute(text("SELECT body FROM enrich_cache WHERE key = :k AND fetched_at > now() - make_interval(secs => :t)"),
                              {"k": key, "t": ttl_s})).first()  # fmt: skip
    if not row:
        return None
    return json.loads(row[0]) if isinstance(row[0], str) else row[0]


async def cache_put(conn: Any, key: str, body: Any) -> None:
    await conn.execute(text("INSERT INTO enrich_cache (key, body) VALUES (:k, CAST(:b AS jsonb)) "
                            "ON CONFLICT (key) DO UPDATE SET body = EXCLUDED.body, fetched_at = now()"),
                       {"k": key, "b": json.dumps(body, default=str)})  # fmt: skip


async def cache_sweep(conn: Any, days: int = 30) -> None:
    await conn.execute(text("DELETE FROM enrich_cache WHERE fetched_at < now() - make_interval(days => :d)"), {"d": days})


# --- positions ------------------------------------------------------------------------------------------------------
async def point_of(conn: Any, postcode: Any) -> tuple[float, float] | None:
    """Where a postcode is, from the local table; None when it is not there or the table is not built."""
    pc = compact_pc(postcode)
    if not pc:
        return None
    try:
        async with conn.begin_nested():
            row = (await conn.execute(text("SELECT lat, lon FROM postcode WHERE pc = :pc"), {"pc": pc})).first()
    except DBAPIError:
        return None
    return (float(row[0]), float(row[1])) if row else None


# --- organisations -------------------------------------------------------------------------------------------------
async def upsert_org(conn: Any, org: dict[str, Any]) -> None:
    pos = await point_of(conn, org.get("postcode"))
    await conn.execute(
        text("""INSERT INTO enrich_org (id, source, ref, name, kind, status, address, postcode, lat, lon, facts)
                VALUES (:id, :source, :ref, :name, :kind, :status, :address, :postcode, :lat, :lon, CAST(:facts AS jsonb))
                ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, kind = EXCLUDED.kind, status = EXCLUDED.status,
                  address = EXCLUDED.address, postcode = EXCLUDED.postcode, lat = EXCLUDED.lat, lon = EXCLUDED.lon,
                  facts = EXCLUDED.facts, fetched_at = now()"""),
        {"id": org["id"], "source": org["source"], "ref": org["ref"], "name": org["name"], "kind": org.get("kind"),
         "status": org.get("status"), "address": org.get("address"), "postcode": org.get("postcode"),
         "lat": pos[0] if pos else None, "lon": pos[1] if pos else None,
         "facts": json.dumps(org.get("facts") or {}, default=str)})  # fmt: skip


async def org(conn: Any, org_id: str) -> dict[str, Any] | None:
    r = (await conn.execute(text("SELECT id, source, ref, name, kind, status, address, postcode, lat, lon, facts, fetched_at "
                                 "FROM enrich_org WHERE id = :i"), {"i": org_id})).first()  # fmt: skip
    return dict(r._mapping) if r else None


async def link(conn: Any, org_id: str, subject_kind: str, subject_id: str, relation: str, confidence: str) -> None:
    await conn.execute(text("""INSERT INTO enrich_link (org_id, subject_kind, subject_id, relation, confidence)
                               VALUES (:o, :k, :s, :r, :c)
                               ON CONFLICT (org_id, subject_kind, subject_id, relation)
                               DO UPDATE SET confidence = EXCLUDED.confidence, seen_at = now()"""),
                       {"o": org_id, "k": subject_kind, "s": subject_id, "r": relation, "c": confidence})  # fmt: skip


async def stale_orgs(conn: Any, older_than_h: float, limit: int) -> list[dict[str, Any]]:
    """Companies not read for a while, oldest first (the daily refresh works down this list)."""
    rows = await conn.execute(text("SELECT id, ref, status FROM enrich_org WHERE source = 'companieshouse' "
                                   "AND fetched_at < now() - make_interval(hours => :h) ORDER BY fetched_at LIMIT :n"),
                              {"h": older_than_h, "n": limit})  # fmt: skip
    return [dict(r._mapping) for r in rows]


# --- changes -------------------------------------------------------------------------------------------------------
async def save_changes(conn: Any, changes: list[dict[str, Any]]) -> int:
    """Keep each change once (its id is made from what it says). Returns how many were new."""
    new = 0
    for c in changes:
        r = await conn.execute(
            text("""INSERT INTO enrich_change (id, org_id, kind, happened_on, summary, source, url, detail)
                    VALUES (:id, :org_id, :kind, CAST(:on AS date), :summary, :source, :url, CAST(:detail AS jsonb))
                    ON CONFLICT (id) DO NOTHING"""),
            {"id": c["id"], "org_id": c["org_id"], "kind": c["kind"], "on": c.get("happened_on"), "summary": c["summary"],
             "source": c["source"], "url": c.get("url"), "detail": json.dumps(c.get("detail") or {}, default=str)})  # fmt: skip
        new += r.rowcount or 0
    return new


async def changes_for(conn: Any, org_id: str, limit: int = 30) -> list[dict[str, Any]]:
    rows = await conn.execute(text("SELECT id, org_id, kind, happened_on, summary, source, url, detail FROM enrich_change "
                                   "WHERE org_id = :o ORDER BY happened_on DESC NULLS LAST LIMIT :n"), {"o": org_id, "n": limit})  # fmt: skip
    return [_change(r) for r in rows]


async def changes_near(conn: Any, lat: float, lon: float, km: float, days: int, limit: int, kinds: list[str] | None = None) -> list[dict[str, Any]]:
    """Recent changes in organisations whose register address is within km of a point, newest first."""
    rows = await conn.execute(
        text("""SELECT c.id, c.org_id, c.kind, c.happened_on, c.summary, c.source, c.url, c.detail, o.name AS org_name,
                       o.address AS org_address, ST_Distance(o.geog, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography) / 1000.0 AS km
                FROM enrich_change c JOIN enrich_org o ON o.id = c.org_id
                WHERE o.geog IS NOT NULL AND ST_DWithin(o.geog, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography, :m)
                  AND c.happened_on >= CURRENT_DATE - :d AND (CAST(:kinds AS text[]) IS NULL OR c.kind = ANY(CAST(:kinds AS text[])))
                ORDER BY c.happened_on DESC, c.kind LIMIT :n"""),
        {"lat": lat, "lon": lon, "m": km * 1000.0, "d": days, "n": limit, "kinds": kinds})  # fmt: skip
    return [{**_change(r), "org_name": r.org_name, "org_address": r.org_address, "km": round(float(r.km), 2)} for r in rows]


def _change(r: Any) -> dict[str, Any]:
    d = dict(r._mapping)
    return {"id": d["id"], "org_id": d["org_id"], "kind": d["kind"], "happened_on": d["happened_on"].isoformat() if d["happened_on"] else None,
            "summary": d["summary"], "source": d["source"], "url": d["url"],
            "detail": json.loads(d["detail"]) if isinstance(d["detail"], str) else d["detail"] or {}}  # fmt: skip


# --- land registry titles ------------------------------------------------------------------------------------------
async def replace_titles(conn: Any, dataset: str, rows: list[dict[str, Any]]) -> None:
    """Add a batch of titles (a title already held is replaced: the newest file wins)."""
    if not rows:
        return
    await conn.execute(
        text("""INSERT INTO enrich_title (title_no, dataset, tenure, address, postcode, pc, owners, company_no, price, added_on)
                VALUES (:title_no, :dataset, :tenure, :address, :postcode, :pc, CAST(:owners AS jsonb), :company_no, :price, CAST(:added_on AS date))
                ON CONFLICT (title_no) DO UPDATE SET dataset = EXCLUDED.dataset, tenure = EXCLUDED.tenure, address = EXCLUDED.address,
                  postcode = EXCLUDED.postcode, pc = EXCLUDED.pc, owners = EXCLUDED.owners, company_no = EXCLUDED.company_no,
                  price = EXCLUDED.price, added_on = EXCLUDED.added_on"""),
        [{**{k: r.get(k) for k in ("title_no", "dataset", "tenure", "address", "postcode", "pc", "company_no", "price", "added_on")},
          "owners": json.dumps(r.get("owners") or [])} for r in rows])  # fmt: skip


async def clear_titles(conn: Any, dataset: str) -> int:
    """Before a full file goes in: drop that dataset's titles, so one the file no longer lists (sold to a person, or the
    company dissolved) is gone. The import runs in one transaction, so a failed file changes nothing."""
    r = await conn.execute(text("DELETE FROM enrich_title WHERE dataset = :d"), {"d": dataset})
    return r.rowcount or 0


async def geocode_titles(conn: Any) -> int:
    """Give each title the position of its postcode (the local Code-Point table), for those that have none yet."""
    try:
        async with conn.begin_nested():
            r = await conn.execute(text("UPDATE enrich_title t SET lat = p.lat, lon = p.lon FROM postcode p "
                                        "WHERE t.pc = p.pc AND t.lat IS NULL"))
    except DBAPIError:
        log.warning("the postcode table is not available: titles are kept without positions")
        return 0
    return r.rowcount or 0


def _title(r: Any) -> dict[str, Any]:
    d = dict(r._mapping)
    d["owners"] = json.loads(d["owners"]) if isinstance(d["owners"], str) else d["owners"] or []
    d["added_on"] = d["added_on"].isoformat() if d.get("added_on") else None
    return d




async def titles_at(conn: Any, postcode: Any, limit: int = 20) -> list[dict[str, Any]]:
    pc = compact_pc(postcode)
    if not pc:
        return []
    rows = await conn.execute(text("SELECT title_no, dataset, tenure, address, postcode, owners, company_no, price, added_on FROM enrich_title WHERE pc = :pc ORDER BY address LIMIT :n"), {"pc": pc, "n": limit})
    return [_title(r) for r in rows]


async def titles_near(conn: Any, lat: float, lon: float, km: float, limit: int = 20) -> list[dict[str, Any]]:
    rows = await conn.execute(
        text("""SELECT title_no, dataset, tenure, address, postcode, owners, company_no, price, added_on, ST_Distance(geog, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography) / 1000.0 AS km
                 FROM enrich_title WHERE geog IS NOT NULL AND ST_DWithin(geog, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography, :m)
                 ORDER BY km LIMIT :n"""), {"lat": lat, "lon": lon, "m": km * 1000.0, "n": limit})  # fmt: skip
    return [_title(r) for r in rows]


async def title_count(conn: Any) -> int:
    """About how many titles are held, from Postgres's own estimate: counting the national file row by row took tens of
    seconds on every place profile, long enough for Here to give up on the whole part."""
    from app.modules.enrich import records  # (records imports nothing from here)

    return await records.size_of(conn, "enrich_title")


# --- price paid (what properties sold for) --------------------------------------------------------------------------
async def replace_sales(conn: Any, rows: list[dict[str, Any]]) -> None:
    """Add a batch of sales (one already held is replaced: a changed record wins)."""
    if not rows:
        return
    await conn.execute(
        text("""INSERT INTO enrich_sale (tx_id, price, sold_on, postcode, pc, ptype, new_build, tenure, address)
                VALUES (:tx_id, :price, CAST(:sold_on AS date), :postcode, :pc, :ptype, :new_build, :tenure, :address)
                ON CONFLICT (tx_id) DO UPDATE SET price = EXCLUDED.price, sold_on = EXCLUDED.sold_on, postcode = EXCLUDED.postcode,
                  pc = EXCLUDED.pc, ptype = EXCLUDED.ptype, new_build = EXCLUDED.new_build, tenure = EXCLUDED.tenure,
                  address = EXCLUDED.address, lat = NULL, lon = NULL"""),
        [{k: r.get(k) for k in ("tx_id", "price", "sold_on", "postcode", "pc", "ptype", "new_build", "tenure", "address")} for r in rows])  # fmt: skip


async def delete_sales(conn: Any, ids: list[str]) -> int:
    """Sales the Land Registry has since deleted (record status D in a monthly update)."""
    if not ids:
        return 0
    r = await conn.execute(text("DELETE FROM enrich_sale WHERE tx_id = ANY(CAST(:ids AS text[]))"), {"ids": ids})
    return r.rowcount or 0


async def geocode_sales(conn: Any, pcs: list[str] | None = None) -> int:
    """Give each sale the position of its postcode (the local Code-Point table), for those that have none yet; with `pcs`,
    only the sales on those postcodes (a batch of a large file)."""
    try:
        async with conn.begin_nested():
            r = await conn.execute(text("UPDATE enrich_sale s SET lat = p.lat, lon = p.lon FROM postcode p WHERE s.pc = p.pc AND s.lat IS NULL "
                                        "AND (CAST(:pcs AS text[]) IS NULL OR s.pc = ANY(CAST(:pcs AS text[])))"), {"pcs": pcs})
    except DBAPIError:
        log.warning("the postcode table is not available: sales are kept without positions")
        return 0
    return r.rowcount or 0


def _sale(r: Any) -> dict[str, Any]:
    d = dict(r._mapping)
    d["sold_on"] = d["sold_on"].isoformat() if d.get("sold_on") else None
    return d


async def sales_near(conn: Any, lat: float, lon: float, km: float, since_days: int, limit: int = 12) -> list[dict[str, Any]]:
    """The newest sales within km of a point (at a postcode's position: sales on one postcode share it)."""
    rows = await conn.execute(
        text("""SELECT tx_id, price, sold_on, postcode, ptype, new_build, tenure, address,
                       ST_Distance(geog, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography) / 1000.0 AS km
                FROM enrich_sale
                WHERE geog IS NOT NULL AND ST_DWithin(geog, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography, :m)
                  AND sold_on >= CURRENT_DATE - :d
                ORDER BY sold_on DESC, price DESC LIMIT :n"""),
        {"lat": lat, "lon": lon, "m": km * 1000.0, "d": since_days, "n": limit})  # fmt: skip
    return [_sale(r) for r in rows]


async def sales_summary(conn: Any, lat: float, lon: float, km: float, since_days: int) -> dict[str, Any]:
    """How many sales and their median, lowest and highest price in the same area and period."""
    r = (await conn.execute(
        text("""SELECT count(*) AS n, percentile_cont(0.5) WITHIN GROUP (ORDER BY price) AS median, min(price) AS low, max(price) AS high
                FROM enrich_sale
                WHERE geog IS NOT NULL AND ST_DWithin(geog, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography, :m)
                  AND sold_on >= CURRENT_DATE - :d"""),
        {"lat": lat, "lon": lon, "m": km * 1000.0, "d": since_days})).first()  # fmt: skip
    if not r or not r.n:
        return {"n": 0}
    return {"n": int(r.n), "median": round(float(r.median)), "low": int(r.low), "high": int(r.high)}


async def sale_count(conn: Any) -> int:
    from app.modules.enrich import records  # (records imports nothing from here)

    return await records.size_of(conn, "enrich_sale")


# --- press ---------------------------------------------------------------------------------------------------------
async def press_replace(conn: Any, subject: str, items: list[dict[str, Any]]) -> None:
    """What the sources say now replaces what was kept (an article withdrawn since is then gone here too)."""
    await conn.execute(text("DELETE FROM enrich_press WHERE subject = :s"), {"s": subject})
    for i in items:
        await conn.execute(text("INSERT INTO enrich_press (id, subject, source, title, outlet, url, published, kind) "
                                "VALUES (:id, :subject, :source, :title, :outlet, :url, CAST(:published AS date), :kind) ON CONFLICT (id) DO NOTHING"),
                           {k: i.get(k) for k in ("id", "subject", "source", "title", "outlet", "url", "published", "kind")})  # fmt: skip


async def press_for(conn: Any, subject: str, limit: int = 10) -> list[dict[str, Any]]:
    rows = await conn.execute(text("SELECT id, subject, source, title, outlet, url, published, kind, fetched_at FROM enrich_press "
                                   "WHERE subject = :s ORDER BY (kind = 'review') DESC, published DESC NULLS LAST LIMIT :n"), {"s": subject, "n": limit})  # fmt: skip
    out = []
    for r in rows:
        d = dict(r._mapping)
        d["published"] = d["published"].isoformat() if d.get("published") else None
        d["fetched_at"] = d["fetched_at"].isoformat() if d.get("fetched_at") else None
        out.append(d)
    return out
