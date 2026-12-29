"""The person table. Only the core reads or writes it; modules ask app.people for who is acting."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

ROLES = ("admin", "user")


def _row(r: Any) -> dict[str, Any]:
    return {
        "id": str(r.id),
        "name": r.name,
        "role": r.role,
        "login": r.login,
        "created_at": r.created_at,
        "disabled_at": r.disabled_at,
    }


async def all_people(conn: Any) -> list[dict[str, Any]]:
    rows = await conn.execute(
        text(
            "SELECT id, name, role, login, created_at, disabled_at FROM person ORDER BY disabled_at NULLS FIRST, name"
        )
    )
    return [_row(r) for r in rows]


async def by_login(conn: Any, login: str) -> dict[str, Any] | None:
    r = (
        await conn.execute(
            text(
                "SELECT id, name, role, login, created_at, disabled_at FROM person WHERE lower(login) = lower(:l) AND disabled_at IS NULL"
            ),
            {"l": login},
        )
    ).first()
    return _row(r) if r else None


async def an_admin_has_a_login(conn: Any) -> bool:
    """Whether some administrator can be told by their Tailscale login (app/view.py)."""
    return bool(
        (
            await conn.execute(
                text("SELECT EXISTS (SELECT 1 FROM person WHERE role = 'admin' AND disabled_at IS NULL AND coalesce(login, '') <> '')")
            )
        ).scalar()
    )


async def active_admins(conn: Any) -> int:
    return int(
        (
            await conn.execute(
                text("SELECT count(*) FROM person WHERE role = 'admin' AND disabled_at IS NULL")
            )
        ).scalar()
        or 0
    )


async def add(conn: Any, name: str, role: str, login: str | None) -> str:
    return str(
        (
            await conn.execute(
                text("INSERT INTO person (name, role, login) VALUES (:n, :r, :l) RETURNING id"),
                {"n": name, "r": role, "l": login or None},
            )
        ).scalar_one()
    )


async def get(conn: Any, pid: str) -> dict[str, Any] | None:
    r = (
        await conn.execute(
            text(
                "SELECT id, name, role, login, created_at, disabled_at FROM person WHERE id = CAST(:i AS uuid)"
            ),
            {"i": pid},
        )
    ).first()
    return _row(r) if r else None


async def update(
    conn: Any,
    pid: str,
    *,
    name: str | None,
    role: str | None,
    login: str | None,
    clear_login: bool,
    disabled: bool | None,
) -> None:
    await conn.execute(
        text("UPDATE person SET name = COALESCE(:n, name), role = COALESCE(:r, role), login = CASE WHEN CAST(:cl AS boolean) THEN NULL ELSE COALESCE(:l, login) END, "
             "disabled_at = CASE WHEN CAST(:d AS boolean) IS NULL THEN disabled_at WHEN CAST(:d AS boolean) THEN COALESCE(disabled_at, now()) ELSE NULL END WHERE id = CAST(:i AS uuid)"),
        {"i": pid, "n": name, "r": role, "l": login, "cl": clear_login, "d": disabled})  # fmt: skip
