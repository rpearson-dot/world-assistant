"""An outside sign-in service (Pocket ID, or any OpenID Connect provider), on trial: link and compare, nothing more.

While on trial ("shadow") a person who World Assistant already knows (by their Tailscale login) can link their account
there, and test the link again whenever they like. World Assistant records which account it is and whether the two
agree. **Nothing is granted by it**: no session, no access, no admin mode. Who someone is still comes from Tailscale
(app/people). Enforcing comes later, once it has been tried (docs/pocket-id.md).

The flow is the standard one for a web app: authorisation code with PKCE (S256), a one-time `state` and `nonce` kept
in person_challenge for five minutes, the code exchanged on the internal network, and the ID token checked here
(signature against the provider's published keys, issuer, audience, expiry, nonce). Only asymmetric signatures are
accepted.

Two addresses: `issuer` is the provider's own HTTPS address, the one browsers open (passkeys are tied to it) and the
`iss` in its tokens; `internal_url` is how this server reaches it on the compose network (http://pocket-id:1411), used
for discovery, the code exchange and the keys. Endpoints the provider names under its issuer are reached through the
internal address instead.

Settings (app_setting "people.oidc"): mode (off, shadow), issuer, client_id, internal_url. The client secret is a key
(pocketid_client_secret), saved from the People page or Settings, never in the database.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import time
from typing import Any
from urllib.parse import urlencode, urlsplit

import httpx
import jwt
from sqlalchemy import text

SETTING = "people.oidc"
KEY = "pocketid_client_secret"
CHALLENGE = "oidc"
MODES = ("off", "shadow")
DEFAULT: dict[str, Any] = {"mode": "off", "issuer": "", "client_id": "", "internal_url": "http://pocket-id:1411"}
ALGS = ("RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "EdDSA")  # never HS* or none
LEEWAY_S = 60
CACHE_S = 600
_cache: dict[str, tuple[float, Any]] = {}


class OIDCError(Exception):
    """Something the person or admin can act on; the text is shown as it is."""


# --- settings ---------------------------------------------------------------------------------------------------------
def _defaults() -> dict[str, Any]:
    """With docker-compose.pocketid.yml, its address is known (WA_POCKETID_URL), so nobody has to type it."""
    env = os.environ.get("WA_POCKETID_URL", "").strip().rstrip("/")
    return {**DEFAULT, "issuer": env if env.startswith("https://") and not env.endswith(".") else ""}


async def settings(conn: Any) -> dict[str, Any]:
    v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": SETTING})).scalar()
    v = json.loads(v) if isinstance(v, str) else (v or {})
    base = _defaults()
    out = {**base, **{k: v[k] for k in DEFAULT if k in v}}
    if not out["issuer"]:
        out["issuer"] = base["issuer"]
    return out


def check_settings(s: dict[str, Any]) -> dict[str, Any]:
    """Tidy and check settings before they are saved. The issuer must be https (passkeys need it); the internal
    address may be plain http on the compose network."""
    out = {**DEFAULT, **{k: s[k] for k in DEFAULT if k in s and s[k] is not None}}
    out["issuer"] = str(out["issuer"]).strip().rstrip("/")
    out["internal_url"] = str(out["internal_url"]).strip().rstrip("/")
    out["client_id"] = str(out["client_id"]).strip()
    if out["mode"] not in MODES:
        raise OIDCError("mode is off or shadow (enforcing comes later)")
    if out["issuer"] and urlsplit(out["issuer"]).scheme != "https":
        raise OIDCError("the provider's address must start with https://")
    if out["internal_url"] and urlsplit(out["internal_url"]).scheme not in ("http", "https"):
        raise OIDCError("the internal address must start with http:// or https://")
    if out["mode"] != "off" and not (out["issuer"] and out["client_id"]):
        raise OIDCError("to try it, give the provider's address and the client ID it gave World Assistant")
    return out


async def save_settings(conn: Any, s: dict[str, Any]) -> None:
    await conn.execute(
        text("INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
             "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
        {"k": SETTING, "v": json.dumps(s)},
    )  # fmt: skip
    _cache.clear()


def client_secret() -> str:
    from app.config import SECRETS_DIR
    from app.secretstore import read_secret

    return read_secret(KEY, SECRETS_DIR)


# --- the pieces of the flow (pure) ----------------------------------------------------------------------------------
def _b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def pkce() -> tuple[str, str]:
    """(verifier, S256 challenge)."""
    verifier = _b64u(secrets.token_bytes(48))
    return verifier, _b64u(hashlib.sha256(verifier.encode()).digest())


def redirect_uri(host: str) -> str:
    """Where the provider sends the browser back: this server's own address, as the browser used it. It must be listed
    exactly in the provider's client settings."""
    host = (host or "").strip().lower()
    if not host or any(c in host for c in "/\\@ "):
        raise OIDCError("cannot tell this server's address from the request")
    return f"https://{host}/people/oidc/callback"


def authorize_url(meta: dict[str, Any], client_id: str, redirect: str, state: str, nonce: str, challenge: str) -> str:
    endpoint = str(meta.get("authorization_endpoint") or "")
    if urlsplit(endpoint).scheme != "https":
        raise OIDCError("the provider's sign-in address is not https")
    q = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect, "scope": "openid profile email groups",
         "state": state, "nonce": nonce, "code_challenge": challenge, "code_challenge_method": "S256", "prompt": "login"}  # fmt: skip
    return endpoint + ("&" if "?" in endpoint else "?") + urlencode(q)


def via_internal(url: str, issuer: str, internal: str) -> str:
    """An endpoint the provider names under its public address, reached on the internal network instead."""
    if internal and url.startswith(issuer + "/"):
        return internal + url[len(issuer) :]
    return url


def verify_id_token(token: str, keys: list[dict[str, Any]], issuer: str, client_id: str, nonce: str,
                    now: float | None = None) -> dict[str, Any]:  # fmt: skip
    """The ID token's claims, once its signature, issuer, audience, times and nonce all check out."""
    try:
        head = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise OIDCError("the sign-in token could not be read") from exc
    alg = head.get("alg")
    if alg not in ALGS:
        raise OIDCError(f"the sign-in token is signed with {alg!r}, which World Assistant does not accept")
    kid = head.get("kid")
    match = [k for k in keys if (kid is None or k.get("kid") == kid) and k.get("use", "sig") == "sig"]
    if not match:
        raise OIDCError("the provider's keys do not include the one that signed the sign-in token")
    try:
        key = jwt.PyJWK(match[0], algorithm=alg)
        claims = jwt.decode(
            token, key.key, algorithms=[alg], audience=client_id, issuer=issuer, leeway=LEEWAY_S,
            options={"require": ["exp", "iat", "iss", "aud", "sub"], "verify_iat": True},
        )  # fmt: skip
    except jwt.PyJWTError as exc:
        raise OIDCError(f"the sign-in token did not check out: {exc}") from exc
    if now is not None and float(claims["exp"]) + LEEWAY_S < now:
        raise OIDCError("the sign-in token has expired")
    aud = claims.get("aud")
    if isinstance(aud, list) and len(aud) > 1 and claims.get("azp") != client_id:
        raise OIDCError("the sign-in token was made for another app")
    if not nonce or not secrets.compare_digest(str(claims.get("nonce") or ""), nonce):
        raise OIDCError("the sign-in token does not belong to this attempt (nonce)")
    return claims


def compare(existing: dict[str, Any] | None, subject: str) -> str:
    """linked (first time), match (the same account again) or other (a different account than the one linked)."""
    if existing is None:
        return "linked"
    return "match" if existing["subject"] == subject else "other"


# --- talking to the provider ---------------------------------------------------------------------------------------
def _http() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=10, follow_redirects=False)


async def discover(s: dict[str, Any]) -> dict[str, Any]:
    """The provider's published configuration, checked to be the one we were told about."""
    key = "meta:" + s["issuer"] + "|" + s["internal_url"]
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_S:
        return dict(hit[1])
    base = s["internal_url"] or s["issuer"]
    try:
        async with _http() as c:
            r = await c.get(base + "/.well-known/openid-configuration")
            r.raise_for_status()
            meta = r.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise OIDCError(f"could not read the provider's configuration at {base}: {exc}") from exc
    if str(meta.get("issuer") or "").rstrip("/") != s["issuer"]:
        raise OIDCError(f"the provider calls itself {meta.get('issuer')!r}, not {s['issuer']!r}: set its APP_URL to that address")
    _cache[key] = (time.monotonic(), meta)
    return dict(meta)


async def signing_keys(s: dict[str, Any], meta: dict[str, Any]) -> list[dict[str, Any]]:
    url = via_internal(str(meta.get("jwks_uri") or ""), s["issuer"], s["internal_url"])
    key = "jwks:" + url
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_S:
        return list(hit[1])
    try:
        async with _http() as c:
            r = await c.get(url)
            r.raise_for_status()
            keys = list(r.json().get("keys") or [])
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        raise OIDCError(f"could not read the provider's signing keys: {exc}") from exc
    _cache[key] = (time.monotonic(), keys)
    return keys


async def exchange(s: dict[str, Any], meta: dict[str, Any], code: str, redirect: str, verifier: str) -> dict[str, Any]:
    secret = client_secret()
    url = via_internal(str(meta.get("token_endpoint") or ""), s["issuer"], s["internal_url"])
    data = {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect, "code_verifier": verifier,
            "client_id": s["client_id"]}  # fmt: skip
    try:
        async with _http() as c:
            r = await c.post(url, data=data, auth=(s["client_id"], secret) if secret else None)
    except httpx.HTTPError as exc:
        raise OIDCError(f"could not reach the provider to finish signing in: {exc}") from exc
    if r.status_code != 200:
        try:
            why = r.json().get("error_description") or r.json().get("error")
        except ValueError:
            why = r.text[:200]
        raise OIDCError(f"the provider refused to finish signing in ({r.status_code}): {why}")
    body = r.json()
    if not body.get("id_token"):
        raise OIDCError("the provider sent no sign-in token")
    return body


async def check(s: dict[str, Any]) -> dict[str, Any]:
    """Can this server reach the provider, and does it describe itself as expected? For the admin's Test button."""
    out: dict[str, Any] = {"ok": False, "secret_set": bool(client_secret())}
    try:
        meta = await discover(s)
        keys = await signing_keys(s, meta)
    except OIDCError as exc:
        out["error"] = str(exc)
        return out
    algs = meta.get("id_token_signing_alg_values_supported") or []
    out.update(ok=bool(keys), issuer=meta.get("issuer"), keys=len(keys), algorithms=algs,
               pkce=("S256" in (meta.get("code_challenge_methods_supported") or ["S256"])))  # fmt: skip
    if not keys:
        out["error"] = "the provider publishes no signing keys"
    return out


# --- the link, stored ------------------------------------------------------------------------------------------------
async def link_of(conn: Any, pid: str) -> dict[str, Any] | None:
    r = (await conn.execute(text(
        "SELECT issuer, subject, username, email, groups, linked_at, checked_at, last_result, checks FROM person_oidc "
        "WHERE person_id = CAST(:p AS uuid)"), {"p": pid})).mappings().first()  # fmt: skip
    return dict(r) if r else None


async def links(conn: Any) -> dict[str, dict[str, Any]]:
    rows = (await conn.execute(text(
        "SELECT person_id::text AS pid, username, email, groups, linked_at, checked_at, last_result, checks FROM person_oidc"
    ))).mappings().all()  # fmt: skip
    return {r["pid"]: dict(r) for r in rows}


async def record(conn: Any, pid: str, issuer: str, claims: dict[str, Any]) -> str:
    """Store or re-check a person's link from a verified ID token; returns linked, match, other or taken."""
    sub = str(claims["sub"])
    taken = (await conn.execute(text(
        "SELECT person_id::text FROM person_oidc WHERE issuer = :i AND subject = :s AND person_id <> CAST(:p AS uuid)"),
        {"i": issuer, "s": sub, "p": pid})).scalar()  # fmt: skip
    if taken:
        return "taken"
    existing = await link_of(conn, pid)
    result = compare(existing, sub)
    groups = claims.get("groups") or []
    groups = [str(g) for g in groups][:50] if isinstance(groups, list) else []
    user = str(claims.get("preferred_username") or claims.get("name") or "")[:120] or None
    email = str(claims.get("email") or "")[:200] or None
    if result == "other":  # keep the account that was linked; only note that a different one turned up
        await conn.execute(text(
            "UPDATE person_oidc SET checked_at = now(), last_result = 'other', checks = checks + 1 "
            "WHERE person_id = CAST(:p AS uuid)"), {"p": pid})  # fmt: skip
        return result
    await conn.execute(text(
        "INSERT INTO person_oidc (person_id, issuer, subject, username, email, groups, last_result) "
        "VALUES (CAST(:p AS uuid), :i, :s, :u, :e, CAST(:g AS jsonb), :r) "
        "ON CONFLICT (person_id) DO UPDATE SET issuer = EXCLUDED.issuer, username = EXCLUDED.username, "
        "email = EXCLUDED.email, groups = EXCLUDED.groups, checked_at = now(), last_result = EXCLUDED.last_result, "
        "checks = person_oidc.checks + 1"),
        {"p": pid, "i": issuer, "s": sub, "u": user, "e": email, "g": json.dumps(groups), "r": result})  # fmt: skip
    return result


async def unlink(conn: Any, pid: str) -> bool:
    r = await conn.execute(text("DELETE FROM person_oidc WHERE person_id = CAST(:p AS uuid)"), {"p": pid})
    return bool(r.rowcount)
