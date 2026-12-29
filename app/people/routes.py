"""/v1/people: the household's people (phase 1: who they are and which sign-in login is theirs)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from app.auth import require_token
from app.people import credentials as cr
from app.people import forget as forget_cache
from app.people import identify, profiles, schools, store


def _full_only(request: Request) -> None:
    if getattr(request.state, "client_access", "full") != "full":
        raise HTTPException(
            403, "only the main token, the home network or a full client manages people"
        )


router = APIRouter(
    prefix="/v1/people", tags=["people"], dependencies=[Depends(require_token), Depends(_full_only)]
)


class PersonIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    role: str = Field("user", pattern="^(admin|user)$")
    login: str | None = Field(
        None,
        max_length=120,
        description="the sign-in login that identifies them (the Tailscale login)",
    )


class PersonPatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=60)
    role: str | None = Field(None, pattern="^(admin|user)$")
    login: str | None = Field(None, max_length=120)
    clear_login: bool = False
    disabled: bool | None = None
    may_email_household: bool | None = Field(None, description="may email Home and life (the shared inbox)")


class ProfileIn(BaseModel):
    kind: Literal["adult", "child"] = Field(..., description="the one thing asked of everyone")
    born: date | None = None
    school_id: int | None = Field(None, description="a school from /v1/people/schools (children)")
    lunch: Literal["school", "packed", "home"] | None = Field(None, description="school dinners, a packed lunch, or lunch at home")
    diet: str | None = Field(None, max_length=120, description="vegetarian, halal, no pork...")
    allergies: str | None = Field(None, max_length=200)
    notes: str | None = Field(None, max_length=500)


class SchoolIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    calendar: dict[str, Any] = Field(default_factory=dict, description="{terms: [{name, from, to}], breaks: [...], inset: [dates], notes: [{date, note}]}")


class EmailIn(BaseModel):
    address: str = Field(..., min_length=3, max_length=254)


@router.get("")
async def list_people(request: Request) -> dict[str, Any]:
    from app.people import mail

    async with request.app.state.engine.connect() as conn:
        people = await store.all_people(conn)
        emails = await mail.all_addresses(conn)
        may = await mail.permissions(conn)
        prof = await profiles.all_profiles(conn)
        for p in people:
            p["profile"] = prof.get(str(p["id"])) or profiles.empty(str(p["id"]))
            p["emails"] = emails.get(str(p["id"]), [])
            p["may_email_household"] = may.get(str(p["id"]), False)  # what each person has set up (never the secrets): the page shows it beside their name
            creds = await cr.list_for(conn, p["id"])
            p["signin"] = {
                "totp": any(c["kind"] == "totp" for c in creds),
                "passkeys": sum(1 for c in creds if c["kind"] == "passkey"),
                "backup_codes": await cr.backup_codes_left(conn, p["id"]),
            }
    return {"people": people, "enforcing": False,
            "note": "People are identified and recorded in the audit log. Nothing is refused because of who it is yet."}  # fmt: skip


def _today() -> date:
    from zoneinfo import ZoneInfo

    from app.config import get_settings

    return datetime.now(ZoneInfo(get_settings().local_tz)).date()


@router.get("/schools")
async def list_schools(request: Request) -> dict[str, Any]:
    """The schools and their calendars, from today on."""
    async with request.app.state.engine.connect() as conn:
        found = await schools.all_schools(conn)
    t = _today()
    return {"schools": [{**x, "calendar": schools.drop_past(x["calendar"], t)} for x in found]}


async def _save_school(request: Request, sid: int | None, body: SchoolIn) -> dict[str, Any]:
    try:
        cal = schools.drop_past(schools.check_calendar(body.calendar), _today())
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422, f"calendar: {exc}") from exc
    try:
        async with request.app.state.engine.begin() as conn:
            sid = await schools.save(conn, sid, body.name.strip(), cal)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"id": sid, "name": body.name.strip(), "calendar": cal}


@router.post("/schools", status_code=201)
async def add_school(request: Request, body: SchoolIn) -> dict[str, Any]:
    return await _save_school(request, None, body)


@router.put("/schools/{sid}")
async def change_school(request: Request, sid: int, body: SchoolIn) -> dict[str, Any]:
    return await _save_school(request, sid, body)


@router.delete("/schools/{sid}")
async def remove_school(request: Request, sid: int) -> dict[str, Any]:
    async with request.app.state.engine.begin() as conn:
        if not await schools.remove(conn, sid):
            raise HTTPException(404, "no such school")
    return {"removed": sid}


@router.get("/days")
async def days_ahead(request: Request, start: date | None = None, days: int = Query(7, ge=1, le=31)) -> dict[str, Any]:
    """For planning (meals, lifts): each day's bank holiday, each school's day (school or not, and why), and who needs
    a lunch: children with a school day, by how they have lunch. With `diets`: who has a diet or allergies."""
    from app import bankholidays

    first = start or _today()
    async with request.app.state.engine.connect() as conn:
        people = [p for p in await store.all_people(conn) if not p["disabled_at"]]
        prof = await profiles.all_profiles(conn)
        sch = await schools.all_schools(conn)
    by_id = {x["id"]: x for x in sch}
    out = []
    for i in range(days):
        d = first + timedelta(days=i)
        bh = bankholidays.name_of(d)
        day_of = {x["id"]: schools.school_day(d, x["calendar"], bool(bh)) for x in sch}
        lunches: dict[str, list[str]] = {"school": [], "packed": [], "home": [], "not said": []}
        for p in people:
            pr = prof.get(str(p["id"])) or {}
            if pr.get("kind") != "child" or pr.get("school_id") not in day_of or not day_of[pr["school_id"]][0]:
                continue
            lunches[pr.get("lunch") or "not said"].append(p["name"])
        out.append({"date": d.isoformat(), "bank_holiday": bh,
                    "schools": [{"id": k, "name": by_id[k]["name"], "school": v[0], "why": v[1]} for k, v in day_of.items()],
                    "lunches": {k: v for k, v in lunches.items() if v}})  # fmt: skip
    diets = [{"name": p["name"], "diet": (prof.get(str(p["id"])) or {}).get("diet"), "allergies": (prof.get(str(p["id"])) or {}).get("allergies")}
             for p in people if (prof.get(str(p["id"])) or {}).get("diet") or (prof.get(str(p["id"])) or {}).get("allergies")]  # fmt: skip
    return {"days": out, "diets": diets, "people": len(people)}


@router.get("/me")
async def me(request: Request) -> dict[str, Any]:
    p = await identify(request)
    return {"person": ({"id": p.id, "name": p.name, "role": p.role} if p else None)}


@router.post("", status_code=201)
async def add_person(request: Request, body: PersonIn) -> dict[str, Any]:
    login = body.login.strip().lower() if body.login and body.login.strip() else None
    try:
        async with request.app.state.engine.begin() as conn:
            pid = await store.add(conn, body.name.strip(), body.role, login)
    except IntegrityError as exc:
        raise HTTPException(409, "another person already has that login") from exc
    forget_cache()
    return {"id": pid}


@router.patch("/{pid}")
async def change_person(request: Request, pid: str, body: PersonPatch) -> dict[str, Any]:
    try:
        uuid.UUID(pid)
    except ValueError as exc:
        raise HTTPException(422, "not a person id") from exc
    login = body.login.strip().lower() if body.login and body.login.strip() else None
    try:
        async with request.app.state.engine.begin() as conn:
            was = await store.get(conn, pid)
            if was is None:
                raise HTTPException(404, "no such person")
            leaving = (
                was["role"] == "admin"
                and was["disabled_at"] is None
                and (body.role == "user" or body.disabled is True)
            )
            if leaving and await store.active_admins(conn) <= 1:
                raise HTTPException(409, "the last admin cannot be demoted or disabled")
            await store.update(
                conn,
                pid,
                name=body.name.strip() if body.name else None,
                role=body.role,
                login=login,
                clear_login=body.clear_login,
                disabled=body.disabled,
            )
            if body.may_email_household is not None:
                from app.people import mail

                await mail.set_permission(conn, pid, body.may_email_household)
    except IntegrityError as exc:
        raise HTTPException(409, "another person already has that login") from exc
    forget_cache()
    return {"id": pid}


@router.put("/{pid}/profile")
async def set_profile(request: Request, pid: str, body: ProfileIn) -> dict[str, Any]:
    """A person's profile: adult or child is required, the rest is optional."""
    pid = _pid(pid)
    if body.born and body.born > _today():
        raise HTTPException(422, "born: a date in the future")
    async with request.app.state.engine.begin() as conn:
        if await store.get(conn, pid) is None:
            raise HTTPException(404, "no such person")
        if body.school_id is not None and await schools.get(conn, body.school_id) is None:
            raise HTTPException(422, "no such school")
        await profiles.save(conn, pid, body.model_dump(mode="json"))
    return {"id": pid, "profile": {**body.model_dump(mode="json"), "person_id": pid}}


def _pid(pid: str) -> str:
    try:
        return str(uuid.UUID(pid))
    except ValueError as exc:
        raise HTTPException(422, "not a person id") from exc


@router.post("/{pid}/emails", status_code=201)
async def add_email(request: Request, pid: str, body: EmailIn) -> dict[str, Any]:
    """An email address of theirs that Pocket ID does not give (or keep the one it gives, should Pocket ID go)."""
    from app.people import mail

    pid = _pid(pid)
    try:
        async with request.app.state.engine.begin() as conn:
            if await store.get(conn, pid) is None:
                raise HTTPException(404, "no such person")
            address = await mail.add(conn, pid, body.address)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    except IntegrityError as exc:
        raise HTTPException(409, "another person already has that address") from exc
    return {"address": address}


@router.delete("/{pid}/emails/{address}")
async def remove_email(request: Request, pid: str, address: str) -> dict[str, Any]:
    """Forget an address added here (one from Pocket ID goes when they are unlinked or change it there)."""
    from app.people import mail

    pid = _pid(pid)
    async with request.app.state.engine.begin() as conn:
        gone = await mail.remove(conn, pid, address)
    if not gone:
        raise HTTPException(404, "that address was not added here")
    return {"removed": True}


# --- the outside sign-in service (Pocket ID), on trial: link and compare only (app/people/oidc.py) ------------------
class OIDCIn(BaseModel):
    mode: str = Field("off", pattern="^(off|shadow)$", description="off, or shadow: people can link and test; nothing is granted")
    issuer: str = Field("", max_length=200, description="the provider's https address, e.g. https://id.<tailnet>.ts.net")
    client_id: str = Field("", max_length=200)
    internal_url: str = Field("http://pocket-id:1411", max_length=200, description="how this server reaches it on the compose network")


@router.get("/oidc")
async def oidc_settings(request: Request) -> dict[str, Any]:
    """The trial's settings, the return address to give the provider, and who has linked an account."""
    from app.people import oidc as O

    async with request.app.state.engine.connect() as conn:
        s = await O.settings(conn)
        linked = await O.links(conn)
        people = await store.all_people(conn)
    try:
        back = O.redirect_uri(request.headers.get("host", ""))
    except O.OIDCError:
        back = None
    rows = [{"id": str(p["id"]), "name": p["name"], "link": linked.get(str(p["id"]))} for p in people]
    return {**s, "secret_set": bool(O.client_secret()), "secret_key": O.KEY, "redirect_uri": back, "people": rows}


@router.put("/oidc")
async def put_oidc_settings(body: OIDCIn, request: Request) -> dict[str, Any]:
    from app.people import oidc as O

    try:
        s = O.check_settings(body.model_dump())
    except O.OIDCError as exc:
        raise HTTPException(422, str(exc)) from exc
    async with request.app.state.engine.begin() as conn:
        await O.save_settings(conn, s)
    return s


@router.post("/oidc/check")
async def check_oidc(request: Request) -> dict[str, Any]:
    """Can World Assistant reach the provider, and does it describe itself as expected?"""
    from app.people import oidc as O

    async with request.app.state.engine.connect() as conn:
        s = await O.settings(conn)
    if not s["issuer"]:
        raise HTTPException(409, "give the provider's address first")
    return await O.check(s)
