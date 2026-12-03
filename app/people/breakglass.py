"""The break-glass account: for when every admin is locked out.

One account, with a generated username and a long generated password. It has one power: clearing a person's sign-in
methods, so they can add new ones. It cannot change a setting, read anything or hold elevated rights. It works only from
the home network (never the tailnet, never with a token), signing in with it tells every admin and is logged, and five
wrong tries lock it for five minutes. Only a slow hash of the password is kept; the password is shown once, when it is
made, for the admin to copy somewhere safe and offline.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import secrets
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.auth import require_token
from app.localnet import is_local
from app.people import identify

log = logging.getLogger("wa.people")

ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i: it is read off a screen or a printout
SCRYPT = (2**14, 8, 1)
MAX_FAILS, WINDOW_S = 5, 300
_fails: list[float] = []  # recent wrong tries, any username (this process only)


def new_username() -> str:
    return "breakglass-" + "".join(secrets.choice(ALPHABET) for _ in range(6))


def new_password() -> str:
    """Twenty-four characters in six groups: 120 bits."""
    chars = "".join(secrets.choice(ALPHABET) for _ in range(24))
    return "-".join(chars[i : i + 4] for i in range(0, 24, 4))


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    n, r, p = SCRYPT
    h = hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${salt.hex()}${h.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, want = stored.split("$")
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(got.hex(), want)
    except (ValueError, TypeError):
        return False


_DUMMY = hash_password("not-a-real-password")  # so a wrong username takes as long as a wrong password


def _locked() -> bool:
    now = time.monotonic()
    _fails[:] = [t for t in _fails if now - t < WINDOW_S]
    return len(_fails) >= MAX_FAILS


def _full_only(request: Request) -> None:
    if getattr(request.state, "client_access", "full") != "full":
        raise HTTPException(403, "only the main token, the home network or a full client manages this")


admin_router = APIRouter(prefix="/v1/people/break-glass", tags=["people"], dependencies=[Depends(require_token), Depends(_full_only)])
public_router = APIRouter(prefix="/v1/break-glass", tags=["people"])


@admin_router.get("")
async def status(request: Request) -> dict[str, Any]:
    """Whether there is a break-glass account, its username, when it was made and last used. Never the password."""
    async with request.app.state.engine.connect() as conn:
        row = (await conn.execute(text("SELECT username, created_at, last_used_at FROM break_glass WHERE id = 1"))).first()
    if row is None:
        return {"exists": False}
    return {"exists": True, "username": row[0], "created_at": row[1], "last_used_at": row[2]}


@admin_router.post("", status_code=201)
async def generate(request: Request) -> dict[str, Any]:
    """Make the break-glass account (or replace it: the old username and password stop working). The username and
    password are in this answer only: World Assistant keeps a hash of the password and cannot show it again."""
    username, password = new_username(), new_password()
    hashed = await asyncio.to_thread(hash_password, password)
    me = await identify(request)
    async with request.app.state.engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO break_glass (id, username, password_hash, created_by) VALUES (1, :u, :h, CAST(:p AS uuid)) "
            "ON CONFLICT (id) DO UPDATE SET username = EXCLUDED.username, password_hash = EXCLUDED.password_hash, "
            "created_at = now(), created_by = EXCLUDED.created_by, last_used_at = NULL"),
            {"u": username, "h": hashed, "p": me.id if me else None})  # fmt: skip
    await _tell(request, "A new break-glass account was made. The old one no longer works.")
    return {"username": username, "password": password,
            "note": "Shown once: copy both now and keep them somewhere safe, offline. World Assistant keeps only a hash of the password."}  # fmt: skip


@admin_router.delete("")
async def remove(request: Request) -> dict[str, Any]:
    async with request.app.state.engine.begin() as conn:
        n = (await conn.execute(text("DELETE FROM break_glass WHERE id = 1"))).rowcount
    if not n:
        raise HTTPException(404, "there is no break-glass account")
    await _tell(request, "The break-glass account was removed.")
    return {"removed": True}


class ResetIn(BaseModel):
    username: str = Field(..., max_length=60)
    password: str = Field(..., max_length=80)
    person_id: str = Field(..., max_length=40, description="whose sign-in methods to clear")


@public_router.post("/reset")
async def reset(request: Request, body: ResetIn) -> dict[str, Any]:
    """The break-glass account's one power: clear a person's sign-in methods (their authenticator, passkeys and backup
    codes), so they can add new ones. Home network only; it refuses a tailnet or proxied request and any token."""
    request.state.client = "break-glass"
    if not is_local(request, request.method):
        raise HTTPException(403, "the break-glass account works only from the home network")
    if _locked():
        raise HTTPException(429, "too many wrong tries: wait five minutes")
    async with request.app.state.engine.connect() as conn:
        row = (await conn.execute(text("SELECT username, password_hash FROM break_glass WHERE id = 1"))).first()
    stored = row[1] if row else _DUMMY
    good = await asyncio.to_thread(check_password, body.password.strip().lower(), stored)
    if not (row and good and hmac.compare_digest(row[0], body.username.strip().lower())):
        _fails.append(time.monotonic())
        raise HTTPException(401, "wrong username or password")
    import uuid

    try:
        uuid.UUID(body.person_id)
    except ValueError as exc:
        raise HTTPException(422, "not a person id") from exc
    from app.people import store

    async with request.app.state.engine.begin() as conn:
        if await store.get(conn, body.person_id) is None:
            raise HTTPException(404, "no such person")
        r = await conn.execute(text("UPDATE person_credential SET disabled_at = now() WHERE person_id = CAST(:p AS uuid) AND disabled_at IS NULL"), {"p": body.person_id})
        await conn.execute(text("DELETE FROM person_backup_code WHERE person_id = CAST(:p AS uuid)"), {"p": body.person_id})
        await conn.execute(text("UPDATE break_glass SET last_used_at = now() WHERE id = 1"))
    _fails.clear()
    log.warning("people: the break-glass account was used to clear a person's sign-in methods")
    await _tell(request, "The break-glass account was used to clear a person's sign-in methods. If that was not you, make a new one and check the audit log.")
    return {"cleared": r.rowcount}


async def _tell(request: Request, message: str) -> None:
    """A note to the admins (ntfy), best effort."""
    try:
        from app import notify

        await notify.send(request.app.state.engine, "people", f"people-bg-{time.time():.0f}", "Break-glass account", message, priority=5, force=True)
    except Exception as exc:  # noqa: BLE001 - a failed note must never block or undo the action
        log.info("people: could not send the break-glass note: %s", exc)
