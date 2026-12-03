"""System accounts: a non-person caller with its own token and a fixed, narrow list of calls.

The updater (scripts/auto-deploy.sh) used to reach the API with the main token, which can do everything, or as "home
network". It now gets a token of its own: the API makes it at start, keeps only its hash in `api_client` (system = true)
and writes the token to the keys folder, which the updater container can read. That token can make only the calls the
updater needs; anything else answers 403. The audit log names the caller "Updater".

Shadow first: the updater falls back to the main token when it has no token of its own or the API does not accept it,
and the endpoints still answer to the main token, so a missing or stale file can never stop an update."""

from __future__ import annotations

import logging
import secrets
from pathlib import Path
from typing import Any

from sqlalchemy import text

from app.clients import digest, forget
from app.secretstore import keys_dir

log = logging.getLogger("wa.people")

UPDATER = "Updater"
TOKEN_FILE = "updater_token.txt"

# every call the updater makes on the API (scripts/auto-deploy.sh); nothing else is allowed to this token
UPDATER_CALLS = frozenset({
    ("GET", "/v1/auto-deploy"),
    ("POST", "/v1/auto-deploy/request/claim"),
    ("POST", "/v1/auto-deploy/available"),
    ("POST", "/v1/auto-deploy/progress"),
    ("POST", "/v1/auto-deploy/report"),
})  # fmt: skip


def permitted(method: str, path: str) -> bool:
    return (method.upper(), path.rstrip("/") or "/") in UPDATER_CALLS


async def ensure_updater(engine: Any, directory: Path | None = None) -> str:
    """Make sure the updater's token exists and its file matches. Returns "kept", "made" or "remade".

    The token is only ever stored as a hash, so a missing or mismatched file means making a new token (the old row is
    reused: its hash replaced and its revoked mark cleared)."""
    path = (directory or keys_dir()) / TOKEN_FILE
    try:
        have = path.read_text().strip()
    except OSError:
        have = ""
    async with engine.begin() as conn:
        row = (await conn.execute(text("SELECT token_hash, revoked_at FROM api_client WHERE name = :n AND system"), {"n": UPDATER})).first()  # fmt: skip
        if row and have and row[1] is None and secrets.compare_digest(row[0], digest(have)):
            return "kept"
        token = "wac_" + secrets.token_urlsafe(32)
        await conn.execute(text(
            "INSERT INTO api_client (name, token_hash, hint, access, paths, system) VALUES (:n, :h, :hint, 'full', '[]', true) "
            "ON CONFLICT (name) DO UPDATE SET token_hash = EXCLUDED.token_hash, hint = EXCLUDED.hint, access = 'full', "
            "paths = '[]', system = true, revoked_at = NULL"), {"n": UPDATER, "h": digest(token), "hint": token[-4:]})  # fmt: skip
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(token + "\n")
    tmp.chmod(0o600)
    tmp.replace(path)
    forget()
    log.info("people: the updater's token was %s", "remade" if row else "made")
    return "remade" if row else "made"
