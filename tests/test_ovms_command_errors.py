"""A car command that fails comes back as an answer for the page, not a bare 500."""

from types import SimpleNamespace

import pytest

from app.modules.ovms import api as A
from app.modules.ovms import commands, store


class Conn:
    def __init__(self, fail=False):
        self.fail = fail

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


def request(engine):
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine)))


@pytest.mark.asyncio
async def test_exception_in_the_command_becomes_an_error_answer(monkeypatch):
    async def boom(engine, vehicle, command):
        raise RuntimeError("broker exploded")

    async def note(conn, *a):
        return 1

    monkeypatch.setattr(commands, "run", boom)
    monkeypatch.setattr(store, "notice", note)
    r = await A._send(
        request(SimpleNamespace(begin=lambda: Conn())), "HV66BZD", "climatecontrol on", "climate on"
    )
    assert (
        r["ok"] is False and "broker exploded" in r["error"] and r["command"] == "climatecontrol on"
    )


@pytest.mark.asyncio
async def test_nul_bytes_and_a_failed_note_do_not_break_the_answer(monkeypatch):
    saved = []

    async def ok(engine, vehicle, command):
        return {"ok": True, "response": "Climate on\x00\x07 done"}

    async def note(conn, v, k, s, words):
        saved.append(words)
        raise RuntimeError("db down")

    monkeypatch.setattr(commands, "run", ok)
    monkeypatch.setattr(store, "notice", note)
    r = await A._send(
        request(SimpleNamespace(begin=lambda: Conn())), "HV66BZD", "climatecontrol on", "climate on"
    )
    assert r["ok"] is True and r["response"] == "Climate on done"
    assert "\x00" not in saved[0]
