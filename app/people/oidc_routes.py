"""Linking your account at the outside sign-in service (Pocket ID, on trial): /v1/me/oidc and the page it returns to.

Only someone World Assistant already knows by their Tailscale login can link, and only their own account. Linking grants
nothing (app/people/oidc.py): it records which account it is and whether later tests agree. The return address,
/people/oidc/callback, is opened by the browser straight from the provider, so it carries no token: it is accepted only
over the tailnet (the person is told apart there) and only with the one-time state this server gave that person.
"""

from __future__ import annotations

import json
import logging
import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from app.auth import require_token
from app.people import credentials as cr
from app.people import identify
from app.people import oidc as O

log = logging.getLogger("wa.people")
router = APIRouter(prefix="/v1", tags=["people"], dependencies=[Depends(require_token)])
page_router = APIRouter(include_in_schema=False)


async def _me(request: Request) -> Any:
    p = await identify(request)
    if p is None:
        raise HTTPException(409, "World Assistant cannot tell who you are on this address. Open it on its tailnet address and sign in to Tailscale.")
    return p


def _view(link: dict[str, Any] | None) -> dict[str, Any] | None:
    if link is None:
        return None
    return {k: link[k] for k in ("username", "email", "groups", "linked_at", "checked_at", "last_result", "checks")}


@router.get("/me/oidc")
async def my_link(request: Request) -> dict[str, Any]:
    """The trial's state and your own link to it."""
    p = await identify(request)
    async with request.app.state.engine.connect() as c:
        s = await O.settings(c)
        link = await O.link_of(c, p.id) if p else None
    return {"mode": s["mode"], "issuer": s["issuer"] or None, "configured": bool(s["issuer"] and s["client_id"]),
            "person": p.name if p else None, "link": _view(link)}  # fmt: skip


@router.post("/me/oidc/link")
async def start_link(request: Request) -> dict[str, Any]:
    """Start linking (or re-testing) your account there: the address to open. Nothing is granted by it."""
    p = await _me(request)
    async with request.app.state.engine.connect() as c:
        s = await O.settings(c)
    if s["mode"] == "off":
        raise HTTPException(409, "the sign-in service trial is off (People and access, Sign-in service)")
    try:
        meta = await O.discover(s)
        redirect = O.redirect_uri(request.headers.get("host", ""))
    except O.OIDCError as exc:
        raise HTTPException(409, str(exc)) from exc
    verifier, challenge = O.pkce()
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    async with request.app.state.engine.begin() as c:
        await cr.save_challenge(c, p.id, O.CHALLENGE, json.dumps({"state": state, "nonce": nonce, "verifier": verifier, "redirect": redirect}))
    try:
        url = O.authorize_url(meta, s["client_id"], redirect, state, nonce, challenge)
    except O.OIDCError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"url": url}


@router.delete("/me/oidc", status_code=204)
async def unlink(request: Request) -> None:
    p = await _me(request)
    async with request.app.state.engine.begin() as c:
        if not await O.unlink(c, p.id):
            raise HTTPException(404, "your account is not linked")


def _back(result: str, why: str = "") -> RedirectResponse:
    q = "oidc=" + result + ("&why=" + why.replace("&", " ").replace("#", " ")[:200] if why else "")
    return RedirectResponse("/people?" + q, status_code=303)


@page_router.get("/people/oidc/callback")
async def callback(request: Request, code: str | None = None, state: str | None = None, error: str | None = None) -> RedirectResponse:
    """Where the provider sends the browser back. Checks the attempt is this person's, finishes signing in on the
    internal network, checks the token and records the link; then back to the People page with the result."""
    from urllib.parse import quote

    from app.localnet import from_tailnet

    if not from_tailnet(request):
        return _back("refused", quote("open World Assistant on its tailnet address to link"))
    p = await identify(request)
    if p is None:
        return _back("refused", quote("World Assistant does not know your Tailscale login"))
    async with request.app.state.engine.begin() as c:
        raw = await cr.take_challenge(c, p.id, O.CHALLENGE)
    if raw is None:
        return _back("refused", quote("that attempt has expired: start again"))
    want = json.loads(raw)
    if not state or not secrets.compare_digest(state, want["state"]):
        return _back("refused", quote("that answer was not for this attempt"))
    if error:
        return _back("cancelled", quote(error[:80]))
    if not code:
        return _back("refused", quote("the provider sent no code"))
    try:
        async with request.app.state.engine.connect() as c:
            s = await O.settings(c)
        if s["mode"] == "off":
            raise O.OIDCError("the sign-in service trial is off")
        meta = await O.discover(s)
        tokens = await O.exchange(s, meta, code, want["redirect"], want["verifier"])
        keys = await O.signing_keys(s, meta)
        claims = O.verify_id_token(tokens["id_token"], keys, s["issuer"], s["client_id"], want["nonce"])
        async with request.app.state.engine.begin() as c:
            result = await O.record(c, p.id, s["issuer"], claims)
    except O.OIDCError as exc:
        log.warning("people: sign-in service link failed for a person: %s", exc)
        return _back("failed", quote(str(exc)))
    log.info("people: sign-in service link checked: %s", result)
    return _back(result)
