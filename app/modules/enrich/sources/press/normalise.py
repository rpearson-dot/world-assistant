"""Newspaper mentions as plain dicts. Pure.

Only the headline, the outlet, the date and the link are kept, never the article text: the link is the way to read
it. The Guardian's terms allow personal, non-commercial use, and ask that withdrawn articles are not kept (every
refresh replaces what was stored). GDELT gives metadata only.
"""

from __future__ import annotations

import hashlib
import re
from datetime import date
from typing import Any

from app.modules.enrich.match import tokens

GUARDIAN_NOTE = "The Guardian (Open Platform, non-commercial use)"


def _s(v: Any, n: int = 300) -> str | None:
    s = str(v).strip() if v is not None else ""
    return s[:n] or None


def _day(v: Any) -> str | None:
    """A day from '2026-11-30T12:00:00Z' (the Guardian) or '20261130T120000Z' (GDELT)."""
    m = re.match(r"(\d{4})-?(\d{2})-?(\d{2})", str(v or ""))
    if not m:
        return None
    try:
        return date(*(int(x) for x in m.groups())).isoformat()
    except ValueError:
        return None


def _kind(title: str | None, section: str | None = None) -> str:
    t = (title or "").lower()
    if "review" in t and (("restaurant" in t) or (section or "").lower() in ("food", "life and style", "travel")):
        return "review"
    return "mention"


def _id(subject: str, url: str) -> str:
    return hashlib.sha1(f"{subject}|{url}".encode(), usedforsecurity=False).hexdigest()[:20]


def query_for(name: str, town: str | None = None) -> str:
    """A search that wants the name as a phrase, and the town beside it."""
    n = " ".join(tokens(name, drop_stop=False)) or name
    return f'"{n}"' + (f" {town}" if town else "")


def mentions_title(item: dict[str, Any], name: str) -> bool:
    """Does the headline carry the business's distinguishing words? A full-text search finds pages that only mention a
    word in passing, so a hit whose headline lacks the name is kept as a weaker 'mention' only when it has them all."""
    want = set(tokens(name))
    have = set(tokens(item.get("title")))
    return bool(want) and want <= have


def parse_guardian(d: Any, subject: str) -> list[dict[str, Any]]:
    out = []
    for r in ((d or {}).get("response") or {}).get("results") or []:
        url = _s(r.get("webUrl"), 400)
        title = _s(r.get("webTitle"))
        if not url or not title:
            continue
        out.append({"id": _id(subject, url), "subject": subject, "source": "guardian", "title": title,
                    "outlet": "The Guardian", "url": url, "published": _day(r.get("webPublicationDate")),
                    "kind": _kind(title, r.get("sectionName"))})  # fmt: skip
    return out


def parse_gdelt(d: Any, subject: str) -> list[dict[str, Any]]:
    out = []
    for r in (d or {}).get("articles") or []:
        url = _s(r.get("url"), 400)
        title = _s(r.get("title"))
        if not url or not title:
            continue
        out.append({"id": _id(subject, url), "subject": subject, "source": "gdelt", "title": title,
                    "outlet": _s(r.get("domain"), 80), "url": url, "published": _day(r.get("seendate")),
                    "kind": _kind(title)})  # fmt: skip
    return out


def words(items: list[dict[str, Any]]) -> str:
    if not items:
        return "No newspaper coverage found."
    rev = [i for i in items if i.get("kind") == "review"]
    top = rev[0] if rev else items[0]
    when = f", {top['published']}" if top.get("published") else ""
    return f"{len(items)} press item{'s' if len(items) != 1 else ''}, latest {top.get('outlet') or 'press'}{when}: {top['title']}"


__all__ = ["date", "parse_gdelt", "parse_guardian", "query_for", "words"]
