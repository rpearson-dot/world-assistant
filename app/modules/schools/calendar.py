"""A school's term dates, holidays, INSET days and exam dates, read from its own website: no official source publishes them.

When asked, the school's home page is read, then the pages and documents linked from it about term dates, the calendar,
INSET days and exams: web pages, PDFs and shared Google Sheets. What is found is given with the page and the line it was
read from, for a person to check. What looks like a date but cannot be read safely (no year, a weekday that is not that
date's, two pages that disagree) is given as `unsure`, never guessed. Exam and mock timetables are not read, as their
layouts differ and some name pupils: their addresses are given instead.

Years: a date's own year, else the school year or term named above it ("2026-27", "Spring Term 2027"). August to December
are the school year's first calendar year, January to July its second.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import pairwise
from typing import Any

from app.modules.schools.pages import GAP, Line, Page
from app.modules.schools.site import Link, Site

MAX_ITEMS = 80
MAX_UNSURE = 30
CARRY = 3  # a label's dates are on its own line or the next three

# --- dates ---------------------------------------------------------------------------------------------------------
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
WD = r"(?:mon|tues?|wed(?:nes|s)?|thu(?:rs?)?|fri|sat(?:ur)?|sun)(?:day)?\b\.?,?\s*"
MON = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b\.?"
DAY = r"(?<![\d.:/£#])(?:[12]\d|3[01]|0?[1-9])(?:st|nd|rd|th)?(?![\d:%/]|\.\d)"
JOIN = r"\s*(?:-|–|—|to|until|till|&|and|,|\+)\s*"
YEAR = r"(?:,?\s*(20\d\d)(?!\d|\s*[-–/]\s*\d\d(?!\d|st|nd|rd|th|\s|[./])))?"
WORDS = re.compile(rf"((?:(?:{WD})?{DAY}{JOIN})*(?:{WD})?{DAY})\s*(?:of\s+)?({MON}){YEAR}", re.IGNORECASE)
AMERICAN = re.compile(rf"({WD})?({MON})\s+({DAY}){YEAR}", re.IGNORECASE)  # "Friday, Jul 2nd, 2027"
NUMBERS = re.compile(rf"({WD})?(?<![\d/.-])(\d{{1,2}})([/.-])(\d{{1,2}})\3(20\d\d|\d\d)(?![\d/])", re.IGNORECASE)
ISO = re.compile(r"(?<!\d)(20\d\d)-(\d\d)-(\d\d)(?!\d)")
ONE = re.compile(rf"({WD})?({DAY})", re.IGNORECASE)
RANGE = re.compile(r"^(?:-|–|—|to|until|till)$|(?:^|\s)(?:-|–|—|to|until|till)(?:\s|$)", re.IGNORECASE)
AND = re.compile(r"^(?:&|and|,|;|\+|, and)?$", re.IGNORECASE)
CLOCK = re.compile(r"\(?\b(?:at\s+|from\s+)?(?:\d{1,2}[.:]\d\d\s*(?:am|pm)?|\d{1,2}\s*(?:am|pm)|noon|midday|12 noon)\b\)?", re.IGNORECASE)
SCHOOL_YEAR = re.compile(r"(?<!\d)(20\d\d)\s*(?:[-–—/]|to)\s*(20)?(\d\d)(?!\d|-\d)")
YEAR_GROUPS = re.compile(r"\b(?:years?|yrs?|y)\s*\d{1,2}(?:\s*(?:,|&|and|-|–|/|to)\s*(?:years?|yrs?|y)?\s*\d{1,2}\b(?!\s*(?:st|nd|rd|th|[/.]|" + MON + r")))*", re.IGNORECASE)


@dataclass
class When:
    day: int
    month: int
    year: int | None
    weekday: int | None
    start: int  # where it stands in the line
    end: int
    tied: str = ""  # what stands between it and the one before


def _month(s: str) -> int:
    return MONTHS.index(s.strip().lower()[:3]) + 1


def _weekday(s: str | None) -> int | None:
    return WEEKDAYS.index(s.strip().lower()[:3]) if s and s.strip() else None


def _int(s: str) -> int:
    return int(re.match(r"\d+", s).group(0))  # type: ignore[union-attr]


def dates(t: str) -> list[When]:
    """Every date in a line, in order: "2 - 6 November" is two."""
    out: list[When] = []
    taken: list[tuple[int, int]] = []

    def free(m: re.Match[str]) -> bool:
        return all(m.end() <= a or m.start() >= b for a, b in taken)

    for m in ISO.finditer(t):
        taken.append(m.span())
        out.append(When(int(m[3]), int(m[2]), int(m[1]), None, *m.span()))
    for m in NUMBERS.finditer(t):
        if free(m):
            taken.append(m.span())
            out.append(When(int(m[2]), int(m[4]), int(m[5]) + (2000 if len(m[5]) == 2 else 0), _weekday(m[1]), *m.span()))
    for m in WORDS.finditer(t):
        if free(m):
            taken.append(m.span())
            days = list(ONE.finditer(m[1]))
            for i, d in enumerate(days):
                out.append(When(_int(d[2]), _month(m[2]), int(m[3]) if m[3] else None, _weekday(d[1]), m.start() + d.start(),
                                m.end() if i == len(days) - 1 else m.start() + d.end()))  # fmt: skip
    for m in AMERICAN.finditer(t):
        if free(m):
            taken.append(m.span())
            out.append(When(_int(m[3]), _month(m[2]), int(m[4]) if m[4] else None, _weekday(m[1]), *m.span()))
    out.sort(key=lambda w: w.start)
    for a, b in pairwise(out):
        b.tied = " ".join(CLOCK.sub(" ", t[a.end : b.start]).strip(" ,()").split())
    return out


def school_year(t: str) -> int | None:
    """The first year of the one school year a line names: 2026 for "2026-27"."""
    found = {int(m[1]) for m in SCHOOL_YEAR.finditer(t) if (int(m[1]) + 1) % 100 == int(m[3])}
    return found.pop() if len(found) == 1 else None


def of_year(d: date) -> int:
    return d.year if d.month >= 8 else d.year - 1


class Doubt(Exception):
    """Why a date could not be read safely, in words."""


def settle(ws: list[When], year: int | None, why: str) -> list[date]:
    """The dates with their years: their own, a neighbour's, or the school year's. Doubt when that is not enough."""
    years = [w.year for w in ws]
    for i in range(len(ws) - 2, -1, -1):  # "21 December to 4 January 2027": the first is the year before
        n = years[i + 1]
        if years[i] is None and n is not None and (year is None or ws[i].month <= ws[i + 1].month or ws[i].month >= 8):
            years[i] = n - 1 if ws[i].month > ws[i + 1].month else n
    for i in range(1, len(ws)):
        n = years[i - 1]
        if years[i] is None and n is not None:
            years[i] = n + 1 if ws[i].month < ws[i - 1].month else n
    out = []
    for w, y in zip(ws, years, strict=True):
        if y is None:
            if year is None:
                raise Doubt(why)
            y = year if w.month >= 8 else year + 1
        try:
            d = date(y, w.month, w.day)
        except ValueError as exc:
            raise Doubt("there is no such date") from exc
        if w.weekday is not None and d.weekday() != w.weekday:
            raise Doubt(f"{d.day} {d.strftime('%B %Y')} is a {d.strftime('%A')}, not the day it says")
        out.append(d)
    return out


# --- what a line is about ------------------------------------------------------------------------------------------
SEASON = r"autumn|spring|summer|winter|michaelmas|lent|hilary|trinity"
INSET = re.compile(r"\binse[td]s?\b|\bstaff (?:training|development|cpd)\b|\bcpd\b|teacher (?:training|days?)|training days?|(?:development|improvement) days?|non[\s-]?(?:pupil|contact)|closed (?:to|for) (?:all )?(?:pupils|students|learners|staff)|disaggregated|\bpd days?\b", re.IGNORECASE)  # fmt: skip
EXAM = re.compile(r"\bmocks?\b|\bexam(?:s|inations?)?\b|\b(?:gcse|a[\s-]?level|btec)\b.*\bresults\b|\bresults days?\b|\bcontingency (?:day|date)", re.IGNORECASE)
BANK = re.compile(r"bank holidays?|good friday|easter monday|may day|boxing day|christmas day|new year'?s day|occasional day", re.IGNORECASE)
HALF = re.compile(rf"(?:(?:{SEASON}|october|february|may)\s+)?(?:half|mid)[\s-]?term(?!\s*\d)(?:\s+(?:holidays?|break))?", re.IGNORECASE)
HOLIDAY = re.compile(r"(?:(?:christmas|easter|summer|winter|spring|autumn|october|february|may)(?:\s*/\s*\w+)?\s+)?(?:holidays?|vacation|break)\b(?!\s*up|fast|time)", re.IGNORECASE)
TERM = re.compile(rf"\b(?:{SEASON})\s+(?:half\s+)?term(?:\s*[1-6]\b)?|\bterm\s*[1-6]\b", re.IGNORECASE)
BARE_SEASON = re.compile(rf"\b(?:{SEASON})(?:\s*[12]\b)?", re.IGNORECASE)
STARTS = re.compile(r"\b(?:begins?|beginning|starts?|opens?|re-?opens|returns?|first day|commences?)\b", re.IGNORECASE)
ENDS = re.compile(r"\b(?:ends?|finish(?:es)?|closes?|breaks? up|last day)\b", re.IGNORECASE)
WHOSE = re.compile(r"\b(?:term|school|college|students?|pupils?|lessons|teaching)\b", re.IGNORECASE)
NOT_ALL = re.compile(r"\bstaff\b|\bteachers?\b|\bnew\b|\bsummer school\b|\bonly\b|\benrol", re.IGNORECASE)
FILLER = re.compile(
    rf"\b(?:{SEASON}|term|half|first|second|1st|2nd|dates?|days?|weeks?|the|of|on|for|from|to|all|and|in|at|by|is|are|inclusive|whole|school|college|students?|pupils?|lessons|teaching|"
    r"begins?|beginning|starts?|start|opens?|re-?opens|returns?|commences?|ends?|finish(?:es)?|closes?|breaks? up|last|early|dismissed|normal|time|holidays?|break|inset|insed|"
    r"monday|tuesday|wednesday|thursday|friday|provisional|no)\b", re.IGNORECASE)  # fmt: skip


def left(label: str) -> list[str]:
    """What a label says beyond its dates and the usual words for a term."""
    t = re.sub(r"\([^)]*\)", " ", label)
    return re.findall(r"[A-Za-z]{2,}", FILLER.sub(" ", CLOCK.sub(" ", t)))


def kind_of(label: str) -> str | None:
    """inset, exam, bank, half, holiday or term, in that order: "summer half term" has "summer" in it. None: none of them."""
    for name, rx in (("inset", INSET), ("exam", EXAM), ("bank", BANK), ("half", HALF), ("holiday", HOLIDAY), ("term", TERM)):
        if rx.search(label):
            return name
    if BARE_SEASON.search(label) and not left(label) and not re.search(r"\bsummer school\b", label, re.IGNORECASE):
        return "term"
    return None


def season_fits(name: str, d: date) -> bool:
    n = name.lower()
    months = ({8, 9, 10, 11, 12, 1} if re.search("autumn|michaelmas", n) else {12, 1, 2, 3, 4} if re.search("spring|lent|hilary|winter", n)
              else {3, 4, 5, 6, 7, 8} if re.search("summer|trinity", n) else set(range(1, 13)))  # fmt: skip
    return d.month in months


def season_of(d: date, start: bool) -> str | None:
    """The term that starts or ends about then, for a line that does not name it: only at the usual times of year."""
    return ({8: "Autumn", 9: "Autumn", 12: "Spring", 1: "Spring", 3: "Summer", 4: "Summer"} if start else {12: "Autumn", 3: "Spring", 4: "Spring", 6: "Summer", 7: "Summer"}).get(d.month)


def caps(s: str) -> str:
    s = " ".join(s.split())
    return s[:1].upper() + s[1:]


@dataclass
class Found:
    terms: list[dict[str, Any]] = field(default_factory=list)
    breaks: list[dict[str, Any]] = field(default_factory=list)
    inset: list[dict[str, Any]] = field(default_factory=list)
    notes: list[dict[str, Any]] = field(default_factory=list)
    unsure: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class _Label:
    text: str
    kind: str | None
    at: int


def _tidy(lines: list[Line]) -> list[Line]:
    """Lines ready to read: "2 nd" put back together, and a range broken over two lines joined."""
    out: list[Line] = []
    for x in lines:
        t = re.sub(r"(\d)\s+(st|nd|rd|th)\b", r"\1\2", x.text.replace("\u00a0", " ").replace("’", "'"))
        if out and dates(t) and re.search(r"(?:-|–|—|\bto|\buntil)\s*$", out[-1].text) and dates(out[-1].text) and not left(t):
            out[-1] = Line(f"{out[-1].text} {t}", out[-1].link)
        else:
            out.append(Line(t, x.link))
    return out


def read(page: Page, url: str, *, name: str = "", british: bool = True) -> Found:
    """The dates on one page or document. `name`: the link's words or the file's name, which may hold the school year."""
    f = Found()
    lines = _tidy(page.lines)
    named = {y for x in lines if not x.link and (y := school_year(x.text)) is not None}
    heading = school_year(page.title)
    if heading is None:
        heading = school_year(re.sub(r"[_+]|%20", " ", name)) if name else None
    year = heading if heading is not None else (next(iter(named)) if len(named) == 1 else None)
    section = ""  # the term whose heading we are under
    label: _Label | None = None
    two_columns = False
    edges: dict[tuple[int, str], dict[str, list[tuple[date, str]]]] = {}

    def quote(*xs: str) -> str:
        return " / ".join(dict.fromkeys(x.replace(GAP, " | ") for x in xs))[:300]

    def unsure(line: str, why: str, about: date | None = None) -> None:
        f.unsure.append({"line": quote(line), "page": url, "why": why, "_d": about})

    def titled(words: str, d: date) -> str:
        """"Half term" under "Autumn Term" is "Autumn half term"."""
        return caps(f"{section.split()[0]} {words.lower()}") if section and not section.lower().startswith("term") and season_fits(section, d) else caps(words)

    for i, x in enumerate(lines):
        t = x.text
        whole = YEAR_GROUPS.sub(lambda m: re.sub(r"\d", "#", m.group(0)), t)  # "Years 10 and 11" are not days
        ws = dates(whole)
        said = school_year(t)
        if not ws:
            if x.link:
                continue
            if said is not None:
                year = said
            tm = TERM.search(t) or (BARE_SEASON.search(t) if not left(t) else None)
            if tm:
                own = re.search(r"(?<!\d)(20\d\d)(?!\d)", t)
                if said is None and own and not re.match(r"term", tm.group(0), re.IGNORECASE):
                    year = int(own[1]) if re.search("autumn|michaelmas", tm.group(0), re.IGNORECASE) else int(own[1]) - 1
                if kind_of(t) == "term" and not (STARTS.search(t) or ENDS.search(t)):
                    section = caps(tm.group(0))
            cols = t.split(GAP.strip())
            two_columns = any(re.search(r"\b(?:start|first day|from|begin)", c, re.IGNORECASE) for c in cols) and any(re.search(r"\b(?:end|last day|to|finish)", c, re.IGNORECASE) for c in cols) and len(cols) > 1
            label = _Label(t, kind_of(t), i) if len(t) <= 160 else None
            continue

        words, at = "", 0
        for w in ws:
            words, at = words + t[at : w.start] + " ", w.end
        words = " ".join(SCHOOL_YEAR.sub(" ", words + t[at:]).split()).strip(" -–—:,;|¦*•")
        kind, line = kind_of(words), t
        edge = bool((STARTS.search(words) or ENDS.search(words)) and WHOSE.search(words))
        if kind is None and not edge:
            if label and not left(re.sub(r"^[A-Za-z]$", "", words)) and i - label.at <= CARRY and (label.kind or STARTS.search(label.text) or ENDS.search(label.text)):
                words, kind, line = f"{label.text} {words}".strip(), label.kind, f"{label.text}: {t}"
                edge = bool((STARTS.search(words) or ENDS.search(words)) and WHOSE.search(words))
                if kind == "inset":
                    label.at = i  # a list of INSET days, however long
                else:
                    label = None
            else:
                continue
        if kind is None and not edge:
            continue
        here = said if said is not None else year
        own = re.search(rf"\b({SEASON})(?:\s+term)?\s+(20\d\d)(?!\d)", words, re.IGNORECASE)
        if said is None and own:
            here = int(own[2]) if re.search("autumn|michaelmas", own[1], re.IGNORECASE) else int(own[2]) - 1
        if not british and any(w.day <= 12 and w.day != w.month and re.match(r"\D*\d{1,2}[/.-]\d{1,2}[/.-]", t[w.start : w.end]) for w in ws):
            unsure(line, "day and month could be either way round")
            continue
        try:
            ds = settle(ws, here, "no year on the page" if len(named) <= 1 else "the page names more than one school year, and not which this is")
        except Doubt as exc:
            if kind != "exam" or len(t) <= 200:
                unsure(line, str(exc))
            continue
        spans: list[tuple[date, date]] = []  # ranges, and single days as a range of one
        broken = False
        for k, d in enumerate(ds):
            tied = ws[k].tied
            ranged = k > 0 and (RANGE.search(tied) is not None and len(tied) <= 30 or (tied == GAP.strip() and two_columns))
            if ranged and spans and spans[-1][0] == spans[-1][1]:
                spans[-1] = (spans[-1][0], d)
                broken |= d < spans[-1][0]
            else:
                spans.append((d, d))
        if broken:
            unsure(line, "it ends before it starts")
            continue
        listed = all(AND.match(w.tied) or RANGE.search(w.tied) for w in ws[1:])
        a, b = spans[0]
        n = (b - a).days + 1

        if kind == "inset":
            if sum((q - p).days + 1 for p, q in spans) > 12:
                unsure(line, "too many days for an INSET day", a)
                continue
            for p, q in spans:
                for j in range((q - p).days + 1):
                    d = p + timedelta(days=j)
                    if d.weekday() < 5:
                        f.inset.append({"date": d.isoformat(), "note": "INSET day", "page": url, "line": quote(line)})
        elif kind == "exam":
            if len(t) > 200:
                continue
            if len(spans) > 1 and not listed:
                unsure(line, "more than one date, and not which is which")
                continue
            for p, q in spans:
                f.notes.append({"date": p.isoformat(), **({"to": q.isoformat()} if q > p else {}), "note": caps(words.replace(GAP, " "))[:120], "page": url, "line": quote(line)})
        elif kind in ("bank", "half", "holiday"):
            rx = {"bank": BANK, "half": HALF, "holiday": HOLIDAY}[kind]
            what = rx.search(words)
            if what is None:
                continue
            nm = what.group(0)
            if len(spans) > 1 and not (kind == "bank" and listed):
                unsure(line, "more than one date, and not which is which", a)
            elif kind != "bank" and a == b:
                unsure(line, "one date, where a start and an end are needed", a)
            elif n > (19 if kind == "half" else 70):
                unsure(line, "too long for a half term" if kind == "half" else "too long for a holiday", a)
            else:
                plain = nm.lower() in ("half term", "half-term", "holiday", "holidays", "break", "mid-term", "midterm", "half term break", "half term holiday")
                each = [m.group(0) for m in BANK.finditer(words)] if kind == "bank" else []
                names = each if len(each) == len(spans) else [nm if len(set(each)) <= 1 else "bank holiday"] * len(spans)  # "Good Friday and Easter Monday: 26 and 29 March"
                for (p, q), nm in zip(spans, names, strict=True):
                    f.breaks.append({"name": titled(nm, p) if plain else caps(nm), "from": p.isoformat(), "to": q.isoformat(), "page": url, "line": quote(line)})
        elif NOT_ALL.search(re.sub(r"\([^)]*\)", " ", words)) or len(left(words)) > 3:
            continue  # "New staff start", "Autumn term concert"
        elif a != b and len(spans) == 1:
            tm = TERM.search(words) or BARE_SEASON.search(words)
            nm = caps(tm.group(0)) if tm else section
            if len(left(words)) > 1:
                continue
            if n < 14 or n > 160:
                if kind == "term":
                    unsure(line, "not as long as a term" if n < 14 else "too long for a term", a)
            elif nm and season_fits(nm, a):
                section = nm
                f.terms.append({"name": nm if re.search("term", nm, re.IGNORECASE) else f"{nm} term", "from": a.isoformat(), "to": b.isoformat(), "page": url, "line": quote(line)})
            else:
                unsure(line, "it does not say which term", a)
        elif len(spans) > 1:
            if kind == "term" and not left(words):
                unsure(line, "more than one date, and not which is which", a)
        elif YEAR_GROUPS.search(words) and not re.search(r"\ball\b|\bwhole\b", words, re.IGNORECASE):
            continue  # some year groups only
        elif bool(STARTS.search(words)) == bool(ENDS.search(words)):
            if kind == "term" and not left(words):
                unsure(line, "one date, where a start and an end are needed", a)
        else:
            start = bool(STARTS.search(words))
            tm = TERM.search(words) or BARE_SEASON.search(words)
            nm = caps(tm.group(0)) if tm else section if section and season_fits(section, a) else (season_of(a, start) or "")
            if not nm:
                continue  # back after half term, and the like
            if not re.search("term", nm, re.IGNORECASE):
                nm += " term"
            edges.setdefault((of_year(a), nm.lower()), {"start": [], "end": []})["start" if start else "end"].append((a, line))

    for (_, nm), e in edges.items():
        if e["start"] and e["end"]:  # the first start and the last end: half terms in between do not matter
            (a, la), (b, lb) = min(e["start"]), max(e["end"])
            if 14 <= (b - a).days <= 160:
                f.terms.append({"name": caps(nm), "from": a.isoformat(), "to": b.isoformat(), "page": url, "line": quote(la, lb)})
                continue
        for side, other in (("start", "end"), ("end", "start")):
            for d, ln in e[side][:1]:
                unsure(ln, f"the {side} of a term, but its {other} was not found", d)
    return f


def _key(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower().replace("holidays", "holiday"))


def gather(parts: list[Found], today: date) -> dict[str, Any]:
    """Every page's dates together: the same thing said twice given once, two pages that disagree given as unsure, and
    school years that are over left out."""
    out: dict[str, Any] = {"terms": [], "breaks": [], "inset": [], "notes": [], "unsure": []}
    now = of_year(today)
    doubts = [u for p in parts for u in p.unsure]
    for kind in ("terms", "breaks"):
        rows = [r for p in parts for r in getattr(p, kind) if of_year(date.fromisoformat(r["to"])) >= now or date.fromisoformat(r["to"]) >= today]
        kept: list[dict[str, Any]] = []
        argued: list[dict[str, Any]] = []
        for r in rows:
            same = [k for k in kept if k["from"] == r["from"] and k["to"] == r["to"]]
            if same:
                continue
            clash = [k for k in kept if _key(k["name"]) == _key(r["name"]) and k["from"] <= r["to"] and r["from"] <= k["to"]]
            if clash or any(_key(k["name"]) == _key(r["name"]) and k["from"] <= r["to"] and r["from"] <= k["to"] for k in argued):
                kept = [k for k in kept if k not in clash]
                argued += [*clash, r]
            else:
                kept.append(r)
        out[kind] = sorted(kept, key=lambda r: (r["from"], r["to"]))[:MAX_ITEMS]
        doubts += [{"line": r["line"], "page": r["page"], "why": f"the school gives two sets of dates for {r['name']}"} for r in argued]
    for kind in ("inset", "notes"):
        seen = set()
        for r in sorted((r for p in parts for r in getattr(p, kind)), key=lambda r: r["date"]):
            once = (r["date"], r.get("to"), "" if kind == "inset" else _key(r["note"]))
            if once not in seen and of_year(date.fromisoformat(r["date"])) >= now:
                seen.add(once)
                out[kind].append(r)
        out[kind] = out[kind][:MAX_ITEMS]
    known = [(date.fromisoformat(r["from"]), date.fromisoformat(r["to"])) for k in ("terms", "breaks") for r in out[k]]
    lines = set()
    for u in doubts:
        d = u.pop("_d", None)
        if d and (of_year(d) < now or any(abs((d - a).days) <= 3 or abs((d - b).days) <= 3 for a, b in known)):
            continue  # over, or said properly elsewhere
        if u["line"] not in lines:
            lines.add(u["line"])
            out["unsure"].append(u)
    out["unsure"] = out["unsure"][:MAX_UNSURE]
    years = {of_year(date.fromisoformat(r["from"])) for r in out["terms"]}
    out["years"] = [f"{y}-{(y + 1) % 100:02d}" for y in sorted(years)]
    for k, when in (("terms", "from"), ("breaks", "from"), ("inset", "date"), ("notes", "date")):
        for r in out[k]:
            y = of_year(date.fromisoformat(r[when]))
            r["year"] = f"{y}-{(y + 1) % 100:02d}"
    return out


def plain(got: dict[str, Any]) -> dict[str, Any]:
    """The same in World Assistant's own school calendar shape (app/people/schools.py), ready to be saved."""
    from app.people.schools import check_calendar

    return check_calendar({"terms": got["terms"], "breaks": got["breaks"], "inset": [x["date"] for x in got["inset"]], "notes": got["notes"]})


# --- a school's site -----------------------------------------------------------------------------------------------
DATES = re.compile(r"term\s*(?:and holiday\s*)?dates|holiday\s*dates|school\s*(?:year|holidays)|inset", re.IGNORECASE)
CALENDAR = re.compile(r"calendar|\bdates\b|diary|term times", re.IGNORECASE)
TIMETABLE = re.compile(r"(?:mock|exam|gcse|a[\s-]?level|btec|winter|summer)\w*\b.*(?:timetable|schedule|series)|timetables?\b.*(?:mock|exam|gcse)|\bmocks?\b", re.IGNORECASE)
RESULTS = re.compile(r"results|past papers|policy|policies|appeal|handbook|\bjcq\b|revision", re.IGNORECASE)


def _years(about: str) -> list[int]:
    return [int(y) for y in re.findall(r"(?<!\d)20\d\d(?!\d)", about)] + [2000 + int(b) for _, b in re.findall(r"(?<!\d)(?:20)?(\d\d)[\s-](\d\d)(?!\d)", about) if 15 <= int(b) <= 60]


def is_timetable(ln: Link, today: date) -> bool:
    """A link to an exam or mock timetable, not one from a year that is over."""
    if not TIMETABLE.search(ln.about) or RESULTS.search(ln.words):
        return False
    ys = _years(ln.about)
    return not ys or max(ys) > of_year(today) or (max(ys) == of_year(today) and re.search(r"summer", ln.about, re.IGNORECASE) is None)


def _rank(today: date) -> Any:
    def rank(ln: Link) -> int | None:
        about = ln.about
        if not ln.near and ln.kind == "page":
            return 1 if re.match(r"https://sites\.google\.com/.*exam", ln.url, re.IGNORECASE) else None
        if re.search(r"/(?:event|item|news|article)s?/", ln.url, re.IGNORECASE):
            return 3 if re.search(r"inset|insed", about, re.IGNORECASE) else None
        if ln.kind != "page":
            if is_timetable(ln, today) or RESULTS.search(about) or not (DATES.search(about) or CALENDAR.search(about)):
                return None
            ys = _years(about)
            return None if ys and max(ys) < of_year(today) else 0
        if DATES.search(about):
            return 0
        if re.search(r"exams?\b|examinations?\b|\bmocks?\b", about, re.IGNORECASE) and not RESULTS.search(about):
            return 1
        if CALENDAR.search(about):
            return 2
        return 4 if re.search(r"timetable|\bparents?\b|school day|about us$", ln.words, re.IGNORECASE) else None

    return rank


async def look(site: Site, home: str, today: date, *, british: bool = True) -> dict[str, Any]:
    """Everything found on a school's site: terms, breaks, inset, notes, unsure, years, pages, documents."""
    got, unread, late = await site.walk(home, _rank(today))
    out = gather([read(g.page, g.url, name=f"{g.words} {g.url.rsplit('/', 1)[-1]}", british=british) for g in got], today)
    papers: dict[str, dict[str, Any]] = {}
    for g in got:
        for ln in g.links:
            if is_timetable(ln, today) and ln.url not in papers:
                papers[ln.url] = {"label": ln.words or "Exam timetable", "url": ln.url, "kind": "exam timetable"}
    for ln in unread:
        if ln.kind != "page" and DATES.search(ln.about):
            papers.setdefault(ln.url, {"label": ln.words or "Term dates", "url": ln.url, "kind": "term dates"})
    said = {x["page"] for k in ("terms", "breaks", "inset", "notes") for x in out[k]}
    for g in got:
        if g.kind != "page" and g.url not in said:  # a calendar drawn as a grid: a person can read it, this cannot
            papers.setdefault(g.url, {"label": g.words or "Term dates", "url": g.url, "kind": "term dates"})
    return {**out, "pages": [g.url for g in got], "documents": list(papers.values())[:20], "partial": late}
