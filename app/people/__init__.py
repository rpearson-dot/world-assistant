"""Who is acting: the one place the core knows about the people who use World Assistant.

A module may use this or not care who the user is. It never keeps its own user details (names, logins, credentials):
at most the opaque `Person.id`, as a reference. Only the core reads the person table. A module that asks who is acting
says so in its declaration (Module(people="aware")), and the boundary test holds it to that.

Phase 1 identifies people and records them in the audit log; nothing is refused because of who it is yet.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any

from starlette.requests import HTTPConnection

from app.people import store

log = logging.getLogger("wa.people")
CACHE_S = 30
_cache: dict[str, tuple[float, Any]] = {}


@dataclass(frozen=True)
class Person:
    id: str  # opaque: the only thing a module may keep
    name: str
    role: str  # "admin" or "user"

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


def forget() -> None:
    from app import view

    _cache.clear()
    view.forget()


async def identify(request: Any) -> Person | None:
    """Who is making this request, or None when they cannot be told. Never raises and never refuses anything.

    A request that came through the Tailscale sidecar carries the signed-in user's login (app/localnet.py trusts the
    header only from that container); the person with that login is who is acting."""
    from app.localnet import from_tailnet

    cached = getattr(request.state, "person_checked", False)
    if cached:
        return getattr(request.state, "person", None)
    request.state.person_checked = True
    request.state.person = None
    request.state.person_id = None
    request.state.elevated = False
    try:
        conn: HTTPConnection = request
        if not from_tailnet(conn):
            return None
        login = (request.headers.get("tailscale-user-login") or "").strip().lower()
        engine = getattr(request.app.state, "engine", None)
        if not login or engine is None:
            return None
        hit = _cache.get(login)
        if hit and time.monotonic() - hit[0] < CACHE_S:
            row = hit[1]
        else:
            async with engine.connect() as c:
                row = await store.by_login(c, login)
            _cache[login] = (time.monotonic(), row)
        if row is None:
            return None
        p = Person(row["id"], row["name"], row["role"])
        request.state.person, request.state.person_id = p, p.id
        request.state.elevated = await _elevated(request, engine, p)
        return p
    except Exception as exc:  # noqa: BLE001 - identity is a note on the request, never a reason to fail it
        log.warning("people: could not identify the caller: %s", exc)
        return None


async def _elevated(request: Any, engine: Any, p: Person) -> bool:
    """Does this person hold elevated rights on this request? Only an admin can, and only with the cookie they were given."""
    from app.people import elevation

    token = (getattr(request, "cookies", None) or {}).get(elevation.COOKIE)
    if not token or not p.is_admin:
        return False
    async with engine.connect() as c:
        return await elevation.current(c, p.id, token) is not None


async def everyone(engine: Any) -> list[Person]:
    """The household's people who are not switched off (id, name, role), by name: for a module that assigns things to
    people or shows who did something. It keeps only the id."""
    async with engine.connect() as conn:
        rows = await store.all_people(conn)
    return [Person(r["id"], r["name"], r["role"]) for r in rows if not r["disabled_at"]]


async def current_person(request: Any) -> Person | None:
    """For a module that wants to know who is acting (declare Module(people="aware")). None means unknown: treat as
    you would have before people existed."""
    return await identify(request)


async def mail_senders(engine: Any) -> dict[str, Person]:
    """Who may email Home and life, by email address (lower case): active people with the switch on, at each address that
    is theirs alone (their Pocket ID address and any added on the People page)."""
    from app.people import mail

    return {a: Person(p["id"], p["name"], p["role"]) for a, p in (await mail.senders(engine)).items()}


async def addresses_of(engine: Any, person: str) -> list[str]:
    """A person's email addresses (theirs alone), for a module that sends them something, such as a calendar invitation."""
    from app.people import mail

    return await mail.addresses_of(engine, person)
