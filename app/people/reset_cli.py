"""Back in from the server itself, when an administrator has lost every way to confirm it is them.

    docker compose exec -it api python -m app.people.reset_cli

Lists the people and clears one person's sign-in methods (their authenticator, passkeys and backup codes), so they can add
new ones on the People page. That is all it does: it gives nobody a role, signs nobody in and shows no secret. It works on
the database directly, so it needs neither the web pages nor Tailscale to be up; whoever can run it already runs the server.

It asks at the keyboard and has no option to skip that. Each use is in the audit log ("server console") and the
administrators are told.
"""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Callable
from typing import Any

from sqlalchemy import text

from app.people import credentials, store

WHO = "server console"


async def listed(engine: Any) -> list[dict[str, Any]]:
    """Everyone active, administrators first, each with how many sign-in methods and backup codes they have."""
    async with engine.connect() as conn:
        rows = [p for p in await store.all_people(conn) if not p["disabled_at"]]
        for p in rows:
            p["methods"] = len(await credentials.list_for(conn, p["id"]))
            p["codes"] = await credentials.backup_codes_left(conn, p["id"])
    return sorted(rows, key=lambda p: (p["role"] != "admin", p["name"].lower()))


def line(n: int, p: dict[str, Any]) -> str:
    """One person as the list shows them. Pure."""
    what = f"{p['methods']} sign-in method{'' if p['methods'] == 1 else 's'}, {p['codes']} backup code{'' if p['codes'] == 1 else 's'} left"
    return f"  {n}. {p['name']} ({'administrator' if p['role'] == 'admin' else 'user'}): {what}"


async def clear(engine: Any, person: dict[str, Any]) -> int:
    """Clear one person's methods and note it in the audit log, together or not at all."""
    async with engine.begin() as conn:
        n = await credentials.clear_all(conn, person["id"])
        await conn.execute(text("INSERT INTO audit_log (client, method, path, status) VALUES (:c, 'DELETE', :p, 200)"),
                           {"c": WHO, "p": f"/v1/people/{person['id']}/credentials"})  # fmt: skip
    return n


async def tell(engine: Any) -> bool:
    """Tell the administrators. Best effort: the way back in must work with notifications down."""
    import time

    from app import notify

    try:
        got = await asyncio.wait_for(notify.send(
            engine, "people", f"people-console-{time.time():.0f}", "Sign-in reset at the server",
            "Somebody's sign-in methods were cleared from the server's console. If that was not you, look at who can reach the server.",
            priority=5, force=True), 20)  # fmt: skip
        return bool(got.get("sent"))
    except Exception:  # noqa: BLE001
        return False


async def run(engine: Any, ask: Callable[[str], str] = input, say: Callable[[str], None] = print) -> int:
    people = await listed(engine)
    if not people:
        say("There is nobody in People, so there is nothing to reset. Open World Assistant on the home network and add yourself.")
        return 0
    say("Whose sign-in methods were lost?")
    for n, p in enumerate(people, 1):
        say(line(n, p))
    got = ask("Number (Enter to stop): ").strip()
    if not got:
        say("Nothing changed.")
        return 0
    if not got.isdecimal() or not 1 <= int(got) <= len(people):
        say("That is not on the list. Nothing changed.")
        return 1
    p = people[int(got) - 1]
    if not p["methods"] and not p["codes"]:
        say(f"{p['name']} has none to clear: they can add one now on the People page.")
        return 0
    say(f"This clears the authenticator, passkeys and backup codes of {p['name']}. It cannot be undone; they add new ones.")
    if ask(f"Type {p['name']} to go ahead: ").strip().casefold() != p["name"].strip().casefold():
        say("That does not match. Nothing changed.")
        return 1
    await clear(engine, p)
    told = await tell(engine)
    say(f"Done. {p['name']} can now open People and access at the Tailscale address and add a passkey or an authenticator."
        + (" The administrators have been told." if told else ""))  # fmt: skip
    if not p["login"]:
        say("They have no Tailscale login set, so they will not be recognised there: open /signin at the server's own address with "
            "the main token (api_token.txt in the secrets folder) and set it on the People page first.")  # fmt: skip
    return 0


async def _main() -> int:
    from app.config import get_settings
    from app.db import make_engine

    engine = make_engine(get_settings().database_url, pool_size=1, max_overflow=1)
    try:
        return await run(engine)
    except OSError as exc:
        print(f"Could not reach the database ({type(exc).__name__}). Is the stack running?")
        return 1
    finally:
        await engine.dispose()


def main() -> int:
    if not sys.stdin.isatty():
        print("Run this at a keyboard: docker compose exec -it api python -m app.people.reset_cli")
        return 2
    try:
        return asyncio.run(_main())
    except (KeyboardInterrupt, EOFError):
        print("\nNothing changed.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
