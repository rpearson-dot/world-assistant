"""The worker's memory watch (app/workermem.py), and telling a stopped worker from a killed one (app/worker.py)."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import pytest

from app import worker
from app import workermem as W


class Now:
    def __init__(self) -> None:
        self.t, self.mb = 0.0, 300.0

    def watch(self) -> W.Watch:
        return W.Watch(size=lambda: self.mb, clock=lambda: self.t)


def test_growth_is_put_down_to_the_job_that_ran_alone() -> None:
    n = Now()
    w = n.watch()
    w.begin("cron:first:1")
    n.mb = 400
    w.end("cron:first:1")  # loading everything once is not growth
    assert not w.jobs
    n.t = W.SETTLE_S
    w.look()
    for i in range(3):
        w.begin(f"cron:graph_build:{i}")
        n.mb += 12
        w.end(f"cron:graph_build:{i}")
    w.begin("cron:a:9")
    w.begin("cron:b:9")
    n.mb += 6
    w.end("cron:a:9")
    w.end("cron:b:9")
    assert w.jobs["graph_build"] == {"runs": 3, "mb": 36.0, "alone_runs": 3, "alone_mb": 36.0}
    assert w.jobs["a"]["alone_runs"] == w.jobs["b"]["alone_runs"] == 0 and w.jobs["a"]["mb"] == 6
    n.t += 2 * 3600
    r = w.report()
    assert r["mb"] == 442 and r["mb_an_hour"] == 21.0 and r["jobs"][0]["job"] == "graph_build"
    said = W.words(r)
    assert said.startswith("Worker memory: 442 MB after 2.5 h, growing 21 MB an hour") and "graph_build 36 MB in 3 runs" in said and W.words({}) == ""


def test_it_tidies_and_counts_only_between_jobs() -> None:
    n = Now()
    w = n.watch()
    n.t = W.TIDY_S + 1
    w.begin("cron:x:1")
    w.look()
    assert w.tidied is None and w.base is None
    w.end("cron:x:1")
    w.look()
    assert w.tidied is not None and w.base is not None
    keep = [type("Leaky", (), {})() for _ in range(500)]
    n.t += W.TYPES_S + 1
    w.look()
    assert any(x["type"] == "Leaky" and x["more"] == 500 for x in w.more) and len(keep) == 500


def test_it_restarts_only_when_too_big_idle_and_settled() -> None:
    n = Now()
    w = n.watch()
    n.mb = 1600
    assert not w.too_big(1500)  # just started: a restart would only come round again
    n.t = W.SETTLE_S + 1
    w.begin("cron:x:1")
    assert not w.too_big(1500)
    w.end("cron:x:1")
    assert w.too_big(1500) and not w.too_big(0) and not w.too_big(2000)


class Redis:
    def __init__(self) -> None:
        self.d: dict[str, Any] = {}
        self.h: dict[str, Any] = {}

    async def get(self, k: str) -> Any:
        return self.d.get(k)

    async def set(self, k: str, v: Any, ex: int | None = None) -> None:
        self.d[k] = v

    async def incr(self, k: str) -> int:
        self.d[k] = int(self.d.get(k, 0)) + 1
        return int(self.d[k])

    async def expire(self, _k: str, _s: int) -> None: ...

    async def hgetall(self, _k: str) -> dict[str, Any]:
        return dict(self.h)

    async def hdel(self, _k: str, *names: str) -> None:
        for x in names:
            self.h.pop(x, None)


def test_the_watch_stops_the_worker_once_and_keeps_its_report() -> None:
    n = Now()
    w = n.watch()
    n.t, n.mb = W.SETTLE_S + 1, 2000
    r, stops = Redis(), []
    r.d[W.KEY] = '{"mb": 900}'
    asyncio.run(asyncio.wait_for(W.run(r, 1500, w, every=0, stop=lambda: stops.append(1)), 5))
    assert r.d[W.BEFORE] == '{"mb": 900}'  # what the worker before it had found is not lost
    assert stops == [1] and json.loads(r.d[W.KEY])["mb"] == 2000


def _ended(r: Redis, caplog: pytest.LogCaptureFixture, goodbye: str | None = None) -> str:
    caplog.clear()

    async def go() -> None:
        with caplog.at_level(logging.WARNING, logger="wa.worker"):
            task = await worker._how_it_ended({"redis": r}, wait=0.02)
            if goodbye:  # the old worker finishes its jobs and stops after the new one has started, as in an update
                r.d[f"wa:worker:clean:{goodbye}"] = "1"
            if task:
                await task

    asyncio.run(go())
    return caplog.text


def test_an_update_is_not_taken_for_a_crash_and_a_crash_still_is(caplog: pytest.LogCaptureFixture) -> None:
    r = Redis()
    assert _ended(r, caplog) == ""  # the first ever
    r.d["wa:worker:last"] = json.dumps({"id": "old1", "at": "x", "up_min": 60, "rss_mb": 500})
    r.h = {b"cron:graph_build:1": b"1"}
    assert _ended(r, caplog, goodbye="old1") == ""
    r.h = {"cron:graph_build:1": "1"}
    r.d["wa:worker:last"] = json.dumps({"id": "old2", "at": "x", "up_min": 60, "rss_mb": 500})
    said = _ended(r, caplog)
    assert "did not stop cleanly" in said and "graph_build" in said and r.h == {}
    r.d["wa:worker:last"] = json.dumps({"at": "x", "up_min": 60})  # from a version before this one
    assert "did not stop" not in _ended(r, caplog)
    assert "keeps stopping" in _ended(r, caplog)  # the fifth start in a short while
