"""/v1/me and /v1/elevate: a person's own sign-in methods, and getting elevated rights.

A person is told apart by the Tailscale login the sidecar passes on (app/people), so these work only over the tailnet
address. Adding a sign-in method needs no elevation (it is how the first one is made); removing someone else's does (the
other admin's job when an authenticator is lost, shown in the shadow report until it is enforced)."""

from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.auth import require_token
from app.people import credentials as cr
from app.people import elevation, identify, store, totp
from app.people import webauthn as wa

log = logging.getLogger("wa.people")
router = APIRouter(prefix="/v1", tags=["people"], dependencies=[Depends(require_token)])

_fails: dict[str, list[float]] = {}  # person id -> times of recent wrong answers (this process only)
MAX_FAILS, WINDOW_S = 5, 300


async def _me(request: Request) -> Any:
    p = await identify(request)
    if p is None:
        raise HTTPException(
            409, "World Assistant cannot tell who you are on this address. Open it on its tailnet address and sign in to Tailscale."
        )
    return p


def _locked(pid: str) -> bool:
    now = time.monotonic()
    _fails[pid] = [t for t in _fails.get(pid, []) if now - t < WINDOW_S]
    return len(_fails[pid]) >= MAX_FAILS


def _fail(pid: str) -> None:
    _fails.setdefault(pid, []).append(time.monotonic())


def _rp(request: Request) -> tuple[str, str]:
    try:
        return wa.rp_for(request.headers.get("host", ""), request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https")
    except wa.WebAuthnError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/me/access")
async def my_access(request: Request) -> dict[str, Any]:
    p = await identify(request)
    if p is None:
        return {"person": None, "why": "World Assistant cannot tell who you are on this address (open it on its tailnet address)."}
    token = request.cookies.get(elevation.COOKIE)
    async with request.app.state.engine.connect() as conn:
        creds = await cr.list_for(conn, p.id)
        ends = await elevation.current(conn, p.id, token) if p.is_admin else None
        left = await cr.backup_codes_left(conn, p.id)
        mins = await elevation.minutes(conn)
    try:
        rp_id, _ = _rp(request)
        passkeys_here = True
    except HTTPException:
        rp_id, passkeys_here = None, False
    return {
        "person": {"id": p.id, "name": p.name, "role": p.role},
        "credentials": [{k: c[k] for k in ("id", "kind", "label", "created_at", "last_used_at", "rp_id")} for c in creds],
        "backup_codes_left": left,
        "elevated_until": ends,
        "elevation_minutes": mins,
        "can_elevate": p.is_admin and bool(creds),
        "passkeys_here": passkeys_here,
        "rp_id": rp_id,
    }


class TotpConfirm(BaseModel):
    id: str
    code: str = Field(..., max_length=12)


@router.post("/me/totp/begin")
async def totp_begin(request: Request) -> dict[str, Any]:
    p = await _me(request)
    secret = totp.new_secret()
    try:
        async with request.app.state.engine.begin() as conn:
            cid = await cr.add_totp(conn, p.id, "Authenticator app", secret)
    except cr.NoKey as exc:
        raise HTTPException(503, str(exc)) from exc
    uri = totp.otpauth_uri(secret, p.name)
    return {"id": cid, "secret": secret, "uri": uri, "qr_svg": totp.qr_svg(uri)}


@router.post("/me/totp/confirm")
async def totp_confirm(request: Request, body: TotpConfirm) -> dict[str, Any]:
    p = await _me(request)
    async with request.app.state.engine.begin() as conn:
        row = await cr.pending_totp(conn, p.id, body.id)
        if row is None:
            raise HTTPException(404, "no authenticator is waiting to be confirmed")
        counter = totp.verify(cr.unseal(row.secret_enc), body.code)
        if counter is None:
            raise HTTPException(422, "that code is not right: check the phone's clock and try the next code")
        await cr.confirm(conn, body.id, counter)
        codes: list[str] = []
        if await cr.backup_codes_left(conn, p.id) == 0:
            codes = cr.new_backup_codes()
            await cr.set_backup_codes(conn, p.id, codes)
    return {"confirmed": True, "backup_codes": codes, "note": "Keep the backup codes somewhere safe: each works once, and they are not shown again." if codes else ""}


@router.post("/me/backup-codes")
async def new_codes(request: Request) -> dict[str, Any]:
    p = await _me(request)
    async with request.app.state.engine.begin() as conn:
        if not await cr.has_any(conn, p.id):
            raise HTTPException(409, "add an authenticator or a passkey first")
        codes = cr.new_backup_codes()
        await cr.set_backup_codes(conn, p.id, codes)
    return {"backup_codes": codes, "note": "The old codes no longer work. These are not shown again."}


@router.post("/me/passkey/begin")
async def passkey_begin(request: Request) -> dict[str, Any]:
    p = await _me(request)
    rp_id, _ = _rp(request)
    challenge = wa.new_challenge()
    async with request.app.state.engine.begin() as conn:
        have = [r.credential_id for r in await cr.passkeys(conn, p.id, rp_id)]
        await cr.save_challenge(conn, p.id, "passkey-register", challenge)
    return wa.registration_options(rp_id=rp_id, rp_name="World Assistant", user_id=p.id, user_name=p.name, challenge=challenge, exclude=have)


class PasskeyFinish(BaseModel):
    label: str = Field("Passkey", max_length=60)
    client_data_json: str
    attestation_object: str


@router.post("/me/passkey/finish")
async def passkey_finish(request: Request, body: PasskeyFinish) -> dict[str, Any]:
    p = await _me(request)
    rp_id, origin = _rp(request)
    async with request.app.state.engine.begin() as conn:
        challenge = await cr.take_challenge(conn, p.id, "passkey-register")
        if challenge is None:
            raise HTTPException(409, "that request expired: start again")
        try:
            got = wa.verify_registration(challenge=challenge, rp_id=rp_id, origin=origin, client_data_json=body.client_data_json, attestation_object=body.attestation_object)
        except wa.WebAuthnError as exc:
            raise HTTPException(422, str(exc)) from exc
        await cr.add_passkey(conn, p.id, body.label.strip() or "Passkey", got["credential_id"], got["public_key"], got["sign_count"], rp_id)
        codes: list[str] = []
        if await cr.backup_codes_left(conn, p.id) == 0:
            codes = cr.new_backup_codes()
            await cr.set_backup_codes(conn, p.id, codes)
    return {"added": True, "backup_codes": codes}


@router.delete("/me/credentials/{cid}")
async def remove_mine(request: Request, cid: str) -> dict[str, Any]:
    p = await _me(request)
    async with request.app.state.engine.begin() as conn:
        if not await cr.remove(conn, p.id, cid):
            raise HTTPException(404, "no such sign-in method")
    return {"removed": True}


@router.delete("/people/{pid}/credentials")
async def clear_theirs(request: Request, pid: str) -> dict[str, Any]:
    """When someone has lost their authenticator and passkey: the other admin clears them, and the person adds new ones.
    Needs elevated rights (shadow for now)."""
    me = await _me(request)
    if not me.is_admin:
        raise HTTPException(403, "only an admin can do this")
    if pid == me.id:
        raise HTTPException(409, "use your own list: you cannot reset yourself this way")
    async with request.app.state.engine.begin() as conn:
        if await store.get(conn, pid) is None:
            raise HTTPException(404, "no such person")
        r = await conn.execute(text("UPDATE person_credential SET disabled_at = now() WHERE person_id = CAST(:p AS uuid) AND disabled_at IS NULL"), {"p": pid})
        await conn.execute(text("DELETE FROM person_backup_code WHERE person_id = CAST(:p AS uuid)"), {"p": pid})
    await _tell_admins(request, f"{me.name} cleared the sign-in methods of another person: they can add new ones.", exclude=me.id)
    return {"cleared": r.rowcount}


# --- elevated rights ----------------------------------------------------------------------------------------


@router.post("/elevate/begin")
async def elevate_begin(request: Request) -> dict[str, Any]:
    """What can be used to confirm it is you: the passkey challenge when there is a passkey for this address."""
    p = await _me(request)
    if not p.is_admin:
        raise HTTPException(403, "only an admin has elevated rights")
    out: dict[str, Any] = {"methods": []}
    async with request.app.state.engine.begin() as conn:
        if await cr.totps(conn, p.id):
            out["methods"] += ["totp", "backup"]
        try:
            rp_id, _ = _rp(request)
            keys = await cr.passkeys(conn, p.id, rp_id)
        except HTTPException:
            keys = []
        if keys:
            challenge = wa.new_challenge()
            await cr.save_challenge(conn, p.id, "passkey-sign-in", challenge)
            out["methods"].append("passkey")
            out["passkey"] = wa.authentication_options(rp_id=rp_id, challenge=challenge, allow=[k.credential_id for k in keys])
    if not out["methods"]:
        raise HTTPException(409, "add an authenticator app or a passkey first (People and access)")
    return out


class ElevateIn(BaseModel):
    method: str = Field(..., pattern="^(totp|backup|passkey)$")
    code: str = Field("", max_length=40)
    credential_id: str = ""
    client_data_json: str = ""
    authenticator_data: str = ""
    signature: str = ""


@router.post("/elevate")
async def elevate(request: Request, response: Response, body: ElevateIn) -> dict[str, Any]:
    p = await _me(request)
    if not p.is_admin:
        raise HTTPException(403, "only an admin has elevated rights")
    if _locked(p.id):
        raise HTTPException(429, "too many wrong answers: wait five minutes")
    how = ""
    try:
        async with request.app.state.engine.begin() as conn:
            if body.method == "totp":
                for row in await cr.totps(conn, p.id):
                    counter = totp.verify(cr.unseal(row.secret_enc), body.code, last_counter=row.last_counter)
                    if counter is not None:
                        await cr.used_totp(conn, str(row.id), counter)
                        how = "authenticator app"
                        break
            elif body.method == "backup":
                if await cr.use_backup_code(conn, p.id, body.code):
                    how = "backup code"
            else:
                rp_id, origin = _rp(request)
                challenge = await cr.take_challenge(conn, p.id, "passkey-sign-in")
                key = next((k for k in await cr.passkeys(conn, p.id, rp_id) if k.credential_id == body.credential_id), None)
                if challenge and key:
                    try:
                        count = wa.verify_assertion(challenge=challenge, rp_id=rp_id, origin=origin, public_key_pem=key.public_key, sign_count=int(key.sign_count),
                                                    client_data_json=body.client_data_json, authenticator_data=body.authenticator_data, signature=body.signature)
                        await cr.used_passkey(conn, str(key.id), count)
                        how = "passkey"
                    except wa.WebAuthnError as exc:
                        log.info("people: passkey refused: %s", exc)
            if not how:
                _fail(p.id)
                raise HTTPException(401, "that did not work")
            token, ends = await elevation.start(conn, p.id, how, getattr(request.state, "client", "") or "")
    except cr.NoKey as exc:
        raise HTTPException(503, str(exc)) from exc
    _fails.pop(p.id, None)
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    mins = max(1, int((ends.timestamp() - time.time()) // 60)) if hasattr(ends, "timestamp") else elevation.DEFAULT_MIN
    response.set_cookie(elevation.COOKIE, token, max_age=mins * 60, httponly=True, samesite="strict", secure=secure, path="/")
    await _tell_admins(request, f"{p.name} switched on admin mode ({how}) for {mins} minutes.", exclude=p.id)
    return {"elevated_until": ends, "how": how}


@router.delete("/elevate")
async def done(request: Request, response: Response) -> dict[str, Any]:
    p = await _me(request)
    async with request.app.state.engine.begin() as conn:
        await elevation.end(conn, p.id, request.cookies.get(elevation.COOKIE))
    response.delete_cookie(elevation.COOKIE, path="/")
    return {"elevated_until": None}


@router.get("/people/shadow")
async def shadow(request: Request, days: int = 14) -> dict[str, Any]:
    """What would have needed elevated rights, from the audit log (nothing is refused yet)."""
    async with request.app.state.engine.connect() as conn:
        rows = await conn.execute(
            text("SELECT a.at, a.method, a.path, a.class, a.client, p.name AS person, coalesce(a.elevated, false) AS elevated "
                 "FROM audit_log a LEFT JOIN person p ON p.id = a.person_id "
                 "WHERE a.class IS NOT NULL AND a.at > now() - make_interval(days => :d) ORDER BY a.at DESC LIMIT 200"),
            {"d": max(1, min(days, 90))},
        )  # fmt: skip
        items = [{"at": r.at, "method": r.method, "path": r.path, "class": r._mapping["class"], "client": r.client,
                  "person": r.person, "elevated": r.elevated, "would_have_needed_elevation": not r.elevated} for r in rows]
    return {"enforcing": False, "items": items, "would_have_needed": sum(1 for i in items if not i["elevated"]), "of": len(items)}


async def _tell_admins(request: Request, message: str, *, exclude: str) -> None:
    """A note to the other admins (ntfy), best effort: elevated rights are always visible to the others."""
    try:
        from app import notify

        await notify.send(request.app.state.engine, "people", f"people-{time.time():.0f}", "Admin mode", message, priority=4, force=True)
    except Exception as exc:  # noqa: BLE001 - a failed note must never block or undo the confirmation
        log.info("people: could not send the admin note: %s", exc)
