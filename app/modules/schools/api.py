"""Schools: every school and college in England from Get Information about Schools (GIAS), with its results and pupils
from Explore Education Statistics (EES).

    GET /v1/schools/near?lat=&lon=&km=&phase=   open schools around a point, nearest first (a Here part)
    GET /v1/schools/search?q=                   by name, town, postcode or URN
    GET /v1/schools/{urn}                       one school: the register entry, its latest results and pupils, and links

The register is fetched weekly (schools_sync, a daily job that acts only when a week has passed). Results are asked of
EES when a school is first looked at and kept for 30 days: they are published once a year.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.auth import require_token
from app.jobs import tracked
from app.modules.schools import ees as E
from app.modules.schools import gias as G
from app.modules.schools import store as S

log = logging.getLogger("wa.schools")
router = APIRouter(prefix="/v1/schools", tags=["schools"], dependencies=[Depends(require_token)])
META_TTL_S = 7 * 86400
RESULTS_TTL_S = 30 * 86400
NEAR_KM = 1.5


def gias_url(urn: int) -> str:
    return f"https://get-information-schools.service.gov.uk/Establishments/Establishment/Details/{quote(str(urn))}"


def ages(s: dict[str, Any]) -> str | None:
    lo, hi = s.get("low_age"), s.get("high_age")
    return f"ages {lo}–{hi}" if lo is not None and hi is not None else None


def _when(d: Any) -> str | None:
    return d.strftime("%-d %b %Y") if isinstance(d, date) else (str(d)[:10] if d else None)


def describe(s: dict[str, Any]) -> str:
    """One line: phase, ages, who, type, size, faith, last inspection."""
    size = (f"{s['pupils']} pupils" + (f" of {s['capacity']} places" if s.get("capacity") else "")) if s.get("pupils") else None
    insp = _when(s.get("ofsted_date"))
    bits = [s.get("phase"), ages(s), (s.get("gender") or "").lower() or None, s.get("kind"),
            f"in {s['trust']}" if s.get("trust") else None, size,
            s.get("religion") if s.get("religion") and s["religion"].lower() not in ("none", "does not apply") else None,
            f"last Ofsted inspection {insp}" + (f" ({s['ofsted']})" if s.get("ofsted") else "") if insp else None,
            s.get("status") if s.get("status") and not s["status"].lower().startswith("open") else None]  # fmt: skip
    return ", ".join(b for b in bits if b)


def links(s: dict[str, Any]) -> list[dict[str, str]]:
    urn = s["urn"]
    out = [{"label": "Get Information about Schools", "url": gias_url(urn)},
           {"label": "Ofsted reports", "url": f"https://reports.ofsted.gov.uk/search?q={urn}"},
           {"label": "School performance (DfE)", "url": f"https://www.compare-school-performance.service.gov.uk/school/{urn}"}]  # fmt: skip
    if s.get("website"):
        out.insert(0, {"label": "The school's website", "url": s["website"]})
    return out


def _item(s: dict[str, Any]) -> dict[str, Any]:
    return {"label": s["name"], "text": (f"{s['km']} km. " if s.get("km") is not None else "") + describe(s),
            "url": s.get("website") or gias_url(s["urn"]), "more": f"/v1/schools/{s['urn']}"}  # fmt: skip


def near_sections(rows: list[dict[str, Any]], km: float) -> list[dict[str, Any]]:
    if not rows:
        return []
    by: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by.setdefault(r.get("phase") or "Other", []).append(r)
    order = ["Nursery", "Primary", "Middle deemed primary", "Middle deemed secondary", "Secondary", "All-through", "16 plus", "Other"]
    secs = []
    for ph in sorted(by, key=lambda p: order.index(p) if p in order else len(order)):
        secs.append({"title": f"{ph if ph != 'Other' else 'Other schools and colleges'} within {km:g} km",
                     "text": "From the Department for Education's register (Get Information about Schools).",
                     "items": [_item(s) for s in by[ph][:8]], "conf": "high"})  # fmt: skip
    return secs


async def _empty_note(engine: Any) -> str | None:
    async with engine.connect() as conn:
        n = await S.count(conn)
    return None if n else "The schools register has not been loaded yet; it is fetched by the weekly schools_sync job."


@router.get("/near")
async def get_near(request: Request, lat: float = Query(..., ge=49, le=61), lon: float = Query(..., ge=-9, le=2.5),
                   km: float = Query(NEAR_KM, gt=0, le=10), phase: str | None = Query(None, max_length=30),
                   limit: int = Query(15, ge=1, le=50)) -> dict[str, Any]:  # fmt: skip
    """Open schools around a point, as Here shows them: {text, blank, sections, schools}."""
    engine = request.app.state.engine
    async with engine.connect() as conn:
        rows = await S.near(conn, lat, lon, km, limit, phase)
    note = None if rows else await _empty_note(engine)
    counts: dict[str, int] = {}
    for r in rows:
        counts[(r.get("phase") or "other").lower()] = counts.get((r.get("phase") or "other").lower(), 0) + 1
    words = ", ".join(f"{n} {p}" for p, n in counts.items())
    textv = note or (f"Within {km:g} km: {words}. Nearest: {rows[0]['name']} ({rows[0]['km']} km)." if rows
                     else f"No open schools within {km:g} km.")  # fmt: skip
    return {"text": textv, "blank": not rows, "sections": near_sections(rows, km), "schools": rows}


@router.get("/search")
async def get_search(request: Request, q: str = Query(..., min_length=2, max_length=80)) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        rows = await S.search(conn, q)
    return {"schools": [{**r, "summary": describe(r)} for r in rows]}


async def _cached(engine: Any, key: str, ttl: float, fetch: Any) -> Any:
    async with engine.connect() as conn:
        got = await S.cache_get(conn, key, ttl)
    if got is not None:
        return got
    body = await fetch()
    async with engine.begin() as conn:
        await S.cache_put(conn, key, body)
    return body


async def performance(request: Request, s: dict[str, Any], client: Any = None) -> tuple[list[dict[str, Any]], list[str]]:
    """The school's latest results and pupils, one block per data set that applies to it."""
    from app.ratelimit import SlidingWindowLimiter

    engine = request.app.state.engine
    redis = getattr(request.app.state, "redis", None)
    problems: list[str] = []
    blocks: list[dict[str, Any]] = []
    own = client is None
    client = client or E.Ees(limiter=SlidingWindowLimiter(redis, "schools-ees", 30, 60.0) if redis is not None else None)
    try:
        for ds in E.for_school(s):
            try:
                meta = await _cached(engine, f"meta:{ds['id']}", META_TTL_S, lambda ds=ds: client.meta(ds["id"]))
                ids = [i["id"] for i in meta.get("indicators") or [] if i.get("id")]
                if not ids:
                    continue
                rows = await _cached(engine, f"ees:{ds['id']}:{s['urn']}", RESULTS_TTL_S,
                                     lambda ds=ds, ids=ids: client.school(ds["id"], s["urn"], ids))  # fmt: skip
            except E.EesError as exc:
                problems.append(f"{ds['title']}: {exc}")
                continue
            period, values = E.pick(rows, meta)
            head = E.headline(ds, meta, values)
            if head:
                blocks.append({"key": ds["key"], "title": ds["title"], "period": period, "headline": head,
                               "values": E.all_values(meta, values)})  # fmt: skip
    finally:
        if own:
            await client.__aexit__(None, None, None)
    return blocks, problems


@router.get("/{urn}")
async def get_school(request: Request, urn: int) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        s = await S.one(conn, urn)
    if s is None:
        raise HTTPException(404, "No school with that URN in the register (it may not be loaded yet).")
    try:
        perf, problems = await asyncio.wait_for(performance(request, s), 40)
    except TimeoutError:
        perf, problems = [], ["Explore Education Statistics did not answer within 40 seconds"]
    lines = [f"{s['name']}: {describe(s)}."]
    for b in perf:
        lines.append(f"{b['title']}, {b['period']}: " + "; ".join(f"{h['label']} {h['value']}" for h in b["headline"]) + ".")
    addr = ", ".join(x for x in (s.get("address"), s.get("town"), s.get("postcode")) if x)
    secs = [{"title": f"{b['title']}, {b['period']}", "text": "Explore Education Statistics (DfE).",
             "items": [{"label": h["label"], "text": h["value"]} for h in b["headline"]], "conf": "high"} for b in perf]
    secs.append({"title": "More about it", "text": addr, "items": [{"label": x["label"], "text": "", "url": x["url"]} for x in links(s)]})
    return {"school": s, "summary": describe(s), "address": addr, "performance": perf, "links": links(s), "sections": secs,
            "problems": problems, "text": " ".join(lines),
            "attribution": f"{G.ATTRIBUTION}; {E.ATTRIBUTION}"}  # fmt: skip


# --- Tell me about (the subject.sections point) --------------------------------------------------------------------


async def subject_sections(request: Any, kind: str, about: dict[str, Any]) -> list[dict[str, Any]]:
    """Schools around a place."""
    if kind != "place" or about.get("lat") is None:
        return []
    async with request.app.state.engine.connect() as conn:
        rows = await S.near(conn, float(about["lat"]), float(about["lon"]), NEAR_KM, 10)
    if not rows:
        return []
    return [{"title": f"Schools within {NEAR_KM:g} km", "text": "From the Department for Education's register (Get Information about Schools).",
             "items": [_item(r) for r in rows],
             "conf": "high"}]  # fmt: skip


# --- the weekly register sync ------------------------------------------------------------------------------------------


async def schools_sync(ctx: dict[str, Any]) -> Any:
    """Daily; fetches the register only when it is missing or a week old."""

    async def run() -> Any:
        if not await G.due(ctx["engine"]):
            return "up to date"
        try:
            return await G.sync(ctx["engine"])
        except G.GiasError as exc:
            return {"problem": str(exc)}

    return await tracked(ctx["engine"], "schools_sync", run)
