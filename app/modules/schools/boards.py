"""Which exam boards a school uses, read from its own website: no official source says (the Department for Education's
data names qualifications, not awarding bodies, and the boards do not publish their centres).

Schools usually say it on their curriculum, subject and exam pages ("GCSE Biology (AQA)", "We follow the Edexcel
specification"). So, when asked, the school's home page is read, then up to a dozen pages on the same site whose links
mention the curriculum, subjects, options, exams, GCSE, A level or the sixth form; in each, a board named within a line
of a subject is recorded as that subject's board. What is found is reported as found on the school's website, with
the page; a school that does not say is reported as such, never guessed.

Boards change for a new school year, if at all, so an answer is kept until the next 1 July, 1 August, 1 September or
1 October: monthly from July to October, then until the next July. In those months schools_sync reads again, a few a
day, the schools already asked about.

Many schools put this in a PDF or a shared Google Sheet of subjects, boards and codes, so those are read too, and the codes
given: they also say whether it is the GCSE or the A level. How a site is read, and the care taken: site.py.
"""

from __future__ import annotations

import html as H
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlparse

from app.modules.schools.pages import GAP, Page, squash
from app.modules.schools.site import BoardError, Link, Site

__all__ = ["BoardError", "Reader"]
REFRESH_MONTHS = (7, 8, 9, 10)  # schools change a subject's board for the new school year: looked at again on the 1st of July to October
REFRESH_PER_DAY = 20  # schools already looked at, read again by schools_sync in those months, this many a day

BOARDS = [  # (pattern, name as shown)
    (r"\bpearson\s+btec\b|\bbtec\b", "Pearson (BTEC)"),
    (r"\b(?:pearson\s+)?edexcel\b", "Pearson Edexcel"),
    (r"\baqa\b", "AQA"),
    (r"\bocr\b", "OCR"),
    (r"\beduqas\b", "WJEC Eduqas"),
    (r"\bwjec\b", "WJEC"),
    (r"\bccea\b", "CCEA"),
    (r"\bsqa\b", "SQA"),
    (r"\bcambridge\s+(?:international|igcse|pre-u)\b|\bcaie\b", "Cambridge International"),
    (r"\binternational\s+baccalaureate\b|\bib\s+diploma\b", "International Baccalaureate"),
]  # fmt: skip
SUBJECTS = [
    "English Language and Literature", "English Lang and Lit", "English Language", "English Literature", "English", "Further Mathematics", "Further Maths", "Core Mathematics", "Core Maths", "Mathematics", "Maths", "Statistics",
    "Combined Science", "Biology", "Chemistry", "Physics", "Computer Science", "Computing", "Geography", "History",
    "Religious Studies", "Religious Education", "French", "Spanish", "German", "Latin", "Italian", "Mandarin", "Chinese",
    "Arabic", "Urdu", "Polish", "Welsh", "Irish", "Gaelic", "Fine Art", "Photography", "Textiles", "Art and Design", "Art, Craft and Design",
    "Graphic", "Design and Technology", "Food Preparation", "Drama", "Music", "Dance", "Physical Education", "Sport",
    "Business", "Economics", "Psychology", "Sociology", "Politics", "Government and Politics", "Law", "Media Studies", "Media",
    "Film Studies", "Classical Civilisation", "Philosophy", "Citizenship", "Engineering", "Health and Social Care",
    "Child Development", "Electronics", "Astronomy", "Geology", "Environmental Science", "Accounting", "Criminology",
    "Extended Project", "Medical Science",
]  # fmt: skip
LEVELS = [(r"\bgcses?\b|\bigcse\b", "GCSE"), (r"\ba[\s-]?levels?\b|\bas[\s-]level\b|\bgce\b", "A level"),
          (r"\bbtec\b|\baaq\b|\bapplied\s+diploma\b|\bcambridge\s+national|\bcambridge\s+technical|\bt[\s-]?level", "Vocational"),
          (r"\bnational\s+5\b|\bhighers?\b|\badvanced\s+higher\b", "SQA"),
          (r"\blevel\s+2\b", "Level 2"), (r"\blevel\s+3\b", "Level 3")]  # fmt: skip
LINK_WORDS = re.compile(r"curriculum|subject|option|exam|gcse|a[\s_-]?level|sixth|post[\s_-]?16|key[\s_-]?stage|ks4|ks5|specification|qualification|department|faculty|courses?", re.IGNORECASE)  # fmt: skip
SAYS = re.compile(r"exam(?:ination|ining)?\s*boards?|\bboards?\b|subject\s*codes?|specifications?", re.IGNORECASE)  # a link that is about just this
DOCS = re.compile(r"curriculum|subject|options|course|gcse|a[\s_-]?level|sixth", re.IGNORECASE)
NOT_LISTS = re.compile(r"time\s*table|past\s*papers?|handbook|polic(?:y|ies)|\bjcq\b|results|newsletter", re.IGNORECASE)
LIST = 8  # a document naming this many subjects with their boards is the school's list of them
_EXAM_SITE = re.compile(r"^https://sites\.google\.com/.*exam", re.IGNORECASE)
# The boards' own codes say which qualification it is: AQA 8300 is a GCSE and 7357 an A level, Edexcel 1MA1 and 9MA0, OCR J560
# and H240, Eduqas C660QS and A660PA.
CODE = re.compile(r"(?<![\d/])\b(?:[78]\d{3}|[1489][A-Z]{2}[01]|[JH]\d{3}|C\d{3}QS|A\d{3}PA)(?=[A-Z]{0,2}\b(?!/\d))")
BLOCK = re.compile(r"<(?:/?(?:p|li|tr|td|th|h[1-6]|div|section|article|br|dt|dd|option)\b)[^>]*>", re.IGNORECASE)


def checkpoint(now: datetime) -> datetime:
    """The most recent 1 July, 1 August, 1 September or 1 October: an answer from before it is read again."""
    points = [datetime(y, m, 1, tzinfo=UTC) for y in (now.year, now.year - 1) for m in REFRESH_MONTHS]
    return max(p for p in points if p <= now)


def fresh(fetched: datetime | None, now: datetime) -> bool:
    return fetched is not None and fetched >= checkpoint(now)


def text_lines(page: str) -> list[str]:
    """A page's visible text, one line per paragraph, list item, heading or table cell."""
    page = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>", " ", page)
    page = BLOCK.sub("\n", page)
    page = re.sub(r"<[^>]+>", " ", page)
    return [x for x in (" ".join(H.unescape(line).split()) for line in page.split("\n")) if 3 <= len(x) <= 600]


def level_of(line: str) -> str | None:
    return next((name for rx, name in LEVELS if re.search(rx, line, re.IGNORECASE)), None)


def code_level(code: str) -> str | None:
    if code[0] in "14JC" or (code[0] == "8" and code[1].isdigit()):
        return "GCSE"
    return "A level"  # 7, H and A, and Edexcel's 8 (AS) and 9


def _boards(line: str) -> list[str]:
    got = [name for rx, name in BOARDS if re.search(rx, line, re.IGNORECASE)]
    return [b for b in got if not (b == "Pearson Edexcel" and "Pearson (BTEC)" in got and "edexcel" not in line.lower())]


_SUBJECTS = [(s, re.compile(r"\b" + re.escape(s) + r"\b", re.IGNORECASE)) for s in SUBJECTS]


def _subject(line: str) -> str | None:
    t = re.sub(r"\s*&\s*", " and ", line)
    return next((s for s, rx in _SUBJECTS if rx.search(t)), None)


def board_lines(page: Page, pdf: bool) -> list[str]:
    """A page's lines for find(). In a PDF, a row of several columns is matched to its headings ("Subject, GCSE, A level"),
    and a row holding two subjects side by side is two lines."""
    out: list[str] = []
    head: list[str] = []
    for x in page.lines:
        cells = [squash(c) for c in x.text.split(GAP.strip())]
        if not pdf or len(cells) < 2:
            out.append(x.text)
            continue
        if not _boards(x.text) and sum(1 for c in cells if level_of(c)) >= 2:
            head = cells
            continue
        if head and len(cells) == len(head) and _subject(cells[0]):
            out.extend(f"{cells[0]}, {h}: {c}" for h, c in zip(head[1:], cells[1:], strict=True))
            continue
        part: list[str] = []
        for c in cells:
            if part and _subject(c) and _boards(GAP.join(part)):
                out.append(GAP.join(part))
                part = []
            part.append(c)
        out.append(GAP.join(part))
    return out


def find(lines: list[str], url: str, *, under: bool = False, level: str | None = None) -> list[dict[str, Any]]:
    """(subject, board, level, codes) wherever a board and a subject are named in the same line, or a subject heading is
    followed within two lines by a board. `under`: in a document, a heading such as "GCSE" holds for the rows below it."""
    out: list[dict[str, Any]] = []
    last: tuple[str, int] | None = None
    for i, line in enumerate(lines):
        subj, boards, own = _subject(line), _boards(line), level_of(line)
        if under and own and not boards and not subj and len(line) <= 80:
            level = own
        if subj and len(line) <= 160 and not boards:
            last = (subj, i)
        target = subj or (last[0] if last and i - last[1] <= 2 else None)
        if not boards or not target:
            continue
        codes = list(dict.fromkeys(m.group(0) for m in CODE.finditer(line))) if len(boards) == 1 else []
        lv = own or next((code_level(c) for c in codes if code_level(c)), None) or (level if under else None)
        for b in dict.fromkeys(boards):
            out.append({"subject": {"Maths": "Mathematics", "Further Maths": "Further Mathematics", "Media": "Media Studies", "Core Maths": "Core Mathematics", "English Lang and Lit": "English Language and Literature", "Art, Craft and Design": "Art and Design"}.get(target, target), "board": b, "level": lv, "codes": codes, "page": url})
    return out


def summarise(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One entry per subject and level: its board(s), their codes for it, and where it was said."""
    by: dict[tuple[str, str | None], dict[str, Any]] = {}
    for f in found:
        k = (f["subject"], f["level"])
        e = by.setdefault(k, {"subject": f["subject"], "level": f["level"], "boards": [], "codes": [], "page": f["page"]})
        if f["board"] not in e["boards"]:
            e["boards"].append(f["board"])
        e["codes"] += [c for c in f.get("codes") or [] if c not in e["codes"]]
    return sorted(by.values(), key=lambda e: (e["level"] or "~", e["subject"]))


def _rank(ln: Link) -> int | None:
    """Which links may say the boards, and which first."""
    about = ln.about
    old = [int(y) for y in re.findall(r"(?<!\d)20\d\d(?!\d)", about)]
    late = 3 if old and max(old) < datetime.now(UTC).year - 1 else 0  # a file from years ago: only if there is room
    if ln.kind != "page":
        if NOT_LISTS.search(about):
            return None
        return 0 + late if SAYS.search(about) else 2 + late if DOCS.search(about) or ln.kind == "sheet" else None
    if not ln.near:  # the exams pages some schools keep on Google Sites, and a sixth form's own site
        if _EXAM_SITE.search(ln.url):
            return 1
        return 2 if re.search(r"sixth|6th", ln.url, re.IGNORECASE) and re.search(r"curriculum|course|subject", about, re.IGNORECASE) else None
    if SAYS.search(about) or re.search(r"exams?\b(?!\W*results)", about, re.IGNORECASE):
        return 1
    return 2 if LINK_WORDS.search(ln.words) or LINK_WORDS.search(urlparse(ln.url).path) else None


class Reader(Site):
    async def read(self, home: str, *, obey: bool = False) -> dict[str, Any]:
        """Boards by subject from the school's site: {summary, pages}."""
        got, _, late = await self.walk(home, _rank, obey=obey)
        each = [(g, find(board_lines(g.page, g.kind == "pdf"), g.url, under=g.kind != "page", level=level_of(g.words))) for g in got]
        # The exams office's own list says it all. Beside it, a passing mention elsewhere (a past year's page, a past paper,
        # an entry requirement) would only add boards the school does not use.
        lists = [(g, f) for g, f in each if g.kind != "page" and len({(x["subject"], x["level"]) for x in f}) >= LIST]
        named = [(g, f) for g, f in lists if SAYS.search(f"{g.words} {g.url}")]
        found = [x for _, f in named or lists or each for x in f]
        return {"summary": summarise(found), "pages": [g.url for g in got], **({"partial": True} if late else {})}
