"""Shops' product lists, from the sitemaps they publish for search engines, to suggest a wish's product page.

Most shops ask robots not to use their search, but list a sitemap in robots.txt: every product page they want found.
Once a week World Assistant reads the sitemaps of the shops below into one table (shop, product link, the words of the
link) and suggests the products whose link has every word of a wish. Nothing is tracked until you choose a suggestion:
from then the product's own page is read for its price every day, so a failing list only stops new suggestions.

Each shop is kept safe from a bad week on its own: its sitemap is found through robots.txt each time (not a fixed
address); a refresh that fails, or finds under half the products of its last good one, keeps that one; and its age
shows on the Wishlist page, with a notification once it is over a week old.

Sizes when measured in December 2026: John Lewis about 250,000 links in 51 files (12 MB, half a minute).

    python -m app.modules.wishlist.sources.wishlist.shop_index [words]          each list's state, and what matches
    python -m app.modules.wishlist.sources.wishlist.shop_index --refresh [shop]  read the sitemaps now
"""

from __future__ import annotations

import asyncio
import gzip
import json
import re
import sys
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.modules.wishlist.sources.wishlist import clients as C
from app.modules.wishlist.sources.wishlist import pages as PG

STATE_KEY = "wishlist.shop_index"
LOC = re.compile(r"<loc>\s*([^<]+?)\s*</loc>")
SHRINK = 0.5  # a refresh finding fewer than this share of the shop's last good list is a failure
STALE = timedelta(days=8)
MOST_FILES = 80
FILE_BYTES = 8_000_000


@dataclass(frozen=True)
class Shop:
    key: str
    name: str
    site: str
    product: re.Pattern[str]  # a product page's link; group 1: its words; group 2 (if any): its number, one per product
    follow: tuple[str, ...] = ("product",)  # an index's entries worth following hold one of these


SHOPS = (
    Shop("johnlewis", "John Lewis", "https://www.johnlewis.com",
         re.compile(r"^https://www\.johnlewis\.com/([a-z0-9][a-z0-9-]*)(?:/[a-z0-9-]+)?/p(\d{5,})$")),
    Shop("overclockers", "Overclockers", "https://www.overclockers.co.uk",
         re.compile(r"^https://www\.overclockers\.co\.uk/([a-z0-9][a-z0-9-]+)/([A-Z0-9][A-Z0-9-]+)\.html$"), ("product", "sitemap")),
    Shop("ebuyer", "Ebuyer", "https://www.ebuyer.com",
         re.compile(r"^https://www\.ebuyer\.com/([a-z0-9][a-z0-9-]+)-(\d{5,})$"), ("product", "sitemap")),
    Shop("box", "Box", "https://box.co.uk",
         re.compile(r"^https://(?:www\.)?box\.co\.uk/([a-z0-9]+-[a-z0-9-]{8,})$"), ("product", "sitemap")),
    Shop("mands", "M&S", "https://www.marksandspencer.com",
         re.compile(r"^https://www\.marksandspencer\.com/([a-z0-9][a-z0-9-]+)/p/([a-z0-9]{6,})$"), ("product", "pdp")),
    Shop("halfords", "Halfords", "https://www.halfords.com",
         re.compile(r"^https://www\.halfords\.com/(?:[a-z0-9-]+/)*([a-z0-9][a-z0-9-]{8,}?)-?(\d{5,})?\.html$"), ("product", "sitemap")),
)  # fmt: skip
BY_KEY = {s.key: s for s in SHOPS}


class SitemapError(Exception):
    """A shop's list could not be refreshed: the message says why, in words."""


def _xml(body: bytes) -> str:
    if body[:2] == b"\x1f\x8b":
        body = gzip.decompress(body)
    return body.decode("utf-8", "replace")


def products_in(shop: Shop, xml: str) -> dict[str, tuple[str, str]]:
    """{product: (its link, its words)} for the product pages in one sitemap file (a colour's link and the product's
    own count once)."""
    out: dict[str, tuple[str, str]] = {}
    for u in LOC.findall(xml):
        u = u.strip()
        m = shop.product.match(u)
        if m:
            key = (m.group(2) if m.lastindex and m.lastindex >= 2 and m.group(2) else None) or u
            if key not in out:
                out[key] = (u, m.group(1).replace("-", " "))
    return out


async def _read(shop: Shop, reader: Any, pause: float) -> dict[str, tuple[str, str]]:
    """Every product in the sitemaps a shop's robots.txt lists: indexes followed to their product files."""
    home = urlparse(shop.site).hostname

    def ours(u: str) -> bool:  # the shop's own address: not its help site or another country's
        return (urlparse(u).hostname or "").removeprefix("www.") == (home or "").removeprefix("www.")

    todo = [u for u in await reader.sitemaps(shop.site) if ours(u)]
    if not todo:
        raise SitemapError(f"{shop.name}'s robots.txt lists no sitemap any more")
    found: dict[str, tuple[str, str]] = {}
    seen: set[str] = set()
    files = 0
    while todo and len(seen) < MOST_FILES:
        u = todo.pop(0)
        if u in seen:
            continue
        seen.add(u)
        x = _xml((await reader.fetch(u, most=FILE_BYTES))[0])
        if "<sitemapindex" in x[:3000]:
            locs = [loc for loc in LOC.findall(x) if ours(loc)]
            todo += [loc for loc in locs if any(w in loc.lower() for w in shop.follow)] or locs
        else:
            got = products_in(shop, x)
            files += bool(got)
            found.update(got)
        await asyncio.sleep(pause)
    if not files:
        raise SitemapError(f"{shop.name}'s sitemap has no product pages World Assistant recognises any more")
    return found


async def state(engine: AsyncEngine) -> dict[str, Any]:
    """{shop: {name, products, ok_at, tried_at, error, stale}} for each shop's list."""
    async with engine.connect() as conn:
        v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": STATE_KEY})).scalar()
    s = (json.loads(v) if isinstance(v, str) else v) or {}
    now = datetime.now(UTC)
    for k, st in s.items():
        st["name"] = BY_KEY[k].name if k in BY_KEY else k
        st["stale"] = bool(st.get("ok_at")) and now - datetime.fromisoformat(st["ok_at"]) > STALE
    return s


async def _save(engine: AsyncEngine, key: str, st: dict[str, Any]) -> None:
    keep = {k: v for k, v in st.items() if k not in ("stale", "name")}
    async with engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO app_setting (key, value, updated_at) VALUES (:k, jsonb_build_object(CAST(:s AS text), CAST(:v AS jsonb)), now()) "
            "ON CONFLICT (key) DO UPDATE SET value = app_setting.value || jsonb_build_object(CAST(:s AS text), CAST(:v AS jsonb)), "
            "updated_at = now()"), {"k": STATE_KEY, "s": key, "v": json.dumps(keep)})  # fmt: skip


async def refresh_shop(engine: AsyncEngine, shop: Shop, reader: Any, pause: float = 0.5) -> dict[str, Any]:
    """One shop's list read anew, or its last good one kept and why said."""
    before = (await state(engine)).get(shop.key) or {}
    st = {k: v for k, v in before.items() if k not in ("stale", "name")}
    st["tried_at"] = datetime.now(UTC).isoformat()
    try:
        found = await _read(shop, reader, pause)
        last = int(before.get("products") or 0)
        if last and len(found) < last * SHRINK:
            raise SitemapError(f"it listed only {len(found):,} products (the last good list had {last:,}): kept that one")
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM wishlist_index WHERE shop = :s"), {"s": shop.key})
            rows = [{"s": shop.key, "u": u, "w": w} for u, w in found.values()]
            for i in range(0, len(rows), 5000):
                await conn.execute(text("INSERT INTO wishlist_index (shop, url, words) VALUES (:s, :u, :w) "
                                        "ON CONFLICT DO NOTHING"), rows[i : i + 5000])  # fmt: skip
        st.update(ok_at=st["tried_at"], products=len(found), error=None)
    except (SitemapError, PG.PageError, OSError, EOFError) as exc:
        st["error"] = str(exc)
    await _save(engine, shop.key, st)
    st["name"] = shop.name
    st["stale"] = bool(st.get("ok_at")) and datetime.now(UTC) - datetime.fromisoformat(st["ok_at"]) > STALE
    return st


async def refresh(engine: AsyncEngine, reader: Any = None, shops: tuple[Shop, ...] = SHOPS,
                  pause: float = 0.5) -> dict[str, dict[str, Any]]:  # fmt: skip
    """Every shop's list read anew, one after another (one failing does not stop the rest)."""
    own = reader is None
    r = reader or PG.Reader()
    try:
        return {s.key: await refresh_shop(engine, s, r, pause) for s in shops}
    finally:
        if own:
            await r.__aexit__(None, None, None)


def _words(s: str) -> list[str]:
    return [w for w in re.sub(r"[^a-z0-9]+", " ", s.lower()).split() if len(w) > 1]


async def suggest(engine: AsyncEngine, query: str, must: list[str] | None = None, skip_shops: set[str] | None = None,
                  each: int = 2, most: int = 6) -> list[dict[str, Any]]:  # fmt: skip
    """Products whose link has every word of a wish (as the wish's own matching does), the closest (shortest) first,
    at most `each` a shop; not from shops the wish already has a link to."""
    want = [w for m in (must or []) for w in _words(m)] or _words(query)
    if not want:
        return []
    cond = " AND ".join(f"words LIKE :w{i}" for i in range(len(want)))
    params: dict[str, Any] = {f"w{i}": f"%{w}%" for i, w in enumerate(want)}
    async with engine.connect() as conn:
        sql = f"SELECT shop, url, words FROM wishlist_index WHERE {cond} ORDER BY length(words) LIMIT 200"  # nosec B608
        rows = (await conn.execute(text(sql), params)).all()
    out: list[dict[str, Any]] = []
    per: dict[str, int] = {}
    for shop, url, words in rows:
        if shop in (skip_shops or set()) or per.get(shop, 0) >= each or not C.matches(words, query, must):
            continue
        per[shop] = per.get(shop, 0) + 1
        out.append({"url": url, "name": words.capitalize()[:160], "shop": BY_KEY[shop].name if shop in BY_KEY else shop})
        if len(out) >= most:
            break
    return out


async def _main(args: list[str]) -> None:
    from app.config import get_settings
    from app.db import make_engine

    engine = make_engine(get_settings().database_url)
    try:
        if args[:1] == ["--refresh"]:
            shops = tuple(s for s in SHOPS if not args[1:] or s.key in args[1:])
            print(json.dumps(await refresh(engine, shops=shops), indent=2))
        else:
            print(json.dumps(await state(engine), indent=2))
            if args:
                print(json.dumps(await suggest(engine, " ".join(args), each=5, most=20), indent=2))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_main(sys.argv[1:]))
