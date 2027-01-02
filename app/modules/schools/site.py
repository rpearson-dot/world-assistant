"""Reading one school's website when a person asks about that school: its home page, then the few pages and documents linked
from it that are about what was asked.

Care taken: public addresses only (each redirect checked, and the address that was checked is the one connected to), a
page a second, at most 12 pages and 4 documents, 2 MB a page and 8 MB a document, and about 45 seconds in all. It says
who it is, and a page that is refused is left alone. robots.txt is a request to programs that gather pages by themselves:
a lookup someone has asked for, of one school, once in a while, is not held to it, as a browser is not; a job that reads
schools again by itself is (`obey`).

Documents may be on another host, as many schools' are (a file store, Google Sheets), if the school's own page links them.
PDFs are read by poppler in a limited process of its own, as the inbox's are; spreadsheets as app/xlsx.py does.
"""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, unquote, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from app.modules.schools.pages import Page, read_html, read_layout, read_rows
from app.version import VERSION

UA = f"WorldAssistant/{VERSION} (self-hosted home assistant; https://github.com/rpearson-dot/world-assistant)"
MAX_BYTES = 2_000_000  # some put half a megabyte of styling before their menu
MAX_DOC = 8_000_000
MAX_PAGES = 12
MAX_DOCS = 4
MAX_HOPS = 4
PAUSE_S = 1.0
DEADLINE_S = 45.0
SHEET = re.compile(r"^https://docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]{20,})")
NOT_PAGES = re.compile(r"\.(docx?|xlsx?|pptx?|zip|jpe?g|png|gif|svg|webp|mp4|mp3|ics|css|js)(\?|$)|^(mailto|tel|javascript|data):", re.IGNORECASE)
PDF = re.compile(r"\.pdf(\?|#|$)", re.IGNORECASE)
NO = (401, 403, 429)


class BoardError(Exception):
    """What went wrong, in words."""


@dataclass
class Link:
    url: str
    words: str  # its own words, or the file's name when it has none
    kind: str  # page, pdf or sheet
    near: bool  # on the school's own site

    @property
    def about(self) -> str:
        """What the link says it is: its words and its address."""
        return f"{self.words} {re.sub(r'[-_+./]', ' ', unquote(urlparse(self.url).path))}"


@dataclass
class Got:
    url: str
    page: Page
    links: list[Link]
    kind: str = "page"
    words: str = ""


Rank = Callable[[Link], int | None]  # how soon to read a link (0 first), or None to leave it


async def _resolve(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return sorted({str(i[4][0]) for i in infos})


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").removeprefix("www.")


def links(page: Page, base: str) -> list[Link]:
    out: dict[str, Link] = {}
    for href, words in page.links:
        try:
            u = urljoin(base, href.strip()).split("#")[0]
            p = urlparse(u)
            if p.hostname == "www.google.com" and p.path == "/url":  # how Google Sites writes its links
                u = next(iter(parse_qs(p.query).get("q") or parse_qs(p.query).get("url") or [""]))
                p = urlparse(u)
        except ValueError:
            continue
        if p.scheme not in ("http", "https") or not p.hostname or NOT_PAGES.search(href) or NOT_PAGES.search(p.path):
            continue
        sheet = SHEET.match(u)
        kind = "sheet" if sheet else "pdf" if PDF.search(u) else "page"
        words = words or (unquote(p.path.rsplit("/", 1)[-1]) if kind == "pdf" else "")
        if u not in out or len(words) > len(out[u].words):
            out[u] = Link(u, words[:160], kind, _host(u) == _host(base))
    return list(out.values())


class Site:
    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None, resolve: Any = _resolve, pause: float = PAUSE_S) -> None:
        self._resolve, self._pause = resolve, pause
        self._c = httpx.AsyncClient(timeout=15.0, transport=transport, follow_redirects=False,
                                    headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/pdf;q=0.9,*/*;q=0.5"})  # fmt: skip

    async def aclose(self) -> None:
        await self._c.aclose()

    async def _check(self, url: str) -> str:
        """The public address to connect to for this web address, or BoardError."""
        try:
            u = urlparse(url)
            port = u.port
        except ValueError as exc:
            raise BoardError("not a plain web address") from exc
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or port not in (None, 80, 443):
            raise BoardError("not a plain web address")
        try:
            addrs = [u.hostname] if ipaddress.ip_address(u.hostname) else []
        except ValueError:
            try:
                addrs = await self._resolve(u.hostname)
            except (OSError, UnicodeError) as exc:
                raise BoardError("the school's web address did not resolve") from exc
        if not addrs or not all(ipaddress.ip_address(a).is_global for a in addrs):
            raise BoardError("the school's web address is not a public address")
        return min(addrs, key=lambda a: ":" in a)  # IPv4 first: not every home has IPv6

    async def fetch(self, url: str, limit: int = MAX_BYTES, *, documents: bool = False) -> tuple[int, str, bytes, str, str]:
        """(status, content type, body, where it ended up, encoding). 415 for what is not a page (or document) to read."""
        for _ in range(MAX_HOPS + 1):
            ip = await self._check(url)
            u = httpx.URL(url)
            host = u.host
            try:
                # Connected to the address just checked, not looked up again, with the site's name for TLS and the server.
                async with self._c.stream("GET", u.copy_with(host=ip), headers={"Host": u.netloc.decode()}, extensions={"sni_hostname": host}) as r:
                    if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                        url = urljoin(url, r.headers["location"])
                        continue
                    ctype = r.headers.get("content-type", "").lower()
                    doc = documents and ("pdf" in ctype or "spreadsheetml" in ctype or ("octet-stream" in ctype and PDF.search(url) is not None))
                    if r.status_code == 200 and not doc and "html" not in ctype and "text/plain" not in ctype:
                        return 415, ctype, b"", url, "utf-8"
                    most = MAX_DOC if doc else limit
                    body = bytearray()
                    async for chunk in r.aiter_bytes():
                        body += chunk
                        if len(body) >= most:
                            if doc:
                                return 413, ctype, b"", url, "utf-8"  # half a document cannot be read
                            break
                    return r.status_code, ctype, bytes(body[:most]), url, r.encoding or "utf-8"
            except (httpx.HTTPError, httpx.InvalidURL) as exc:
                raise BoardError(f"the school's website could not be read ({type(exc).__name__})") from exc
        raise BoardError("too many redirects")

    async def get(self, url: str, limit: int = MAX_BYTES) -> tuple[int, str, str]:
        status, _, body, final, enc = await self.fetch(url, limit)
        try:
            return status, body.decode(enc, errors="replace"), final
        except LookupError:
            return status, body.decode("utf-8", errors="replace"), final

    async def _rules(self, home: str) -> RobotFileParser | None:
        base = urlparse(home)
        st, robots, _ = await self.get(f"{base.scheme}://{base.netloc}/robots.txt", 100_000)
        if 400 <= st < 500:
            return None
        if st != 200:
            raise BoardError("the school's robots.txt could not be read, so its site was not read")
        rules = RobotFileParser()
        rules.parse(robots.splitlines())
        return rules

    async def _open(self, ln: Link) -> Got | int:
        """One page or document read, or the status it was refused with."""
        m = SHEET.match(ln.url)
        url = f"https://docs.google.com/spreadsheets/d/{m[1]}/export?format=xlsx" if m else ln.url
        st, ctype, body, final, enc = await self.fetch(url, documents=True)
        if st != 200 or not body:
            return st
        if "pdf" in ctype or body[:5] == b"%PDF-":
            page = await asyncio.to_thread(_pdf, body)
            return Got(ln.url, page, [], "pdf", ln.words) if page.lines else 415
        if "spreadsheetml" in ctype:
            from app import xlsx

            try:
                return Got(ln.url, read_rows(await asyncio.to_thread(xlsx.sheets, body)), [], "sheet", ln.words)
            except (ValueError, KeyError, TypeError, AttributeError, SyntaxError, zipfile.BadZipFile):  # not what it says it is
                return 415
        if "html" not in ctype:
            return 415
        try:
            html = body.decode(enc, errors="replace")
        except LookupError:
            html = body.decode("utf-8", errors="replace")
        page = read_html(html)
        return Got(final, page, links(page, final), "page", ln.words)

    async def walk(self, home: str, rank: Rank, *, obey: bool = False, seconds: float = DEADLINE_S) -> tuple[list[Got], list[Link], bool]:
        """(what was read, the links wanted but not read, whether time ran out). Links are followed in the order `rank`
        gives; those on a page ranked 0 or 1 are followed too."""
        stop = time.monotonic() + seconds
        first = await self._open(Link(home, "", "page", True))
        if isinstance(first, int):
            raise BoardError(f"the school's website answered HTTP {first}" if first != 415 else "that address is not a web page")
        rules = await self._rules(first.url) if obey else None
        base = _host(first.url)

        def allowed(url: str) -> bool:
            return rules is None or _host(url) != base or rules.can_fetch(UA, url)

        if not allowed(first.url):
            raise BoardError("the school's robots.txt asks not to be read")
        got, unread, seen = [first], [], {first.url.rstrip("/"), home.rstrip("/")}
        queue: list[tuple[int, int, Link]] = []

        def add(found: list[Link], deep: int) -> None:
            for ln in found:
                r = rank(ln)
                if r is not None and ln.url.rstrip("/") not in seen and allowed(ln.url):
                    seen.add(ln.url.rstrip("/"))
                    queue.append((r + deep, len(seen), ln))
            queue.sort(key=lambda q: q[:2])

        add(first.links, 0)
        pages = docs = 0
        late = refused = False
        while queue:
            r, _, ln = queue.pop(0)
            is_doc = ln.kind != "page"
            if late or refused or (docs >= MAX_DOCS if is_doc else pages >= MAX_PAGES):
                unread.append(ln)
                continue
            docs, pages = docs + is_doc, pages + (not is_doc)
            await asyncio.sleep(self._pause)
            left = stop - time.monotonic()
            try:
                g = await asyncio.wait_for(self._open(ln), max(left, 0.1))
            except TimeoutError:
                late = True
                unread.append(ln)
                continue
            except BoardError:
                unread.append(ln)
                continue
            if isinstance(g, int):
                refused = g == 429  # asked to slow down: stop
                unread.append(ln)
                continue
            if g.url.rstrip("/") in {x.url.rstrip("/") for x in got}:
                continue
            got.append(g)
            if r <= 1:
                add(g.links, 1)
        return got, unread, late


def _pdf(data: bytes) -> Page:
    import subprocess  # nosec B404 - only its exception is used here
    import tempfile
    from pathlib import Path

    from app.modules.inbox.docs import _run

    with tempfile.TemporaryDirectory(prefix="wa-schools-") as tmp:
        (Path(tmp) / "in.pdf").write_bytes(data)
        try:
            out = _run(["pdftotext", "-layout", "-enc", "UTF-8", "-l", "12", "in.pdf", "-"], tmp)
        except (OSError, RuntimeError, subprocess.SubprocessError):
            return Page()
    return read_layout(out.decode("utf-8", errors="replace")[:400_000])
