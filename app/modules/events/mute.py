"""Muted events (by name, or a word in them, set on the Events page): kept apart from the Events page so the graph can
leave them out without bringing in the page and its browser script."""

from __future__ import annotations

from typing import Any


def _norm(s: str | None) -> str:
    return " ".join(str(s or "").lower().split())


def is_muted(e: dict[str, Any], m: dict[str, list[str]]) -> str | None:
    """Why an event is muted (its name, or a word in it), or None."""
    name = _norm(e.get("name"))
    if name and name in {_norm(n) for n in m.get("names") or []}:
        return "the event"
    hay = " ".join(_norm(e.get(k)) for k in ("name", "venue", "description", "town"))
    for w in m.get("words") or []:
        w = _norm(w)
        if w and w in hay:
            return f'the word "{w}"'
    return None
