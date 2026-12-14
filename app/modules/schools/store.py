"""The SQL for the schools module: the register from GIAS, and a small cache of what Explore Education Statistics said."""

from __future__ import annotations

import json
import math
import re
from typing import Any

from sqlalchemy import text

FIELDS = ("id, nation, ref, urn, name, kind, type_group, status, phase, low_age, high_age, gender, religion, admissions, sixth_form, nursery, language, "
          "capacity, pupils, fsm_pct, trust, trust_code, la, address, town, postcode, website, phone, ofsted, ofsted_date, "
          "ukprn, opened, closed, urban_rural, constituency, ward, lat, lon, funding_kind, funding_year, "
          "CAST(funding_amount AS float) AS funding_amount, funding_pupils")  # fmt: skip
OPEN = "status IS NULL OR status NOT ILIKE 'closed%'"


def _km(lat: float, lon: float, a: float, b: float) -> float:
    return math.hypot((a - lat) * 111.32, (b - lon) * 111.32 * math.cos(math.radians(lat)))


async def near(conn: Any, lat: float, lon: float, km: float = 1.5, limit: int = 12, phase: str | None = None) -> list[dict[str, Any]]:
    """Open schools within km of a point, nearest first (a box, then the distance)."""
    dlat = km / 111.32
    dlon = km / (111.32 * max(0.1, math.cos(math.radians(lat))))
    rows = (await conn.execute(text(
        f"SELECT {FIELDS} FROM school WHERE lat BETWEEN :a AND :b AND lon BETWEEN :c AND :d AND ({OPEN}) "  # nosec B608 - fixed column names; values are bound
        "AND (CAST(:phase AS text) IS NULL OR phase ILIKE :phase || '%')"),
        {"a": lat - dlat, "b": lat + dlat, "c": lon - dlon, "d": lon + dlon, "phase": phase})).mappings().all()  # fmt: skip
    out = []
    for r in rows:
        d = _km(lat, lon, r["lat"], r["lon"])
        if d <= km:
            out.append({**dict(r), "km": round(d, 2)})
    out.sort(key=lambda x: x["km"])
    return out[:limit]


async def one(conn: Any, key: str) -> dict[str, Any] | None:
    """By id (a URN in England, nation-ref elsewhere such as sco-5244439)."""
    r = (await conn.execute(text(f"SELECT {FIELDS} FROM school WHERE id = :k"), {"k": str(key).strip().lower()})).mappings().first()  # nosec B608 - fixed column names; values are bound
    return dict(r) if r else None


async def search(conn: Any, q: str, limit: int = 10) -> list[dict[str, Any]]:
    """By name (all its words, any order), postcode or URN; open schools first."""
    q = " ".join(q.split())[:80]
    if q.isdigit() or re.fullmatch(r"(wal|sco|ni)-\d+", q.lower()):
        rows = (await conn.execute(text(f"SELECT {FIELDS} FROM school WHERE id = :k OR ref = :k"), {"k": q.lower()})).mappings().all()  # nosec B608 - fixed column names; values are bound
        return [dict(r) for r in rows]
    words = [w for w in q.lower().split() if w not in ("school", "the", "of")] or [q.lower()]
    cond = " AND ".join(f"(lower(name) LIKE :w{i} OR lower(coalesce(town,'')) LIKE :w{i} OR replace(lower(coalesce(postcode,'')),' ','') LIKE :p{i})"
                        for i in range(len(words)))  # fmt: skip
    params: dict[str, Any] = {"n": limit}
    for i, w in enumerate(words):
        params[f"w{i}"] = f"%{w}%"
        params[f"p{i}"] = w.replace(" ", "") + "%"
    rows = (await conn.execute(text(
        f"SELECT {FIELDS} FROM school WHERE {cond} ORDER BY ({OPEN}) DESC, length(name), name LIMIT :n"), params)).mappings().all()  # fmt: skip  # nosec B608 - fixed column names; values are bound
    return [dict(r) for r in rows]


async def count(conn: Any) -> int:
    return int((await conn.execute(text("SELECT count(*) FROM school"))).scalar() or 0)


async def cache_get(conn: Any, key: str, ttl_s: float) -> Any:
    r = (await conn.execute(text(
        "SELECT body FROM school_cache WHERE key = :k AND fetched_at > now() - make_interval(secs => :t)"),
        {"k": key, "t": ttl_s})).scalar()  # fmt: skip
    return r


async def cache_put(conn: Any, key: str, body: Any) -> None:
    await conn.execute(text(
        "INSERT INTO school_cache (key, fetched_at, body) VALUES (:k, now(), CAST(:b AS jsonb)) "
        "ON CONFLICT (key) DO UPDATE SET fetched_at = now(), body = EXCLUDED.body"), {"k": key, "b": json.dumps(body, default=str)})  # fmt: skip


async def cache_row(conn: Any, key: str) -> tuple[Any, Any]:
    """(fetched_at, body) for a key, or (None, None)."""
    r = (await conn.execute(text("SELECT fetched_at, body FROM school_cache WHERE key = :k"), {"k": key})).first()
    return (r[0], r[1]) if r else (None, None)


async def stale_keys(conn: Any, prefix: str, before: Any, limit: int) -> list[str]:
    rows = (await conn.execute(text(
        "SELECT key FROM school_cache WHERE key LIKE :p AND fetched_at < :b ORDER BY fetched_at LIMIT :n"),
        {"p": prefix + "%", "b": before, "n": limit})).scalars().all()  # fmt: skip
    return list(rows)
