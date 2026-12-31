"""What Home shows: what needs you, then today and tomorrow (GET /v1/home).

The core has two lines of its own (a bank holiday or a day off school; for an administrator, what the self-check found).
Everything else comes from the switched-on modules at the `home.today` point, all asked at once and none waited for longer
than a few seconds: one that is slow or fails is named as missing, never left out in silence.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from app import bankholidays, clock
from app.auth import require_token

log = logging.getLogger("wa.home")
router = APIRouter(prefix="/v1/home", tags=["home"], dependencies=[Depends(require_token)])
WAIT_S = 5.0
DAYS = 2  # today and tomorrow
MOST = 12  # things that need you, before "and N more"


async def _days_off(engine: Any, who: str | None, start: date, days: int) -> list[dict[str, Any]]:
    """Bank holidays, and the weekdays a child here is off school."""
    from app.people import profiles, schools, store

    await bankholidays.ensure(engine)
    async with engine.connect() as conn:
        prof = await profiles.all_profiles(conn)
        here = {str(p["id"]) for p in await store.all_people(conn) if not p["disabled_at"]}
        sch = await schools.all_schools(conn)
    attended = {v.get("school_id") for k, v in prof.items() if k in here and v.get("kind") == "child"}
    out: list[dict[str, Any]] = []
    for d in (start + timedelta(days=i) for i in range(days)):
        if bh := bankholidays.name_of(d):
            out.append({"day": d.isoformat(), "what": bh, "note": "bank holiday"})
            continue
        for x in sch:
            open_, why = schools.school_day(d, x["calendar"])
            if x["id"] in attended and not open_ and d.weekday() < 5:
                out.append({"day": d.isoformat(), "what": f"No school at {x['name']}", "note": why})
    return out


async def _faults(redis: Any) -> list[dict[str, Any]]:
    """What the self-check last found wrong. It is read, never run, from here."""
    from app.watchdog import LAST

    raw = await redis.get(LAST)
    return [{"day": None, "what": p["text"], "link": "/logs", "admin": True} for p in (json.loads(raw).get("problems") or [])] if raw else []


def arrange(items: list[dict[str, Any]], start: date, days: int, *, admin: bool, pages: frozenset[str] | None) -> dict[str, Any]:
    """The items sorted into what needs you and each day. Left out: what is for an administrator when this is not one, and
    what lives on an optional page this person does not have (`pages`: the ones they have, None for all). Pure."""
    from app.pagestyle import EXTRAS

    need: list[dict[str, Any]] = []
    by_day: dict[str, dict[str, Any]] = {(start + timedelta(days=i)).isoformat(): {"weather": None, "items": []} for i in range(days)}
    seen: set[tuple[str, str]] = set()
    for it in items:
        page = it.get("page")
        if (it.get("admin") and not admin) or (page in EXTRAS and pages is not None and page not in pages):
            continue
        row = {k: it.get(k) or "" for k in ("what", "note", "time", "link")}
        if it.get("day") is None:
            need.append(row)
            continue
        day = by_day.get(str(it["day"])[:10])
        if day is None:
            continue
        if it.get("weather"):
            day["weather"] = row["what"]
            continue
        same = (str(it["day"])[:10], row["what"].strip().casefold())  # an accepted event is in the shared calendar too
        if same not in seen:
            seen.add(same)
            day["items"].append(row)
    for day in by_day.values():
        day["items"].sort(key=lambda r: r["time"])  # those with no time first; otherwise as they came
    return {"need": need[:MOST], "more": max(0, len(need) - MOST), "days": [{"date": k, **v} for k, v in by_day.items()]}


async def gather(engine: Any, redis: Any, who: str | None, start: date, days: int) -> tuple[list[dict[str, Any]], list[str]]:
    from app.modules import registry

    names = {m.id: m.name for m in registry.modules()}

    async def one(name: str, make: Any) -> tuple[list[dict[str, Any]], str | None]:
        try:
            return list(await asyncio.wait_for(make(), WAIT_S)), None
        except HTTPException as exc:
            log.info("home: %s: %s", name, exc.detail)
        except Exception as exc:  # noqa: BLE001 - one part never takes Home down
            log.warning("home: %s could not say what there is today: %s", name, type(exc).__name__)
        return [], name

    asks = [("Bank holidays and schools", lambda: _days_off(engine, who, start, days)), ("The self-check", lambda: _faults(redis))]
    asks += [(names.get(m, m), lambda fn=fn: fn(engine, who, start, days)) for m, fn in registry.provided_on("home.today")]
    got = await asyncio.gather(*(one(n, f) for n, f in asks))
    return [i for items, _ in got for i in items], [m for _, m in got if m]


@router.get("")
async def home(request: Request) -> dict[str, Any]:
    """What needs you now, and today and tomorrow: jobs due, suggestions to look at, events, meals, days off and the weather.
    For the person asking, when it can be told who that is. `missing` names whatever could not be read."""
    from app import view
    from app.people import identify

    v, p, start = await view.of(request), await identify(request), clock.today()
    items, missing = await gather(request.app.state.engine, request.app.state.redis, p.id if p else None, start, DAYS)
    return {"name": v.name, **arrange(items, start, DAYS, admin=v.admin, pages=v.extras), "missing": missing}
