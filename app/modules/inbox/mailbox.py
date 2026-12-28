"""The shared mailbox: read over IMAP, never changed; calendar invitations sent over SMTP. Both with the account's app
password (Gmail: 2-Step Verification on, then myaccount.google.com/apppasswords), over TLS 1.2 or newer.

The mailbox is opened with EXAMINE (read-only) and messages fetched with BODY.PEEK, so nothing is marked read, moved or
deleted. Each message is taken once: the highest UID seen is kept per mailbox (and UIDVALIDITY, which changes if the
server renumbers). The first time, only the last FIRST_DAYS days are taken, so an old mailbox is not read from the start.
"""

from __future__ import annotations

import asyncio
import imaplib
import smtplib
import ssl
import time
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from typing import Any

FIRST_DAYS = 7
MAX_PER_RUN = 40
MAX_SIZE = 30_000_000


def _tls() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


class MailError(Exception):
    pass


def _fetch(host: str, user: str, password: str, folder: str, last: tuple[int, int] | None) -> dict[str, Any]:
    """{uidvalidity, messages: [(uid, raw bytes, received)]} newer than `last` (uidvalidity, uid)."""
    try:
        m = imaplib.IMAP4_SSL(host, 993, ssl_context=_tls(), timeout=60)
    except (OSError, imaplib.IMAP4.error) as exc:
        raise MailError(f"could not connect to {host} ({type(exc).__name__})") from exc
    try:
        try:
            m.login(user, password)
        except imaplib.IMAP4.error as exc:
            raise MailError("the mailbox refused the address or app password") from exc
        typ, _ = m.select(f'"{folder}"', readonly=True)  # EXAMINE: nothing can change
        if typ != "OK":
            raise MailError(f"there is no folder {folder!r}")
        uv = int((m.untagged_responses.get("UIDVALIDITY") or [b"0"])[0])
        if last and last[0] == uv:
            typ, data = m.uid("SEARCH", None, f"UID {last[1] + 1}:*")
        else:
            since = (datetime.now(UTC) - timedelta(days=FIRST_DAYS)).strftime("%d-%b-%Y")
            typ, data = m.uid("SEARCH", None, f"SINCE {since}")
        uids = sorted(int(x) for x in (data[0] or b"").split()) if typ == "OK" else []
        if last and last[0] == uv:
            uids = [u for u in uids if u > last[1]]
        out = []
        for uid in uids[:MAX_PER_RUN]:
            typ, sz = m.uid("FETCH", str(uid), "(RFC822.SIZE)")
            size = 0
            if typ == "OK" and sz and isinstance(sz[0], bytes) and b"RFC822.SIZE" in sz[0]:
                size = int(sz[0].split(b"RFC822.SIZE")[1].strip(b" )").split()[0])
            if size > MAX_SIZE:
                out.append((uid, b"", None))
                continue
            typ, data = m.uid("FETCH", str(uid), "(BODY.PEEK[] INTERNALDATE)")
            raw = next((p[1] for p in data if isinstance(p, tuple) and len(p) > 1), b"") if typ == "OK" else b""
            received = None
            head = next((p[0] for p in data if isinstance(p, tuple)), b"") if typ == "OK" else b""
            if b"INTERNALDATE" in head:
                t = imaplib.Internaldate2tuple(head)
                if t:
                    received = datetime.fromtimestamp(time.mktime(t), UTC)
            out.append((uid, raw, received))
        return {"uidvalidity": uv, "messages": out, "more": len(uids) > MAX_PER_RUN}
    finally:
        try:
            m.logout()
        except Exception:  # noqa: BLE001, S110 - closing a connection that may already be gone
            pass


def _fetch_one(host: str, user: str, password: str, folder: str, uv: int, uid: int) -> bytes:
    """One email again, by its UID, if the folder's UIDVALIDITY is still `uv` (else the UID may now be another email)."""
    try:
        m = imaplib.IMAP4_SSL(host, 993, ssl_context=_tls(), timeout=60)
    except (OSError, imaplib.IMAP4.error) as exc:
        raise MailError(f"could not connect to {host} ({type(exc).__name__})") from exc
    try:
        try:
            m.login(user, password)
        except imaplib.IMAP4.error as exc:
            raise MailError("the mailbox refused the address or app password") from exc
        typ, _ = m.select(f'"{folder}"', readonly=True)
        if typ != "OK":
            raise MailError(f"there is no folder {folder!r}")
        if int((m.untagged_responses.get("UIDVALIDITY") or [b"0"])[0]) != uv:
            raise MailError("the mailbox has been renumbered since: forward it again")
        typ, sz = m.uid("FETCH", str(uid), "(RFC822.SIZE)")
        head = sz[0] if typ == "OK" and sz and isinstance(sz[0], bytes) else b""
        if b"RFC822.SIZE" in head and int(head.split(b"RFC822.SIZE")[1].strip(b" )").split()[0]) > MAX_SIZE:
            raise MailError("it is too large to read")
        typ, data = m.uid("FETCH", str(uid), "(BODY.PEEK[])")
        raw = next((p[1] for p in data if isinstance(p, tuple) and len(p) > 1), b"") if typ == "OK" else b""
        if not raw:
            raise MailError("it is no longer in the mailbox")
        return bytes(raw)
    finally:
        try:
            m.logout()
        except Exception:  # noqa: BLE001, S110 - closing a connection that may already be gone
            pass


async def fetch_one(cfg: dict[str, Any], password: str, uv: int, uid: int) -> bytes:
    return await asyncio.to_thread(_fetch_one, cfg["imap_host"], cfg["address"], password, cfg.get("folder") or "INBOX", uv, uid)


async def fetch(cfg: dict[str, Any], password: str, last: tuple[int, int] | None) -> dict[str, Any]:
    return await asyncio.to_thread(_fetch, cfg["imap_host"], cfg["address"], password, cfg.get("folder") or "INBOX", last)


def _send(cfg: dict[str, Any], password: str, msg: EmailMessage) -> None:
    try:
        with smtplib.SMTP(cfg.get("smtp_host") or "smtp.gmail.com", 587, timeout=60) as s:
            s.starttls(context=_tls())
            s.login(cfg["address"], password)
            s.send_message(msg)
    except smtplib.SMTPAuthenticationError as exc:
        raise MailError("the mail server refused the address or app password") from exc
    except (OSError, smtplib.SMTPException) as exc:
        raise MailError(f"the invitation could not be sent ({type(exc).__name__})") from exc


async def send(cfg: dict[str, Any], password: str, msg: EmailMessage) -> None:
    await asyncio.to_thread(_send, cfg, password, msg)


def _check(cfg: dict[str, Any], password: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    try:
        m = imaplib.IMAP4_SSL(cfg["imap_host"], 993, ssl_context=_tls(), timeout=30)
        try:
            m.login(cfg["address"], password)
            typ, _ = m.select(f'"{cfg.get("folder") or "INBOX"}"', readonly=True)
            out["read"] = {"ok": typ == "OK", "detail": "the mailbox opened (read-only)" if typ == "OK" else "no such folder"}
        finally:
            try:
                m.logout()
            except Exception:  # noqa: BLE001, S110
                pass
    except (OSError, imaplib.IMAP4.error) as exc:
        out["read"] = {"ok": False, "detail": f"reading failed: {type(exc).__name__}: {str(exc)[:120]}"}
    try:
        with smtplib.SMTP(cfg.get("smtp_host") or "smtp.gmail.com", 587, timeout=30) as s:
            s.starttls(context=_tls())
            s.login(cfg["address"], password)
        out["send"] = {"ok": True, "detail": "signed in to send invitations (nothing sent)"}
    except (OSError, smtplib.SMTPException) as exc:
        out["send"] = {"ok": False, "detail": f"sending failed: {type(exc).__name__}"}
    return out


async def check(cfg: dict[str, Any], password: str) -> dict[str, Any]:
    return await asyncio.to_thread(_check, cfg, password)
