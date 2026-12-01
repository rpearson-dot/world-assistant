"""On/off switches for the keys and outside sources a module reads, and the pauses that rate limits cause.

A key (companies_house_api_key) or a keyless source (gdelt) can be switched off without forgetting the key. It is off for one
of two reasons, and the reason decides whether it comes back:

  user         you switched it off. It stays off until you switch it on. Nothing here ever switches it on again.
  rate-limit   the source refused us for asking too often (HTTP 429). It is off for a set time, with the reason shown beside its
               switch, and comes back on its own when the time is up.

A pause never overrides a switch you set: if you have switched it off, a rate limit changes nothing. If you switch it on during
a pause, you win and it is on at once. The switches are small files in the keys folder (WA_DATA_DIR/keys), which the web server
and the worker both read, so a pause started by the worker shows on the page and the other way round. A folder that cannot be
written falls back to memory for this process. A key that is off reads as not set (see secretstore.read_secret), so everything
that checks for a key already copes.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from app import secretstore

# Outside sources that need no key but have a switch of their own (a module declares them as feeds=(...)).
FEEDS: dict[str, str] = {"gdelt": "GDELT news search (no key needed)"}
NAME = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
CACHE_S = 2.0
_mem: dict[str, dict[str, Any]] = {}
_seen: dict[str, tuple[float, dict[str, Any] | None]] = {}


def _names() -> set[str]:
    """Every switch there can be: the keys the app knows, and the keys and keyless sources the modules declare."""
    from app.modules import registry

    out = set(secretstore.WEB_KEYS) | set(FEEDS) | {k.name for k in secretstore.KNOWN}
    for m in registry.modules():
        out.update((*m.keys, *m.more_keys, *m.feeds))
    return {n for n in out if NAME.match(n)}


def _path(name: str) -> str | None:
    """The marker file for a switch, only for a name that is one of the known ones (the file name comes from that list, never from the caller)."""
    known = next((k for k in _names() if k == name), None)
    if known is None:
        return None
    base = os.path.realpath(secretstore.keys_dir())
    target = os.path.realpath(os.path.join(base, known + ".off"))
    return target if target.startswith(base + os.sep) else None


def forget_cache() -> None:
    _seen.clear()


def _load(name: str) -> dict[str, Any] | None:
    hit = _seen.get(name)
    if hit and time.monotonic() - hit[0] < CACHE_S:
        return hit[1]
    data: dict[str, Any] | None = _mem.get(name)
    path = _path(name)
    if path and os.path.exists(path):
        try:
            with open(path) as f:
                got = json.load(f)
            data = got if isinstance(got, dict) else {"by": "user", "reason": "switched off"}
        except (OSError, ValueError):
            data = {
                "by": "user",
                "reason": "switched off",
            }  # an unreadable marker is treated as the safe side: off
    _seen[name] = (time.monotonic(), data)
    return data


def _store(name: str, data: dict[str, Any] | None) -> None:
    _seen.pop(name, None)
    path = _path(name)
    if path is None:
        raise ValueError("not a switch name")
    if data is None:
        _mem.pop(name, None)
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        except OSError:
            pass
        return
    d = os.path.dirname(path)
    try:
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".off.")
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
        os.replace(tmp, path)
    except OSError:
        _mem[name] = data  # the folder is not writable: remembered by this process only


def _now() -> datetime:
    return datetime.now(UTC)


def state(name: str, now: datetime | None = None) -> dict[str, Any]:
    """{on, by, reason, until, since}: by is "user" or "rate-limit" when it is off. A pause that has run its time is lifted here."""
    now = now or _now()
    data = _load(name)
    if data and data.get("by") == "rate-limit":
        try:
            until = datetime.fromisoformat(str(data.get("until")))
        except ValueError:
            until = now
        if (
            until <= now
        ):  # the pause is over: back on by itself (only a pause, never a switch the user set)
            _store(name, None)
            data = None
    if not data:
        return {"on": True, "by": None, "reason": "", "until": None, "since": None}
    return {
        "on": False,
        "by": data.get("by") or "user",
        "reason": str(data.get("reason") or ""),
        "until": data.get("until"),
        "since": data.get("since"),
    }


def is_off(name: str) -> bool:
    return not state(name)["on"]


def blocked(name: str) -> str | None:
    """Why it must not be asked right now, in words; None when it may be."""
    s = state(name)
    if s["on"]:
        return None
    if s["by"] == "user":
        return "switched off (on the Modules page)"
    when = ""
    try:
        when = " until " + datetime.fromisoformat(str(s["until"])).strftime("%H:%M")
    except ValueError:
        pass
    return f"paused{when}: {s['reason']}"


def switch(name: str, on: bool) -> dict[str, Any]:
    """You switch it. On removes any pause too; off is a manual switch-off that is never lifted automatically."""
    _store(
        name,
        None
        if on
        else {
            "by": "user",
            "reason": "switched off",
            "since": _now().isoformat(timespec="seconds"),
        },
    )
    return state(name)


def rate_limited(name: str, seconds: float, reason: str) -> None:
    """The source refused us for asking too often: pause it for `seconds`, with the reason shown. Changes nothing if you have switched it off."""
    if _path(name) is None:
        return  # not a switch the app knows
    cur = _load(name)
    if cur and cur.get("by") == "user":
        return  # your switch wins: never turned into a pause that would then switch itself on
    now = _now()
    _store(name, {"by": "rate-limit", "reason": reason[:200], "since": now.isoformat(timespec="seconds"),
                  "until": (now + timedelta(seconds=seconds)).isoformat(timespec="seconds")})  # fmt: skip


class Pause:
    """What a client holds for one source: ask `blocked()` before each request, call `start()` after a refusal for asking too often."""

    def __init__(self, name: str, reason: str = "") -> None:
        self.name = name
        self.reason = reason

    async def blocked(self) -> str | None:
        return blocked(self.name)

    async def start(self, seconds: float) -> None:
        rate_limited(
            self.name, seconds, self.reason or "the source said we ask too often (HTTP 429)"
        )


__all__ = ["FEEDS", "Pause", "blocked", "forget_cache", "is_off", "rate_limited", "state", "switch"]
