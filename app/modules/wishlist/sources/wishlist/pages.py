"""Prices from shops' own product pages, for wishes with a link to one.

Most shops describe a product page for search engines in schema.org JSON-LD: a Product with an Offer (its price and
whether it is in stock) or, on a price-comparison site such as PriceSpy, an AggregateOffer (the lowest and highest
price, and how many shops). One reader covers every shop that publishes it; a shop that blocks automated visits (Currys,
Argos and Very did when this was written) is told as a reason, not worked around.

Read gently and politely: public addresses only, each redirect checked, robots.txt obeyed, no cookies, a plain GET of
at most MAX_BYTES, once a day.

    python -m app.modules.wishlist.sources.wishlist.pages <link>      what World Assistant reads from a page

Shops' own searches are not read: John Lewis's robots.txt asks robots not to (Disallow: /search), and the other shops'
search pages carry no readable products.
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import socket
import sys
from typing import Any, Self
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from app.version import VERSION

MAX_BYTES = 3_000_000
UA = f"WorldAssistant/{VERSION} (personal wishlist price check, once a day)"
# The shops World Assistant reads, tested from a home connection in December 2026 (their product pages publish a
# readable price and robots.txt allows them): its own address for each host it may be reached at. Only these are
# fetched, so a link can never make World Assistant ask anything else on the internet (or your network).
SHOPS = {"johnlewis.com": ("johnlewis", "John Lewis"), "pricespy.co.uk": ("pricespy", "PriceSpy"), "ee.co.uk": ("ee", "EE"),
         "cartridgesave.co.uk": ("cartridgesave", "Cartridge Save"), "epson.co.uk": ("epson", "Epson UK"),
         "overclockers.co.uk": ("overclockers", "Overclockers"), "ebuyer.com": ("ebuyer", "Ebuyer"), "box.co.uk": ("box", "Box"),
         "marksandspencer.com": ("mands", "M&S"), "sainsburys.co.uk": ("sainsburys", "Sainsbury's"),
         "waitrose.com": ("waitrose", "Waitrose"), "halfords.com": ("halfords", "Halfords")}
HOSTS = {"www.johnlewis.com": "www.johnlewis.com", "johnlewis.com": "www.johnlewis.com",
         "pricespy.co.uk": "pricespy.co.uk", "www.pricespy.co.uk": "pricespy.co.uk",
         "ee.co.uk": "ee.co.uk", "www.ee.co.uk": "ee.co.uk", "shop.ee.co.uk": "shop.ee.co.uk",
         "www.cartridgesave.co.uk": "www.cartridgesave.co.uk", "cartridgesave.co.uk": "www.cartridgesave.co.uk",
         "www.epson.co.uk": "www.epson.co.uk", "epson.co.uk": "www.epson.co.uk",
         "www.overclockers.co.uk": "www.overclockers.co.uk", "overclockers.co.uk": "www.overclockers.co.uk",
         "www.ebuyer.com": "www.ebuyer.com", "ebuyer.com": "www.ebuyer.com",
         "box.co.uk": "box.co.uk", "www.box.co.uk": "box.co.uk",
         "www.marksandspencer.com": "www.marksandspencer.com", "marksandspencer.com": "www.marksandspencer.com",
         "www.sainsburys.co.uk": "www.sainsburys.co.uk", "sainsburys.co.uk": "www.sainsburys.co.uk",
         "www.waitrose.com": "www.waitrose.com", "waitrose.com": "www.waitrose.com",
         "www.halfords.com": "www.halfords.com", "halfords.com": "www.halfords.com"}
# shops that turn automated visits away, or publish no readable price, when tested: said so by name
BLOCKING = {"currys.co.uk": "Currys", "argos.co.uk": "Argos", "very.co.uk": "Very", "ocado.com": "Ocado",
            "wexphotovideo.com": "Wex", "scan.co.uk": "Scan", "fenwick.co.uk": "Fenwick", "tesco.com": "Tesco",
            "webuy.com": "CEX", "costco.co.uk": "Costco"}
NAMES = ", ".join(n for _, n in SHOPS.values())
SHOPS_BY_KEY = dict(SHOPS.values())


def known(url: str, hosts: dict[str, str] | None = None) -> str:
    """The link rebuilt on a known shop's own address (its path and query kept), or PageError naming the shops read."""
    u = urlparse(url.strip())
    host = (hosts or HOSTS).get((u.hostname or "").lower())
    if u.scheme != "https" or host is None or u.username or u.password or u.port not in (None, 443):
        name = shop_of(url)[1]
        if any((u.hostname or "").endswith(b) for b in BLOCKING):
            raise PageError(f"{name} turns World Assistant away, or has no price it can read. It reads: {NAMES}")
        raise PageError(f"World Assistant doesn't read {name or 'that address'} (yet). It reads: {NAMES}")
    return "https://" + host + (u.path or "/") + (f"?{u.query}" if u.query else "")
LD = re.compile(r"<script[^>]+application/ld\+json[^>]*>(.*?)</script>", re.DOTALL | re.IGNORECASE)
URLS = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)


class PageError(Exception):
    """A page could not be read: the message says why, in words."""


def shop_of(url: str) -> tuple[str, str]:
    """(key, name) of a shop from a link: a known one, else its host."""
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    for end, ks in SHOPS.items():
        if host == end or host.endswith("." + end):
            return ks
    for end, name in BLOCKING.items():
        if host == end or host.endswith("." + end):
            return end.split(".")[0], name
    return host, host


def _blocks(html: str) -> list[Any]:
    out = []
    for blk in LD.findall(html):
        try:
            out.append(json.loads(blk.strip()))
        except ValueError:
            continue  # a malformed block (Wex's, when this was written): skipped
    return out


def _products(o: Any) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    if isinstance(o, list):
        for x in o:
            found += _products(x)
    elif isinstance(o, dict):
        t = o.get("@type")
        if t == "Product" or (isinstance(t, list) and "Product" in t):
            found.append(o)
        for k in ("@graph", "mainEntity", "itemOffered"):
            if k in o:
                found += _products(o[k])
    return found


def _num(v: Any) -> float | None:
    try:
        return round(float(str(v).replace(",", "").replace("£", "").strip()), 2)
    except (TypeError, ValueError):
        return None


def _gbp(offer: dict[str, Any]) -> bool:
    return str(offer.get("priceCurrency") or "GBP").upper() == "GBP"


def product_of(html: str, url: str) -> dict[str, Any] | None:
    """The product a page describes, its price (the lowest offer's), the highest and how many shops when it is a
    comparison, and whether it is in stock. None if the page has no readable price."""
    for p in (p for b in _blocks(html) for p in _products(b)):
        offers = p.get("offers")
        offers = offers if isinstance(offers, list) else [offers] if isinstance(offers, dict) else []
        offers = [o for o in offers if isinstance(o, dict) and _gbp(o)]
        price = high = count = None
        stock = None
        for o in offers:
            if str(o.get("@type")) == "AggregateOffer" or "lowPrice" in o:
                price, high = _num(o.get("lowPrice")), _num(o.get("highPrice"))
                count = int(_num(o.get("offerCount")) or 0) or None
            else:
                v = _num(o.get("price") if o.get("price") is not None else (o.get("priceSpecification") or {}).get("price"))
                if v is not None and (price is None or v < price):
                    price = v
            a = str(o.get("availability") or "").rsplit("/", 1)[-1].lower()
            if a:
                stock = stock or a in ("instock", "limitedavailability", "onlineonly", "instoreonly", "presale", "preorder")
        if price is None:
            continue
        key, name = shop_of(url)
        brand = p.get("brand")
        brand = brand.get("name") if isinstance(brand, dict) else brand if isinstance(brand, str) else None
        canon = str(p.get("url") or (offers[0].get("url") if offers else "") or url)
        return {"retailer": key, "shop": name, "id": _id(urljoin(url, canon)), "name": str(p.get("name") or "").strip()[:200],
                "brand": brand, "price": price, "high": high, "offers": count, "url": url,
                "on_sale": None, "status": "on sale" if stock is not False else "unavailable",
                "availability": "in stock" if stock else "out of stock" if stock is False else None}  # fmt: skip
    return None


def _id(url: str) -> str:
    """One product, however the link is written: host and path, without query or trailing slash."""
    u = urlparse(url)
    return ((u.hostname or "").removeprefix("www.") + u.path.rstrip("/"))[:300]


def links_in(text: str) -> list[str]:
    return [u.rstrip(".,;)") for u in URLS.findall(text or "")]


async def _resolve(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return sorted({str(i[4][0]) for i in infos})


class Reader:
    """Plain GETs of public pages: each address and redirect checked, robots.txt obeyed, at most MAX_BYTES."""

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None, resolve: Any = _resolve,
                 hosts: dict[str, str] | None = None) -> None:  # fmt: skip
        self._resolve = resolve
        self._hosts = hosts
        self._robots: dict[str, RobotFileParser | None] = {}
        self._c = httpx.AsyncClient(timeout=httpx.Timeout(25.0, connect=10.0), transport=transport, follow_redirects=False,
                                    headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml",
                                             "Accept-Language": "en-GB,en;q=0.9"})  # fmt: skip

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._c.aclose()

    async def _check(self, url: str) -> None:
        known(url, self._hosts)
        u = urlparse(url)
        if u.scheme != "https" or not u.hostname or u.username or u.password or u.port not in (None, 443):
            raise PageError("not a plain https web address")
        try:
            addrs = [u.hostname] if ipaddress.ip_address(u.hostname) else []
        except ValueError:
            try:
                addrs = await self._resolve(u.hostname)
            except OSError as exc:
                raise PageError("the address did not resolve") from exc
        if not addrs or not all(ipaddress.ip_address(a).is_global for a in addrs):
            raise PageError("not a public address")

    async def _allowed(self, url: str) -> bool:
        base = "/".join(known(url, self._hosts).split("/", 3)[:3])
        if base not in self._robots:
            rp: RobotFileParser | None = RobotFileParser()
            try:
                r = await self._c.get(base + "/robots.txt")
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])  # type: ignore[union-attr]
            except httpx.HTTPError:
                rp = None
            self._robots[base] = rp
        rp = self._robots[base]
        return rp is None or rp.can_fetch(UA, url)

    async def get(self, url: str) -> str:
        body, enc = await self.fetch(url)
        return body.decode(enc or "utf-8", "replace")

    async def sitemaps(self, site: str) -> list[str]:
        """The sitemaps a site's robots.txt lists (where a site tells robots its pages are)."""
        base = "/".join(known(site, self._hosts).split("/", 3)[:3])
        await self._allowed(base + "/")
        rp = self._robots.get(base)
        return list((rp.site_maps() if rp else None) or [])

    async def fetch(self, url: str, most: int = MAX_BYTES) -> tuple[bytes, str | None]:
        """The body of a public page that allows it (at most `most` bytes: more is an error), and its encoding."""
        for _ in range(5):
            await self._check(url)
            url = known(url, self._hosts)
            if not await self._allowed(url):
                raise PageError(f"{shop_of(url)[1]} asks robots not to read that page")
            try:
                async with self._c.stream("GET", url) as r:
                    if r.is_redirect:
                        url = urljoin(url, r.headers.get("location", ""))
                        continue
                    if r.status_code in (403, 429):
                        raise PageError(f"{shop_of(url)[1]} turned World Assistant away (HTTP {r.status_code}): it blocks automated visits")
                    if r.status_code >= 400:
                        raise PageError(f"{shop_of(url)[1]} answered HTTP {r.status_code}")
                    body = b""
                    async for chunk in r.aiter_bytes():
                        body += chunk
                        if len(body) > most:
                            if most == MAX_BYTES:
                                break  # a page: its start is enough
                            raise PageError(f"{shop_of(url)[1]} sent more than {most // 1_000_000} MB")
                    return body, r.encoding
            except httpx.HTTPError as exc:
                raise PageError(f"{shop_of(url)[1]} could not be reached ({type(exc).__name__})") from exc
        raise PageError("too many redirects")

    async def product(self, url: str) -> dict[str, Any]:
        html = await self.get(url)
        p = product_of(html, url)
        if p is None:
            raise PageError(f"{shop_of(url)[1]}'s page has no price World Assistant can read")
        return p


async def probe(arg: str) -> None:
    async with Reader() as r:
        try:
            print(json.dumps(await r.product(arg), indent=2))
        except PageError as exc:
            print(f"FAILED: {exc}")


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1].startswith("https://"):
        sys.exit("usage: python -m app.modules.wishlist.sources.wishlist.pages https://<a product page>")
    asyncio.run(probe(sys.argv[1]))
