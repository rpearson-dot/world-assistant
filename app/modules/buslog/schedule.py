"""When the recorder runs: the window (07:00 to 09:00 by default) on school days, or on every day while testing, or
now for a while when asked. Pure, apart from the bank holidays it is given.

A school day is a weekday inside a term, outside its half term, holidays and INSET days, and not a bank holiday. The
school and its calendar are the People page's (app.people.schools); with none entered, every weekday counts.
"""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Any

from app.people.schools import (  # noqa: F401 - the school calendar is the core's (People page)
    check_calendar,
    drop_past,
    school_day,
)

DEFAULT_SETTINGS: dict[str, Any] = {
    "line": "213",
    "start": "07:00",
    "end": "09:00",
    "every_day": False,
    "school_id": None,  # whose school's days to follow (People page); none: the first school
}


def _d(v: str) -> date:
    return date.fromisoformat(v)


def _hm(v: str) -> time:
    h, m = v.split(":")
    return time(int(h), int(m))


def in_window(now: datetime, st: dict[str, Any]) -> bool:
    return _hm(st["start"]) <= now.time().replace(second=0, microsecond=0) < _hm(st["end"])


def recording(
    now: datetime,
    st: dict[str, Any],
    cal: dict[str, Any],
    bank_holiday: bool,
    until: float | None = None,
) -> tuple[bool, str]:
    """Should the recorder be asking now (local time), and why."""
    if until and now.timestamp() < until:
        return True, "recording now, as asked"
    if not in_window(now, st):
        return False, f"outside {st['start']} to {st['end']}"
    if st.get("every_day"):
        return True, "every day (test)"
    ok, why = school_day(now.date(), cal, bank_holiday)
    return ok, why


def check_settings(st: dict[str, Any]) -> dict[str, Any]:
    out = {**DEFAULT_SETTINGS, **{k: v for k, v in st.items() if k in DEFAULT_SETTINGS}}
    line = str(out["line"]).strip().upper()
    if not line or len(line) > 8 or not line.replace("-", "").isalnum():
        raise ValueError("a route number such as 213")
    if _hm(out["end"]) <= _hm(out["start"]):
        raise ValueError("the window must end after it starts")
    sid = out.get("school_id")
    return {"line": line, "start": _hm(out["start"]).strftime("%H:%M"), "end": _hm(out["end"]).strftime("%H:%M"),
            "every_day": bool(out["every_day"]), "school_id": int(sid) if sid not in (None, "") else None}  # fmt: skip
