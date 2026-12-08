"""A company's own web page as plain dicts. Pure: no network.

What is read is what the page publishes for search engines and for visitors: its structured data (schema.org JSON-LD: the
branches with an address, a menu link) and its links (a page of locations, a menu, a list of services). Nothing is guessed from
the page's wording: a page with no structured list of branches yields none, and says so.
"""

from __future__ import annotations

import json
import logging
import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlparse

LOCAL = re.compile(r"(Restaurant|FoodEstablishment|LocalBusiness|Store|Hotel|Clinic|Salon|Pub|Bar|Cafe|Bakery|Gym|Dentist|Pharmacy|Shop|Centre|Center|Establishment|Business)$")
LOCATION_LINK = re.compile(r"\b(locations?|restaurants|find[- ]us|find an? \w+|branches|stores|our[- ](?:restaurants|locations|stores|branches)|where to find)\b", re.IGNORECASE)
# the site's own navigation, not a menu of what it offers ("Back to main menu", "Skip to content", "Open menu")
NAV_CHROME = re.compile(r"\b(main menu|back to|skip to|open menu|close menu|toggle|navigation|home ?page)\b|^\s*home\s*$", re.IGNORECASE)
MENU_LINK = re.compile(r"\b(menus?|services|price list|prices|treatments|what we do|our services|food and drink|drinks list)\b", re.IGNORECASE)
log = logging.getLogger(__name__)
MAX_LINKS = 600


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ld: list[str] = []
        self.links: list[tuple[str, str]] = []
        self._ld = False
        self._href: str | None = None
        self._text: list[str] = []
        self.title = ""
        self._title = False
        self.meta: dict[str, str] = {}  # generator, description, og:site_name
        self.scripts: list[str] = []  # script src addresses (what the site is built with, what it measures with)
        self.inline: list[str] = []  # the start of each inline script (where an analytics id is set)
        self._script = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "title":
            self._title = True
        elif tag == "meta" and (a.get("name") or "").lower() in ("generator", "description") and a.get("content"):
            self.meta[(a.get("name") or "").lower()] = str(a["content"])[:200]
        elif tag == "meta" and (a.get("property") or "").lower() == "og:site_name" and a.get("content"):
            self.meta["og:site_name"] = str(a["content"])[:200]
        elif tag == "script" and a.get("src") and len(self.scripts) < 80:
            self.scripts.append(str(a["src"])[:300])
        elif tag == "script" and "ld+json" not in (a.get("type") or "").lower():
            self._script = True
            self.inline.append("")
        if tag == "script" and "ld+json" in (a.get("type") or "").lower():
            self._ld = True
            self.ld.append("")
        elif tag == "a" and a.get("href") and len(self.links) < MAX_LINKS:
            self._href, self._text = a["href"], [a.get("aria-label") or ""]

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._title = False
        if tag == "script":
            self._ld = False
            self._script = False
        elif tag == "a" and self._href is not None:
            self.links.append((self._href, " ".join("".join(self._text).split())[:80]))
            self._href = None

    def handle_data(self, data: str) -> None:
        if self._title and len(self.title) < 200:
            self.title += data
        if self._script and self.inline and len(self.inline[-1]) < 4000 and len(self.inline) < 40:
            self.inline[-1] += data[:4000]
        if self._ld:
            self.ld[-1] += data
        elif self._href is not None:
            self._text.append(data)


def parse_page(html: str, base: str) -> dict[str, Any]:
    """{ld: [objects], links: [{url, text}]} from a page's HTML (links made absolute, http and https only)."""
    p = _Page()
    try:
        p.feed(html[:1_500_000])
    except Exception as exc:  # noqa: BLE001 - broken markup: keep what was read
        log.info("site: markup not fully read: %s", exc)
    ld: list[Any] = []
    for raw in p.ld:
        try:
            ld.append(json.loads(raw.strip()))
        except ValueError:
            continue
    links = []
    for href, text in p.links:
        u = urljoin(base, href.strip())
        if urlparse(u).scheme in ("http", "https"):
            links.append({"url": u.split("#")[0], "text": text})
    return {"ld": _flatten(ld), "links": links, "title": " ".join(p.title.split())[:200], "meta": p.meta,
            "scripts": [urljoin(base, s) for s in p.scripts], "inline": p.inline}  # fmt: skip


def _flatten(x: Any, depth: int = 0) -> list[dict[str, Any]]:
    """Every object in the JSON-LD, whether in a list, an @graph or nested (a chain listing its branches)."""
    if depth > 6:
        return []
    out: list[dict[str, Any]] = []
    if isinstance(x, list):
        for i in x[:500]:
            out += _flatten(i, depth + 1)
    elif isinstance(x, dict):
        out.append(x)
        for k, v in x.items():
            if k in ("@graph", "location", "subOrganization", "department", "branchOf", "itemListElement", "item", "containsPlace", "hasPart"):
                out += _flatten(v, depth + 1)
    return out


def _types(o: dict[str, Any]) -> list[str]:
    t = o.get("@type")
    return [str(x) for x in (t if isinstance(t, list) else [t]) if x]


def _s(v: Any, n: int = 120) -> str:
    return " ".join(str(v).split())[:n] if isinstance(v, str | int | float) else ""


def _geo(o: dict[str, Any]) -> tuple[float, float] | None:
    g = o.get("geo")
    if isinstance(g, dict):
        try:
            la, lo = float(g.get("latitude")), float(g.get("longitude"))
        except (TypeError, ValueError):
            return None
        if 49.5 <= la <= 61 and -8.7 <= lo <= 2:  # Britain
            return la, lo
    return None


def branches(ld: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The places the page lists with an address: {name, street, locality, postcode, lat, lon, url}. Distinct by name and address."""
    out: dict[tuple[str, str, str], dict[str, Any]] = {}
    for o in ld:
        if not any(LOCAL.search(t) for t in _types(o)):
            continue
        a = o.get("address")
        a = a if isinstance(a, dict) else {}
        name, street, loc, pc = _s(o.get("name")), _s(a.get("streetAddress")), _s(a.get("addressLocality")), _s(a.get("postalCode"), 10)
        if not name or not (street or loc or pc):
            continue
        g = _geo(o)
        out.setdefault((name.lower(), street.lower(), pc.lower()), {"name": name, "street": street, "locality": loc, "postcode": pc, "lat": g[0] if g else None,
                                                                  "lon": g[1] if g else None, "url": _s(o.get("url"), 300) or None})  # fmt: skip
    return list(out.values())


def menus_in_ld(ld: list[dict[str, Any]]) -> list[dict[str, str]]:
    """A menu the structured data points to (hasMenu or menu, as a link or an object with one)."""
    out = []
    for o in ld:
        for k in ("hasMenu", "menu"):
            v = o.get(k)
            for item in v if isinstance(v, list) else [v]:
                u = item if isinstance(item, str) else (item.get("url") if isinstance(item, dict) else None)
                if isinstance(u, str) and u.startswith(("http://", "https://")):
                    out.append({"text": "Menu", "url": u[:300]})
    return out


def pick_links(links: list[dict[str, str]], site: str) -> dict[str, Any]:
    """{locations: url or None, menus: [{text, url}]}: the page of locations (on the same site) and links to a menu or a list of services."""
    host = urlparse(site).hostname
    locations = None
    menus: list[dict[str, str]] = []
    seen: set[str] = set()
    for ln in links:
        u, t = ln["url"], ln["text"]
        path = urlparse(u).path.replace("-", " ").replace("/", " ")
        same = urlparse(u).hostname == host
        if locations is None and same and (LOCATION_LINK.search(t) or LOCATION_LINK.search(path)) and u.rstrip("/") != site.rstrip("/"):
            locations = u
        root = not urlparse(u).path.strip("/")
        if (MENU_LINK.search(t) or MENU_LINK.search(path)) and not NAV_CHROME.search(t) and not root and u not in seen and len(menus) < 6:
            seen.add(u)
            menus.append({"text": t or "Menu", "url": u[:300]})
    return {"locations": locations, "menus": menus}


__all__ = ["branches", "menus_in_ld", "parse_page", "pick_links"]
