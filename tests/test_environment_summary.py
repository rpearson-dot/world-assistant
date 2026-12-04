"""The environment summary is answered from the last good copy, with one refresh at a time, and its cache keeps
what has not expired."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest

from app.modules.environment import environment as E
from app.modules.environment.sources.environment import clients as C


class _Req:  # only what the summary hands on
    app = object()


@pytest.fixture(autouse=True)
def _fresh(monkeypatch: pytest.MonkeyPatch) -> None:
    E._summary.update(at=0.0, data=None)
    E._refresh = None
    C.forget()


def _counting(monkeypatch: pytest.MonkeyPatch, delay: float = 0.05) -> list[int]:
    calls: list[int] = []

    async def build(request: Any) -> dict[str, Any]:
        calls.append(1)
        await asyncio.sleep(delay)
        return {"home": "home", "places": [], "n": len(calls)}

    monkeypatch.setattr(E, "_build_summary", build)
    return calls


async def test_callers_that_arrive_together_share_one_build(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _counting(monkeypatch)
    got = await asyncio.gather(*(E.summary(_Req()) for _ in range(6)))  # type: ignore[arg-type]
    assert len(calls) == 1 and {g["n"] for g in got} == {1}


async def test_a_fresh_answer_is_served_without_building(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _counting(monkeypatch)
    await E.summary(_Req())  # type: ignore[arg-type]
    await E.summary(_Req())  # type: ignore[arg-type]
    assert len(calls) == 1


async def test_a_stale_answer_is_served_at_once_while_it_refreshes(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _counting(monkeypatch, delay=0.2)
    await E.summary(_Req())  # type: ignore[arg-type]
    E._summary["at"] = time.monotonic() - (E.SUMMARY_FRESH_S + 1)  # past fresh, within an hour
    t0 = time.monotonic()
    got = await E.summary(_Req())  # type: ignore[arg-type]
    assert time.monotonic() - t0 < 0.1 and got["n"] == 1  # the old one, immediately
    await asyncio.sleep(0.3)
    assert len(calls) == 2 and (await E.summary(_Req()))["n"] == 2  # type: ignore[arg-type]


async def test_a_failed_refresh_keeps_serving_the_last_good_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    _counting(monkeypatch)
    await E.summary(_Req())  # type: ignore[arg-type]

    async def boom(request: Any) -> dict[str, Any]:
        raise RuntimeError("upstream down")

    monkeypatch.setattr(E, "_build_summary", boom)
    E._summary["at"] = time.monotonic() - (E.SUMMARY_FRESH_S + 1)
    assert (await E.summary(_Req()))["n"] == 1  # type: ignore[arg-type]
    await asyncio.sleep(0.05)
    assert (await E.summary(_Req()))["n"] == 1  # type: ignore[arg-type]


async def test_an_hour_old_answer_is_rebuilt_before_it_is_returned(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _counting(monkeypatch)
    await E.summary(_Req())  # type: ignore[arg-type]
    E._summary["at"] = time.monotonic() - (E.SUMMARY_STALE_S + 1)
    assert (await E.summary(_Req()))["n"] == 2 and len(calls) == 2  # type: ignore[arg-type]


def test_the_source_cache_keeps_what_has_not_expired_however_many_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    for i in range(1000):  # one summary can ask for hundreds of addresses; none of them is dropped early
        C._keep(f"k{i}", i)
    assert all(f"k{i}" in C._cache for i in range(1000))


def test_the_source_cache_drops_what_has_expired(monkeypatch: pytest.MonkeyPatch) -> None:
    for i in range(300):
        C._keep(f"old{i}", i)
    later = time.monotonic() + C.CACHE_S + 1
    monkeypatch.setattr(C.time, "monotonic", lambda: later)
    C._keep("new", 1)
    assert list(C._cache) == ["new"]
