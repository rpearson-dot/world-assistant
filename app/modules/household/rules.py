"""When a household job is next due. Pure: no database, no clock of its own.

A job repeats in one of these ways (its `rule`):

    {"once": "2027-01-31"}                                   a one-off, due that day
    {"every": 1, "unit": "week", "from": "done"}             a week after it was last done (vacuuming)
    {"every": 2, "unit": "week", "from": "schedule", "start": "2026-12-01", "weekdays": [1]}
                                                             every other Tuesday from 1 Dec (the bins)
    {"every": 1, "unit": "month", "from": "schedule", "start": "2026-12-01", "monthday": -1}
                                                             the last day of each month
    {"every": 1, "unit": "year", "from": "schedule", "start": "2027-01-31"}
                                                             31 January each year (the tax return)

"from": "done" counts from when it was last done (or from `start`, or today, before the first time). "from":
"schedule" keeps to the calendar: the job is due on the earliest scheduled day after the one last done, so a missed
one stays due (overdue) until it is done or skipped.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from typing import Any

UNITS = ("day", "week", "month", "year")
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class RuleError(ValueError):
    pass


def _d(v: Any) -> date | None:
    if v is None or v == "":
        return None
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError as exc:
        raise RuleError(f"{v!r} is not a date such as 2027-01-31") from exc


def check(rule: dict[str, Any]) -> dict[str, Any]:
    """The rule tidied, or RuleError saying what is wrong with it."""
    if "once" in rule:
        return {"once": _d(rule["once"]).isoformat()}  # type: ignore[union-attr]
    every, unit = int(rule.get("every") or 1), str(rule.get("unit") or "")
    if unit not in UNITS:
        raise RuleError(f"the unit is one of {', '.join(UNITS)}")
    if not 1 <= every <= 366:
        raise RuleError("every is 1 to 366")
    out: dict[str, Any] = {"every": every, "unit": unit, "from": "schedule" if rule.get("from") == "schedule" else "done"}
    if rule.get("start"):
        out["start"] = _d(rule["start"]).isoformat()  # type: ignore[union-attr]
    if rule.get("weekdays"):
        days = sorted({int(x) for x in rule["weekdays"]})
        if unit != "week" or any(not 0 <= x <= 6 for x in days):
            raise RuleError("weekdays (0 Monday to 6 Sunday) go with a weekly rule")
        out["weekdays"] = days
    if rule.get("monthday") not in (None, ""):
        md = int(rule["monthday"])
        if unit != "month" or not (md == -1 or 1 <= md <= 31):
            raise RuleError("monthday (1 to 31, or -1 for the last day) goes with a monthly rule")
        out["monthday"] = md
    if out["from"] == "schedule" and "start" not in out:
        raise RuleError("a rule on a schedule needs the day it starts")
    return out


def add(d: date, n: int, unit: str) -> date:
    """d moved on n units; a month or year that has no such day ends on its last day (31 Jan + 1 month = 28/29 Feb)."""
    if unit == "day":
        return d + timedelta(days=n)
    if unit == "week":
        return d + timedelta(weeks=n)
    months = n * (12 if unit == "year" else 1)
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _monthday(y: int, m: int, md: int) -> date:
    last = calendar.monthrange(y, m)[1]
    return date(y, m, last if md == -1 else min(md, last))


def occurrences(rule: dict[str, Any], after: date, limit: int = 400) -> date:
    """The first scheduled day on or after `after` (a rule on a schedule)."""
    start = _d(rule["start"])
    assert start is not None
    every, unit = int(rule["every"]), rule["unit"]
    if rule.get("weekdays"):
        week0 = start - timedelta(days=start.weekday())
        day = max(after, start)
        for _ in range(limit * 7):
            weeks = (day - week0).days // 7
            if weeks % every == 0 and day.weekday() in rule["weekdays"]:
                return day
            day += timedelta(days=1)
        raise RuleError("no scheduled day found")
    if rule.get("monthday") is not None:
        k = 0
        while k < limit:
            first = add(date(start.year, start.month, 1), k * every, "month")
            d = _monthday(first.year, first.month, rule["monthday"])
            if d >= max(after, start):
                return d
            k += 1
        raise RuleError("no scheduled day found")
    d, k = start, 0
    while d < after and k < limit * 10:
        k += 1
        d = add(start, k * every, unit)
    return d


def next_due(rule: dict[str, Any], last_done: date | None, today: date, created: date | None = None) -> date:
    """The day the job is next due. `last_done` is, for a rule counted from when it was done, the day it was last done;
    for a rule on a schedule, the due day the last tick covered (a tax return filed on 20 January covers 31 January),
    so doing it early never makes the same day due again."""
    if "once" in rule:
        return _d(rule["once"])  # type: ignore[return-value]
    if rule.get("from") == "schedule":
        return occurrences(rule, last_done + timedelta(days=1) if last_done else _d(rule["start"]))  # type: ignore[arg-type]
    if last_done is not None:
        return add(last_done, int(rule["every"]), rule["unit"])
    return _d(rule.get("start")) or created or today


def status(due: date, today: date, lead_days: int) -> str:
    """overdue, today, soon (within its lead time) or later."""
    if due < today:
        return "overdue"
    if due == today:
        return "today"
    return "soon" if (due - today).days <= lead_days else "later"


def words(rule: dict[str, Any]) -> str:
    """The rule as a person would say it."""
    if "once" in rule:
        return "once, by " + _d(rule["once"]).strftime("%-d %b %Y")  # type: ignore[union-attr]
    n, unit = int(rule["every"]), rule["unit"]
    every = {"day": "day", "week": "week", "month": "month", "year": "year"}[unit]
    base = f"every {every}" if n == 1 else f"every {n} {every}s"
    if rule.get("weekdays"):
        base += " on " + ", ".join(WEEKDAYS[d] for d in rule["weekdays"])
    elif rule.get("monthday") is not None:
        base += " on the " + ("last day" if rule["monthday"] == -1 else _ordinal(rule["monthday"]))
    elif unit == "year" and rule.get("start"):
        base += " on " + _d(rule["start"]).strftime("%-d %B")  # type: ignore[union-attr]
    return base + (", counted from when it was last done" if rule.get("from") != "schedule" else "")


def _ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
