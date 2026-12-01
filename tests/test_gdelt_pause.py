"""GDELT allows few requests: one budget for the whole server, and a pause for everyone after a refusal."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Self

import httpx
import pytest

from app import feeds
from app.feeds import Pause
from app.modules.buzz.sources.news.client import News, NewsError
from app.modules.enrich.sources.press.client import Press, PressError


@pytest.fixture(autouse=True)
def keys(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WA_KEYS_DIR", str(tmp_path))
    feeds.forget_cache()


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.gdelt as G

    async def nap(s: float) -> None:
        return None

    monkeypatch.setattr(G.asyncio, "sleep", nap)  # the waits between tries are not slept in tests


async def test_a_pause_is_shared_and_lifts_itself() -> None:
    a, b = Pause("gdelt"), Pause("gdelt")
    assert await b.blocked() is None
    await a.start(900)
    assert "paused until" in (await b.blocked() or "")
    feeds.forget_cache()
    far = datetime.now(UTC) + timedelta(hours=1)
    assert feeds.state("gdelt", far)["on"] is True  # the time is up: back on by itself


async def test_a_switch_you_set_is_never_undone_or_replaced_by_a_pause() -> None:
    feeds.switch("gdelt", False)
    await Pause("gdelt").start(900)
    s = feeds.state("gdelt", datetime.now(UTC) + timedelta(days=30))
    assert (s["on"], s["by"]) == (False, "user")
    feeds.switch("gdelt", True)
    assert feeds.blocked("gdelt") is None


def test_a_key_that_is_off_reads_as_not_set_and_comes_back_with_its_value(tmp_path: Any) -> None:
    from app import secretstore

    (tmp_path / "guardian_api_key.txt").write_text("abc")
    assert secretstore.read_secret("guardian_api_key", tmp_path) == "abc"
    feeds.switch("guardian_api_key", False)
    assert secretstore.read_secret("guardian_api_key", tmp_path) == ""
    feeds.switch("guardian_api_key", True)
    assert secretstore.read_secret("guardian_api_key", tmp_path) == "abc"


def refused(seen: list[str]) -> httpx.MockTransport:
    def h(req: httpx.Request) -> httpx.Response:
        seen.append(req.url.host or "")
        return httpx.Response(429, text="Please limit requests")

    return httpx.MockTransport(h)


async def test_one_refusal_from_the_press_check_pauses_the_news_check_too_and_nothing_asks_during_the_pause() -> None:
    seen: list[str] = []
    async with Press("", gdelt_cooldown=Pause("gdelt"), transport=refused(seen)) as p:
        with pytest.raises(PressError, match="paused for 5 minutes"):
            await p.gdelt("The Crown Inn", None, "s")
        with pytest.raises(PressError, match="not being asked"):
            await p.gdelt("The Crown Inn", None, "s")
    async with News("", gdelt_cooldown=Pause("gdelt"), transport=refused(seen)) as n:
        with pytest.raises(NewsError, match="not being asked"):
            await n.gdelt("Southwark")
    assert seen == ["api.gdeltproject.org"] * 3  # three tries, then nothing: the rest did not ask


async def test_a_refusal_seen_by_the_news_check_pauses_the_press_check() -> None:
    seen: list[str] = []
    async with News("", gdelt_cooldown=Pause("gdelt"), transport=refused(seen)) as n:
        with pytest.raises(NewsError, match="429"):
            await n.gdelt("Southwark")
    async with Press("", gdelt_cooldown=Pause("gdelt"), transport=refused(seen)) as p:
        with pytest.raises(PressError, match="not being asked"):
            await p.gdelt("Southwark", None, "s")
    assert len(seen) == 3  # the three tries of the first refusal; nothing asked after


def test_both_modules_draw_on_the_same_gdelt_budget() -> None:
    import inspect

    from app.modules.buzz import buzz
    from app.modules.enrich import enrich

    for src in (inspect.getsource(buzz.open_news), inspect.getsource(enrich.open_clients)):
        assert '"gdelt", 1, 8.0' in src and 'Pause("gdelt"' in src


async def test_a_failed_press_look_up_is_not_repeated_for_hours(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from app.modules.enrich import profile as P

    cache: dict[str, Any] = {}

    class Conn:
        async def __aenter__(self) -> Self:
            return self

        async def __aexit__(self, *a: object) -> None:
            return None

    class Eng:
        def connect(self) -> Conn:
            return Conn()

        begin = connect

    async def cache_get(conn: Any, key: str, ttl: int) -> Any:
        return cache.get(key)

    async def cache_put(conn: Any, key: str, value: Any) -> None:
        cache[key] = value

    async def press_for(conn: Any, subject: str) -> list[Any]:
        return []

    async def press_replace(conn: Any, subject: str, items: Any) -> None:
        cache["replaced"] = True

    for name, fn in (("cache_get", cache_get), ("cache_put", cache_put), ("press_for", press_for), ("press_replace", press_replace)):
        monkeypatch.setattr(P.S, name, fn)
    calls: list[str] = []

    async def boom(*a: Any, **k: Any) -> list[Any]:
        calls.append("x")
        raise PressError("GDELT says too many requests (HTTP 429)")

    clients = SimpleNamespace(press=SimpleNamespace(guardian=boom, gdelt=boom))
    _k, problems = await P.press_for(Eng(), clients, "The Crown Inn", "Epsom")
    assert problems and len(calls) == 2 and "replaced" not in cache
    _k, problems = await P.press_for(Eng(), clients, "The Crown Inn", "Epsom")
    assert problems == [] and len(calls) == 2  # not asked again


async def test_the_modules_api_lists_each_key_with_its_switch_and_dependants(tmp_path: Any) -> None:
    from types import SimpleNamespace

    from app.modules import registry
    from app.modules.routes import describe, key_rows

    m = registry.get("enrich")
    assert m is not None
    names = {r["name"]: r for r in key_rows(m)}
    assert names["gdelt"]["kind"] == "feed" and names["guardian_api_key"]["kind"] == "key"
    feeds.switch("gdelt", False)
    assert {r["name"]: r for r in key_rows(m)}["gdelt"]["by"] == "user"
    d = describe(m, SimpleNamespace(), {}, {"enrich"}, {})
    assert "needed_by" in d and "used_by" in d and d["people"] in ("ignore", "aware")


async def test_one_refusal_is_retried_before_anything_is_paused(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.gdelt as G

    waits: list[float] = []

    async def nap(s: float) -> None:
        waits.append(s)

    monkeypatch.setattr(G.asyncio, "sleep", nap)
    seen = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["n"] += 1
        return httpx.Response(429, text="Please limit requests to one every 5 seconds") if seen["n"] == 1 else httpx.Response(200, json={"articles": []})

    cool = Pause("gdelt")
    async with News(gdelt_cooldown=cool, transport=httpx.MockTransport(handler)) as n:
        assert await n.gdelt("The Ivy") == []
    assert seen["n"] == 2 and waits == [6.0]
    assert await cool.blocked() is None  # a refusal that cleared on the retry paused nobody


async def test_a_refusal_that_keeps_coming_pauses_gdelt_after_three_tries(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.gdelt as G

    async def nap(s: float) -> None:
        return None

    monkeypatch.setattr(G.asyncio, "sleep", nap)
    seen = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["n"] += 1
        return httpx.Response(429)

    cool = Pause("gdelt")
    async with News(gdelt_cooldown=cool, transport=httpx.MockTransport(handler)) as n:
        with pytest.raises(NewsError):
            await n.gdelt("The Ivy")
    assert seen["n"] == 3 and "paused until" in (await cool.blocked() or "")
