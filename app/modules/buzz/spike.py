"""Is there more incident talk about an area than usual? Pure functions over counts kept in 15-minute slots.

A spike needs all of: enough posts in the last hour to matter (MIN_POSTS), well above the usual hour (RATIO times it), and
more than chance would give (the usual plus three standard deviations of a count of that size). Until a day of history has
been kept it is "learning" and needs a higher count, so a new area does not flag its ordinary chatter.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta

SLOT_MIN = 15
RECENT_SLOTS = 4  # the last hour
MIN_POSTS = 3
LEARNING_MIN_POSTS = 6
RATIO = 3.0
HISTORY_DAYS = 7  # the overall usual is learned from this many days
KEEP_DAYS = 29  # counts are kept this long, so the same hour of the week can be compared over four weeks
MAX_WEEKS = 4
MIN_WEEKS = 2
LEARNED_HOURS = 24


def slot_of(when: datetime) -> datetime:
    return when.replace(minute=when.minute - when.minute % SLOT_MIN, second=0, microsecond=0)


def usual_per_hour(counts: dict[datetime, int], now: datetime) -> tuple[float, float]:
    """(posts in an ordinary hour, hours of history) from the slots before the last hour, over up to HISTORY_DAYS."""
    cut = slot_of(now) - timedelta(minutes=SLOT_MIN * (RECENT_SLOTS - 1))
    past = {s: n for s, n in counts.items() if s < cut and s >= cut - timedelta(days=HISTORY_DAYS)}
    if not past:
        return 0.0, 0.0
    hours = (cut - min(past)).total_seconds() / 3600.0
    hours = max(hours, 1.0)
    return sum(past.values()) / hours, hours


def recent(counts: dict[datetime, int], now: datetime) -> int:
    cut = slot_of(now) - timedelta(minutes=SLOT_MIN * (RECENT_SLOTS - 1))
    return sum(n for s, n in counts.items() if s >= cut)


def week_samples(counts: dict[datetime, int], now: datetime) -> list[int]:
    """The last hour's counterpart in each of the previous weeks (same weekday, same time), up to MAX_WEEKS, while history reaches back."""
    if not counts:
        return []
    first = min(counts)
    now_slots = [slot_of(now) - timedelta(minutes=SLOT_MIN * j) for j in range(RECENT_SLOTS)]
    out: list[int] = []
    for k in range(1, MAX_WEEKS + 1):
        back = [s - timedelta(weeks=k) for s in now_slots]
        if min(back) < first:
            break
        out.append(sum(counts.get(s, 0) for s in back))
    return out


def assess(counts: dict[datetime, int], now: datetime) -> dict[str, float | int | str | bool]:
    """{recent, usual, hours_of_history, learning, flagged, level, basis}: level is 'unusual' or 'normal'. With two or more weeks
    kept, "usual" is the same hour of the week in those weeks (a Friday night is compared with Friday nights); otherwise it is the
    average hour of the last week."""
    r = recent(counts, now)
    usual, hours = usual_per_hour(counts, now)
    samples = week_samples(counts, now)
    basis = "overall"
    if len(samples) >= MIN_WEEKS:
        usual, basis = sum(samples) / len(samples), "hour of the week"
    learning = hours < LEARNED_HOURS and basis == "overall"
    need = LEARNING_MIN_POSTS if learning else MIN_POSTS
    chance = usual + 3.0 * math.sqrt(max(usual, 1.0))
    flagged = r >= need and r >= RATIO * usual and r > chance
    return {"recent": r, "usual": round(usual, 2), "hours_of_history": round(hours, 1), "learning": learning,
            "flagged": flagged, "level": "unusual" if flagged else "normal", "basis": basis}  # fmt: skip


def share(pos: int, neg: int, neutral: int, floor: int = 10) -> dict[str, float | int | None]:
    """How the posts read. Shares are given only when there are at least `floor` posts; fewer is too few to say."""
    n = pos + neg + neutral
    if n < floor:
        return {"n": n, "positive": None, "negative": None}
    return {"n": n, "positive": round(100.0 * pos / n), "negative": round(100.0 * neg / n)}
