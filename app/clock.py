"""Time: stored and passed around in UTC; the household's own zone only for "today", "this morning" and what is shown.

The zone is one setting, WA_LOCAL_TZ (default Europe/London). Everything stored (database timestamps, job runs, caches) is UTC.
A module asks here for the current time (now, always UTC and timezone-aware) or for the household's date and hour (today,
local_now, zone) instead of reading the server's clock, which may be set to anything. Never use datetime.now() or date.today()
with no zone.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from app.config import get_settings


def zone() -> ZoneInfo:
    """The household's timezone (setting WA_LOCAL_TZ)."""
    return ZoneInfo(get_settings().local_tz)


def now() -> datetime:
    """The current time in UTC, with its timezone."""
    return datetime.now(UTC)


def local_now() -> datetime:
    """The current time in the household's zone."""
    return datetime.now(zone())


def today() -> date:
    """Today's date where the household is (not the server's, and not UTC's)."""
    return local_now().date()


def month_name(month: str, fmt: str = "%B") -> str:
    """'2026-03' -> 'March' (or fmt): a calendar month has no timezone."""
    y, m = month.split("-")
    return date(int(y), int(m), 1).strftime(fmt)


AWARE_MAX = datetime.max.replace(tzinfo=UTC)
