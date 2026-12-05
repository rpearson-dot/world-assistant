"""Clients: one token per thing that calls World Assistant (Home Assistant, your phone's Shortcuts, an AI assistant
through MCP, a script), each with only the access it needs, and each revocable on its own. The main token
(api_token) still works for everything; the web app on your home network or tailnet still needs no token.

Access:
- read: GET only, plus the assistant's tools that only look things up (/v1/ask, /mcp). Each tool says whether it
  changes anything (its kind), and a read client is refused the ones that do.
- assistant: read, plus asking the assistant (/v1/ask, /mcp), with all its tools.
- full: everything.
A client can also be limited to some paths ("/v1/ocpp", "/v1/energy").

Only a SHA-256 hash of each token is kept; the token is shown once, when it is made. The audit log records every
change made through the API (anything but GET), and every refused token, with who it was.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import re
import secrets
import time
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.auth import require_token

log = logging.getLogger("wa.clients")
ACCESS = ("read", "assistant", "full")
READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
ASSISTANT_PATHS = ("/v1/ask", "/mcp")
CACHE_S = 30
TOUCH_S = 300
KEEP_AUDIT_DAYS = 400


@dataclass(frozen=True)
class Client:
    id: int
    name: str
    access: str
    paths: tuple[str, ...]
    system: bool = False  # a system account (the updater): only the calls app/people/system.py lists


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def allowed(c: Client, method: str, path: str) -> str | None:
    """None when the client may make this request, else why not."""
    if c.system:
        from app.people.system import permitted

        return None if permitted(method, path) else f"{c.name} may only report on updates"
    if c.paths and not any(path == p or path.startswith(p.rstrip("/") + "/") for p in c.paths):
        return f"{c.name} may use only {', '.join(c.paths)}"
    if c.access == "full" or method.upper() in READ_METHODS:
        return None
    if (
        c.access == "read"
        and method.upper() == "POST"
        and any(path == p or path.startswith(p + "/") for p in ASSISTANT_PATHS)
    ):
        return None  # the path is open; the assistant then lets a read client run only the tools that read
    if c.access == "assistant" and any(
        path == p or path.startswith(p + "/") for p in ASSISTANT_PATHS
    ):
        return None
    return f"{c.name} may only read" + (" and ask the assistant" if c.access == "assistant" else "")


_cache: dict[str, tuple[float, Client | None]] = {}
_touched: dict[int, float] = {}


async def lookup(engine: Any, token: str) -> Client | None:
    """The client a token belongs to (cached briefly), or None."""
    if not token or len(token) > 200:
        return None
    h = digest(token)
    hit = _cache.get(h)
    if hit and time.monotonic() - hit[0] < CACHE_S:
        c = hit[1]
    else:
        try:
            async with engine.connect() as conn:
                row = (await conn.execute(text(
                    "SELECT id, name, access, paths, system FROM api_client WHERE token_hash = :h AND revoked_at IS NULL"), {"h": h})).first()  # fmt: skip
        except Exception:  # noqa: BLE001 - no table yet (before the migration): no clients
            row = None
        c = Client(row[0], row[1], row[2], tuple(row[3] or ()), bool(row[4])) if row else None
        _cache[h] = (time.monotonic(), c)
    if c is not None and time.monotonic() - _touched.get(c.id, 0) > TOUCH_S:
        _touched[c.id] = time.monotonic()
        asyncio.get_running_loop().create_task(_touch(engine, c.id))
    return c


async def _touch(engine: Any, cid: int) -> None:
    with contextlib.suppress(Exception):
        async with engine.begin() as conn:
            await conn.execute(
                text("UPDATE api_client SET last_used_at = now() WHERE id = :i"), {"i": cid}
            )


def forget() -> None:
    _cache.clear()


# --- the audit log ----------------------------------------------------------------------------------------------


class Audit:
    """ASGI middleware: after each change through the API (anything but GET) and each refused token, a row in the
    audit log saying who, what and how it went. Written after the answer has been sent."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http" or not (
            scope["path"].startswith("/v1/") or scope["path"].startswith("/mcp")
        ):
            return await self.app(scope, receive, send)
        status = {"code": 500}

        async def keep(message: Any) -> None:
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, keep)
        finally:
            method, code = scope["method"], status["code"]
            if method not in READ_METHODS or code in (401, 403):
                state = scope.get("state") or {}
                who = state.get("client") or ("no token" if code == 401 else "unknown")
                app = scope.get("app")
                engine = getattr(getattr(app, "state", None), "engine", None)
                if engine is not None and scope["path"] not in ("/v1/health/watch",):
                    from app.localnet import _peer

                    try:
                        from starlette.requests import HTTPConnection

                        peer = str(_peer(HTTPConnection(scope)) or "")
                    except Exception:  # noqa: BLE001
                        peer = ""
                    # after the answer has gone: the caller does not wait on this
                    await _write(engine, who, method, scope["path"][:300], code, peer, state.get("person_id"), state.get("elevated"))


async def _write(engine: Any, who: str, method: str, path: str, code: int, peer: str, person_id: str | None = None, elevated: bool | None = None) -> None:
    from app.people.classes import classify

    cls = classify(method, path) if code < 400 else None  # the shadow report: only what went through
    with contextlib.suppress(Exception):
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO audit_log (client, method, path, status, peer, person_id, class, elevated) VALUES (:c, :m, :p, :s, :peer, CAST(:pid AS uuid), :cls, :el)"
                ),
                {"c": who[:80], "m": method, "p": path, "s": code, "peer": peer[:60] or None, "pid": person_id, "cls": cls, "el": elevated},
            )


# --- managing clients (/v1/clients: the main token, the home network or a full client) -------------------------


def _full_only(request: Request) -> None:
    who = getattr(request.state, "client_access", "full")
    if who != "full":
        raise HTTPException(
            403, "only the main token, the home network or a full client manages clients"
        )


router = APIRouter(
    prefix="/v1", tags=["clients"], dependencies=[Depends(require_token), Depends(_full_only)]
)


@router.get("/clients")
async def list_clients(request: Request) -> dict[str, Any]:
    """Every client: name, access, paths, the token's last four characters, made, last used, revoked."""
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT id, name, hint, access, paths, system, created_at, last_used_at, revoked_at FROM api_client ORDER BY revoked_at NULLS FIRST, name"))).mappings().all()  # fmt: skip
    return {"clients": [dict(r) for r in rows], "access": list(ACCESS)}


class ClientIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    access: str = Field("read", pattern="^(read|assistant|full)$")
    paths: list[str] = Field(default_factory=list, max_length=20)


@router.post("/clients")
async def make_client(request: Request, body: ClientIn) -> dict[str, Any]:
    """A new client and its token. The token is shown this once: copy it into the client now."""
    paths = [p.strip() for p in body.paths if p.strip()]
    if any(not re.fullmatch(r"/(v1|mcp)[A-Za-z0-9/_-]*", p) for p in paths):
        raise HTTPException(422, "a path starts /v1 or /mcp, e.g. /v1/ocpp")
    token = "wac_" + secrets.token_urlsafe(32)
    try:
        async with request.app.state.engine.begin() as conn:
            cid = (await conn.execute(text(
                "INSERT INTO api_client (name, token_hash, hint, access, paths) VALUES (:n, :h, :hint, :a, CAST(:p AS jsonb)) RETURNING id"),
                {"n": body.name.strip(), "h": digest(token), "hint": token[-4:], "a": body.access, "p": json.dumps(paths)})).scalar_one()  # fmt: skip
    except Exception as exc:
        raise HTTPException(409, f"there is already a client called {body.name.strip()!r}") from exc
    forget()
    return {"id": cid, "name": body.name.strip(), "access": body.access, "paths": paths, "token": token,
            "note": "Shown once: copy it now. World Assistant keeps only a hash of it."}  # fmt: skip


@router.post("/clients/{cid}/revoke")
async def revoke(request: Request, cid: int) -> dict[str, Any]:
    """Stop a client's token working, now. The client stays listed, with when it was revoked."""
    async with request.app.state.engine.begin() as conn:
        n = (
            await conn.execute(
                text(
                    "UPDATE api_client SET revoked_at = now() WHERE id = :i AND revoked_at IS NULL"
                ),
                {"i": cid},
            )
        ).rowcount
    forget()
    if not n:
        raise HTTPException(404, "no such client, or already revoked")
    return {"revoked": cid}


@router.get("/audit")
async def audit(
    request: Request,
    days: int = Query(7, ge=1, le=400),
    client: str | None = None,
    limit: int = Query(500, ge=1, le=5000),
) -> dict[str, Any]:
    """Changes made through the API, and refused tokens, newest first."""
    q = "SELECT at, client, method, path, status, peer FROM audit_log WHERE at > now() - make_interval(days => :d)"
    args: dict[str, Any] = {"d": days, "n": limit}
    if client:
        q += " AND client = :c"
        args["c"] = client
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(q + " ORDER BY at DESC LIMIT :n"), args)).mappings().all()
    return {"entries": [dict(r) for r in rows]}


async def purge_captures(engine: Any) -> int:
    """Raw responses saved while learning a source's format (National Highways, Fuel Finder), deleted after a few days.
    This used to run only inside the National Highways capture job, so with capture switched off nothing was ever
    deleted. Nothing when the table does not exist."""
    from app.config import get_settings

    async with engine.begin() as conn:
        if not (await conn.execute(text("SELECT to_regclass('raw_capture')"))).scalar():
            return 0
        n = await conn.execute(
            text("DELETE FROM raw_capture WHERE captured_at < now() - make_interval(days => :d)"),
            {"d": get_settings().nh_capture_retention_days},
        )
        return n.rowcount or 0


async def audit_housekeep(ctx: dict[str, Any]) -> Any:
    from app.jobs import tracked

    async def work() -> dict[str, Any]:
        async with ctx["engine"].begin() as conn:
            n = (
                await conn.execute(
                    text("DELETE FROM audit_log WHERE at < now() - make_interval(days => :d)"),
                    {"d": KEEP_AUDIT_DAYS},
                )
            ).rowcount
        from app import applog

        return {"deleted": n, "log_deleted": await applog.prune(ctx["engine"]),
                "captures_deleted": await purge_captures(ctx["engine"])}  # fmt: skip

    return await tracked(ctx["engine"], "audit_housekeep", work)
