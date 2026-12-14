"""People's email addresses, and who may email Home and life (the shared inbox).

A person's addresses are the one their Pocket ID account gives (kept in person_oidc when they link or test, so Pocket ID
supplies the address and grants nothing) and any added here (person_email: a work address, or a child with no Pocket ID
account). An address that turns up on two people belongs to neither until one is changed: the page shows the clash.
Addresses are compared exactly, in lower case: Gmail's dots and +tags are not folded.

Whether a person may email Home and life is a switch on the person (person.may_email_household), and only counts while
they are active and have an address.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import text

ADDRESS = re.compile(r"^[^@\s<>\"(),;:]{1,64}@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")


def clean(address: str) -> str:
    """An address as it is kept and compared: trimmed and in lower case. Raises ValueError when it is not one."""
    a = (address or "").strip().strip("<>").strip().lower()
    if len(a) > 254 or not ADDRESS.match(a):
        raise ValueError("not an email address")
    return a


async def _rows(conn: Any) -> list[tuple[str, str, str]]:
    """(person id, address, source) for every address: 'added' (person_email) or 'pocketid' (person_oidc)."""
    added = await conn.execute(text("SELECT person_id::text, address FROM person_email"))
    out = [(p, a, "added") for p, a in added]
    try:
        async with conn.begin_nested():  # a savepoint: a database with no Pocket ID table must not spoil the transaction
            linked = (await conn.execute(text("SELECT person_id::text, email FROM person_oidc WHERE email IS NOT NULL AND email <> ''"))).all()
    except Exception:  # noqa: BLE001 - no Pocket ID table yet: only the added addresses
        linked = []
    for p, a in linked:
        try:
            out.append((p, clean(a), "pocketid"))
        except ValueError:
            continue
    return out


async def all_addresses(conn: Any) -> dict[str, list[dict[str, Any]]]:
    """Each person's addresses: {person id: [{address, sources, clash}]}. `clash` is True when another person has it too."""
    rows = await _rows(conn)
    owners: dict[str, set[str]] = {}
    for p, a, _ in rows:
        owners.setdefault(a, set()).add(p)
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for p, a, src in rows:
        e = out.setdefault(p, {}).setdefault(a, {"address": a, "sources": [], "clash": len(owners[a]) > 1})
        if src not in e["sources"]:
            e["sources"].append(src)
    return {p: sorted(v.values(), key=lambda e: e["address"]) for p, v in out.items()}


async def senders(engine: Any) -> dict[str, dict[str, str]]:
    """Who may email Home and life, by address: {address: {id, name, role}}. Only active people with the switch on, and never
    an address two people share."""
    async with engine.connect() as conn:
        addrs = await all_addresses(conn)
        people = (await conn.execute(text(
            "SELECT id::text, name, role FROM person WHERE may_email_household AND disabled_at IS NULL"))).all()  # fmt: skip
    out: dict[str, dict[str, str]] = {}
    for pid, name, role in people:
        for e in addrs.get(pid, []):
            if not e["clash"]:
                out[e["address"]] = {"id": pid, "name": name, "role": role}
    return out


async def addresses_of(engine: Any, person: str) -> list[str]:
    """One active person's addresses that are theirs alone (where calendar invitations for them go)."""
    async with engine.connect() as conn:
        active = (await conn.execute(text("SELECT 1 FROM person WHERE id = CAST(:p AS uuid) AND disabled_at IS NULL"),
                                     {"p": person})).first()  # fmt: skip
        if active is None:
            return []
        return [e["address"] for e in (await all_addresses(conn)).get(person, []) if not e["clash"]]


async def add(conn: Any, person: str, address: str) -> str:
    a = clean(address)
    await conn.execute(text("INSERT INTO person_email (person_id, address) VALUES (CAST(:p AS uuid), :a) ON CONFLICT (person_id, address) DO NOTHING"),
                       {"p": person, "a": a})  # fmt: skip
    return a


async def remove(conn: Any, person: str, address: str) -> bool:
    r = await conn.execute(text("DELETE FROM person_email WHERE person_id = CAST(:p AS uuid) AND address = :a"),
                           {"p": person, "a": (address or "").strip().lower()})  # fmt: skip
    return bool(r.rowcount)


async def set_permission(conn: Any, person: str, on: bool) -> None:
    await conn.execute(text("UPDATE person SET may_email_household = :on WHERE id = CAST(:p AS uuid)"), {"p": person, "on": on})


async def permissions(conn: Any) -> dict[str, bool]:
    return {p: bool(v) for p, v in await conn.execute(text("SELECT id::text, may_email_household FROM person"))}
