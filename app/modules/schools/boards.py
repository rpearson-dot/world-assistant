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

Care taken: public addresses only (each redirect checked), the site's robots.txt obeyed, web pages only (no PDFs),
at most 300 KB a page, one page a second, at most 13 pages a school.
"""

from __future__ import annotations

import asyncio
import html as H
import ipaddress
import re
import socket
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from app.version import VERSION

UA = f"WorldAssistant/{VERSION} (self-hosted home assistant; https://github.com/rpearson-dot/world-assistant)"
MAX_BYTES = 300_000
MAX_PAGES = 12
MAX_HOPS = 4
PAUSE_S = 1.0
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
    "English Language", "English Literature", "English", "Further Mathematics", "Further Maths", "Mathematics", "Maths", "Statistics",
    "Combined Science", "Biology", "Chemistry", "Physics", "Computer Science", "Computing", "Geography", "History",
    "Religious Studies", "Religious Education", "French", "Spanish", "German", "Latin", "Italian", "Mandarin", "Chinese",
    "Arabic", "Urdu", "Polish", "Welsh", "Irish", "Gaelic", "Art and Design", "Fine Art", "Photography", "Textiles",
    "Graphic", "Design and Technology", "Food Preparation", "Drama", "Music", "Dance", "Physical Education", "Sport",
    "Business", "Economics", "Psychology", "Sociology", "Politics", "Government and Politics", "Law", "Media Studies",
    "Film Studies", "Classical Civilisation", "Philosophy", "Citizenship", "Engineering", "Health and Social Care",
    "Child Development", "Electronics", "Astronomy", "Geology", "Environmental Science", "Accounting", "Criminology",
    "Extended Project",
]  # fmt: skip
LEVELS = [(r"\bgcses?\b|\bigcse\b", "GCSE"), (r"\ba[\s-]?levels?\b|\bas[\s-]level\b|\bgce\b", "A level"),
          (r"\bbtec\b|\bcambridge\s+national|\bcambridge\s+technical|\bt[\s-]?level", "Vocational"),
          (r"\bnational\s+5\b|\bhighers?\b|\badvanced\s+higher\b", "SQA")]  # fmt: skip
LINK_WORDS = re.compile(r"curriculum|subject|option|exam|gcse|a[\s_-]?level|sixth|post[\s_-]?16|key[\s_-]?stage|ks4|ks5|specification|qualification|department|faculty|courses?", re.IGNORECASE)  # fmt: skip
SKIP = re.compile(r"\.(pdf|docx?|xlsx?|pptx?|zip|jpe?g|png|gif|mp4|mp3)(\?|$)|mailto:|tel:|javascript:|#", re.IGNORECASE)
BLOCK = re.compile(r"<(?:/?(?:p|li|tr|td|th|h[1-6]|div|section|article|br|dt|dd|option)\b)[^>]*>", re.IGNORECASE)


def checkpoint(now: datetime) -> datetime:
    """The most recent 1 July, 1 August, 1 September or 1 October: an answer from before it is read again."""
    points = [datetime(y, m, 1, tzinfo=UTC) for y in (now.year, now.year - 1) for m in REFRESH_MONTHS]
    return max(p for p in points if p <= now)


def fresh(fetched: datetime | None, now: datetime) -> bool:
    return fetched is not None and fetched >= checkpoint(now)


class BoardError(Exception):
    pass


def text_lines(page: str) -> list[str]:
    """A page's visible text, one line per paragraph, list item, heading or table cell."""
    page = re.sub(r"(?is)<(script|style|noscript|svg)\b.*?</\1>", " ", page)
    page = BLOCK.sub("\n", page)
    page = re.sub(r"<[^>]+>", " ", page)
    return [x for x in (" ".join(H.unescape(line).split()) for line in page.split("\n")) if 3 <= len(x) <= 600]


def find(lines: list[str], url: str) -> list[dict[str, Any]]:
    """(subject, board, level) wherever a board and a subject are named in the same line, or a subject heading is
    followed within two lines by a board."""
    out: list[dict[str, Any]] = []
    subj_re = [(s, re.compile(r"\b" + re.escape(s) + r"\b", re.IGNORECASE)) for s in SUBJECTS]
    last_subject: tuple[str, int] | None = None
    for i, line in enumerate(lines):
        subj = next((s for s, rx in subj_re if rx.search(line)), None)
        boards = [name for rx, name in BOARDS if re.search(rx, line, re.IGNORECASE)]
        level = next((name for rx, name in LEVELS if re.search(rx, line, re.IGNORECASE)), None)
        if subj and len(line) <= 160 and not boards:
            last_subject = (subj, i)
        if boards:
            target = subj or (last_subject[0] if last_subject and i - last_subject[1] <= 2 else None)
            if target:
                for b in dict.fromkeys(boards):
                    if b == "Pearson Edexcel" and "Pearson (BTEC)" in boards and "edexcel" not in line.lower():
                        continue
                    out.append({"subject": {"Maths": "Mathematics", "Further Maths": "Further Mathematics"}.get(target, target), "board": b, "level": level, "page": url})
    return out


def summarise(found: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One entry per subject and level: its board(s) and where it was said."""
    by: dict[tuple[str, str | None], dict[str, Any]] = {}
    for f in found:
        k = (f["subject"], f["level"])
        e = by.setdefault(k, {"subject": f["subject"], "level": f["level"], "boards": [], "page": f["page"]})
        if f["board"] not in e["boards"]:
            e["boards"].append(f["board"])
    return sorted(by.values(), key=lambda e: (e["level"] or "~", e["subject"]))


async def _resolve(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return sorted({str(i[4][0]) for i in infos})


class Reader:
    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None, resolve: Any = _resolve, pause: float = PAUSE_S) -> None:
        self._resolve, self._pause = resolve, pause
        self._c = httpx.AsyncClient(timeout=15.0, transport=transport, follow_redirects=False,
                                    headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml"})  # fmt: skip

    async def aclose(self) -> None:
        await self._c.aclose()

    async def _check(self, url: str) -> None:
        u = urlparse(url)
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or u.port not in (None, 80, 443):
            raise BoardError("not a plain web address")
        try:
            addrs = [u.hostname] if ipaddress.ip_address(u.hostname) else []
        except ValueError:
            try:
                addrs = await self._resolve(u.hostname)
            except OSError as exc:
                raise BoardError("the school's web address did not resolve") from exc
        if not addrs or not all(ipaddress.ip_address(a).is_global for a in addrs):
            raise BoardError("the school's web address is not a public address")

    async def get(self, url: str, limit: int = MAX_BYTES) -> tuple[int, str, str]:
        for _ in range(MAX_HOPS + 1):
            await self._check(url)
            try:
                async with self._c.stream("GET", url) as r:
                    if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                        url = urljoin(url, r.headers["location"])
                        continue
                    ctype = r.headers.get("content-type", "").lower()
                    if r.status_code == 200 and "html" not in ctype and "text/plain" not in ctype:
                        return 415, "", url
                    body = b""
                    async for chunk in r.aiter_bytes():
                        body += chunk
                        if len(body) >= limit:
                            break
                    return r.status_code, body[:limit].decode(r.encoding or "utf-8", errors="replace"), url
            except httpx.HTTPError as exc:
                raise BoardError(f"the school's website could not be read ({type(exc).__name__})") from exc
        raise BoardError("too many redirects")

    async def read(self, home: str) -> dict[str, Any]:
        """Boards by subject from the school's site: {found, pages, summary}."""
        status, page, final = await self.get(home)
        if status != 200:
            raise BoardError(f"the school's website answered HTTP {status}")
        base = urlparse(final)
        rules: RobotFileParser | None = RobotFileParser()
        st, robots, _ = await self.get(f"{base.scheme}://{base.netloc}/robots.txt", 100_000)
        if 400 <= st < 500:
            rules = None
        elif st == 200:
            rules.parse(robots.splitlines())  # type: ignore[union-attr]
        else:
            raise BoardError("the school's robots.txt could not be read, so its site was not read")
        allowed = (lambda u: rules is None or rules.can_fetch(UA, u) or rules.can_fetch("*", u))
        if not allowed(final):
            raise BoardError("the school's robots.txt asks not to be read")
        host = base.hostname or ""
        found = find(text_lines(page), final)
        todo: list[str] = []
        for m in re.finditer(r'<a\b[^>]*href="([^"]+)"[^>]*>(.*?)</a>', page, re.IGNORECASE | re.DOTALL):
            href, label = m.group(1), re.sub(r"<[^>]+>", " ", m.group(2))
            u = urljoin(final, H.unescape(href)).split("#")[0]
            if SKIP.search(href) or urlparse(u).hostname != host or u in todo or u == final:
                continue
            if LINK_WORDS.search(label) or LINK_WORDS.search(urlparse(u).path):
                todo.append(u)
        pages = [final]
        for u in todo[:MAX_PAGES]:
            if not allowed(u):
                continue
            await asyncio.sleep(self._pause)
            try:
                st, body, got = await self.get(u)
            except BoardError:
                continue
            if st == 200 and body:
                pages.append(got)
                found += find(text_lines(body), got)
        return {"summary": summarise(found), "pages": pages}
