"""Passkeys (WebAuthn): sign in with a phone's or computer's own unlock (Face ID, fingerprint, Windows Hello, a security key).

This is the server's half: build the options the browser needs, then check what it sends back. It uses `cryptography`
(already installed) and the small CBOR reader beside it, rather than a new dependency.

Kept deliberately narrow: ES256 and RS256 keys (what every platform passkey uses), the browser must have unlocked the
authenticator (user verification), and the attestation statement is not checked (the key is the person's own; there is
no manufacturer to trust). A passkey belongs to a web address (the "relying party id"), so it works only on the address
it was made on, and only over https (or localhost)."""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

from app.people import cbor

FLAG_UP, FLAG_UV, FLAG_AT = 0x01, 0x04, 0x40
ALGS = (-7, -257)  # ES256, RS256


class WebAuthnError(ValueError):
    pass


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def new_challenge() -> str:
    return b64u(secrets.token_bytes(32))


def rp_for(host_header: str, https: bool) -> tuple[str, str]:
    """(relying party id, expected origin) for the address the page was opened on. Passkeys need https, except on
    localhost."""
    host = (host_header or "").strip().lower()
    name = host.rsplit(":", 1)[0] if host.count(":") == 1 and not host.startswith("[") else host
    if not name:
        raise WebAuthnError("no host name")
    if not https and name not in ("localhost", "127.0.0.1"):
        raise WebAuthnError("passkeys need https: open World Assistant on its tailnet address")
    return name, f"{'https' if https else 'http'}://{host}"


def registration_options(*, rp_id: str, rp_name: str, user_id: str, user_name: str, challenge: str, exclude: list[str]) -> dict[str, Any]:
    return {
        "challenge": challenge,
        "rp": {"id": rp_id, "name": rp_name},
        "user": {"id": b64u(user_id.encode()), "name": user_name, "displayName": user_name},
        "pubKeyCredParams": [{"type": "public-key", "alg": a} for a in ALGS],
        "authenticatorSelection": {"residentKey": "preferred", "userVerification": "required"},
        "attestation": "none",
        "timeout": 120000,
        "excludeCredentials": [{"type": "public-key", "id": c} for c in exclude],
    }


def authentication_options(*, rp_id: str, challenge: str, allow: list[str]) -> dict[str, Any]:
    return {
        "challenge": challenge,
        "rpId": rp_id,
        "userVerification": "required",
        "timeout": 120000,
        "allowCredentials": [{"type": "public-key", "id": c} for c in allow],
    }


def _check_client_data(raw_b64: str, kind: str, challenge: str, origin: str) -> bytes:
    raw = unb64u(raw_b64)
    try:
        cd = json.loads(raw)
    except ValueError as exc:
        raise WebAuthnError("unreadable client data") from exc
    if cd.get("type") != kind:
        raise WebAuthnError("wrong kind of request")
    if cd.get("challenge") != challenge:
        raise WebAuthnError("the challenge does not match (it may have expired)")
    if cd.get("origin") != origin:
        raise WebAuthnError("made on a different address")
    return raw


def _auth_data(ad: bytes, rp_id: str) -> tuple[int, int]:
    if len(ad) < 37:
        raise WebAuthnError("authenticator data too short")
    if ad[:32] != hashlib.sha256(rp_id.encode()).digest():
        raise WebAuthnError("made for a different site")
    flags = ad[32]
    if not flags & FLAG_UP:
        raise WebAuthnError("the person was not present")
    if not flags & FLAG_UV:
        raise WebAuthnError("the device did not check who it was (unlock needed)")
    return flags, int.from_bytes(ad[33:37], "big")


def _public_key_pem(cose: dict[Any, Any]) -> str:
    alg = cose.get(3)
    try:
        if alg == -7 and cose.get(1) == 2 and cose.get(-1) == 1:
            nums = ec.EllipticCurvePublicNumbers(int.from_bytes(cose[-2], "big"), int.from_bytes(cose[-3], "big"), ec.SECP256R1())
            key: Any = nums.public_key()
        elif alg == -257 and cose.get(1) == 3:
            key = rsa.RSAPublicNumbers(int.from_bytes(cose[-2], "big"), int.from_bytes(cose[-1], "big")).public_key()
        else:
            raise WebAuthnError("a key type this server does not accept")
    except (KeyError, TypeError, ValueError) as exc:
        raise WebAuthnError("unreadable public key") from exc
    return key.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()


def verify_registration(*, challenge: str, rp_id: str, origin: str, client_data_json: str, attestation_object: str) -> dict[str, Any]:
    """Check a new passkey. Returns {credential_id, public_key, sign_count}."""
    _check_client_data(client_data_json, "webauthn.create", challenge, origin)
    try:
        att = cbor.loads(unb64u(attestation_object))
        ad = att["authData"]
    except (cbor.CborError, KeyError, TypeError, ValueError) as exc:
        raise WebAuthnError("unreadable attestation") from exc
    flags, count = _auth_data(ad, rp_id)
    if not flags & FLAG_AT or len(ad) < 55:
        raise WebAuthnError("no credential in the response")
    n = int.from_bytes(ad[53:55], "big")
    cred_id = ad[55 : 55 + n]
    try:
        cose, _ = cbor.loads_prefix(ad[55 + n :])
    except cbor.CborError as exc:
        raise WebAuthnError("unreadable public key") from exc
    if not cred_id or not isinstance(cose, dict):
        raise WebAuthnError("no credential in the response")
    return {"credential_id": b64u(cred_id), "public_key": _public_key_pem(cose), "sign_count": count}


def verify_assertion(*, challenge: str, rp_id: str, origin: str, public_key_pem: str, sign_count: int,
                     client_data_json: str, authenticator_data: str, signature: str) -> int:
    """Check a sign-in. Returns the new signature counter."""
    raw = _check_client_data(client_data_json, "webauthn.get", challenge, origin)
    ad = unb64u(authenticator_data)
    _flags, count = _auth_data(ad, rp_id)
    signed = ad + hashlib.sha256(raw).digest()
    key = serialization.load_pem_public_key(public_key_pem.encode())
    sig = unb64u(signature)
    try:
        if isinstance(key, ec.EllipticCurvePublicKey):
            key.verify(sig, signed, ec.ECDSA(hashes.SHA256()))
        elif isinstance(key, rsa.RSAPublicKey):
            key.verify(sig, signed, padding.PKCS1v15(), hashes.SHA256())
        else:
            raise WebAuthnError("unsupported key")
    except InvalidSignature as exc:
        raise WebAuthnError("the signature is wrong") from exc
    if (count or sign_count) and count <= sign_count:
        raise WebAuthnError("the counter went backwards: this passkey may have been copied")
    return count
