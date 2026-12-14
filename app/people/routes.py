"""/v1/people: the household's people (phase 1: who they are and which sign-in login is theirs)."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from app.auth import require_token
from app.people import credentials as cr
from app.people import forget as forget_cache
from app.people import identify, store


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


class EmailIn(BaseModel):
    address: str = Field(..., min_length=3, max_length=254)


@router.get("")
async def list_people(request: Request) -> dict[str, Any]:
    from app.people import mail

    async with request.app.state.engine.connect() as conn:
        people = await store.all_people(conn)
        emails = await mail.all_addresses(conn)
        may = await mail.permissions(conn)
        for p in people:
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
