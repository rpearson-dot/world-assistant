"""Links in an email, read only when that is safe.

Opening a link can do something: confirm a place on a trip, unsubscribe, tell the sender the email was opened, start a
payment. So each link is sorted before anything is fetched:

  * open yourself: anything that looks like an action (unsubscribe, confirm, RSVP, pay, sign in, a one-time token) and
    portals that need a sign-in (ParentPay, Arbor, Online Scout Manager, Google and Microsoft Forms). These go on the
    proposal as a button for a person to tap; World Assistant never opens them.
  * read: pages and PDFs on a site you trust: the original sender's own domain, or one added to the list on the Inbox page.
    Read as text, with no scripts run, from public addresses only, obeying robots.txt, a few per email.
  * listed: everything else, shown with the email, not opened ("Always read links from this site" adds it to the list).

Tracking links that carry the real address inside them (Outlook Safe Links, Google's redirect, ?url=) are decoded here,
without opening them; other tracking links are not followed.
"""

from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from typing import Any
from urllib.parse import parse_qs, unquote, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from app.version import VERSION

UA = f"WorldAssistant/{VERSION} (self-hosted home assistant; https://github.com/rpearson-dot/world-assistant)"
MAX_LINKS = 40
MAX_FETCH = 5
MAX_BYTES = 2_000_000
MAX_HOPS = 4
URL = re.compile(r"https?://[^\s<>\"'\])]+", re.IGNORECASE)
ACTION = re.compile(
    r"unsubscribe|opt-?out|optout|preferences|confirm|rsvp|accept|decline|respond|attend|register|sign-?up|"
    r"pay(ment)?s?\b|checkout|basket|login|log-?in|sign-?in|signin|auth|oauth|sso|verify|password|reset|token=|"
    r"/track|/click|/open|/wf/click|/ls/click|/ss/c/|mailtrack|pixel",
    re.IGNORECASE,
)
SIGN_IN = (
    "parentpay.com", "arbor-education.com", "arbor.sc", "onlinescoutmanager.co.uk", "parentmail.co.uk", "weduc.co.uk", "weduc.com",
    "bromcom.com", "schoolcomms.com", "schoolgateway.com", "scopay.com", "schoolmoney.co.uk", "classdojo.com", "edulinkone.com",
    "satchelone.com", "tapestryjournal.com", "seesaw.me", "forms.gle", "forms.office.com", "forms.microsoft.com",
    "accounts.google.com", "login.microsoftonline.com", "spond.com", "teamsnap.com", "drive.google.com", "docs.google.com",
    "onedrive.live.com", "sharepoint.com", "dropbox.com", "wetransfer.com",
)  # fmt: skip
SHORTENERS = ("bit.ly", "bitly.com", "tinyurl.com", "ow.ly", "t.co", "buff.ly", "rebrand.ly", "is.gd", "cutt.ly", "shorturl.at",
              "tiny.cc", "lnkd.in", "goo.gl", "rb.gy", "t.ly", "s.id", "v.gd", "shorturl.com", "short.io", "bl.ink")  # fmt: skip
TRACKERS = ("safelinks.protection.outlook.com", "www.google.com", "google.com", "l.facebook.com", "urldefense.com")


def found(text: str, html_links: list[str]) -> list[str]:
    """Each link once, in order: the HTML's links first (their text often hides the address), then any in the text."""
    seen: dict[str, None] = {}
    for u in [*html_links, *URL.findall(text or "")]:
        u = u.rstrip(".,;:!?")
        if len(u) <= 2000 and u not in seen:
            seen[u] = None
    return list(seen)[:MAX_LINKS]


def decode(url: str) -> str:
    """The real address inside a tracking link that carries one (Outlook Safe Links, Google's redirect); the link
    itself otherwise. Nothing is opened."""
    for _ in range(3):
        u = urlparse(url)
        host = (u.hostname or "").lower()
        if not any(host == t or host.endswith("." + t) for t in TRACKERS):
            return url
        if host in ("google.com", "www.google.com") and u.path != "/url":
            return url
        q = parse_qs(u.query)
        inner = next((unquote(q[k][0]) for k in ("url", "q", "u") if k in q and unquote(q[k][0]).startswith(("http://", "https://"))), None)
        if not inner:
            return url
        url = inner
    return url


def _host(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def _under(host: str, domain: str) -> bool:
    domain = domain.lower().lstrip(".")
    return bool(domain) and (host == domain or host.endswith("." + domain))


def org(domain: str) -> str:
    """A domain without its first label when that leaves a registrable one (mail.school.sch.uk -> school.sch.uk)."""
    parts = domain.lower().split(".")
    short = {"co", "org", "sch", "ac", "gov", "nhs", "ltd", "plc", "me", "net"}
    keep = 3 if len(parts) >= 3 and parts[-2] in short and len(parts[-1]) == 2 else 2
    return ".".join(parts[-keep:])


def sort(url: str, sender: str, allowed: list[str]) -> dict[str, Any]:
    """{url, real, host, how, why} for one link. how: open-yourself, read or listed."""
    real = decode(url)
    host = _host(real)
    u = urlparse(real)
    out = {"url": url, "real": real, "host": host}
    if u.scheme not in ("http", "https") or not host:
        return {**out, "how": "listed", "why": "not a web address"}
    if any(_under(host, d) for d in SIGN_IN):
        return {**out, "how": "open-yourself", "why": "needs a sign-in"}
    if any(_under(host, d) for d in SHORTENERS):
        return {**out, "how": "open-yourself", "short": True,
                "why": "a shortened link: where it goes can't be seen without opening it, so World Assistant doesn't"}
    if ACTION.search(u.path + "?" + u.query) or (real == url and _looks_tracked(u.path)):
        return {**out, "how": "open-yourself", "why": "opening it may do something (reply, pay, unsubscribe or tracking)"}
    sender_dom = sender.rsplit("@", 1)[-1].lower() if "@" in sender else ""
    if sender_dom and _under(host, org(sender_dom)):
        return {**out, "how": "read", "why": "the sender's own website"}
    if any(_under(host, d) for d in allowed):
        return {**out, "how": "read", "why": "a site on your list"}
    return {**out, "how": "listed", "why": "a site not on your list"}


def _looks_tracked(path: str) -> bool:
    """Long opaque paths (base64-like tokens) are how mailing services track clicks."""
    return any(len(seg) > 60 and re.fullmatch(r"[A-Za-z0-9_\-=.]+", seg) for seg in path.split("/"))


class FetchError(Exception):
    pass


async def _resolve(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return sorted({str(i[4][0]) for i in infos})


class Reader:
    """Reads trusted pages and PDFs politely: public addresses only (each redirect checked), robots.txt obeyed, no
    cookies, a plain GET, at most MAX_BYTES."""

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None, resolve: Any = _resolve) -> None:
        self._resolve = resolve
        self._robots: dict[str, RobotFileParser | None] = {}
        self._c = httpx.AsyncClient(timeout=20.0, transport=transport, follow_redirects=False,
                                    headers={"User-Agent": UA, "Accept": "text/html,application/pdf;q=0.9,*/*;q=0.1"})  # fmt: skip

    async def aclose(self) -> None:
        await self._c.aclose()

    async def _check(self, url: str) -> None:
        u = urlparse(url)
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or u.port not in (None, 80, 443):
            raise FetchError("not a plain web address")
        try:
            addrs = [u.hostname] if ipaddress.ip_address(u.hostname) else []
        except ValueError:
            try:
                addrs = await self._resolve(u.hostname)
            except OSError as exc:
                raise FetchError("the address did not resolve") from exc
        if not addrs or not all(ipaddress.ip_address(a).is_global for a in addrs):
            raise FetchError("not a public address")

    async def _allowed(self, url: str) -> bool:
        u = urlparse(url)
        base = f"{u.scheme}://{u.netloc}"
        if base not in self._robots:
            rp: RobotFileParser | None = RobotFileParser()
            try:
                await self._check(base + "/robots.txt")
                r = await self._c.get(base + "/robots.txt")
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])  # type: ignore[union-attr]
            except (httpx.HTTPError, FetchError):
                rp = None
            self._robots[base] = rp
        rp = self._robots[base]
        return rp is None or rp.can_fetch("WorldAssistant", url)

    async def get(self, url: str) -> tuple[str, bytes, str]:
        """(content type, body, final address)."""
        if not await self._allowed(url):
            raise FetchError("the site's robots.txt asks not to")
        for _ in range(MAX_HOPS + 1):
            await self._check(url)
            try:
                async with self._c.stream("GET", url) as r:
                    if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                        url = urljoin(url, r.headers["location"])
                        if ACTION.search(urlparse(url).path + "?" + urlparse(url).query):
                            raise FetchError("it redirects to something that looks like an action")
                        continue
                    if r.status_code != 200:
                        raise FetchError(f"HTTP {r.status_code}")
                    body = b""
                    async for chunk in r.aiter_bytes():
                        body += chunk
                        if len(body) > MAX_BYTES:
                            raise FetchError("too large")
                    return r.headers.get("content-type", "").lower(), body, url
            except httpx.HTTPError as exc:
                raise FetchError(f"could not be read ({type(exc).__name__})") from exc
        raise FetchError("too many redirects")
