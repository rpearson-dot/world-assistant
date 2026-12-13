"""Enrich: who is behind a place, from the public registers and the press (Companies House, HM Land Registry, the Charity
Commission, planning.data.gov.uk, the Guardian and GDELT). Read-only: it looks things up and remembers them, and acts on nothing.

    GET  /v1/enrich/place?lat=&lon=            (or postcode=) a point's profile: constraints, company-owned land, changes, businesses
    GET  /v1/enrich/lookup?name=&postcode=     who is behind a named business: its register entry, the premises' owner, the press
    GET  /v1/enrich/company/{number}           a company's card: who controls it, its officers, what changed
    GET  /v1/enrich/changes?lat=&lon=&days=    recent changes in the organisations near a point (a possible change of ownership first)
    GET  /v1/enrich/status                     which sources are set up, and how much is kept
    PUT  /v1/enrich/titles/{ccod|ocod|leases|res_cov}  load a Land Registry FULL file (see docs/enrich.md)
    POST /v1/enrich/titles/sync                fetch and load the monthly files (ownership, leases, covenants) with land_registry_api_key
    POST /v1/enrich/sales/fetch                fetch the Price Paid yearly files (last ten years) now; no key needed
    PUT  /v1/enrich/sales                      load a Land Registry Price Paid file by hand (a year, or a monthly update; see docs/enrich.md)
    POST /v1/enrich/refresh                    read the stale companies again now (the worker does it each day)

It is its own module: Here, the graph and the Events page reach it only through the registry (herepart.py and graphpart.py)
or by asking its endpoints. People appear only as a public role: a director, a person with significant control, a trustee.
Home addresses and birth dates are never read.
"""

from __future__ import annotations

import logging
import tempfile
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import text

from app.auth import require_token
from app.config import get_settings
from app.feeds import Pause
from app.modules.enrich import profile as P
from app.modules.enrich import records as RC
from app.modules.enrich import sales as SL
from app.modules.enrich import store as S
from app.modules.enrich import titles as T
from app.ratelimit import SlidingWindowLimiter

log = logging.getLogger("wa.enrich")
router = APIRouter(prefix="/v1/enrich", tags=["enrich"], dependencies=[Depends(require_token)])
ATTRIBUTION = ("Company data from Companies House; land from HM Land Registry; charities from the Charity Commission; "
               "planning from planning.data.gov.uk (Open Government Licence v3.0) and applications gathered by PlanIt (planit.org.uk); press from the Guardian Open Platform and GDELT")


@asynccontextmanager
async def open_clients(redis: Any, settings: Any = None) -> AsyncIterator[P.Clients]:
    """The sources that are set up, each sharing one rate budget across the api and the worker."""
    from app.modules.enrich.sources.charity.client import CharityCommission
    from app.modules.enrich.sources.companieshouse.client import LIMIT, WINDOW_S, CompaniesHouse
    from app.modules.enrich.sources.planit.client import PlanIt
    from app.modules.enrich.sources.planning.client import Planning
    from app.modules.enrich.sources.press.client import Press

    s = settings or get_settings()

    def lim(name: str, n: int, window: float = 60.0) -> Any:
        return SlidingWindowLimiter(redis, f"enrich-{name}", n, window) if redis is not None else None

    async with AsyncExitStack() as stack:
        c = P.Clients()
        if s.companies_house_api_key:
            c.ch = await stack.enter_async_context(CompaniesHouse(s.companies_house_api_key, limiter=lim("ch", LIMIT, WINDOW_S)))
        if s.charity_commission_api_key:
            c.cc = await stack.enter_async_context(CharityCommission(s.charity_commission_api_key, limiter=lim("cc", 60)))
        c.planning = await stack.enter_async_context(Planning(limiter=lim("planning", 30)))
        c.planit = await stack.enter_async_context(PlanIt(limiter=lim("planit", 1, 5.0), cooldown=Pause("planit", "PlanIt said we ask too often (HTTP 429)")))  # gently: one request every five seconds
        c.press = await stack.enter_async_context(Press(s.guardian_api_key, guardian_limiter=lim("guardian", 30),
                                                        gdelt_limiter=SlidingWindowLimiter(redis, "gdelt", 1, 8.0) if redis is not None else None,
                                                        gdelt_cooldown=Pause("gdelt", "GDELT said we ask too often (HTTP 429)")))  # fmt: skip  # one budget with the buzz module's news check
        yield c


async def _point(request: Request, lat: float | None, lon: float | None, postcode: str | None) -> tuple[float, float, str | None]:
    if lat is not None and lon is not None:
        return lat, lon, postcode
    if not (postcode or "").strip():
        raise HTTPException(422, "Give lat and lon, or a postcode.")
    from app.geo import PostcodeError, local_postcode, lookup_postcode

    got = await local_postcode(request.app.state.engine, postcode.strip())  # type: ignore[union-attr]
    if got is None:
        try:
            got = await lookup_postcode(postcode.strip())  # type: ignore[union-attr]
        except PostcodeError as exc:
            raise HTTPException(404, f"Could not find the postcode {postcode!r} ({exc}).") from exc
    return got.lat, got.lon, got.postcode


def _subject(v: str | None) -> tuple[str, str] | None:
    """'business:123' or 'venue:abc' -> (kind, id)."""
    kind, _, ident = (v or "").partition(":")
    return (kind, ident[:80]) if kind in ("business", "venue", "place") and ident else None


@router.get("/place")
async def get_place(request: Request, lat: float | None = Query(None, ge=49.5, le=61.0), lon: float | None = Query(None, ge=-8.7, le=2.0),
                    postcode: str | None = Query(None, max_length=10)) -> dict[str, Any]:  # fmt: skip
    """A point's profile: what constrains it, company-owned land around it, recent changes, and the businesses nearby."""
    la, lo, pc = await _point(request, lat, lon, postcode)
    async with open_clients(request.app.state.redis) as clients:
        return {**await P.place_profile(request.app.state.engine, clients, la, lo, pc), "attribution": ATTRIBUTION}


@router.get("/lookup")
async def get_lookup(request: Request, name: str = Query(..., min_length=2, max_length=120), postcode: str | None = Query(None, max_length=10),
                     town: str | None = Query(None, max_length=60), lat: float | None = Query(None, ge=49.5, le=61.0),
                     lon: float | None = Query(None, ge=-8.7, le=2.0), subject: str | None = Query(None, max_length=90, description="business:ID or venue:ID: the thing this is, so the graph can link it"),
                     press: bool = Query(True)) -> dict[str, Any]:  # fmt: skip
    """Who is behind a named place, by name and postcode: a match says how sure it is."""
    async with open_clients(request.app.state.redis) as clients:
        d = await P.business_lookup(request.app.state.engine, clients, name, postcode, lat, lon, town, _subject(subject), press)
    return {**d, "attribution": ATTRIBUTION}


@router.get("/company/{number}")
async def get_company(request: Request, number: str, fresh: bool = Query(False)) -> dict[str, Any]:
    """A company's card from its register entry, by its number (kept for six hours)."""
    from app.modules.enrich.sources.companieshouse.normalise import number as norm

    n = norm(number)
    if not n:
        raise HTTPException(422, "That is not a Companies House number (eight characters, like 01234567 or SC123456).")
    async with open_clients(request.app.state.redis) as clients:
        try:
            card = await P.company_card(request.app.state.engine, clients, n, force=fresh)
        except Exception as exc:
            raise HTTPException(502, str(exc)) from exc
    if not card.get("name") and card.get("problems"):
        raise HTTPException(404, "; ".join(card["problems"]))
    return {**card, "text": P.card_words(card), "sections": P.card_sections(card), "attribution": ATTRIBUTION}


@router.get("/changes")
async def get_changes(request: Request, lat: float | None = Query(None, ge=49.5, le=61.0), lon: float | None = Query(None, ge=-8.7, le=2.0),
                      postcode: str | None = Query(None, max_length=10), km: float = Query(2.0, gt=0, le=25), days: int = Query(90, ge=1, le=365),
                      limit: int = Query(30, ge=1, le=100), signals_only: bool = Query(False)) -> dict[str, Any]:  # fmt: skip
    """What has changed lately in the organisations near a point (as recorded: a filing can come weeks after the event)."""
    la, lo, _ = await _point(request, lat, lon, postcode)
    async with request.app.state.engine.connect() as conn:
        rows = await S.changes_near(conn, la, lo, km, days, limit, ["ownership_signal"] if signals_only else None)
    return {"changes": rows, "count": len(rows), "days": days, "km": km, "text": changes_words(rows), "attribution": ATTRIBUTION}


def changes_words(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return "No recorded changes in the organisations near here."
    sig = [r for r in rows if r["kind"] == "ownership_signal"]
    first = (sig or rows)[0]
    return (f"{len(sig)} possible change{'s' if len(sig) != 1 else ''} of ownership nearby. " if sig else "") + \
        f"{first['org_name']}: {first['summary']} ({first['happened_on']})."  # fmt: skip


@router.get("/status")
async def get_status(request: Request) -> dict[str, Any]:
    """Which sources are set up, and what is kept."""
    s = get_settings()
    async with request.app.state.engine.connect() as conn:
        counts = {
            "enrich_org": int((await conn.execute(text("SELECT count(*) FROM enrich_org"))).scalar() or 0),
            "enrich_link": int((await conn.execute(text("SELECT count(*) FROM enrich_link"))).scalar() or 0),
            "enrich_change": int((await conn.execute(text("SELECT count(*) FROM enrich_change"))).scalar() or 0),
            "enrich_title": await RC.size_of(conn, "enrich_title"),
            "enrich_sale": await RC.size_of(conn, "enrich_sale"),
            **(await RC.counts(conn)),
            "enrich_press": int((await conn.execute(text("SELECT count(*) FROM enrich_press"))).scalar() or 0),
        }
    return {"sources": {"companies_house": bool(s.companies_house_api_key), "charity_commission": bool(s.charity_commission_api_key),
                        "guardian": bool(s.guardian_api_key), "planning_data": True, "gdelt": True,
                        "land_registry": counts["enrich_title"] > 0, "land_registry_key": bool(s.land_registry_api_key), "price_paid": counts["enrich_sale"] > 0,
                        "registered_leases": counts["enrich_lease"] > 0, "restrictive_covenants": counts["enrich_covenant"] > 0},
            "kept": counts, "land_registry_files": await T.loaded(request.app.state.engine),
            "price_paid_files": await SL.loaded(request.app.state.engine), "attribution": ATTRIBUTION}


@router.put("/titles/{dataset}", status_code=201)
async def put_titles(request: Request, dataset: str) -> dict[str, Any]:
    """Load a Land Registry FULL file (the request body is the CSV). Replaces that dataset's titles in one go."""
    if dataset not in ("ccod", "ocod", "leases", "res_cov"):
        raise HTTPException(404, "the dataset is ccod, ocod, leases or res_cov")
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / f"{dataset.upper()}_upload.csv"
        size = 0
        with path.open("wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > 2_000_000_000:
                    raise HTTPException(413, "that file is larger than 2 GB")
                f.write(chunk)
        try:
            return await (RC.import_file if dataset in RC.DATASETS else T.import_file)(request.app.state.engine, path, dataset)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc


_sync_tasks: set[Any] = set()


@router.post("/titles/sync", status_code=202)
async def post_titles_sync(request: Request) -> dict[str, Any]:
    """Fetch the company-ownership files from the Land Registry service now (with land_registry_api_key). It runs in the background
    (a new month takes a few minutes); its result is the job's last run, shown on the Modules page. The worker does it each morning."""
    import asyncio

    from app.jobs import tracked
    from app.modules.enrich import landsync
    from app.modules.enrich.sources.landregistry.client import LandRegistry

    key = get_settings().land_registry_api_key
    if not key:
        raise HTTPException(422, "Add land_registry_api_key on the Modules page first.")
    if any(not t.done() for t in _sync_tasks):
        return {"started": False, "message": "A fetch is already running; its result will show as the last run."}
    engine = request.app.state.engine

    async def run() -> Any:
        async def work() -> Any:
            async with LandRegistry(key) as lr:
                return await landsync.sync(engine, lr)

        try:
            return await tracked(engine, "land_registry_sync", work)
        except Exception:  # tracked has written the error; nothing is waiting for it
            log.exception("land registry fetch")
            return None

    task = asyncio.create_task(run())
    _sync_tasks.add(task)
    task.add_done_callback(_sync_tasks.discard)
    return {"started": True, "message": "Started. It can take a few minutes; the result shows under this module as the last run."}


_sales_tasks: set[Any] = set()


@router.post("/sales/fetch", status_code=202)
async def post_sales_fetch(request: Request) -> dict[str, Any]:
    """Fetch the Price Paid yearly files (the last ten years) from the Land Registry now: those not held, and this year's and
    last year's when old. No key is needed. It runs in the background (the first time it is a long job: about 1.5 GB); the
    Modules page shows where it has got to, then its result as the last run. The worker also does it each week."""
    import asyncio

    from app.jobs import tracked
    from app.modules.enrich import salesync

    if any(not t.done() for t in _sales_tasks):
        return {"started": False, "message": "A fetch is already running; its progress shows under this module."}
    engine = request.app.state.engine

    async def run() -> Any:
        try:
            return await tracked(engine, "price_paid_sync", lambda: salesync.sync(engine))
        except Exception:  # tracked has written the error; nothing is waiting for it
            log.exception("price paid fetch")
            return None

    task = asyncio.create_task(run())
    _sales_tasks.add(task)
    task.add_done_callback(_sales_tasks.discard)
    return {"started": True, "message": "Started. The first time takes a long while; progress and the result show under this module."}


@router.put("/sales", status_code=201)
async def put_sales(request: Request) -> dict[str, Any]:
    """Load a Price Paid file (the request body is the CSV): a year's file or a monthly update. Adds to what is held."""
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "pp_upload.csv"
        size = 0
        with path.open("wb") as f:
            async for chunk in request.stream():
                size += len(chunk)
                if size > 2_000_000_000:
                    raise HTTPException(413, "that file is larger than 2 GB: load it from the command line (docs/enrich.md)")
                f.write(chunk)
        try:
            return await SL.import_file(request.app.state.engine, path)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc


@router.post("/refresh")
async def post_refresh(request: Request) -> dict[str, Any]:
    """Read the companies not read for a day, now, a few at a time (the worker does the rest each morning)."""
    from app.modules.enrich.jobs import refresh

    async with open_clients(request.app.state.redis) as clients:
        return await refresh(request.app.state.engine, clients, limit=15, seed=3)


def stamp() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")
