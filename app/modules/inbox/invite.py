"""Calendar invitations (iCalendar, RFC 5545 and 5546): an accepted event is sent from the shared address to the people
it is for, and lands in their own calendars. A change sends it again with the same UID and a higher SEQUENCE; a removal
sends METHOD:CANCEL. Times go as UTC, so every calendar shows them in its own zone.

The shared calendar's private iCal address (Google Calendar: Settings, Integrate calendar, "Secret address in iCal
format"), when given, is read for the calendar view on the Inbox page; it is read-only.
"""

from __future__ import annotations

import re
from datetime import UTC, date, datetime, time, timedelta
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from typing import Any
from zoneinfo import ZoneInfo

PRODID = "-//World Assistant//Home and life inbox//EN"


def _esc(v: str) -> str:
    return v.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r\n", "\\n").replace("\n", "\\n")


def _fold(line: str) -> str:
    """Lines longer than 75 octets folded, as RFC 5545 asks."""
    b = line.encode("utf-8")
    if len(b) <= 75:
        return line
    out, cur = [], b""
    for ch in line:
        e = ch.encode("utf-8")
        if len(cur) + len(e) > (75 if not out else 74):
            out.append(cur.decode("utf-8"))
            cur = b""
        cur += e
    out.append(cur.decode("utf-8"))
    return "\r\n ".join(out)


def times(ev: dict[str, Any], tz: ZoneInfo) -> tuple[datetime | date, datetime | date, bool]:
    """(start, end, all day) for an event proposal: {date, end_date, start_time, end_time}."""
    d0 = date.fromisoformat(ev["date"])
    d1 = date.fromisoformat(ev["end_date"]) if ev.get("end_date") else d0
    if not ev.get("start_time"):
        return d0, d1 + timedelta(days=1), True
    t0 = time.fromisoformat(ev["start_time"])
    start = datetime.combine(d0, t0, tz)
    end = datetime.combine(d1, time.fromisoformat(ev["end_time"]), tz) if ev.get("end_time") else start + timedelta(hours=1)
    if end <= start:
        end = start + timedelta(hours=1)
    return start, end, False


def _dt(v: datetime | date, prop: str) -> str:
    if isinstance(v, datetime):
        return f"{prop}:{v.astimezone(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    return f"{prop};VALUE=DATE:{v.strftime('%Y%m%d')}"


def calendar(method: str, uid: str, sequence: int, ev: dict[str, Any], organizer: str, attendees: list[str], tz: ZoneInfo,
             description: str = "", now: datetime | None = None) -> str:  # fmt: skip
    start, end, _ = times(ev, tz)
    now = now or datetime.now(UTC)
    lines = ["BEGIN:VCALENDAR", f"PRODID:{PRODID}", "VERSION:2.0", f"METHOD:{method}", "CALSCALE:GREGORIAN", "BEGIN:VEVENT",
             f"UID:{uid}", f"SEQUENCE:{sequence}", f"DTSTAMP:{now.astimezone(UTC).strftime('%Y%m%dT%H%M%SZ')}",
             _dt(start, "DTSTART"), _dt(end, "DTEND"), f"SUMMARY:{_esc(ev['what'])}",
             f"ORGANIZER;CN=Home and life:mailto:{organizer}"]  # fmt: skip
    if ev.get("where"):
        lines.append(f"LOCATION:{_esc(ev['where'])}")
    if description:
        lines.append(f"DESCRIPTION:{_esc(description)}")
    for a in attendees:
        lines.append(f"ATTENDEE;ROLE=REQ-PARTICIPANT;PARTSTAT=NEEDS-ACTION;RSVP=FALSE:mailto:{a}")
    lines += ["STATUS:CANCELLED" if method == "CANCEL" else "STATUS:CONFIRMED", "TRANSP:OPAQUE", "END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"


def description(ev: dict[str, Any], page: str | None) -> str:
    bits = []
    if ev.get("bring"):
        bits.append("Bring: " + ev["bring"])
    if ev.get("cost"):
        bits.append("Cost: " + ev["cost"])
    if ev.get("source"):
        bits.append("From: " + ev["source"])
    if page:
        bits.append("Added from the shared inbox: " + page)
    return "\n".join(bits)


def message(method: str, ics_text: str, ev: dict[str, Any], organizer: str, attendees: list[str], tz: ZoneInfo, desc: str) -> EmailMessage:
    start, _, all_day = times(ev, tz)
    when = start.strftime("%a %-d %b") if all_day else start.strftime("%a %-d %b, %H:%M")  # type: ignore[union-attr]
    m = EmailMessage()
    m["From"] = f"Home and life <{organizer}>"
    m["To"] = ", ".join(attendees)
    m["Subject"] = ("Cancelled: " if method == "CANCEL" else "") + f"{ev['what']} ({when})"
    m["Date"] = formatdate(localtime=False)
    m["Message-ID"] = make_msgid(domain=organizer.rsplit("@", 1)[-1])
    m.set_content(("Cancelled: " if method == "CANCEL" else "") + f"{ev['what']}, {when}." + (f"\n\n{desc}" if desc else ""))
    m.add_alternative(ics_text, subtype="calendar", params={"method": method})
    m.add_attachment(ics_text.encode("utf-8"), maintype="application", subtype="ics", filename="invite.ics")
    return m


def uid_for(proposal_id: int, organizer: str) -> str:
    return f"wa-inbox-{proposal_id}-{re.sub(r'[^a-z0-9]', '', organizer.split('@')[0].lower())[:20]}@world-assistant"


# --- the shared calendar's private address, read for the calendar view -------------------------------------------------

ALLOWED_FEEDS = ("calendar.google.com",)


def feed_ok(url: str) -> bool:
    from urllib.parse import urlparse

    u = urlparse(url)
    return u.scheme == "https" and (u.hostname or "") in ALLOWED_FEEDS and "/ical/" in u.path
