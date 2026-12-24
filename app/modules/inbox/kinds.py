"""What a message is, as you say it: post (the default: read for events, things to do and filing), a recipe (to the
Recipes page) or something to archive (a certificate, a warranty: only filed, and kept for good).

By email, a word of yours says it, never a word in what you forward:
- the subject starting with it and a colon, before any "Fwd:" ("Recipe: Fox sauce", "archive: Fwd: boiler certificate"),
  or the subject being just the word;
- the first line of your note being just the word ("recipe"), or starting with it and a colon;
- the address it was sent to, with the word after a plus (home+recipe@...), which Gmail delivers to the same mailbox.
On the printer, the name scanned to says it; on the Inbox and Scans pages, "What is this?".
"""

from __future__ import annotations

import re
from email.utils import getaddresses
from typing import Any

KINDS = ("post", "recipe", "archive")
WORDS = {"recipe": "recipe", "recipes": "recipe", "archive": "archive", "keep": "archive", "certificate": "archive",
         "certificates": "archive", "post": "post"}  # fmt: skip
LABEL = {"post": "post", "recipe": "a recipe", "archive": "to archive"}
_SUBJECT = re.compile(r"^\s*\[?(\w+)\]?\s*(?::|$)\s*", re.IGNORECASE)
_NOTE = re.compile(r"^\s*(\w+)\s*[:.!-]?\s*$|^\s*(\w+)\s*:\s*", re.IGNORECASE)


def from_subject(subject: str) -> tuple[str | None, str]:
    """The kind a subject starts with ("Recipe: Fox sauce"), and the subject without it."""
    m = _SUBJECT.match(subject or "")
    if m and m.group(1).lower() in WORDS:
        return WORDS[m.group(1).lower()], subject[m.end():].strip()
    return None, subject


def from_note(note: str) -> str | None:
    first = next((line for line in (note or "").splitlines() if line.strip()), "")
    m = _NOTE.match(first)
    w = m and (m.group(1) or m.group(2))
    return WORDS.get(w.lower()) if w else None


def from_addresses(msg: Any) -> str | None:
    """home+recipe@... in To, Cc, Delivered-To or X-Original-To."""
    heads = [str(v) for h in ("To", "Cc", "Delivered-To", "X-Original-To") for v in (msg.get_all(h) or [])]
    for _, addr in getaddresses(heads):
        local = addr.split("@", 1)[0]
        if "+" in local and local.rsplit("+", 1)[1].lower() in WORDS:
            return WORDS[local.rsplit("+", 1)[1].lower()]
    return None


def of_email(msg: Any, subject: str, note: str) -> tuple[str, str]:
    """(kind, the subject without its word) for an admitted email: the address, then the subject, then the note."""
    k, rest = from_subject(subject)
    return from_addresses(msg) or k or from_note(note) or "post", rest if k else subject
