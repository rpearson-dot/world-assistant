"""Bluesky search results, reduced to what is used: when, what it says (to be read and dropped) and a link to it.

The author's name, handle and profile are never read. The link uses the author's DID, which names an account without a
profile; it is kept only for the few posts behind a flag, so the person checking the flag can open them.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})")
_URI = re.compile(r"^at://(did:[a-z]+:[A-Za-z0-9._:%-]+)/app\.bsky\.feed\.post/([A-Za-z0-9]+)$")


def when(s: Any) -> datetime | None:
    m = _ISO.match(str(s or ""))
    if not m:
        return None
    y, mo, d, h, mi, se = (int(x) for x in m.groups())
    try:
        return datetime(y, mo, d, h, mi, se, tzinfo=UTC)
    except ValueError:
        return None


def link(uri: str) -> str | None:
    m = _URI.match(uri or "")
    return f"https://bsky.app/profile/{m.group(1)}/post/{m.group(2)}" if m else None


def account_of(uri: str) -> str:
    m = _URI.match(uri or "")
    return m.group(1) if m else ""


def parse_profiles(d: Any) -> list[dict[str, Any]]:
    """[{created, avatar, bio, followers}]: only what says how established an account is. Names and handles are not read."""
    return [{"created": when(p.get("createdAt")), "avatar": bool(p.get("avatar")), "bio": bool(str(p.get("description") or "").strip()),
             "followers": int(p.get("followersCount") or 0)} for p in (d or {}).get("profiles") or []]  # fmt: skip


def parse_posts(d: Any) -> list[dict[str, Any]]:
    """[{at, text, uri, by}] newest first as sent (by: an account id, used to count different accounts). Posts without a time or text are dropped."""
    out: list[dict[str, Any]] = []
    for p in (d or {}).get("posts") or []:
        rec = p.get("record") or {}
        at = when(rec.get("createdAt") or p.get("indexedAt"))
        text = str(rec.get("text") or "").strip()
        if at and text:
            uri = str(p.get("uri") or "")
            out.append({"at": at, "text": text, "uri": uri, "by": account_of(uri)})
    return out
