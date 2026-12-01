"""GDELT allows few requests: one budget for the whole server, and a pause for everyone after a refusal."""

from __future__ import annotations

from typing import Any, Self

import httpx
import pytest

from app.modules.buzz.sources.news.client import News, NewsError
from app.modules.enrich.sources.press.client import Press, PressError
from app.ratelimit import Cooldown


class FakeRedis:
    def __init__(self) -> None:
        self.ttl: dict[str, int] = {}

    async def pttl(self, k: str) -> int:
        return self.ttl.get(k, -2)

    async def set(self, k: str, v: str, px: int) -> None:
        self.ttl[k] = px


class Down:
    async def pttl(self, k: str) -> int:
        raise ConnectionError("no redis")

    async def set(self, k: str, v: str, px: int) -> None:
        raise ConnectionError("no redis")


async def test_a_pause_is_shared_and_a_redis_that_cannot_be_asked_means_no_pause() -> None:
    r = FakeRedis()
    a, b = Cooldown(r, "gdelt"), Cooldown(r, "gdelt")  # type: ignore[arg-type]
    assert await b.remaining() == 0.0
    await a.start(900)
    assert await b.remaining() == 900.0
    d = Cooldown(Down(), "gdelt")  # type: ignore[arg-type]
    await d.start(900)
    assert await d.remaining() == 0.0


def refused(seen: list[str]) -> httpx.MockTransport:
    def h(req: httpx.Request) -> httpx.Response:
        seen.append(req.url.host or "")
        return httpx.Response(429, text="Please limit requests")

    return httpx.MockTransport(h)


async def test_one_refusal_from_the_press_check_pauses_the_news_check_too_and_nothing_asks_during_the_pause() -> None:
    r = FakeRedis()
    seen: list[str] = []
    async with Press("", gdelt_cooldown=Cooldown(r, "gdelt"), transport=refused(seen)) as p:  # type: ignore[arg-type]
        with pytest.raises(PressError, match="paused for 15 minutes"):
            await p.gdelt("The Crown Inn", None, "s")
        with pytest.raises(PressError, match="asked for a pause"):
            await p.gdelt("The Crown Inn", None, "s")
    async with News("", gdelt_cooldown=Cooldown(r, "gdelt"), transport=refused(seen)) as n:  # type: ignore[arg-type]
        with pytest.raises(NewsError, match="asked for a pause"):
            await n.gdelt("Southwark")
    assert seen == ["api.gdeltproject.org"]  # one request in all: the rest did not ask


async def test_a_refusal_seen_by_the_news_check_pauses_the_press_check() -> None:
    r = FakeRedis()
    seen: list[str] = []
    async with News("", gdelt_cooldown=Cooldown(r, "gdelt"), transport=refused(seen)) as n:  # type: ignore[arg-type]
        with pytest.raises(NewsError, match="429"):
            await n.gdelt("Southwark")
    async with Press("", gdelt_cooldown=Cooldown(r, "gdelt"), transport=refused(seen)) as p:  # type: ignore[arg-type]
        with pytest.raises(PressError, match="asked for a pause"):
            await p.gdelt("Southwark", None, "s")
    assert len(seen) == 1


def test_both_modules_draw_on_the_same_gdelt_budget() -> None:
    import inspect

    from app.modules.buzz import buzz
    from app.modules.enrich import enrich

    for src in (inspect.getsource(buzz.open_news), inspect.getsource(enrich.open_clients)):
        assert '"gdelt", 1, 8.0' in src and 'Cooldown(redis, "gdelt")' in src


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
    _k, problems = await P.press_for(Eng(), clients, "The Crown Inn", "Epsom")  # type: ignore[arg-type]
    assert problems and len(calls) == 2 and "replaced" not in cache
    _k, problems = await P.press_for(Eng(), clients, "The Crown Inn", "Epsom")  # type: ignore[arg-type]
    assert problems == [] and len(calls) == 2  # not asked again
