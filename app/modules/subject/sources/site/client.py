"""Reading a company's own website, carefully. The address comes from Wikidata (the company's official website), never from a user.

Limits: only http and https on the usual ports; the name must resolve only to public addresses (a home server must never be
made to read its own network); each redirect is checked again; at most two pages (the home page and, if it links one, the
locations page); 1 MB a page; HTML only; the site's robots.txt is obeyed; the answer is kept for a week. What comes back is data
and is never followed as an instruction. The name is resolved and checked just before each request and again by the HTTP
client when it connects, so a site that changes its address in between could slip past: the risk is accepted for a public
address that Wikidata names, and nothing the page says is acted on."""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import logging
import socket
from collections.abc import Awaitable, Callable
from typing import Any, Self
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from app.modules.subject.sources.site import normalise as N

log = logging.getLogger(__name__)
UA = "world-assistant (self-hosted home assistant; reads a company's public pages; https://github.com/rpearson-dot/world-assistant)"
MAX_BYTES = 1_000_000
MAX_HOPS = 3
TTL_S = 7 * 86400


class SiteError(Exception):
    pass


async def _resolve(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return sorted({str(i[4][0]) for i in infos})


class Site:
    def __init__(self, *, redis: Any = None, limiter: Any = None, transport: httpx.AsyncBaseTransport | None = None,
                 resolve: Callable[[str], Awaitable[list[str]]] = _resolve) -> None:  # fmt: skip
        self._redis, self._lim, self._resolve = redis, limiter, resolve
        self._c = httpx.AsyncClient(timeout=10.0, transport=transport, follow_redirects=False,
                                    headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml"})  # fmt: skip

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._c.aclose()

    async def _check(self, url: str) -> str:
        """The url if it is a public web address; SiteError otherwise."""
        u = urlparse(url)
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
            raise SiteError("not a plain web address")
        if u.port not in (None, 80, 443):
            raise SiteError("an unusual port")
        host = u.hostname
        try:
            addrs = [host] if ipaddress.ip_address(host) else []
        except ValueError:
            try:
                addrs = await self._resolve(host)
            except OSError as exc:
                raise SiteError("the name did not resolve") from exc
        if not addrs or not all(ipaddress.ip_address(a).is_global for a in addrs):
            raise SiteError("not a public address")
        return url

    async def _get(self, url: str, limit: int = MAX_BYTES) -> tuple[int, str, str]:
        """(status, text, final url), following up to MAX_HOPS redirects and checking each one."""
        for _ in range(MAX_HOPS + 1):
            await self._check(url)
            if self._lim:
                await self._lim.acquire()
            try:
                async with self._c.stream("GET", url) as r:
                    if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                        url = urljoin(url, r.headers["location"])
                        continue
                    ctype = r.headers.get("content-type", "").lower()
                    if r.status_code == 200 and "html" not in ctype and "robots" not in url and "text/plain" not in ctype:
                        raise SiteError("not a web page")
                    body = b""
                    async for chunk in r.aiter_bytes():
                        body += chunk
                        if len(body) >= limit:
                            break
                    return r.status_code, body[:limit].decode(r.encoding or "utf-8", errors="replace"), url
            except httpx.HTTPError as exc:
                raise SiteError(f"could not be read ({type(exc).__name__})") from exc
        raise SiteError("too many redirects")

    async def _robots(self, url: str) -> RobotFileParser | None:
        """The site's rules, or None when there are none (a 4xx). A server error or an unreadable file means: do not read."""
        u = urlparse(url)
        rp = RobotFileParser()
        try:
            status, text, _ = await self._get(f"{u.scheme}://{u.netloc}/robots.txt", 100_000)
        except SiteError as exc:
            raise SiteError(f"robots.txt could not be read, so the site was not read ({exc})") from exc
        if 400 <= status < 500:
            return None
        if status != 200:
            raise SiteError("robots.txt could not be read, so the site was not read")
        rp.parse(text.splitlines())
        return rp

    async def _page(self, url: str, rules: RobotFileParser | None) -> tuple[dict[str, Any], str]:
        if rules is not None and not rules.can_fetch(UA, url) and not rules.can_fetch("*", url):
            raise SiteError("the site's robots.txt asks not to be read")
        status, html, final = await self._get(url)
        if status != 200:
            raise SiteError(f"answered HTTP {status}")
        return N.parse_page(html, final), final

    async def home(self, url: str) -> dict[str, Any]:
        """The home page as parse_page reads it (title, meta, scripts, structured data, links), with the final address.
        Same care as read(): public addresses only, robots.txt obeyed, one page. Kept for a week. Raises SiteError."""
        key = "wa:subject:home:" + hashlib.sha256(url.encode()).hexdigest()[:32]
        if self._redis is not None:
            try:
                raw = await self._redis.get(key)
                if raw:
                    return {**json.loads(raw), "cached": True}  # type: ignore[no-any-return]
            except Exception as exc:  # noqa: BLE001 - no cache is no problem
                log.info("subject: home page cache not read: %s", exc)
        rules = await self._robots(url)
        page, final = await self._page(url, rules)
        out = {**page, "url": final, "links": page["links"][:300]}
        if self._redis is not None:
            try:
                await self._redis.set(key, json.dumps(out), ex=TTL_S)
            except Exception as exc:  # noqa: BLE001 - no cache is no problem
                log.info("subject: home page cache not written: %s", exc)
        return out

    async def read(self, url: str) -> dict[str, Any]:
        """{url, pages, branches, locations_page, menus} for a company's website: what its own pages list. Raises SiteError."""
        key = "wa:subject:site:" + hashlib.sha256(url.encode()).hexdigest()[:32]
        if self._redis is not None:
            try:
                raw = await self._redis.get(key)
                if raw:
                    return {**json.loads(raw), "cached": True}  # type: ignore[no-any-return]
            except Exception as exc:  # noqa: BLE001 - no cache is no problem
                log.info("subject: site cache not read: %s", exc)
        rules = await self._robots(url)
        page, final = await self._page(url, rules)
        pages = [final]
        picks = N.pick_links(page["links"], final)
        branches = N.branches(page["ld"])
        menus = N.menus_in_ld(page["ld"]) + picks["menus"]
        if not branches and picks["locations"]:
            try:
                more, loc_final = await self._page(picks["locations"], rules)
                pages.append(loc_final)
                branches = N.branches(more["ld"])
                menus += N.menus_in_ld(more["ld"]) + N.pick_links(more["links"], loc_final)["menus"]
            except SiteError:
                pass  # the home page was read; the locations page was not
        seen: set[str] = set()  # the same link however spelled (/menus, /menus/, http or https, #top) is listed once

        def same(u: str) -> str:
            from urllib.parse import urlsplit

            p = urlsplit(u)
            return (p.hostname or "").lower().removeprefix("www.") + p.path.rstrip("/").lower() + ("?" + p.query if p.query else "")

        uniq = [m for m in menus if not (same(m["url"]) in seen or seen.add(same(m["url"])))][:6]
        out = {"url": final, "pages": pages, "branches": branches[:200], "locations_page": picks["locations"], "menus": uniq}
        if self._redis is not None:
            try:
                await self._redis.set(key, json.dumps(out), ex=TTL_S)
            except Exception as exc:  # noqa: BLE001 - no cache is no problem
                log.info("subject: site cache not written: %s", exc)
        return out
