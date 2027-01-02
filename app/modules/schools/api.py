"""Schools across the UK: England from Get Information about Schools (GIAS), with each school's results and pupils
from Explore Education Statistics (EES); Wales, Scotland and Northern Ireland from their own governments' lists.

    GET /v1/schools/near?lat=&lon=&km=&phase=   open schools around a point, nearest first (a Here part)
    GET /v1/schools/search?q=                   by name, town, postcode, URN or reference
    GET /v1/schools/{id}                        one school: its entry, its latest results (England) and links
    GET /v1/schools/{id}/boards                 its exam boards, from its own website (or /boards?url=)
    GET /v1/schools/{id}/calendar               its term dates, INSET days and exam dates, likewise (or /calendar?url=)

The lists are fetched weekly (schools_sync, a daily job that acts on each nation only when a week has passed). Results
are asked of EES when an English school is first looked at and kept for 30 days: they are published once a year.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import quote, urlparse

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from app.auth import require_token
from app.jobs import tracked
from app.modules.schools import ees as E
from app.modules.schools import funding as F
from app.modules.schools import gias as G
from app.modules.schools import nations as N
from app.modules.schools import store as S
from app.modules.schools import sync as SY

log = logging.getLogger("wa.schools")
router = APIRouter(prefix="/v1/schools", tags=["schools"], dependencies=[Depends(require_token)])
META_TTL_S = 7 * 86400
RESULTS_TTL_S = 30 * 86400
NEAR_KM = 1.5


def gias_url(urn: int) -> str:
    return f"https://get-information-schools.service.gov.uk/Establishments/Establishment/Details/{quote(str(urn))}"


def home_url(s: dict[str, Any]) -> str:
    """Where to read more: the school's own site, else its government's register entry or list."""
    if s.get("website"):
        return str(s["website"])
    if s.get("urn"):
        return gias_url(s["urn"])
    return {"wal": "https://www.estyn.gov.wales/", "sco": "https://education.gov.scot/parentzone/find-a-school/",
            "ni": "https://www.education-ni.gov.uk/services/schools-plus"}.get(s.get("nation") or "", "https://www.gov.uk/find-school-in-england")  # fmt: skip


def ages(s: dict[str, Any]) -> str | None:
    lo, hi = s.get("low_age"), s.get("high_age")
    return f"ages {lo}–{hi}" if lo is not None and hi is not None else None


def _when(d: Any) -> str | None:
    return d.strftime("%-d %b %Y") if isinstance(d, date) else (str(d)[:10] if d else None)


def funding_words(s: dict[str, Any]) -> str | None:
    """"pupil premium £123,456 in 2025 to 2026 (for 98 pupils)"."""
    if s.get("funding_amount") is None:
        return None
    who = f" for {s['funding_pupils']} pupils" if s.get("funding_pupils") else ""
    return f"{(s.get('funding_kind') or 'funding').lower().replace('pupil development grant', 'Pupil Development Grant')} £{s['funding_amount']:,.0f} in {s.get('funding_year')}{who}"


def describe(s: dict[str, Any]) -> str:
    """One line: phase, ages, who, type, size, faith, last inspection."""
    size = (f"{s['pupils']} pupils" + (f" of {s['capacity']} places" if s.get("capacity") else "")) if s.get("pupils") else None
    insp = _when(s.get("ofsted_date"))
    bits = [s.get("phase"), ages(s), (s.get("gender") or "").lower() or None, s.get("kind"),
            f"in {s['trust']}" if s.get("trust") else None, size,
            f"{s['fsm_pct']:g}% eligible for free school meals" if s.get("fsm_pct") is not None else None,
            funding_words(s),
            s.get("religion") if s.get("religion") and s["religion"].lower() not in ("none", "does not apply", "non-denominational") else None,
            s.get("language"),
            f"last Ofsted inspection {insp}" + (f" ({s['ofsted']})" if s.get("ofsted") else "") if insp else None,
            s.get("status") if s.get("status") and not s["status"].lower().startswith("open") else None]  # fmt: skip
    return ", ".join(b for b in bits if b)


def links(s: dict[str, Any]) -> list[dict[str, str]]:
    urn, name = s.get("urn"), quote(str(s.get("name") or ""))
    if urn:
        out = [{"label": "Get Information about Schools", "url": gias_url(urn)},
               {"label": "Ofsted reports", "url": f"https://reports.ofsted.gov.uk/search?q={urn}"},
               {"label": "School performance (DfE)", "url": f"https://www.compare-school-performance.service.gov.uk/school/{urn}"}]  # fmt: skip
    elif s.get("nation") == "wal":
        out = [{"label": "Estyn inspection reports", "url": f"https://www.estyn.gov.wales/search?search_api_fulltext={name}"},
               {"label": "My Local School (Welsh Government)", "url": "https://mylocalschool.gov.wales/"}]  # fmt: skip
    elif s.get("nation") == "sco":
        out = [{"label": "Education Scotland inspection reports", "url": "https://education.gov.scot/inspection-and-review/find-an-inspection-report/"},
               {"label": "Parentzone Scotland: find a school", "url": "https://education.gov.scot/parentzone/find-a-school/"}]  # fmt: skip
    else:
        out = [{"label": "Education and Training Inspectorate reports", "url": "https://www.etini.gov.uk/"},
               {"label": "Schools Plus (Department of Education)", "url": "https://www.education-ni.gov.uk/services/schools-plus"}]  # fmt: skip
    if s.get("website"):
        out.insert(0, {"label": "The school's website", "url": s["website"]})
    return out


def _item(s: dict[str, Any]) -> dict[str, Any]:
    return {"label": s["name"], "text": (f"{s['km']} km. " if s.get("km") is not None else "") + describe(s),
            "url": home_url(s), "more": f"/v1/schools/{s['id']}"}  # fmt: skip


SOURCES = {"eng": "the Department for Education's register (Get Information about Schools)",
           "wal": "the Welsh Government's list of schools", "sco": "the Scottish Government's school contact details",
           "ni": "the Department of Education (Northern Ireland)"}  # fmt: skip


def source_words(rows: list[dict[str, Any]]) -> str:
    return "From " + " and ".join(SOURCES[n] for n in dict.fromkeys(r.get("nation") or "eng" for r in rows)) + "."


def near_sections(rows: list[dict[str, Any]], km: float) -> list[dict[str, Any]]:
    if not rows:
        return []
    by: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        by.setdefault(r.get("phase") or "Other", []).append(r)
    order = ["Nursery", "Primary", "Middle", "Middle deemed primary", "Middle deemed secondary", "Secondary", "All-through",
             "16 plus", "Special", "Pupil referral unit", "Other"]  # fmt: skip
    secs = []
    for ph in sorted(by, key=lambda p: order.index(p) if p in order else len(order)):
        secs.append({"title": f"{ph if ph != 'Other' else 'Other schools and colleges'} within {km:g} km",
                     "text": source_words(by[ph]),
                     "items": [_item(s) for s in by[ph][:8]], "conf": "high"})  # fmt: skip
    return secs


async def _empty_note(engine: Any) -> str | None:
    async with engine.connect() as conn:
        n = await S.count(conn)
    return None if n else "The schools lists have not been loaded yet; they are fetched by the weekly schools_sync job."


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
        for ds in (E.for_school(s) if s.get("nation") == "eng" and s.get("urn") else []):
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
                labels = {h["label"] for h in head}
                dis = [h for h in E.headline(ds, meta, E.disadvantaged(rows, meta, period), 12) if h["label"] in labels]
                blocks.append({"key": ds["key"], "title": ds["title"], "period": period, "headline": head,
                               "disadvantaged": dis, "values": E.all_values(meta, values)})  # fmt: skip
    finally:
        if own:
            await client.__aexit__(None, None, None)
    return blocks, problems


def _by_address(url: str) -> dict[str, Any]:
    u = _plain_url(url)
    return {"id": None, "name": (urlparse(u).hostname or "").removeprefix("www."), "website": u}


@router.get("/boards")
async def get_boards_by_address(request: Request, url: str = Query(..., min_length=4, max_length=300), refresh: int = Query(0, ge=0, le=1)) -> dict[str, Any]:
    """The same as /{id}/boards for a web address: a sixth form with its own site, or a school not in the lists. Kept a day."""
    return await _boards_answer(request, _by_address(url), bool(refresh))


@router.get("/calendar")
async def get_calendar_by_address(request: Request, url: str = Query(..., min_length=4, max_length=300), refresh: int = Query(0, ge=0, le=1)) -> dict[str, Any]:
    """The same as /{id}/calendar for a web address: a college, or a school not in the lists. Kept a day."""
    return await _calendar_answer(request, _by_address(url), bool(refresh))


@router.get("/{key}")
async def get_school(request: Request, key: str) -> dict[str, Any]:
    """One school by its id: a URN in England, or the nation and its reference elsewhere (wal-6622001, sco-5244439, ni-1234567)."""
    if len(key) > 24:
        raise HTTPException(422, "That is not a school id.")
    async with request.app.state.engine.connect() as conn:
        s = await S.one(conn, key)
    if s is None:
        raise HTTPException(404, "No school with that id in the lists (they may not be loaded yet).")
    try:
        perf, problems = await asyncio.wait_for(performance(request, s), 40)
    except TimeoutError:
        perf, problems = [], ["Explore Education Statistics did not answer within 40 seconds"]
    lines = [f"{s['name']}: {describe(s)}."]
    for b in perf:
        lines.append(f"{b['title']}, {b['period']}: " + "; ".join(f"{h['label']} {h['value']}" for h in b["headline"]) + ".")
        if b.get("disadvantaged"):
            lines.append("Disadvantaged pupils (those the pupil premium is for): " + "; ".join(f"{h['label']} {h['value']}" for h in b["disadvantaged"]) + ".")
    addr = ", ".join(x for x in (s.get("address"), s.get("town"), s.get("postcode")) if x)
    if s.get("nation") != "eng":
        problems.append("School-by-school results are published as open data for England only.")
    secs = [{"title": f"{b['title']}, {b['period']}", "text": "Explore Education Statistics (DfE).",
             "items": [{"label": h["label"], "text": h["value"] + (f" (disadvantaged pupils: {d['value']})" if (d := next((x for x in b.get("disadvantaged") or [] if x["label"] == h["label"]), None)) else "")}
                       for h in b["headline"]], "conf": "high"} for b in perf]
    if s.get("website"):
        secs.append({"title": "Exam boards", "text": "Which boards it uses for each subject, from its own website (asked when you tap).",
                     "items": [{"label": "Look on the school's website", "text": "", "more": f"/v1/schools/{s['id']}/boards"}]})  # fmt: skip
        secs.append({"title": "Term dates", "text": "Terms, holidays, INSET days and exam dates, from its own website (asked when you tap).",
                     "items": [{"label": "Look on the school's website", "text": "", "more": f"/v1/schools/{s['id']}/calendar"}]})  # fmt: skip
    secs.append({"title": "More about it", "text": addr, "items": [{"label": x["label"], "text": "", "url": x["url"]} for x in links(s)]})
    return {"school": s, "summary": describe(s), "address": addr, "performance": perf, "links": links(s), "sections": secs,
            "problems": problems, "text": " ".join(lines),
            "attribution": f"{G.ATTRIBUTION}; {E.ATTRIBUTION}" if s.get("nation") == "eng" else N.ATTRIBUTION.get(s.get("nation") or "", "")}  # fmt: skip


KEPT_S = {"found": 30 * 86400, "nothing": 2 * 86400, "url": 86400}  # a calendar; an answer with nothing in it; an address not on the register
SLOW = "The school's website took too long to read. Try again later, or look at it yourself."


async def _may_read(request: Request) -> None:
    """At most 30 school sites an hour: this is for one family's schools, not for gathering many."""
    from app.modules.schools.site import BoardError
    from app.ratelimit import SlidingWindowLimiter

    redis = getattr(request.app.state, "redis", None)
    if redis is not None and await SlidingWindowLimiter(redis, "schools-sites", 30, 3600.0).try_acquire() > 0:
        raise BoardError("too many schools' websites have been read in the last hour: try again later")


def _plain_url(url: str) -> str:
    u = url.strip()
    u = u if "://" in u else "https://" + u
    try:
        p = urlparse(u)
        ok = p.scheme in ("http", "https") and "." in (p.hostname or "") and not p.username and not p.password
    except ValueError:
        ok = False
    if not ok or len(u) > 300:
        raise HTTPException(422, "Give the school's web address, such as https://www.school.example.")
    return u


def _url_key(kind: str, url: str) -> str:
    return f"{kind}:url:{hashlib.sha256(url.encode()).hexdigest()[:32]}"


async def _kept(engine: Any, key: str, good: Any) -> Any:
    async with engine.connect() as conn:
        at, body = await S.cache_row(conn, key)
    return dict(body) if body is not None and good(at, body) else None


def _younger(at: Any, seconds: float) -> bool:
    return at is not None and (datetime.now(UTC) - at).total_seconds() < seconds


async def boards_for(engine: Any, s: dict[str, Any], refresh: bool = False, *, obey: bool = False, before: Any = None) -> dict[str, Any]:
    """The school's boards from its website: kept until the next 1 July to 1 October (boards change for a new school year),
    or two days when none were found. `s`: an id (or none, for an address not on the register) and a website."""
    from app.modules.schools import boards as B

    key = f"boards:2:{s['id']}" if s.get("id") else _url_key("boards", s["website"])
    if not refresh:
        got = await _kept(engine, key, lambda at, b: (B.fresh(at, datetime.now(UTC)) and not b.get("partial")) if b.get("summary") and s.get("id") else _younger(at, KEPT_S["nothing" if s.get("id") else "url"]))
        if got is not None:
            return got  # type: ignore[no-any-return]
    if before is not None:
        await before()
    r = B.Reader()
    try:
        got = await r.read(s["website"], obey=obey)
    finally:
        await r.aclose()
    async with engine.begin() as conn:
        await S.cache_put(conn, key, got)
    return got  # type: ignore[no-any-return]


async def calendar_for(engine: Any, s: dict[str, Any], refresh: bool = False, *, before: Any = None) -> dict[str, Any]:
    """The school's term dates from its website: kept 30 days, two when there were none, one for an address not on the register."""
    from app.modules.schools import calendar as C
    from app.modules.schools.site import Site

    key = f"calendar:{s['id']}" if s.get("id") else _url_key("calendar", s["website"])
    if not refresh:
        got = await _kept(engine, key, lambda at, b: _younger(at, KEPT_S["url" if not s.get("id") else "found" if b.get("terms") and not b.get("partial") else "nothing"]))
        if got is not None:
            return got  # type: ignore[no-any-return]
    if before is not None:
        await before()
    site = Site()
    try:
        # Numbers alone (03/04/2027) are read day first for a school on a UK register or with a .uk address.
        british = bool(s.get("id")) or (urlparse(s["website"]).hostname or "").endswith(".uk")
        got = await C.look(site, s["website"], datetime.now(UTC).date(), british=british)
    finally:
        await site.aclose()
    async with engine.begin() as conn:
        await S.cache_put(conn, key, got)
    return got  # type: ignore[no-any-return]


async def refresh_boards(engine: Any) -> dict[str, Any]:
    """In July to October, read again (a few a day) the schools whose boards were asked about before this month's 1st."""
    from app.modules.schools import boards as B

    now = datetime.now(UTC)
    if now.month not in B.REFRESH_MONTHS:
        return {"exam boards": "not the season (July to October)"}
    async with engine.connect() as conn:
        keys = await S.stale_keys(conn, "boards:2:", B.checkpoint(now), B.REFRESH_PER_DAY)
    done, problems = 0, 0
    for k in keys:
        async with engine.connect() as conn:
            s = await S.one(conn, k.split(":", 2)[2])
        if not s or not s.get("website"):
            continue
        try:
            await asyncio.wait_for(boards_for(engine, s, refresh=True, obey=True), 90)
            done += 1
        except (B.BoardError, TimeoutError):
            problems += 1
    return {"exam boards": {"read again": done, "could not read": problems, "waiting": max(0, len(keys) - done - problems)}}


async def _the_school(request: Request, key: str) -> dict[str, Any]:
    if len(key) > 24:
        raise HTTPException(422, "That is not a school id.")
    async with request.app.state.engine.connect() as conn:
        s = await S.one(conn, key)
    if s is None:
        raise HTTPException(404, "No school with that id in the lists (they may not be loaded yet).")
    return s  # type: ignore[no-any-return]


@router.get("/{key}/boards")
async def get_boards(request: Request, key: str, refresh: int = Query(0, ge=0, le=1)) -> dict[str, Any]:
    """Which exam boards the school says it uses, and their codes, read from its own website (no official source says). Kept
    until the next 1 July to 1 October, when boards may change for a new school year; ?refresh=1 reads again."""
    return await _boards_answer(request, await _the_school(request, key), bool(refresh))


async def _boards_answer(request: Request, s: dict[str, Any], refresh: bool) -> dict[str, Any]:
    from app.modules.schools import boards as B

    if not s.get("website"):
        return {"school": s["name"], "boards": [], "text": f"{s['name']} has no website in its government's list, so its exam boards could not be looked up."}
    try:
        got = await asyncio.wait_for(boards_for(request.app.state.engine, s, refresh, before=lambda: _may_read(request)), 65)
    except TimeoutError:
        return {"school": s["name"], "boards": [], "problem": SLOW, "text": SLOW}
    except B.BoardError as exc:
        return {"school": s["name"], "boards": [], "problem": str(exc), "text": f"{s['name']}: {exc}."}
    found = got.get("summary") or []

    def label(f: dict[str, Any]) -> str:
        return f"{f['subject']}{' (' + f['level'] + ')' if f['level'] else ''}"

    def said(f: dict[str, Any]) -> str:
        return ", ".join(f["boards"]) + (f" {'/'.join(f['codes'])}" if f.get("codes") else "")

    if not found:
        textv = (f"{s['name']}'s website ({len(got.get('pages') or [])} pages read) does not name its exam boards for its subjects. "
                 "Its exams officer or the subject pages' specifications would say.")  # fmt: skip
    else:
        textv = f"Found on {s['name']}'s own website (not an official source; check with the school): " + "; ".join(f"{label(f)}: {said(f)}" for f in found) + "."
    return {"school": s["name"], "boards": found, "pages": got.get("pages") or [], "text": textv,
            "sections": [{"title": "Exam boards, from the school's website", "text": "Not an official source: what the school's own pages say.",
                          "items": [{"label": label(f), "text": said(f), "url": f["page"]} for f in found]}] if found else []}  # fmt: skip


EMPTY: dict[str, Any] = {"terms": [], "breaks": [], "inset": [], "notes": [], "unsure": [], "years": [], "pages": [], "documents": []}


@router.get("/{key}/calendar")
async def get_calendar(request: Request, key: str, refresh: int = Query(0, ge=0, le=1)) -> dict[str, Any]:
    """The school's term dates, holidays, INSET days and exam dates, read from its own website (no official source publishes
    them), each with its page and the line it came from; what could not be read safely is under `unsure`. Kept 30 days;
    ?refresh=1 reads again."""
    return await _calendar_answer(request, await _the_school(request, key), bool(refresh))


def _days(r: dict[str, Any]) -> str:
    a = date.fromisoformat(r.get("from") or r["date"])
    b = date.fromisoformat(r.get("to") or a.isoformat())
    return f"{a:%-d %b %Y}" if a == b else f"{a:%-d %b} to {b:%-d %b %Y}"


async def _calendar_answer(request: Request, s: dict[str, Any], refresh: bool) -> dict[str, Any]:
    from app.modules.schools import calendar as C
    from app.modules.schools.site import BoardError

    def no(why: str, problem: bool = True) -> dict[str, Any]:
        return {"school": s["name"], **EMPTY, "calendar": C.plain(EMPTY), "partial": False, "problem": why if problem else None, "text": why, "sections": []}

    if not s.get("website"):
        return no(f"{s['name']} has no website in its government's list, so its term dates could not be looked up.", False)
    try:
        got = await asyncio.wait_for(calendar_for(request.app.state.engine, s, refresh, before=lambda: _may_read(request)), 65)
    except TimeoutError:
        return no(SLOW)
    except BoardError as exc:
        return no(f"{s['name']}: {exc}.")
    parts = [("Terms", [f"{r['name']}: {_days(r)}" for r in got["terms"]]), ("Holidays", [f"{r['name']}: {_days(r)}" for r in got["breaks"]]),
             ("INSET days", [_days(r) for r in got["inset"]]), ("Exams", [f"{r['note']}: {_days(r)}" for r in got["notes"]])]  # fmt: skip
    words = ". ".join(f"{t}: {'; '.join(x)}" for t, x in parts if x)
    papers = got.get("documents") or []
    textv = (f"Found on {s['name']}'s own website (not an official source; check with the school): {words}." if words
             else f"{s['name']}'s website ({len(got['pages'])} pages read) does not give term dates in a way that could be read.")  # fmt: skip
    if got["unsure"]:
        textv += f" {len(got['unsure'])} more could not be read safely."
    if papers:
        textv += " To read yourself: " + ", ".join(p["label"] for p in papers[:6]) + "."
    if got.get("partial"):
        textv += " The site was slow, so not every page was read."
    secs = [{"title": t, "text": "From the school's own pages: check with the school.",
             "items": [{"label": r.get("name") or r.get("note"), "text": _days(r), "url": r["page"]} for r in got[k]]}
            for t, k in (("Terms", "terms"), ("Holidays", "breaks"), ("INSET days", "inset"), ("Exams", "notes")) if got[k]]  # fmt: skip
    if got["unsure"]:
        secs.append({"title": "Not sure", "text": "These look like dates but could not be read safely.", "items": [{"label": u["line"], "text": u["why"], "url": u["page"]} for u in got["unsure"]]})
    if papers:
        secs.append({"title": "To read yourself", "text": "", "items": [{"label": p["label"], "text": p["kind"], "url": p["url"]} for p in papers]})
    return {"school": s["name"], **{k: got[k] for k in EMPTY}, "calendar": C.plain(got), "partial": bool(got.get("partial")), "problem": None, "text": textv, "sections": secs}


# --- Tell me about (the subject.sections point) --------------------------------------------------------------------


async def subject_sections(request: Any, kind: str, about: dict[str, Any]) -> list[dict[str, Any]]:
    """Schools around a place."""
    if kind != "place" or about.get("lat") is None:
        return []
    async with request.app.state.engine.connect() as conn:
        rows = await S.near(conn, float(about["lat"]), float(about["lon"]), NEAR_KM, 10)
    if not rows:
        return []
    return [{"title": f"Schools within {NEAR_KM:g} km", "text": source_words(rows),
             "items": [_item(r) for r in rows],
             "conf": "high"}]  # fmt: skip


# --- the weekly register sync ------------------------------------------------------------------------------------------


async def schools_sync(ctx: dict[str, Any]) -> Any:
    """Daily; fetches each nation's list only when it is missing or a week old."""

    async def run() -> Any:
        out = await SY.sync_all(ctx["engine"])
        out.update(await F.sync(ctx["engine"]))  # pupil premium and Pupil Development Grant, monthly
        out.update(await refresh_boards(ctx["engine"]))  # exam boards already asked about, July to October
        return out

    return await tracked(ctx["engine"], "schools_sync", run)
