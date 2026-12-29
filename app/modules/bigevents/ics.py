"""Fixture calendars (iCalendar, RFC 5545) as clubs, leagues and venues publish them: each event's UID, title, start
and end, place and link. Recurring rules are not expanded: fixture lists list each match."""

from __future__ import annotations

import ipaddress
import re
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_BYTES = 5_000_000


def _unfold(text: str) -> list[str]:
    return re.sub(r"\r?\n[ \t]", "", text.replace("\r\n", "\n")).split("\n")


def _unescape(v: str) -> str:
    return v.replace("\\n", " ").replace("\\N", " ").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\").strip()


def _when(value: str, params: dict[str, str], tz: ZoneInfo) -> tuple[datetime | None, bool]:
    """(start as an aware time, all day): a date is midnight in `tz`."""
    v = value.strip()
    try:
        if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", v):
            return datetime.combine(date(int(v[:4]), int(v[4:6]), int(v[6:8])), datetime.min.time(), tz), True
        dt = datetime.strptime(v.rstrip("Z")[:15], "%Y%m%dT%H%M%S").replace(tzinfo=UTC)  # the zone is set below
    except ValueError:
        return None, False
    if v.endswith("Z"):
        return dt.replace(tzinfo=UTC), False
    zone = tz
    if params.get("TZID"):
        try:
            zone = ZoneInfo(params["TZID"].strip('"'))
        except (ZoneInfoNotFoundError, ValueError):
            zone = tz
    return dt.replace(tzinfo=zone), False


def events(data: bytes, tz: ZoneInfo) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    for line in _unfold(data[:MAX_BYTES].decode("utf-8", errors="replace")):
        if ":" not in line:
            continue
        head, value = line.split(":", 1)
        prop, *ps = head.split(";")
        prop = prop.upper()
        params = {k.upper(): v for k, _, v in (p.partition("=") for p in ps)}
        if prop == "BEGIN" and value.strip().upper() == "VEVENT":
            cur = {}
        elif prop == "END" and value.strip().upper() == "VEVENT" and cur is not None:
            if cur.get("start") and cur.get("status") != "CANCELLED":
                cur.setdefault("uid", f"{cur.get('title')}@{cur['start'].isoformat()}")
                cur.setdefault("end", cur["start"] + (timedelta(days=1) if cur.get("all_day") else timedelta(hours=2)))
                out.append(cur)
            cur = None
        elif cur is not None:
            if prop == "UID":
                cur["uid"] = value.strip()[:300]
            elif prop == "SUMMARY":
                cur["title"] = _unescape(value)[:300]
            elif prop == "LOCATION":
                cur["location"] = _unescape(value)[:300]
            elif prop == "URL":
                cur["url"] = value.strip()[:500]
            elif prop == "STATUS":
                cur["status"] = value.strip().upper()
            elif prop in ("DTSTART", "DTEND"):
                when, all_day = _when(value, params, tz)
                if when:
                    cur["start" if prop == "DTSTART" else "end"] = when
                    if prop == "DTSTART":
                        cur["all_day"] = all_day
    return out


def feed_url(url: str) -> str:
    """A calendar address made safe to fetch: webcal:// is https://; only https to a public name."""
    u = url.strip()
    if u.lower().startswith("webcal://"):
        u = "https://" + u[9:]
    p = urlparse(u)
    host = (p.hostname or "").lower()
    if p.scheme != "https" or not host or "." not in host or host.endswith((".local", ".lan", ".internal", ".home", ".arpa")):
        raise ValueError("a calendar's https:// (or webcal://) address on the internet")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return u
    if not ip.is_global:
        raise ValueError("a calendar's address on the internet, not a private one")
    return u
