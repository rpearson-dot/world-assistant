"""The worker's memory: which jobs add to it, handing back what is free, and a clean restart if it grows too large.

The worker runs for days, and since early December its memory has climbed steadily (about half a gigabyte a day). This
finds out why on the real server, and keeps it in bounds meanwhile:

  * each job's effect: the process's size before and after, kept per job. A run that had the worker to itself is counted
    apart, since jobs that overlap share the blame.
  * every hour: Python's garbage collection, then malloc_trim, noting what each gave back. If trimming gives a lot back it
    was free memory the allocator had kept, not a leak.
  * every six hours: which kinds of object there are more of than soon after the start.
  * above WA_WORKER_MAX_MB (1500) after tidying, with no job running: the worker stops cleanly and Docker starts it again.
    0 switches that off.

It is all in Redis under KEY (and the last worker's under BEFORE), and the assistant's whats_wrong says it (app/diagnose.py).
"""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import gc
import json
import logging
import os
import signal
import time
from collections import Counter
from collections.abc import Callable
from typing import Any

log = logging.getLogger("wa.worker.memory")
KEY, BEFORE = "wa:worker:memory", "wa:worker:memory:before"
TIDY_S, TYPES_S, LOOK_S = 3600.0, 6 * 3600.0, 60.0
SETTLE_S = 1800.0  # everything a worker loads once is loaded by then: growth is counted from here
MOST = 12


def rss_mb() -> float | None:
    """This process's memory in use, in MB (Linux)."""
    try:
        with open("/proc/self/statm") as f:
            return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 1048576
    except (OSError, ValueError, IndexError):
        return None


def trim() -> bool:
    """Ask the C library to give free memory back to the system. False where it cannot (not glibc)."""
    try:
        return bool(ctypes.CDLL("libc.so.6").malloc_trim(0))
    except (OSError, AttributeError):
        return False


def types() -> Counter[str]:
    return Counter(type(o).__name__ for o in gc.get_objects())


class Watch:
    def __init__(self, size: Callable[[], float | None] = rss_mb, clock: Callable[[], float] = time.monotonic) -> None:
        self.size, self.clock = size, clock
        self.started = clock()
        self.first = size()
        self.settled: float | None = None  # the size once everything loaded once had loaded
        self.running: dict[str, tuple[float | None, bool]] = {}  # job id -> size when it began, and whether it is alone
        self.jobs: dict[str, dict[str, float]] = {}
        self.tidied: dict[str, Any] | None = None
        self.base: Counter[str] | None = None
        self.more: list[dict[str, Any]] = []
        self.next_tidy, self.next_types = self.started + TIDY_S, self.started + SETTLE_S

    def begin(self, job_id: str) -> None:
        alone = not self.running
        for k, (at, _) in self.running.items():  # whoever is running already is no longer alone
            self.running[k] = (at, False)
        self.running[job_id] = (self.size(), alone)

    def end(self, job_id: str) -> None:
        before, alone = self.running.pop(job_id, (None, False))
        now = self.size()
        if before is None or now is None or self.clock() - self.started < SETTLE_S:
            return
        name = job_id.split(":")[1] if ":" in job_id else "one-off jobs"
        j = self.jobs.setdefault(name[:80], {"runs": 0, "mb": 0.0, "alone_runs": 0, "alone_mb": 0.0})
        j["runs"] += 1
        j["mb"] += now - before
        if alone:
            j["alone_runs"] += 1
            j["alone_mb"] += now - before

    def tidy(self) -> dict[str, Any]:
        """Collect garbage and trim, saying what each gave back."""
        a = self.size() or 0.0
        found = gc.collect()
        b = self.size() or 0.0
        trim()
        c = self.size() or 0.0
        self.tidied = {"before_mb": round(a), "collected_mb": round(a - b), "trimmed_mb": round(b - c), "after_mb": round(c), "objects_freed": found}
        self.next_tidy = self.clock() + TIDY_S
        return self.tidied

    def count_types(self) -> None:
        got = types()
        if self.base is None:
            self.base = got
        else:
            up = Counter({k: n - self.base.get(k, 0) for k, n in got.items()})
            self.more = [{"type": k, "more": n, "now": got[k]} for k, n in up.most_common(MOST) if n > 0]
        self.next_types = self.clock() + TYPES_S

    def look(self) -> None:
        """Once a minute: whatever is due."""
        now = self.clock()
        if self.settled is None and now - self.started >= SETTLE_S:
            self.settled = self.size()
        if now >= self.next_tidy and not self.running:
            self.tidy()
        if now >= self.next_types and not self.running:
            self.count_types()

    def too_big(self, limit_mb: int) -> bool:
        """Over the limit even after a tidy, with nothing running. The size is asked for again: a tidy may have mended it."""
        size = self.size()
        if limit_mb <= 0 or size is None or size < limit_mb or self.running or self.clock() - self.started < SETTLE_S:
            return False
        return float(self.tidy()["after_mb"]) >= limit_mb and not self.running

    def report(self) -> dict[str, Any]:
        size, up = self.size(), self.clock() - self.started
        hours = (up - SETTLE_S) / 3600
        top = sorted(self.jobs.items(), key=lambda x: -(x[1]["alone_mb"] or x[1]["mb"]))[:MOST]
        return {
            "mb": round(size) if size is not None else None, "started_at_mb": round(self.first) if self.first is not None else None,
            "up_hours": round(up / 3600, 1),
            "mb_an_hour": round((size - self.settled) / hours, 1) if size is not None and self.settled is not None and hours >= 1 else None,
            "jobs": [{"job": k, **{a: round(b, 1) if "mb" in a else int(b) for a, b in v.items()}} for k, v in top if max(v["mb"], v["alone_mb"]) >= 1],
            "last_tidy": self.tidied, "more_objects": self.more,
        }  # fmt: skip


def words(r: dict[str, Any]) -> str:
    """The report in a sentence or two. Pure."""
    if r.get("mb") is None:
        return ""
    out = f"Worker memory: {r['mb']} MB after {r['up_hours']:g} h"
    if r.get("mb_an_hour") is not None:
        out += f", {'growing' if r['mb_an_hour'] > 0 else 'changing'} {r['mb_an_hour']:g} MB an hour"
    jobs = [j for j in r.get("jobs") or [] if j["alone_mb"] >= 5][:3]
    if jobs:
        out += ". Added while running by themselves: " + ", ".join(f"{j['job']} {j['alone_mb']:g} MB in {j['alone_runs']} runs" for j in jobs)
    if t := r.get("last_tidy"):
        out += f". The last tidy gave back {t['collected_mb'] + t['trimmed_mb']} MB"
    return out + "."


WATCH: Watch | None = None


async def run(redis: Any, limit_mb: int, watch: Watch, every: float = LOOK_S, stop: Callable[[], None] | None = None) -> None:
    """For the life of the worker: look once a minute and keep the report. Nothing here may stop a job."""
    with contextlib.suppress(Exception):  # the last worker's report, for after a restart or an update
        if before := await redis.get(KEY):
            await redis.set(BEFORE, before, ex=14 * 86400)
    stop = stop or (lambda: os.kill(os.getpid(), signal.SIGTERM))
    while True:
        await asyncio.sleep(every)
        try:
            watch.look()
            with contextlib.suppress(Exception):
                await redis.set(KEY, json.dumps(watch.report()), ex=86400)
            if watch.too_big(limit_mb):
                log.warning("the worker holds %s MB, over its limit of %s MB: restarting it between jobs. %s", watch.report()["mb"], limit_mb, words(watch.report()))
                stop()
                return
        except Exception:
            log.debug("could not look at the worker's memory", exc_info=True)
