"""Home and life: the household's recurring jobs, who does them, and who did them.

    GET    /v1/household                     every job with when it is due, for whom, and who did it last
    POST   /v1/household/jobs                a new job;  PUT /jobs/{id} change it;  DELETE /jobs/{id}
    POST   /v1/household/jobs/{id}/done      ticked off, by whoever is acting (or "someone"), with an optional note
    POST   /v1/household/jobs/{id}/skip      not this time (counts as covered, marked skipped)
    POST   /v1/household/jobs/{id}/undo      the last tick or skip taken back (within a day)
    GET    /v1/household/jobs/{id}/history   each time it was done or skipped
    GET    /v1/household/starters            the starter library;  POST /starters adds the ones chosen
    GET    /v1/household/rooms               each room, its people and the cleaning jobs it could have
    PUT    /v1/household/rooms/{id}          the people who look after a room (they do its jobs unless a job names others)
    POST   /v1/household/rooms/{id}/cleaning cleaning jobs added for a room, each with how often
    GET/PUT /v1/household/settings           the hour reminders go out

Jobs other modules already know (a car's MOT and tax, at the household.due point) join the list by themselves: they
can be assigned, notified and ticked off ("booked"), and come back when the source's date moves on.

People are the core's (app.people): a job keeps only their opaque ids. Who ticked a job off is whoever is acting
(signed in through Tailscale); when that cannot be told it is recorded as "someone".
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.auth import require_token
from app.config import get_settings
from app.jobs import QUIET, tracked
from app.modules.household import rules as R
from app.modules.household.starters import AREAS, CLEANING, OFTEN, STARTERS, TICKS, suits

log = logging.getLogger("wa.household")
router = APIRouter(prefix="/v1/household", tags=["household"], dependencies=[Depends(require_token)])
SETTINGS_KEY = "household.settings"
DEFAULTS: dict[str, Any] = {"remind_hour": 8}
NOTIFY = ("none", "due", "lead")
UNDO_S = 86400
SOMEONE = "someone"


def _tz() -> ZoneInfo:
    return ZoneInfo(get_settings().local_tz)


def _today() -> date:
    return datetime.now(_tz()).date()


async def settings(conn: Any) -> dict[str, Any]:
    v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": SETTINGS_KEY})).scalar()
    v = json.loads(v) if isinstance(v, str) else v
    return {**DEFAULTS, **(v or {})}


async def _people(engine: Any) -> dict[str, str]:
    from app.people import everyone

    try:
        return {p.id: p.name for p in await everyone(engine)}
    except Exception:  # no people table yet: nobody to assign to
        log.info("household: the people could not be read", exc_info=True)
        return {}


async def _who(request: Request) -> str | None:
    from app.people import current_person

    p = await current_person(request)
    return p.id if p else None


async def _listed(engine: Any) -> list[dict[str, Any]]:
    from app import rooms as core_rooms

    try:
        return await core_rooms.listing(engine)
    except Exception:  # no rooms synced yet
        log.info("household: the rooms could not be read", exc_info=True)
        return []


def _top(area_id: str, into: dict[str, str | None]) -> str:
    """The room an area is part of now: itself, or the room it was merged into on the Rooms page (followed through)."""
    seen = set()
    while into.get(area_id) and area_id not in seen:
        seen.add(area_id)
        area_id = into[area_id] or area_id
    return area_id


async def rooms(engine: Any) -> dict[str, dict[str, Any]]:
    """The home's rooms as the Rooms page has them: Home Assistant's areas, with any merged into another (a "Downstairs
    loo" and a "Ground floor loo" that are the same room) as one, under the room kept. Each with its people and the
    names of the areas it takes in (`also`)."""
    listed = await _listed(engine)
    into = {r["area_id"]: r.get("merged_into") for r in listed}
    async with engine.connect() as conn:
        owners = {a: list(p or []) for a, p in await conn.execute(text("SELECT area_id, people FROM household_room"))}
    out = {r["area_id"]: {"id": r["area_id"], "name": r["name"], "floor": r.get("floor"), "people": owners.get(r["area_id"], []),
                          "also": []} for r in listed if not r.get("merged_into")}  # fmt: skip
    for r in listed:
        top = _top(r["area_id"], into)
        if r.get("merged_into") and top in out:
            out[top]["also"].append(r["name"])
            if not out[top]["people"] and owners.get(r["area_id"]):  # people given to it before it was merged
                out[top]["people"] = owners[r["area_id"]]
    return out


async def _where(engine: Any) -> dict[str, dict[str, Any]]:
    """The rooms, also under the id of each area merged into one (a job given the area before the merge finds its room)."""
    out = await rooms(engine)
    for area, top in (await room_of(engine)).items():
        if area != top and top in out:
            out.setdefault(area, out[top])
    return out


async def room_of(engine: Any) -> dict[str, str]:
    """Every area (merged or not) to the room it counts as now."""
    listed = await _listed(engine)
    into = {r["area_id"]: r.get("merged_into") for r in listed}
    return {a: _top(a, into) for a in into}


# --- the jobs as they are now ------------------------------------------------------------------------------------------


def _last_done(job: dict[str, Any], last: dict[str, Any] | None) -> date | None:
    """What the rule counts from: the day it was done (a rule from when it was done) or the due day the tick covered."""
    if not last:
        return None
    if job["rule"].get("from") == "schedule" or "once" in job["rule"]:
        return last["for_due"]
    return last["at"].astimezone(_tz()).date()


def _by_name(by: str | None, people: dict[str, str]) -> str:
    """Who did it: a person's name, "someone" when it could not be told, or World Assistant when it ticked itself."""
    if not by:
        return SOMEONE
    if by.startswith("auto:"):
        return "World Assistant (" + by.split(":", 1)[1] + ")"
    return people.get(by, "(no longer here)")


def shape(job: dict[str, Any], last: dict[str, Any] | None, people: dict[str, str], today: date,
          rooms: dict[str, dict[str, Any]] | None = None) -> dict[str, Any]:  # fmt: skip
    """A job as the page and the tools show it: due, status, for whom now, and the last time it was done. A room's job
    nobody is named for is for the room's people."""
    rule = job["rule"]
    due = R.next_due(rule, _last_done(job, last), today, created=job["created_at"].astimezone(_tz()).date())
    covered = "once" in rule and last is not None and last["for_due"] >= due  # a one-off (or a source's date) is done
    assignees = list(job["assignees"] or [])
    room = (rooms or {}).get(job.get("room") or "")  # a merged area's id points at the room it is part of
    base = assignees or (room["people"] if room else [])
    now_for = [base[job["turn"] % len(base)]] if job["rotate"] and base else base
    return {
        "id": job["id"], "title": job["title"], "area": job["area"], "area_name": AREAS.get(job["area"], job["area"]),
        "room": job.get("room"), "room_name": room["name"] if room else None, "from_room": bool(room and not assignees and base),
        "notes": job["notes"], "rule": rule, "rule_words": R.words(rule), "lead_days": job["lead_days"],
        "assignees": [{"id": a, "name": people.get(a, "(no longer here)")} for a in assignees],
        "now_for": [{"id": a, "name": people.get(a, "(no longer here)")} for a in now_for],
        "rotate": job["rotate"], "notify": job["notify"], "active": job["active"], "source": job["source"], "link": job["link"],
        "ticks_when": job.get("ticks_when"),
        "due": due.isoformat(), "days": (due - today).days, "status": "done" if covered else R.status(due, today, job["lead_days"]),
        "last": None if not last else {"at": last["at"].isoformat(), "by": last["by_person"],
                                       "by_name": _by_name(last["by_person"], people),
                                       "note": last["note"], "skipped": last["skipped"], "for_due": last["for_due"].isoformat()},
    }  # fmt: skip


async def _jobs(conn: Any, only: str | None = None) -> list[dict[str, Any]]:
    rows = (await conn.execute(text(
        "SELECT j.*, d.at AS d_at, d.by_person AS d_by, d.for_due AS d_for, d.note AS d_note, d.skipped AS d_skipped "
        "FROM household_job j LEFT JOIN LATERAL (SELECT * FROM household_done x WHERE x.job = j.id ORDER BY x.at DESC LIMIT 1) d ON true "
        "WHERE CAST(:id AS text) IS NULL OR j.id = :id ORDER BY j.title"), {"id": only})).mappings().all()  # fmt: skip
    out = []
    for r in rows:
        job = {k: r[k] for k in ("id", "title", "area", "notes", "rule", "lead_days", "assignees", "rotate", "turn", "notify",
                                 "active", "source", "source_key", "link", "ticks_when", "created_at", "room")}  # fmt: skip
        if isinstance(job["rule"], str):
            job["rule"] = json.loads(job["rule"])
        last = ({"at": r["d_at"], "by_person": r["d_by"], "for_due": r["d_for"], "note": r["d_note"], "skipped": r["d_skipped"]}
                if r["d_at"] else None)  # fmt: skip
        out.append({"job": job, "last": last})
    return out


async def sources(engine: Any) -> None:
    """Bring in what other modules know is due (household.due), as jobs that can be assigned, notified and ticked; a
    date that moves on (a new MOT expiry) moves the job on with it, and one no longer offered is put away."""
    from app.modules import registry

    offered: dict[str, dict[str, Any]] = {}
    for module_id, fn in registry.provided("household.due"):
        try:
            for item in await fn(engine):
                if item.get("due"):
                    offered[f"{module_id}:{item['key']}"] = {**item, "source": module_id}
        except Exception:  # one module failing must not stop the list
            log.warning("household: %s's due items were not read", module_id, exc_info=True)
    async with engine.begin() as conn:
        for key, it in offered.items():
            await conn.execute(text(
                "INSERT INTO household_job (id, title, area, rule, lead_days, source, source_key, link) "
                "VALUES (:id, :t, :a, CAST(:r AS jsonb), :lead, :s, :k, :link) "
                "ON CONFLICT (source_key) DO UPDATE SET title = EXCLUDED.title, rule = EXCLUDED.rule, link = EXCLUDED.link, active = true"),
                {"id": uuid.uuid4().hex[:12], "t": it["title"][:200], "a": it.get("area") or "home",
                 "r": json.dumps({"once": str(it["due"])[:10]}), "lead": int(it.get("lead_days") or 30), "s": it["source"], "k": key,
                 "link": it.get("link")})  # fmt: skip
        await conn.execute(text("UPDATE household_job SET active = false WHERE source IS NOT NULL AND NOT (source_key = ANY(:k))"),
                           {"k": list(offered)})  # fmt: skip


def checks() -> dict[str, tuple[str, str, Any]]:
    """The ways a job can tick itself off (the household.checks point): name -> (module, words, check)."""
    from app.modules import registry

    out: dict[str, tuple[str, str, Any]] = {}
    for module_id, offered in registry.provided("household.checks"):
        for name, (words, fn) in dict(offered).items():
            out.setdefault(name, (module_id, words, fn))
    return out


def covers(job: dict[str, Any], due: date) -> tuple[date, date]:
    """The days a self-ticking job's due date looks after: from the day after it to the next one (a menu planned on
    Sunday for Monday to Wednesday, when it is next planned on Wednesday)."""
    nxt = R.next_due(job["rule"], due, due)
    return due + timedelta(days=1), max(due + timedelta(days=1), nxt)


async def self_ticks(engine: Any, rows: list[dict[str, Any]], people: dict[str, str], today: date) -> bool:
    """Tick off the jobs whose check now says done (planned early counts: anything coming up, due or overdue)."""
    found = checks()
    ticked = False
    for r in rows:
        job = r["job"]
        name = job.get("ticks_when")
        if not name or not job["active"] or name not in found:
            continue
        s = shape(job, r["last"], people, today)
        if s["status"] not in ("soon", "today", "overdue"):
            continue
        module_id, _words, fn = found[name]
        start, end = covers(job, date.fromisoformat(s["due"]))
        try:
            res = await fn(engine, start, end)
        except Exception:  # a source that cannot be asked leaves the job to be ticked by hand
            log.info("household: the %s check for %s could not be asked", name, job["id"], exc_info=True)
            continue
        if res.get("done"):
            async with engine.begin() as conn:
                await conn.execute(text("INSERT INTO household_done (job, by_person, for_due, note) VALUES (:j, :b, :f, :n)"),
                                   {"j": job["id"], "b": "auto:" + module_id, "f": date.fromisoformat(s["due"]), "n": res.get("words")})  # fmt: skip
            ticked = True
    return ticked


async def overview(engine: Any, today: date | None = None, refresh: bool = True) -> dict[str, Any]:
    today = today or _today()
    if refresh:
        await sources(engine)
    people, where = await _people(engine), await _where(engine)
    async with engine.connect() as conn:
        rows = await _jobs(conn)
        st = await settings(conn)
    if refresh and await self_ticks(engine, rows, people, today):
        async with engine.connect() as conn:
            rows = await _jobs(conn)
    jobs = [shape(r["job"], r["last"], people, today, where) for r in rows]
    order = {"overdue": 0, "today": 1, "soon": 2, "later": 3, "done": 4}
    jobs.sort(key=lambda j: (not j["active"], order[j["status"]], j["due"], j["title"].lower()))
    return {"jobs": jobs, "people": [{"id": k, "name": v} for k, v in people.items()], "areas": AREAS, "settings": st,
            "today": today.isoformat(), "checks": {k: v[1] for k, v in checks().items()},
            "rooms": [{**r, "people": [{"id": i, "name": people.get(i, "(no longer here)")} for i in r["people"]]}
                      for k, r in where.items() if k == r["id"]],
            "often": {k: {"label": label, "rule": rule} for k, (label, rule) in OFTEN.items()}}  # fmt: skip


@router.get("")
async def get_overview(request: Request) -> dict[str, Any]:
    d = await overview(request.app.state.engine)
    d["me"] = await _who(request)
    return d


# --- changing jobs -------------------------------------------------------------------------------------------------------


class JobIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    area: str = Field("home", max_length=40)
    notes: str | None = Field(None, max_length=2000)
    rule: dict[str, Any]
    lead_days: int = Field(2, ge=0, le=120)
    assignees: list[str] = Field(default_factory=list, max_length=20)
    rotate: bool = False
    notify: str = Field("due", pattern="^(none|due|lead)$")
    active: bool = True
    ticks_when: str | None = Field(None, max_length=40, description="a way it ticks itself off (GET /v1/household: checks)")
    room: str | None = Field(None, max_length=200, description="a room's id (GET /v1/household: rooms); its people do it unless assignees are given")


def _rule(rule: dict[str, Any]) -> dict[str, Any]:
    """A rule as given, checked; one on a schedule with no start starts today."""
    if rule.get("from") == "schedule" and not rule.get("start"):
        rule = {**rule, "start": _today().isoformat()}
    try:
        return R.check(rule)
    except (R.RuleError, TypeError, ValueError) as exc:
        raise HTTPException(422, f"how it repeats: {exc}") from exc


async def _check_people(engine: Any, ids: list[str]) -> list[str]:
    known = await _people(engine)
    unknown = [i for i in ids if i not in known]
    if unknown:
        raise HTTPException(422, "assign only to people on the People page")
    return list(dict.fromkeys(ids))


def _ticks(name: str | None) -> str | None:
    if name and name not in checks():
        raise HTTPException(422, "ticks itself when: one of " + (", ".join(checks()) or "none (no module offers one)"))
    return name or None


async def _room(engine: Any, room: str | None) -> str | None:
    """A room's id as kept: an area merged into another is that room."""
    if not room:
        return None
    hit = (await _where(engine)).get(room)
    if hit is None:
        raise HTTPException(422, "room: one of the rooms World Assistant knows (the Rooms page)")
    return str(hit["id"])


async def _one(request: Request, job_id: str) -> dict[str, Any]:
    engine = request.app.state.engine
    async with engine.connect() as conn:
        rows = await _jobs(conn, job_id)
    if not rows:
        raise HTTPException(404, "no such job")
    return shape(rows[0]["job"], rows[0]["last"], await _people(engine), _today(), await _where(engine))


@router.post("/jobs", status_code=201)
async def add_job(request: Request, body: JobIn) -> dict[str, Any]:
    engine = request.app.state.engine
    rule, people = _rule(body.rule), await _check_people(engine, body.assignees)
    room, jid = await _room(engine, body.room), uuid.uuid4().hex[:12]
    async with engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO household_job (id, title, area, notes, rule, lead_days, assignees, rotate, notify, active, ticks_when, room, created_by) "
            "VALUES (:id, :t, :a, :n, CAST(:r AS jsonb), :l, :p, :rot, :no, :act, :tw, :room, :by)"),
            {"id": jid, "t": body.title.strip(), "a": body.area, "n": body.notes, "r": json.dumps(rule), "l": body.lead_days,
             "p": people, "rot": body.rotate, "no": body.notify, "act": body.active, "tw": _ticks(body.ticks_when), "room": room,
             "by": await _who(request)})  # fmt: skip
    return await _one(request, jid)


@router.put("/jobs/{job_id}")
async def change_job(request: Request, job_id: str, body: JobIn) -> dict[str, Any]:
    engine = request.app.state.engine
    rule, people = _rule(body.rule), await _check_people(engine, body.assignees)
    room = await _room(engine, body.room)
    async with engine.begin() as conn:
        src = (await conn.execute(text("SELECT source FROM household_job WHERE id = :id"), {"id": job_id})).first()
        if src is None:
            raise HTTPException(404, "no such job")
        if src[0]:  # a job another module keeps: its title and date are the source's; who, how and when to remind are ours
            await conn.execute(text("UPDATE household_job SET notes = :n, lead_days = :l, assignees = :p, rotate = :rot, notify = :no "
                                    "WHERE id = :id"),
                               {"id": job_id, "n": body.notes, "l": body.lead_days, "p": people, "rot": body.rotate, "no": body.notify})  # fmt: skip
        else:
            await conn.execute(text(
                "UPDATE household_job SET title = :t, area = :a, notes = :n, rule = CAST(:r AS jsonb), lead_days = :l, assignees = :p, "
                "rotate = :rot, notify = :no, active = :act, ticks_when = :tw, room = :room WHERE id = :id"),
                {"id": job_id, "t": body.title.strip(), "a": body.area, "n": body.notes, "r": json.dumps(rule), "l": body.lead_days,
                 "p": people, "rot": body.rotate, "no": body.notify, "act": body.active, "tw": _ticks(body.ticks_when), "room": room})  # fmt: skip
    return await _one(request, job_id)


@router.delete("/jobs/{job_id}", status_code=204)
async def delete_job(request: Request, job_id: str) -> None:
    async with request.app.state.engine.begin() as conn:
        src = (await conn.execute(text("SELECT source FROM household_job WHERE id = :id"), {"id": job_id})).first()
        if src is None:
            raise HTTPException(404, "no such job")
        if src[0]:
            raise HTTPException(409, "this one comes from another module: switch its reminders off instead")
        await conn.execute(text("DELETE FROM household_job WHERE id = :id"), {"id": job_id})


# --- ticking off -------------------------------------------------------------------------------------------------------


class DoneIn(BaseModel):
    note: str | None = Field(None, max_length=500)
    by: str | None = Field(None, max_length=80, description="who did it (a person's id), when the caller cannot be told; "
                                                             "a signed-in person is always recorded as themselves")


async def _mark(request: Request, job_id: str, note: str | None, skipped: bool, by: str | None = None) -> dict[str, Any]:
    job = await _one(request, job_id)
    if job["status"] == "done":
        raise HTTPException(409, "already done")
    who = await _who(request)
    if who is None and by:  # told who did it (an assistant that cannot be signed in): someone on the People page
        who = (await _check_people(request.app.state.engine, [by]))[0]
    async with request.app.state.engine.begin() as conn:
        await conn.execute(text("INSERT INTO household_done (job, by_person, for_due, note, skipped) VALUES (:j, :b, :f, :n, :s)"),
                           {"j": job_id, "b": who, "f": date.fromisoformat(job["due"]), "n": note, "s": skipped})  # fmt: skip
        if job["rotate"]:  # the next person's turn
            await conn.execute(text("UPDATE household_job SET turn = turn + 1 WHERE id = :id"), {"id": job_id})
    return await _one(request, job_id)


@router.post("/jobs/{job_id}/done")
async def done(request: Request, job_id: str, body: DoneIn | None = None) -> dict[str, Any]:
    """Ticked off by whoever is acting; "someone" when that cannot be told."""
    return await _mark(request, job_id, body.note if body else None, skipped=False, by=body.by if body else None)


@router.post("/jobs/{job_id}/skip")
async def skip(request: Request, job_id: str, body: DoneIn | None = None) -> dict[str, Any]:
    return await _mark(request, job_id, body.note if body else None, skipped=True)


def _now() -> datetime:
    return datetime.now(UTC)


@router.post("/jobs/{job_id}/undo")
async def undo(request: Request, job_id: str) -> dict[str, Any]:
    async with request.app.state.engine.begin() as conn:
        last = (await conn.execute(text("SELECT id, at FROM household_done WHERE job = :j ORDER BY at DESC LIMIT 1"), {"j": job_id})).first()
        if last is None or (_now() - last.at).total_seconds() > UNDO_S:
            raise HTTPException(409, "nothing done in the last day to take back")
        await conn.execute(text("DELETE FROM household_done WHERE id = :id"), {"id": last.id})
        rot = (await conn.execute(text("SELECT rotate FROM household_job WHERE id = :id"), {"id": job_id})).scalar()
        if rot:
            await conn.execute(text("UPDATE household_job SET turn = greatest(turn - 1, 0) WHERE id = :id"), {"id": job_id})
    return await _one(request, job_id)


@router.get("/jobs/{job_id}/history")
async def history(request: Request, job_id: str) -> dict[str, Any]:
    engine = request.app.state.engine
    people = await _people(engine)
    async with engine.connect() as conn:
        rows = (await conn.execute(text("SELECT at, by_person, for_due, note, skipped FROM household_done WHERE job = :j ORDER BY at DESC LIMIT 100"),
                                   {"j": job_id})).mappings().all()  # fmt: skip
    return {"history": [{"at": r["at"].isoformat(), "by_name": _by_name(r["by_person"], people),
                         "for_due": r["for_due"].isoformat(), "note": r["note"], "skipped": r["skipped"]} for r in rows]}  # fmt: skip


# --- the starter library and settings ----------------------------------------------------------------------------------


@router.get("/starters")
async def starters(request: Request) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        have = {r[0].lower() for r in await conn.execute(text("SELECT title FROM household_job WHERE room IS NULL"))}
    return {"starters": [{"key": k, "title": t, "area": a, "area_name": AREAS[a], "rule_words": R.words(_start(rule, _today())),
                          "often": _often_of(rule), "added": t.lower() in have} for k, t, a, rule, _lead in STARTERS]}  # fmt: skip


def _often_of(rule: dict[str, Any]) -> str | None:
    """The quick choice a rule is, if it is one (so the page can offer it to change)."""
    return next((k for k, (_label, r) in OFTEN.items() if r == rule), None)


def _start(rule: dict[str, Any], today: date) -> dict[str, Any]:
    """A starter's rule made concrete: a yearly date ("01-31") becomes its next such day; a schedule starts today."""
    rule = dict(rule)
    md = rule.pop("month_day", None)
    if md:
        m, d = (int(x) for x in md.split("-"))
        nxt = date(today.year, m, d)
        rule["start"] = (nxt if nxt >= today else date(today.year + 1, m, d)).isoformat()
    elif rule.get("from") == "schedule" and "start" not in rule:
        rule["start"] = today.isoformat()
    return R.check(rule)


class StartersIn(BaseModel):
    keys: list[str] = Field(..., min_length=1, max_length=len(STARTERS))
    assignees: list[str] = Field(default_factory=list, max_length=20)
    often: dict[str, str] = Field(default_factory=dict, description="a starter's key to how often instead (GET /v1/household: often)")


def _often(key: str) -> dict[str, Any]:
    if key not in OFTEN:
        raise HTTPException(422, "how often: one of " + ", ".join(OFTEN))
    return dict(OFTEN[key][1])


@router.post("/starters")
async def add_starters(request: Request, body: StartersIn) -> dict[str, Any]:
    engine = request.app.state.engine
    people = await _check_people(engine, body.assignees)
    chosen = [s for s in STARTERS if s[0] in set(body.keys)]
    changed = {k: _often(v) for k, v in body.often.items() if v}
    today, who = _today(), await _who(request)
    async with engine.begin() as conn:
        have = {r[0].lower() for r in await conn.execute(text("SELECT title FROM household_job WHERE room IS NULL"))}
        added = 0
        can = checks()
        for key, title, area, rule, lead in chosen:
            if title.lower() in have:
                continue
            ticks = TICKS.get(key) if TICKS.get(key) in can else None
            await conn.execute(text(
                "INSERT INTO household_job (id, title, area, rule, lead_days, assignees, ticks_when, created_by) "
                "VALUES (:id, :t, :a, CAST(:r AS jsonb), :l, :p, :tw, :by)"),
                {"id": uuid.uuid4().hex[:12], "t": title, "a": area, "r": json.dumps(_start(changed.get(key, rule), today)), "l": lead, "p": people,
                 "tw": ticks, "by": who})  # fmt: skip
            added += 1
    return {"added": added}


# --- rooms: who looks after each, and its cleaning ---------------------------------------------------------------------------


async def _known_room(engine: Any, area_id: str) -> dict[str, Any]:
    room = (await _where(engine)).get(area_id)
    if room is None:
        raise HTTPException(404, "no such room (rooms come from Home Assistant's areas, on the Rooms page)")
    return room


@router.get("/rooms")
async def get_rooms(request: Request) -> dict[str, Any]:
    """Each room, its people and the cleaning jobs it could have (suggested ones are those that suit it by name)."""
    engine = request.app.state.engine
    people, where, of = await _people(engine), await rooms(engine), await room_of(engine)
    async with engine.connect() as conn:
        have = {(of.get(r, r), t.lower()) for r, t in await conn.execute(text("SELECT room, title FROM household_job WHERE room IS NOT NULL"))}
    return {"rooms": [{**r, "people": [{"id": i, "name": people.get(i, "(no longer here)")} for i in r["people"]],
                       "cleaning": [{"key": k, "title": t, "often": o, "suggested": suits((k, t, o, w), r["name"], *r["also"]),
                                     "added": (r["id"], t.lower()) in have} for k, t, o, w in CLEANING]}
                      for r in where.values()],
            "often": {k: label for k, (label, _rule) in OFTEN.items()}}  # fmt: skip


class RoomIn(BaseModel):
    people: list[str] = Field(default_factory=list, max_length=20)


@router.put("/rooms/{area_id}")
async def put_room(request: Request, area_id: str, body: RoomIn) -> dict[str, Any]:
    engine = request.app.state.engine
    area_id = (await _known_room(engine, area_id))["id"]
    people = await _check_people(engine, body.people)
    async with engine.begin() as conn:
        await conn.execute(text("INSERT INTO household_room (area_id, people, updated_at) VALUES (:a, :p, now()) "
                                "ON CONFLICT (area_id) DO UPDATE SET people = EXCLUDED.people, updated_at = now()"),
                           {"a": area_id, "p": people})  # fmt: skip
    return {"room": area_id, "people": people}


class CleaningTask(BaseModel):
    key: str = Field(..., max_length=40)
    often: str | None = Field(None, max_length=40, description="how often instead of the task's usual (GET /v1/household: often)")


class CleaningIn(BaseModel):
    tasks: list[CleaningTask] = Field(..., min_length=1, max_length=len(CLEANING))


@router.post("/rooms/{area_id}/cleaning")
async def add_cleaning(request: Request, area_id: str, body: CleaningIn) -> dict[str, Any]:
    """Cleaning jobs for a room, for the room's people (unless changed afterwards); one already there is left alone."""
    engine = request.app.state.engine
    area_id = (await _known_room(engine, area_id))["id"]
    of = await room_of(engine)
    tasks = {t[0]: t for t in CLEANING}
    unknown = [t.key for t in body.tasks if t.key not in tasks]
    if unknown:
        raise HTTPException(422, "cleaning: one of " + ", ".join(tasks))
    for t in body.tasks:
        _often(t.often or tasks[t.key][2])
    today, who, added = _today(), await _who(request), 0
    async with engine.begin() as conn:
        have = {t.lower() for r, t in await conn.execute(text("SELECT room, title FROM household_job WHERE room IS NOT NULL")) if of.get(r, r) == area_id}
        for t in body.tasks:
            _key, title, often, _w = tasks[t.key]
            if title.lower() in have:
                continue
            await conn.execute(text(
                "INSERT INTO household_job (id, title, area, rule, lead_days, room, created_by) "
                "VALUES (:id, :t, 'home', CAST(:r AS jsonb), :l, :room, :by)"),
                {"id": uuid.uuid4().hex[:12], "t": title, "r": json.dumps(_start(_often(t.often or often), today)),
                 "l": 0 if (t.often or often) in ("daily", "2days") else 1, "room": area_id, "by": who})  # fmt: skip
            have.add(title.lower())
            added += 1
    return {"added": added}


class SettingsIn(BaseModel):
    remind_hour: int = Field(8, ge=5, le=22)


@router.get("/settings")
async def get_settings_(request: Request) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        return await settings(conn)


@router.put("/settings")
async def put_settings(request: Request, body: SettingsIn) -> dict[str, Any]:
    st = {**DEFAULTS, **body.model_dump()}
    async with request.app.state.engine.begin() as conn:
        await conn.execute(text("INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
                                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
                           {"k": SETTINGS_KEY, "v": json.dumps(st)})  # fmt: skip
    return st


# --- reminders ---------------------------------------------------------------------------------------------------------


def reminders(jobs: list[dict[str, Any]], today: date) -> list[tuple[str, dict[str, Any], str]]:
    """(key, job, what) for each reminder due today: a lead-time warning the day it comes into view, the day it is due,
    and each day it is overdue. The key makes each one go once."""
    out = []
    for j in jobs:
        if not j["active"] or j["notify"] == "none" or j["status"] in ("done", "later"):
            continue
        if j["status"] == "overdue":
            out.append((f"household:{j['id']}:{j['due']}:overdue:{today.isoformat()}", j, "overdue"))
        elif j["status"] == "today":
            out.append((f"household:{j['id']}:{j['due']}:today", j, "today"))
        elif j["notify"] == "lead" and j["days"] == j["lead_days"]:
            out.append((f"household:{j['id']}:{j['due']}:lead", j, "lead"))
    return out


def message(j: dict[str, Any], what: str) -> tuple[str, str]:
    due = date.fromisoformat(j["due"]).strftime("%a %-d %b")
    when = {"overdue": f"overdue since {due}", "today": "due today", "lead": f"due {due}, in {j['days']} days"}[what]
    who = ", ".join(p["name"] for p in j["now_for"])
    body = f"{j['title']}: {when}." + (f" ({who}.)" if who else "") + " Tick it off on the Home and life page when it is done."
    return j["title"], body


async def remind(engine: Any, now: datetime | None = None) -> dict[str, Any]:
    from app import notify

    now = (now or datetime.now(UTC)).astimezone(_tz())
    async with engine.connect() as conn:
        st = await settings(conn)
    if now.hour != int(st["remind_hour"]):
        return {"not_yet": f"reminders go at {st['remind_hour']:02d}:00"}
    d = await overview(engine, now.date())
    sent = 0
    for key, j, what in reminders(d["jobs"], now.date()):
        title, body = message(j, what)
        for p in j["now_for"] or [None]:  # each person's own topic; the household's when nobody is assigned
            r = await notify.send(engine, "household", key + (f":{p['id']}" if p else ""), title, body, priority=4 if what == "overdue" else 3,
                                  tags=["house"], person=p["id"] if p else None, click=notify_link())  # fmt: skip
            sent += bool(r.get("sent"))
    return {"sent": sent}


def notify_link() -> str | None:
    from app.notify_jobs import page_link

    return page_link("/household")


async def household_remind(ctx: dict[str, Any]) -> Any:
    """Each hour: at the household's reminder hour, what is due today, overdue, or coming into view."""
    return await tracked(ctx["engine"], "household_remind", lambda: remind(ctx["engine"]), record_every=QUIET)


async def due_soon(engine: Any, person: str | None, days: int = 7, room: str | None = None) -> list[dict[str, Any]]:
    """For the assistant: what is overdue or due within `days`, for one person (with what nobody is assigned) or all."""
    d = await overview(engine)
    out = [j for j in d["jobs"] if j["active"] and j["status"] != "done" and j["days"] <= days]
    if person:
        out = [j for j in out if not j["now_for"] or any(p["id"] == person for p in j["now_for"])]
    if room:
        out = [j for j in out if j.get("room") == room]
    return out


async def home_today(engine: Any, who: str | None, start: date, days: int) -> list[dict[str, Any]]:
    """For Home: the jobs due or overdue for this person (or for nobody in particular), and those due in the days shown."""
    out = []
    for j in (await overview(engine, start, refresh=False))["jobs"]:
        mine = not who or not j["now_for"] or who in [p["id"] for p in j["now_for"]]
        if not j["active"] or not mine or j["status"] == "done":
            continue
        link = j["link"] if str(j["link"] or "").startswith("/") else "/household"
        if j["days"] <= 0:
            out.append({"day": None, "what": j["title"], "note": "due today" if j["days"] == 0 else f"{-j['days']} day{'' if j['days'] == -1 else 's'} late", "link": link})
        elif j["days"] < days:
            out.append({"day": j["due"], "what": j["title"], "note": "to do", "link": link})
    return out
