"""Authenticator-app codes (TOTP, RFC 6238): the six digits that Google Authenticator, Microsoft Authenticator, Authy,
1Password, Bitwarden and the like show. Standard library only."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote

STEP_S = 30
DIGITS = 6


def new_secret() -> str:
    """A fresh shared secret: 20 random bytes as base32 (what an authenticator app asks for)."""
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _key(secret: str) -> bytes:
    s = secret.strip().replace(" ", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def code_at(secret: str, counter: int) -> str:
    mac = hmac.new(_key(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    o = mac[-1] & 0x0F
    n = (struct.unpack(">I", mac[o : o + 4])[0] & 0x7FFFFFFF) % (10**DIGITS)
    return str(n).zfill(DIGITS)


def counter_now(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // STEP_S)


def verify(secret: str, code: str, *, last_counter: int | None = None, now: float | None = None) -> int | None:
    """The time-step counter the code belongs to if it is right (one step either side is allowed for clock drift),
    otherwise None. A counter at or below `last_counter` is refused, so a code cannot be used twice."""
    c = (code or "").strip().replace(" ", "")
    if len(c) != DIGITS or not c.isdigit():
        return None
    now_c = counter_now(now)
    for cand in (now_c, now_c - 1, now_c + 1):
        if last_counter is not None and cand <= last_counter:
            continue
        if hmac.compare_digest(code_at(secret, cand), c):
            return cand
    return None


def otpauth_uri(secret: str, account: str, issuer: str = "World Assistant") -> str:
    """The link an authenticator app opens (or a QR code carries) to add the account."""
    label = quote(f"{issuer}:{account}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}&algorithm=SHA1&digits={DIGITS}&period={STEP_S}"


def qr_svg(uri: str) -> str:
    """The QR code for an otpauth:// link as an SVG image (scan it with an authenticator app). Nothing leaves the server."""
    import io

    import segno

    buf = io.BytesIO()
    segno.make(uri, error="m").save(buf, kind="svg", scale=6, border=3, xmldecl=False, svgns=True, nl=False, dark="black", light="white")
    return buf.getvalue().decode()
