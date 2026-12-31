"""How a person proves it is them: authenticator-app secrets and passkeys. Only the core reads or writes these."""

from __future__ import annotations

import hashlib
import os
import secrets
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import text

from app.secretstore import keys_dir


class NoKey(RuntimeError):
    pass


def _key_path() -> Path:
    return keys_dir() / "people_key"


def _fernet() -> Fernet:
    """The key that seals authenticator secrets, made once and kept in the keys folder (never in the database), so a
    copy of the database alone does not reveal them."""
    p = _key_path()
    try:
        try:
            return Fernet(p.read_text().strip().encode())
        except FileNotFoundError:
            key = Fernet.generate_key()
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write(key.decode())
            return Fernet(key)
    except (OSError, ValueError) as exc:
        raise NoKey("cannot read or make the people key in the keys folder") from exc


def seal(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode()


def unseal(blob: str) -> str:
    try:
        return _fernet().decrypt(blob.encode()).decode()
    except InvalidToken as exc:
        raise NoKey("the people key does not match (was the keys folder restored from another time?)") from exc


def hash_code(code: str) -> str:
    return hashlib.sha256(code.strip().lower().replace("-", "").encode()).hexdigest()


def new_backup_codes(n: int = 8) -> list[str]:
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return ["".join(secrets.choice(alphabet) for _ in range(4)) + "-" + "".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(n)]


def _row(r: Any) -> dict[str, Any]:
    return {
        "id": str(r.id), "person_id": str(r.person_id), "kind": r.kind, "label": r.label,
        "created_at": r.created_at, "confirmed_at": r.confirmed_at, "last_used_at": r.last_used_at,
        "credential_id": r.credential_id, "rp_id": r.rp_id,
    }  # fmt: skip


async def list_for(conn: Any, pid: str) -> list[dict[str, Any]]:
    rows = await conn.execute(
        text("SELECT id, person_id, kind, label, created_at, confirmed_at, last_used_at, disabled_at, credential_id, rp_id FROM person_credential WHERE person_id = CAST(:p AS uuid) AND disabled_at IS NULL AND confirmed_at IS NOT NULL ORDER BY created_at"),
        {"p": pid},
    )
    return [_row(r) for r in rows]


async def add_totp(conn: Any, pid: str, label: str, secret: str) -> str:
    await conn.execute(text("DELETE FROM person_credential WHERE person_id = CAST(:p AS uuid) AND kind = 'totp' AND confirmed_at IS NULL"), {"p": pid})
    return str((await conn.execute(
        text("INSERT INTO person_credential (person_id, kind, label, secret_enc) VALUES (CAST(:p AS uuid), 'totp', :l, :s) RETURNING id"),
        {"p": pid, "l": label[:60], "s": seal(secret)},
    )).scalar_one())  # fmt: skip


async def pending_totp(conn: Any, pid: str, cid: str) -> Any:
    return (await conn.execute(
        text("SELECT id, secret_enc FROM person_credential WHERE id = CAST(:i AS uuid) AND person_id = CAST(:p AS uuid) AND kind = 'totp' AND confirmed_at IS NULL"),
        {"i": cid, "p": pid},
    )).first()  # fmt: skip


async def confirm(conn: Any, cid: str, counter: int) -> None:
    await conn.execute(text("UPDATE person_credential SET confirmed_at = now(), last_used_at = now(), last_counter = :c WHERE id = CAST(:i AS uuid)"), {"i": cid, "c": counter})


async def totps(conn: Any, pid: str) -> list[Any]:
    return list(await conn.execute(
        text("SELECT id, secret_enc, last_counter FROM person_credential WHERE person_id = CAST(:p AS uuid) AND kind = 'totp' AND confirmed_at IS NOT NULL AND disabled_at IS NULL"),
        {"p": pid},
    ))  # fmt: skip


async def used_totp(conn: Any, cid: str, counter: int) -> None:
    await conn.execute(text("UPDATE person_credential SET last_counter = :c, last_used_at = now() WHERE id = CAST(:i AS uuid)"), {"i": cid, "c": counter})


async def add_passkey(conn: Any, pid: str, label: str, credential_id: str, public_key: str, sign_count: int, rp_id: str) -> str:
    return str((await conn.execute(
        text("INSERT INTO person_credential (person_id, kind, label, credential_id, public_key, sign_count, rp_id, confirmed_at) "
             "VALUES (CAST(:p AS uuid), 'passkey', :l, :c, :k, :n, :r, now()) RETURNING id"),
        {"p": pid, "l": label[:60], "c": credential_id, "k": public_key, "n": sign_count, "r": rp_id},
    )).scalar_one())  # fmt: skip


async def passkeys(conn: Any, pid: str, rp_id: str | None = None) -> list[Any]:
    return list(await conn.execute(
        text("SELECT id, credential_id, public_key, sign_count, rp_id FROM person_credential WHERE person_id = CAST(:p AS uuid) AND kind = 'passkey' "
             "AND disabled_at IS NULL AND (CAST(:r AS text) IS NULL OR rp_id = :r)"),
        {"p": pid, "r": rp_id},
    ))  # fmt: skip


async def used_passkey(conn: Any, cid: str, count: int) -> None:
    await conn.execute(text("UPDATE person_credential SET sign_count = :n, last_used_at = now() WHERE id = CAST(:i AS uuid)"), {"i": cid, "n": count})


async def remove(conn: Any, pid: str, cid: str) -> bool:
    r = await conn.execute(text("UPDATE person_credential SET disabled_at = now() WHERE id = CAST(:i AS uuid) AND person_id = CAST(:p AS uuid) AND disabled_at IS NULL"), {"i": cid, "p": pid})
    return bool(r.rowcount)


async def clear_all(conn: Any, pid: str) -> int:
    """Every sign-in method of one person switched off, and their backup codes gone, so they can add new ones. Any admin mode
    they hold ends too. Returns how many methods there were."""
    r = await conn.execute(text("UPDATE person_credential SET disabled_at = now() WHERE person_id = CAST(:p AS uuid) AND disabled_at IS NULL"), {"p": pid})
    await conn.execute(text("DELETE FROM person_backup_code WHERE person_id = CAST(:p AS uuid)"), {"p": pid})
    await conn.execute(text("UPDATE person_elevation SET ended_at = now() WHERE person_id = CAST(:p AS uuid) AND ended_at IS NULL"), {"p": pid})
    return int(r.rowcount)


async def set_backup_codes(conn: Any, pid: str, codes: list[str]) -> None:
    await conn.execute(text("DELETE FROM person_backup_code WHERE person_id = CAST(:p AS uuid)"), {"p": pid})
    for c in codes:
        await conn.execute(text("INSERT INTO person_backup_code (person_id, code_hash) VALUES (CAST(:p AS uuid), :h)"), {"p": pid, "h": hash_code(c)})


async def use_backup_code(conn: Any, pid: str, code: str) -> bool:
    r = await conn.execute(
        text("UPDATE person_backup_code SET used_at = now() WHERE person_id = CAST(:p AS uuid) AND code_hash = :h AND used_at IS NULL"),
        {"p": pid, "h": hash_code(code)},
    )
    return bool(r.rowcount)


async def backup_codes_left(conn: Any, pid: str) -> int:
    return int((await conn.execute(text("SELECT count(*) FROM person_backup_code WHERE person_id = CAST(:p AS uuid) AND used_at IS NULL"), {"p": pid})).scalar() or 0)


async def has_any(conn: Any, pid: str) -> bool:
    return bool((await conn.execute(text("SELECT 1 FROM person_credential WHERE person_id = CAST(:p AS uuid) AND confirmed_at IS NOT NULL AND disabled_at IS NULL LIMIT 1"), {"p": pid})).first())


async def save_challenge(conn: Any, pid: str, kind: str, challenge: str, minutes: int = 5) -> None:
    await conn.execute(text("DELETE FROM person_challenge WHERE expires_at < now() OR (person_id = CAST(:p AS uuid) AND kind = :k)"), {"p": pid, "k": kind})
    await conn.execute(
        text("INSERT INTO person_challenge (person_id, kind, challenge, expires_at) VALUES (CAST(:p AS uuid), :k, :c, now() + make_interval(mins => :m))"),
        {"p": pid, "k": kind, "c": challenge, "m": minutes},
    )


async def take_challenge(conn: Any, pid: str, kind: str) -> str | None:
    r = (await conn.execute(
        text("DELETE FROM person_challenge WHERE person_id = CAST(:p AS uuid) AND kind = :k AND expires_at > now() RETURNING challenge"),
        {"p": pid, "k": kind},
    )).first()  # fmt: skip
    return r.challenge if r else None
