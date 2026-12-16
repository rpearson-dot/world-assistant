"""Dates and times in a UK household's emails, read without a model: "Friday 9 January", "9th Jan 2027", "09/01/27",
"tomorrow", "next Tuesday", "3.30pm", "15:30", "3.30-5pm". A date with no year is the first one on or after a week
before the email was sent (a letter about "Friday 9 January" sent in December means the coming January)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, time, timedelta

MONTHS = {m: i + 1 for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"))}
DAYS = {d: i for i, d in enumerate(("mon", "tue", "wed", "thu", "fri", "sat", "sun"))}
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)[a-z]*\.?"
_WD = r"(?:(mon|tue|wed|thu|fri|sat|sun)[a-z]*,?\s+)?"
_DAY_MONTH = re.compile(_WD + r"(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + _MON + r"(?:,?\s+(\d{4}))?\b", re.IGNORECASE)
_MONTH_DAY = re.compile(_WD + _MON + r"\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?\b", re.IGNORECASE)
_NUMERIC = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4}|\d{2})\b")
_RELATIVE = re.compile(r"\b(today|tonight|tomorrow|(?:(this|next|on)\s+)(monday|tuesday|wednesday|thursday|friday|saturday|sunday))\b", re.IGNORECASE)
_TIME_12 = re.compile(r"\b(\d{1,2})(?:[:.](\d{2}))?\s*(?:-|–|to)?\s*(?:(\d{1,2})(?:[:.](\d{2}))?\s*)?(am|pm)\b", re.IGNORECASE)
_TIME_24 = re.compile(r"\b([01]?\d|2[0-3])[:.]([0-5]\d)(?:\s*(?:-|–|to)\s*([01]?\d|2[0-3])[:.]([0-5]\d))?\b(?!\s*(?:am|pm))", re.IGNORECASE)
_NOON = re.compile(r"\b(noon|midday)\b", re.IGNORECASE)


@dataclass(frozen=True)
class Found:
    start: int  # where in the text
    end: int
    day: date


def _year(month: int, dom: int, ref: date) -> date | None:
    for y in (ref.year - 1, ref.year, ref.year + 1):
        try:
            d = date(y, month, dom)
        except ValueError:
            continue
        if d >= ref - timedelta(days=7):
            return d
    return None


def _make(y: str | None, month: int, dom: int, ref: date) -> date | None:
    if y:
        try:
            return date(int(y), month, dom)
        except ValueError:
            return None
    return _year(month, dom, ref)


def dates(text: str, ref: date) -> list[Found]:
    """Every date in the text, in order, each once (a span is not read twice)."""
    out: list[Found] = []
    taken: list[tuple[int, int]] = []

    def free(a: int, b: int) -> bool:
        return all(b <= s or a >= e for s, e in taken)

    def keep(m: re.Match[str], d: date | None) -> None:
        if d and free(m.start(), m.end()):
            out.append(Found(m.start(), m.end(), d))
            taken.append((m.start(), m.end()))

    for m in _DAY_MONTH.finditer(text):
        keep(m, _make(m.group(4), MONTHS[m.group(3).lower()[:3]], int(m.group(2)), ref))
    for m in _MONTH_DAY.finditer(text):
        keep(m, _make(m.group(4), MONTHS[m.group(2).lower()[:3]], int(m.group(3)), ref))
    for m in _NUMERIC.finditer(text):
        y = m.group(3)
        y = y if len(y) == 4 else str(2000 + int(y))
        keep(m, _make(y, int(m.group(2)), int(m.group(1)), ref) if 1 <= int(m.group(2)) <= 12 else None)
    for m in _RELATIVE.finditer(text):
        w = m.group(1).lower()
        if w in ("today", "tonight"):
            keep(m, ref)
        elif w == "tomorrow":
            keep(m, ref + timedelta(days=1))
        else:
            target = DAYS[m.group(3).lower()[:3]]
            ahead = (target - ref.weekday()) % 7
            if m.group(2).lower() == "next" and ahead == 0:
                ahead = 7
            keep(m, ref + timedelta(days=ahead))
    return sorted(out, key=lambda f: f.start)


def times(text: str) -> list[tuple[int, time, time | None]]:
    """(where, start, end) for each time of day in the text: "3.30pm", "3.30-5pm", "15:30", "15:30-17:00", "noon"."""
    out: list[tuple[int, time, time | None]] = []
    for m in _TIME_12.finditer(text):
        h1, m1, h2, m2, ap = m.group(1), m.group(2), m.group(3), m.group(4), m.group(5).lower()
        try:
            if h2:  # "3.30-5pm": the second has the am/pm; the first follows it unless that puts it after the end
                end = _hm(int(h2), int(m2 or 0), ap)
                start = _hm(int(h1), int(m1 or 0), ap)
                if start > end:
                    start = _hm(int(h1), int(m1 or 0), "am")
                out.append((m.start(), start, end))
            else:
                out.append((m.start(), _hm(int(h1), int(m1 or 0), ap), None))
        except ValueError:
            continue
    for m in _TIME_24.finditer(text):
        if any(abs(m.start() - p) < 3 for p, _, _ in out):
            continue
        try:
            end = time(int(m.group(3)), int(m.group(4))) if m.group(3) else None
            out.append((m.start(), time(int(m.group(1)), int(m.group(2))), end))
        except ValueError:
            continue
    for m in _NOON.finditer(text):
        out.append((m.start(), time(12, 0), None))
    return sorted(out, key=lambda t: t[0])


def _hm(h: int, mi: int, ap: str) -> time:
    if not 1 <= h <= 12:
        raise ValueError("not an hour")
    if ap == "pm" and h != 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    return time(h, mi)


AMOUNT = re.compile(r"£\s?(\d{1,4}(?:,\d{3})*(?:\.\d{2})?)")


def amounts(text: str) -> list[str]:
    """Money mentioned, as written: ["£12.50"]."""
    return ["£" + m.group(1) for m in AMOUNT.finditer(text)]


_PART = r"(early|mid|middle of|late|end of|beginning of|start of)?\s*"
_VAGUE = re.compile(r"\b" + _PART + r"(?:in\s+)?(jan|feb|mar|apr|may|jun|jul|aug|sept?|oct|nov|dec)[a-z]*\.?(?:\s+(\d{4}))?\b"
                    r"|\b" + _PART + r"(20\d\d)\b", re.IGNORECASE)  # fmt: skip
_PART_DAY = {"early": 1, "beginning of": 1, "start of": 1, "mid": 15, "middle of": 15, "late": 22, "end of": 22}


@dataclass(frozen=True)
class Vague:
    start: int
    end: int
    day: date  # the first day it could mean
    label: str  # as written: "early 2027", "July"


def vague(text: str, ref: date) -> list[Vague]:
    """Dates given only roughly ("early 2027", "in July", "late March", "summer 2027" is not one), each as the first day
    it could mean, skipping any span that dates() reads exactly."""
    exact = [(f.start, f.end) for f in dates(text, ref)]
    out: list[Vague] = []
    for m in _VAGUE.finditer(text):
        if any(not (m.end() <= a or m.start() >= b) for a, b in exact):
            continue
        part = (m.group(1) or m.group(4) or "").lower().strip()
        if m.group(2):
            month = MONTHS[m.group(2).lower()[:3]]
            year = int(m.group(3)) if m.group(3) else None
            if year is None:
                year = ref.year if month >= ref.month else ref.year + 1
            if m.group(2).lower() == "may" and not part and not m.group(3):  # "may" is usually the verb
                continue
            d = date(year, month, _PART_DAY.get(part, 1))
        else:
            year = int(m.group(5))
            if not part:  # a bare year is too vague to remind about
                continue
            d = date(year, {"early": 1, "beginning of": 1, "start of": 1, "mid": 6, "middle of": 6, "late": 10, "end of": 11}.get(part, 1), 1)
        if d >= ref - timedelta(days=7):
            out.append(Vague(m.start(), m.end(), d, m.group(0).strip()))
    return out
