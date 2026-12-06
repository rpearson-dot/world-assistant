"""The Gazette module: company and place notices from the official public record.

    GET /v1/gazette/near?lat=&lon=&postcode=   planning, traffic, environment and company notices around a point (a Here part)
    GET /v1/gazette/company/{number}           a company's notices (insolvency, struck off or restored, ...)

The nightly job (gazette_sync, at night as The Gazette's fair use policy asks) searches around each saved place and for
the companies already linked to places and venues; a question asked in between is answered from what is kept, with at
most one search of The Gazette if that place or company has not been asked about for a week.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import text

from app.auth import require_token
from app.jobs import tracked
from app.modules.gazette import client as GZ
from app.modules.gazette import store

log = logging.getLogger("wa.gazette")
router = APIRouter(prefix="/v1/gazette", tags=["gazette"], dependencies=[Depends(require_token)])
UK = ZoneInfo("Europe/London")
PLACE_CODES = "+".join(str(c) for c in GZ.PLACE)
COMPANY_CODES = "+".join(str(c) for c in GZ.COMPANY)
ORGS_PER_NIGHT = 40
CH_NUMBER = re.compile(r"^[0-9A-Z]{8}$")


def _date(v: Any) -> str:
    return str(v)[:10] if v else ""


def _pc(postcode: str | None) -> str:
    return " ".join(str(postcode or "").upper().split())[:8]


def _same_company(n: dict[str, Any], number: str, name: str | None) -> bool:
    """A text search for a number also finds notices that only mention it in passing: keep those that print the number
    or carry the company's name."""
    def words(x: Any) -> str:
        return " ".join(re.sub(r"[^a-z0-9 ]", " ", str(x or "").lower()).replace(" limited", " ltd").split())

    printed = re.search(r"(?<![0-9A-Z])0*" + re.escape(number.lstrip("0") or number) + r"(?![0-9A-Z])", str(n.get("excerpt") or "").upper())
    return bool(printed) or (bool(name) and bool(words(name)) and words(name) in words(n.get("title")))


async def _live(request: Request, params: dict[str, Any]) -> list[dict[str, Any]]:
    _, notices = await GZ.search(getattr(request.app.state, "redis", None), params)
    return notices


async def notices_near(request: Request, lat: float, lon: float, postcode: str | None, km: float = 1.6) -> dict[str, Any]:
    """Kept notices around a point; The Gazette is asked once (by the postcode) if it has not been for a week."""
    engine = request.app.state.engine
    pc = _pc(postcode)
    problem = None
    if pc:
        async with engine.connect() as conn:
            at = await store.asked(conn, "pc:" + pc)
        if not store.fresh(at):
            try:
                since = (datetime.now(UTC) - timedelta(days=90)).date().isoformat()
                got = await _live(request, {"location-postcode-1": pc, "location-distance-1": 1, "start-publish-date": since,
                                            "categorycode": PLACE_CODES + "+" + COMPANY_CODES, "results-page-size": 50})  # fmt: skip
                async with engine.begin() as conn:
                    await store.keep(conn, got)
                    await store.mark(conn, "pc:" + pc, len(got))
            except GZ.GazetteError as exc:
                problem = str(exc)
    async with engine.connect() as conn:
        rows = await store.near(conn, lat, lon, km)
    return {"notices": rows, "problem": problem}


def near_sections(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    place = [r for r in rows if r["kind"] == "place"]
    company = [r for r in rows if r["kind"] == "company"]
    secs = []
    if place:
        secs.append({"title": "Notices nearby in The Gazette", "text": "Planning, traffic orders, environment, water and energy, from the official public record.",
                     "items": [{"label": r["title"] or r["category"], "text": f"{r['category']}, {_date(r['published'])}, {r['km']} km", "url": r["url"]} for r in place[:10]],
                     "conf": "high"})  # fmt: skip
    if company:
        secs.append({"title": "Company notices nearby in The Gazette", "text": "Insolvency and register notices for companies at addresses nearby.",
                     "items": [{"label": r["title"] or r["category"], "text": f"{r['category']}, {_date(r['published'])}", "url": r["url"]} for r in company[:10]],
                     "conf": "high"})  # fmt: skip
    return secs


@router.get("/near")
async def get_near(request: Request, lat: float = Query(..., ge=49, le=61), lon: float = Query(..., ge=-9, le=2.5),
                   postcode: str | None = Query(None, max_length=10)) -> dict[str, Any]:  # fmt: skip
    """What The Gazette holds around a point, as Here shows it: {text, blank, sections, notices}."""
    d = await notices_near(request, lat, lon, postcode)
    secs = near_sections(d["notices"])
    n_place = sum(1 for r in d["notices"] if r["kind"] == "place")
    n_co = len(d["notices"]) - n_place
    words = ", ".join(x for x in (f"{n_place} planning, traffic or environment notice(s)" if n_place else "",
                                   f"{n_co} company notice(s)" if n_co else "") if x)  # fmt: skip
    textv = (f"In the last 90 days within a mile: {words}." if words else "No Gazette notices within a mile in the last 90 days.")
    if d["problem"]:
        textv += f" ({d['problem']}; this is what was kept.)"
    return {"text": textv, "blank": not secs, "sections": secs, "notices": d["notices"]}


async def company_notices(request: Request, number: str, name: str | None = None) -> dict[str, Any]:
    number = number.strip().upper()
    if not CH_NUMBER.match(number):
        raise HTTPException(422, "a Companies House number is 8 letters and digits, such as 01234567")
    engine = request.app.state.engine
    key = "org:ch:" + number
    problem = None
    async with engine.connect() as conn:
        at = await store.asked(conn, key)
    if not store.fresh(at):
        try:
            got = await _live(request, {"text": number, "categorycode": COMPANY_CODES, "results-page-size": 20})
            mine = [n for n in got if _same_company(n, number, name)]
            async with engine.begin() as conn:
                await store.keep(conn, mine, org="ch:" + number)
                await store.mark(conn, key, len(mine))
        except GZ.GazetteError as exc:
            problem = str(exc)
    async with engine.connect() as conn:
        rows = await store.about_org(conn, "ch:" + number)
    return {"number": number, "notices": rows, "problem": problem}


@router.get("/company/{number}")
async def get_company(request: Request, number: str, name: str | None = Query(None, max_length=160)) -> dict[str, Any]:
    d = await company_notices(request, number, name)
    n = d["notices"]
    d["text"] = (f"{len(n)} Gazette notice(s) for company {d['number']} in the last two years, newest: {n[0]['category']} "
                 f"({_date(n[0]['published'])})." if n else f"No Gazette notices for company {d['number']} in the last two years.")  # fmt: skip
    return d


# --- Tell me about (the subject.sections point) --------------------------------------------------------------------


async def subject_sections(request: Any, kind: str, about: dict[str, Any]) -> list[dict[str, Any]]:
    """What The Gazette says about a subject, as sections: a company's notices (by its Companies House number), or
    the notices around a place."""
    if about.get("ch_number"):
        d = await company_notices(request, str(about["ch_number"]), about.get("name"))
        if not d["notices"]:
            return []
        return [{"title": "Notices in The Gazette", "text": "The official public record: insolvency, struck off or restored, and other company notices.",
                 "items": [{"label": f"{r['category']}: {_date(r['published'])}", "text": r["excerpt"] or r["title"], "url": r["url"]} for r in d["notices"][:8]],
                 "conf": "high"}]  # fmt: skip
    if about.get("lat") is not None and about.get("lon") is not None:
        d = await notices_near(request, float(about["lat"]), float(about["lon"]), about.get("postcode"))
        return near_sections(d["notices"])
    return []


# --- the nightly sync ------------------------------------------------------------------------------------------------


async def _orgs(conn: Any) -> list[dict[str, Any]]:
    """The companies already in World Assistant (linked to places and venues), least recently asked about first."""
    try:
        rows = (await conn.execute(text(
            "SELECT o.id, o.name FROM enrich_org o LEFT JOIN gazette_search s ON s.key = 'org:' || o.id "
            "WHERE o.id LIKE 'ch:%' ORDER BY s.asked_at NULLS FIRST LIMIT :n"), {"n": ORGS_PER_NIGHT})).mappings().all()  # fmt: skip
    except Exception:  # noqa: BLE001 - no enrich module: places only
        return []
    return [dict(r) for r in rows]


async def sync(engine: Any, redis: Any, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UK)
    if not GZ.night(now):
        return {"skipped": "outside The Gazette's crawling hours (21:00 to 07:00)"}
    async with engine.connect() as conn:
        places = (await conn.execute(text("SELECT id, postcode FROM place WHERE postcode IS NOT NULL AND postcode <> ''"))).mappings().all()
        orgs = await _orgs(conn)
    out: dict[str, Any] = {"places": 0, "companies": 0, "notices": 0, "problems": []}
    seen: set[str] = set()
    for p in places:
        pc = _pc(p["postcode"])
        if not pc or pc in seen:
            continue
        seen.add(pc)
        async with engine.connect() as conn:
            at = await store.asked(conn, "pc:" + pc)
        since = (at or (datetime.now(UTC) - timedelta(days=90))).date().isoformat()
        try:
            _, got = await GZ.search(redis, {"location-postcode-1": pc, "location-distance-1": 1, "start-publish-date": since,
                                             "categorycode": PLACE_CODES + "+" + COMPANY_CODES, "results-page-size": 100})  # fmt: skip
        except GZ.GazetteError as exc:
            out["problems"].append(str(exc))
            if "wait" in str(exc):
                break
            continue
        async with engine.begin() as conn:
            out["notices"] += await store.keep(conn, got)
            await store.mark(conn, "pc:" + pc, len(got))
        out["places"] += 1
    for o in orgs:
        number = o["id"].split(":", 1)[1]
        try:
            _, got = await GZ.search(redis, {"text": number, "categorycode": COMPANY_CODES, "results-page-size": 20})
        except GZ.GazetteError as exc:
            out["problems"].append(str(exc))
            if "wait" in str(exc):
                break
            continue
        mine = [n for n in got if _same_company(n, number, o["name"])]
        async with engine.begin() as conn:
            out["notices"] += await store.keep(conn, mine, org=o["id"])
            await store.mark(conn, "org:" + o["id"], len(mine))
        out["companies"] += 1
    async with engine.begin() as conn:
        out["trimmed"] = await store.trim(conn)
    if not out["problems"]:
        out.pop("problems")
    return out


async def gazette_sync(ctx: dict[str, Any]) -> Any:
    """At night: the notices around each saved place and for the companies World Assistant knows."""
    return await tracked(ctx["engine"], "gazette_sync", lambda: sync(ctx["engine"], ctx["redis"]))
