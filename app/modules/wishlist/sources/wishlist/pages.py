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
# shops known to publish a readable price, by the end of their host name; any other shop is tried as well
SHOPS = {"johnlewis.com": ("johnlewis", "John Lewis"), "pricespy.co.uk": ("pricespy", "PriceSpy"), "ee.co.uk": ("ee", "EE"),
         "cartridgesave.co.uk": ("cartridgesave", "Cartridge Save"), "epson.co.uk": ("epson", "Epson UK")}  # fmt: skip
BLOCKING = {"currys.co.uk": "Currys", "argos.co.uk": "Argos", "very.co.uk": "Very"}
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

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None, resolve: Any = _resolve) -> None:
        self._resolve = resolve
        self._robots: dict[str, RobotFileParser | None] = {}
        self._c = httpx.AsyncClient(timeout=httpx.Timeout(25.0, connect=10.0), transport=transport, follow_redirects=False,
                                    headers={"User-Agent": UA, "Accept": "text/html,application/xhtml+xml",
                                             "Accept-Language": "en-GB,en;q=0.9"})  # fmt: skip

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._c.aclose()

    async def _check(self, url: str) -> None:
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
        u = urlparse(url)
        base = f"https://{u.netloc}"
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
        base = f"https://{urlparse(site).netloc or site}"
        await self._allowed(base + "/")
        rp = self._robots.get(base)
        return list((rp.site_maps() if rp else None) or [])

    async def fetch(self, url: str, most: int = MAX_BYTES) -> tuple[bytes, str | None]:
        """The body of a public page that allows it (at most `most` bytes: more is an error), and its encoding."""
        for _ in range(5):
            await self._check(url)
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
