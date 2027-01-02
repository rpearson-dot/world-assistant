"""Birthdays and other days to make a card for: from people's dates of birth (People), the shared calendar, and events
accepted from emails and scans (Inbox). Found by the worker and kept, so that Home can offer them at once.

A day is known by what its event is called ("Person A's birthday"), or a date of birth. The same day from two places is
offered once. Nobody is offered a card for themselves.
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import text

log = logging.getLogger("wa.cards")
AHEAD = 62  # days looked ahead: more than can be asked for
KINDS: dict[str, tuple[str, str, str]] = {  # kind -> (words that say so, what the front starts with, its name)
    "anniversary": (r"anniversary", "Happy anniversary", "anniversary"),
    "birthday": (r"birthday|b-?day", "Happy birthday", "birthday"),
    "wedding": (r"wedding|getting married|civil partnership", "Congratulations", "wedding"),
    "christening": (r"christening|baptism|naming (?:day|ceremony)|dedication", "With love on your special day", "christening"),
    "baby": (r"baby shower|new baby|baby due", "Welcome to the world", "new baby"),
    "engagement": (r"engagement (?:party|do|drinks)", "Congratulations", "engagement"),
    "retirement": (r"retirement|leaving (?:do|party|drinks)", "Happy retirement", "retirement"),
    "graduation": (r"graduation", "Congratulations", "graduation"),
}
NOT = re.compile(r"\b(?:buy|order|post|send|present|gift|card|cake|rsvp|fair|rehearsal|fitting|meeting|dress|invoice|deposit|thank you|plan|book|reminder)\b", re.IGNORECASE)
_SMALL = {"s", "the", "and", "of", "a", "an", "party", "birthday", "bday", "anniversary", "wedding", "day", "s'", "mr", "mrs", "ms", "th", "st", "nd", "rd", "invited", "you", "to"}


def kind_of(what: str) -> str | None:
    """What sort of day this is, if it is one for a card. A job about it ("buy a birthday present") is not."""
    if NOT.search(what):
        return None
    return next((k for k, (words, *_) in KINDS.items() if re.search(rf"\b(?:{words})\b", what, re.IGNORECASE)), None)


def name_in(what: str, kind: str) -> str:
    """Whose day it is, from what the event is called: "Person A's 40th birthday party" is Person A. "" if it does not say."""
    what = re.sub(r"\s+", " ", what).strip(" .!")
    m = re.match(r"^(.{1,60}?)(?:['\u2019]s?)\s+(?:\d{1,3}(?:st|nd|rd|th)\s+)?(?:\w+\s+){0,2}?(?:" + KINDS[kind][0] + r")\b", what, re.IGNORECASE)
    if m:
        return m[1].strip()
    m = re.match(r"^(?:happy\s+)?(?:" + KINDS[kind][0] + r")\s*(?:[:\-\u2013]|of|for)\s*(.{1,60})$", what, re.IGNORECASE)
    if m:
        return m[1].strip()
    m = re.match(r"^([A-Z][\w'\u2019-]+(?:(?:\s+(?:and|&))?\s+[A-Z][\w'\u2019-]+){0,3})\s+(?:\d{1,3}(?:st|nd|rd|th)\s+)?(?:" + KINDS[kind][0] + r")\b", what)
    return m[1].strip() if m else ""


def _words(v: str) -> set[str]:
    return {w for w in re.findall(r"[^\W\d_]+", v.casefold()) if w not in _SMALL}


def on_year(d: date, year: int) -> date:
    """This day in a year: 29 February is the 28th in most."""
    try:
        return d.replace(year=year)
    except ValueError:
        return date(year, 2, 28)


def next_of(d: date, start: date) -> date:
    t = on_year(d, start.year)
    return t if t >= start else on_year(d, start.year + 1)


def when_next(e: dict[str, Any], start: date) -> date | None:
    """When a calendar event next happens. Only yearly repeats are followed; any other repeat counts on its first day."""
    s = e["start"]
    d = s.date() if isinstance(s, datetime) else s
    parts = (p.split("=", 1) for p in str(e.get("rrule") or "").upper().split(";") if "=" in p)
    rule = dict(parts)
    if rule.get("FREQ") != "YEARLY" or d >= start:
        return d if d >= start else None
    n = next_of(d, start)
    gap = rule.get("INTERVAL", "1")
    every = int(gap) if gap.isdigit() else 1
    if every > 1 and (n.year - d.year) % every:
        return None
    if rule.get("COUNT", "").isdigit() and (n.year - d.year) // max(1, every) >= int(rule["COUNT"]):
        return None
    until = re.match(r"(\d{4})(\d\d)(\d\d)", rule.get("UNTIL", ""))
    return None if until and n > date(int(until[1]), int(until[2]), int(until[3])) else n


def from_event(what: str, on: date, source: str) -> dict[str, Any] | None:
    k = kind_of(what)
    if k is None:
        return None
    return {"kind": k, "what": what.strip()[:120], "name": name_in(what, k), "on": on, "person_id": None, "source": source}


def from_people(people: list[dict[str, Any]], profiles: dict[str, dict[str, Any]], start: date) -> list[dict[str, Any]]:
    out = []
    for p in people:
        born = (profiles.get(str(p["id"])) or {}).get("born")
        if p.get("disabled_at") or not born:
            continue
        b = date.fromisoformat(born)
        on = next_of(b, start)
        if on.year > b.year:
            out.append({"kind": "birthday", "what": f"{p['name']}'s birthday ({on.year - b.year})", "name": p["name"], "on": on, "person_id": str(p["id"]), "source": "people"})
    return out


def once(found: list[dict[str, Any]], people: list[dict[str, Any]], start: date) -> list[dict[str, Any]]:
    """Each day once: the same kind on the same day for the same name. A date of birth is kept before a calendar's event, and
    an event naming one person of the household is theirs, so they are not offered it."""
    out: list[dict[str, Any]] = []
    names = {str(p["id"]): _words(p["name"]) for p in people if not p.get("disabled_at")}
    for o in sorted(found, key=lambda x: (x["on"], x["source"] != "people", x["what"])):
        if not start <= o["on"] <= start + timedelta(days=AHEAD):
            continue
        w = _words(o["name"] or o["what"])
        same = next((x for x in out if x["kind"] == o["kind"] and x["on"] == o["on"] and (not w or not _words(x["name"] or x["what"]) or w & _words(x["name"] or x["what"]))), None)
        if same:
            continue
        if not o["person_id"] and o["kind"] == "birthday":
            theirs = [i for i, n in names.items() if w and (w <= n or n <= w)]
            o = {**o, "person_id": theirs[0] if len(theirs) == 1 else None}
        out.append({**o, "key": f"{o['kind']}:{o['on'].isoformat()}:{'-'.join(sorted(w))[:60]}"})
    return out


async def collect(engine: Any, start: date) -> dict[str, Any]:
    """Look everywhere, and keep what is coming. A place that cannot be read is left for the next time: what it gave before
    stays."""
    from app.modules.gate import is_enabled
    from app.people import profiles, store

    missing = []
    async with engine.connect() as conn:
        people = [dict(p) for p in await store.all_people(conn)]
        found = from_people(people, await profiles.all_profiles(conn), start)
        if await is_enabled("inbox", engine):
            rows = await conn.execute(text("SELECT data->>'what' AS what, data->>'date' AS d FROM inbox_proposal WHERE kind = 'event' AND state = 'accepted' "
                                           "AND data->>'date' BETWEEN :a AND :z"), {"a": start.isoformat(), "z": (start + timedelta(days=AHEAD)).isoformat()})  # fmt: skip
            for r in rows:
                try:
                    o = from_event(r.what or "", date.fromisoformat((r.d or "")[:10]), "inbox")
                except ValueError:
                    continue
                found += [o] if o else []
    if await is_enabled("inbox", engine):
        from app.modules.inbox.api import feed_events

        try:
            for e in await feed_events():
                on = when_next(e, start)
                o = from_event(e.get("summary") or "", on, "calendar") if on and str(e.get("status") or "").upper() != "CANCELLED" else None
                found += [o] if o else []
        except Exception as exc:  # noqa: BLE001 - the calendar is someone else's server: the rest still counts
            log.info("cards: the shared calendar could not be read (%s)", type(exc).__name__)
            missing.append("the shared calendar")
    rows_ = once(found, people, start)
    async with engine.begin() as conn:
        for o in rows_:
            await conn.execute(text(
                "INSERT INTO card_occasion (key, kind, what, name, on_date, person_id, source) VALUES (:key, :kind, :what, :name, :on, CAST(:person_id AS uuid), :source) "
                "ON CONFLICT (key) DO UPDATE SET what = EXCLUDED.what, name = EXCLUDED.name, person_id = EXCLUDED.person_id, source = EXCLUDED.source, seen_at = now()"),
                {k: o[k] for k in ("key", "kind", "what", "name", "on", "person_id", "source")})  # fmt: skip
        keep = [o["key"] for o in rows_]
        await conn.execute(text("DELETE FROM card_occasion WHERE on_date < :old OR (state = 'open' AND NOT key = ANY(:keep) AND (source <> 'calendar' OR :read))"),
                           {"old": start - timedelta(days=40), "keep": keep, "read": not missing})  # fmt: skip
    return {"coming": len(rows_), "missing": missing}


async def coming(engine: Any, start: date, days: int, who: str | None) -> list[dict[str, Any]]:
    """What to offer a card for now, soonest first; never to the person whose day it is."""
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT o.key, o.kind, o.what, o.name, o.on_date, (SELECT max(c.id) FROM card c WHERE c.occasion = o.key) AS card FROM card_occasion o "
            "WHERE o.state = 'open' AND o.on_date BETWEEN :a AND :z AND (o.person_id IS NULL OR o.person_id::text IS DISTINCT FROM :w) ORDER BY o.on_date, o.what LIMIT 50"),
            {"a": start, "z": start + timedelta(days=days), "w": who})).mappings().all()  # fmt: skip
    return [{**r, "on_date": r["on_date"].isoformat(), "in_days": (r["on_date"] - start).days} for r in rows]
