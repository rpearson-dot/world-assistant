"""Bearer-token check for the /v1 API: the main token (the api_token secret), or a client's own token with only
the access it was given (app/clients.py).

Requests from the local network need no token, nor do the web pages' own fetches from a browser on the
tailnet (app/localnet.py says exactly what counts). Where people can be told apart (app/view.py), someone who cannot be
told by their Tailscale login may only look: a change needs the login, or a token.
"""

from __future__ import annotations

import re
import secrets

from fastapi import Header, HTTPException, Request

from app.config import get_settings
from app.localnet import is_local, tailnet_page_fetch

READ_ONLY = "Read only here: World Assistant cannot tell who you are at this address. Open it on its Tailscale address to make changes."
# Looking at these would give away more than a look: the main token, a whole copy of the data, a shop's sign-in page, a
# family's photo library
PRIVATE = re.compile(r"^/v1/(ha/token|backups/.+|shopping/login/.+|photoprism(/.*)?|cards/[0-9]+/photos)$")
# Lookups that are a POST only because of what they carry
LOOKUPS = frozenset({("POST", "/v1/graph/query"), ("POST", "/v1/subject/email-check")})
# What a screen on the wall sends: a thing with nobody signed in, doing only what you set its buttons to do
SCREENS = frozenset({("POST", "/v1/epaper/report"), ("POST", "/v1/epaper/button")})


async def _home_device(request: Request, supplied: str) -> bool:
    """A client's own token sent from the home network counts there too: it is held to its own access, not to read only."""
    from app.clients import allowed, lookup

    engine = getattr(request.app.state, "engine", None)
    c = await lookup(engine, supplied) if supplied.startswith("wac_") and engine is not None else None
    if c is None:
        return False
    request.state.client, request.state.client_access = c.name, c.access
    why = allowed(c, request.method, request.url.path)
    if why:
        raise HTTPException(status_code=403, detail=why)
    return True


async def require_token(request: Request, authorization: str | None = Header(default=None)) -> None:
    await _check(request, authorization)
    # who it is, noted for the audit log and for modules that care (app/people); never a reason to refuse (phase 1)
    from app.actions import asker
    from app.people import identify

    p = await identify(request)
    asker.set(p.name if p else str(getattr(request.state, "client", "") or "someone"))  # for the Activity page (app/actions.py)


async def _system_account(request: Request, supplied: str) -> bool:
    """A system account's own token (the updater's) is recognised first, even from the home network, so the call is
    recorded as that account and held to its short list. Any other token goes the usual way."""
    if not supplied.startswith("wac_"):
        return False
    from app.clients import allowed, lookup

    engine = getattr(request.app.state, "engine", None)
    c = await lookup(engine, supplied) if engine is not None else None
    if c is None or not c.system:
        return False
    request.state.client, request.state.client_access = c.name, c.access
    why = allowed(c, request.method, request.url.path)
    if why:
        raise HTTPException(status_code=403, detail=why)
    return True


async def _check(request: Request, authorization: str | None) -> None:
    scheme0, _, supplied0 = (authorization or "").partition(" ")
    if scheme0.lower() == "bearer" and await _system_account(request, supplied0.strip()):
        return
    expected = get_settings().api_token
    supplied = supplied0.strip() if scheme0.lower() == "bearer" else ""
    # a good token first, wherever it comes from: it says more than the address does
    if expected and supplied and secrets.compare_digest(supplied, expected):
        request.state.client, request.state.client_access = "main token", "full"
        return
    local = is_local(request, request.method)
    if local or tailnet_page_fetch(request, request.method):
        from app.view import looks_only

        request.state.client = "home network" if local else "web app (tailnet)"
        request.state.client_access = "read" if await looks_only(request) else "full"
        if request.state.client_access == "full" or await _home_device(request, supplied):
            return
        from app.clients import Client, allowed

        if PRIVATE.match(request.url.path):
            raise HTTPException(status_code=403, detail=READ_ONLY)
        if (request.method, request.url.path) not in LOOKUPS | SCREENS and allowed(Client(0, "", "read", ()), request.method, request.url.path):
            raise HTTPException(status_code=403, detail=READ_ONLY)
        return
    # a client's own token (app/clients.py): only what it is allowed
    from app.clients import allowed, lookup

    engine = getattr(request.app.state, "engine", None)
    c = await lookup(engine, supplied) if supplied and engine is not None else None
    if c is not None:
        request.state.client, request.state.client_access = c.name, c.access
        why = allowed(c, request.method, request.url.path)
        if why:
            raise HTTPException(status_code=403, detail=why)
        return
    if not expected:
        # Fail closed: an unset token must never mean "open" (beyond the local network, above).
        raise HTTPException(status_code=503, detail="api_token secret is not set")
    raise HTTPException(
        status_code=401, detail="invalid token", headers={"WWW-Authenticate": "Bearer"}
    )
