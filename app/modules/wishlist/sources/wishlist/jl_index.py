"""John Lewis's product index, from the sitemap it publishes for search engines, to suggest a wish's product page.

John Lewis's robots.txt asks robots not to use its search, but lists its sitemap: the list of every product page it
wants found. Once a week World Assistant reads it (about 250,000 links in 51 compressed files, 12 MB, half a minute
when measured in December 2026) into a table of product number and the words of its link, and suggests the products
whose link has every word of a wish. Nothing is tracked until you choose a suggestion: from then the product's own
page is read for its price every day, so a failing index only stops new suggestions.

Kept safe from a bad week: the sitemap is found through robots.txt each time (not a fixed address); a refresh that
fails, or finds under half the products of the last good one, keeps the last good index; and its age shows on the
Wishlist page, with a notification once it is over a week old.

    python -m app.modules.wishlist.sources.wishlist.jl_index [words]       the index's state, and what matches
    python -m app.modules.wishlist.sources.wishlist.jl_index --refresh     read the sitemap now
"""

from __future__ import annotations

import asyncio
import gzip
import json
import re
import sys
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.modules.wishlist.sources.wishlist import clients as C
from app.modules.wishlist.sources.wishlist import pages as PG

SITE = "https://www.johnlewis.com"
STATE_KEY = "wishlist.jl_index"
LOC = re.compile(r"<loc>\s*([^<]+?)\s*</loc>")
PRODUCT = re.compile(r"^https://www\.johnlewis\.com/([a-z0-9][a-z0-9-]*)(?:/[a-z0-9-]+)?/p(\d{5,})$")
SHRINK = 0.5  # a refresh finding fewer than this share of the last good one's products is a failure
STALE = timedelta(days=8)
MOST_FILES = 200
FILE_BYTES = 8_000_000


class SitemapError(Exception):
    """The index could not be refreshed: the message says why, in words."""


def _xml(body: bytes) -> str:
    if body[:2] == b"\x1f\x8b":
        body = gzip.decompress(body)
    return body.decode("utf-8", "replace")


def products_in(xml: str) -> dict[str, str]:
    """{product number: the words of its link} for every product page in one sitemap file (a colour's link and the
    product's own count once)."""
    out: dict[str, str] = {}
    for u in LOC.findall(xml):
        m = PRODUCT.match(u.strip())
        if m and m.group(2) not in out:
            out[m.group(2)] = m.group(1)
    return out


async def _read_products(reader: Any, pause: float) -> dict[str, str]:
    """Every product in the sitemap robots.txt lists: its indexes followed to their product files (the others list
    categories, guides and shops), each read a moment apart."""
    todo = [u for u in await reader.sitemaps(SITE) if u.startswith(SITE + "/")]
    if not todo:
        raise SitemapError("John Lewis's robots.txt lists no sitemap any more")
    found: dict[str, str] = {}
    seen: set[str] = set()
    files = 0
    while todo and len(seen) < MOST_FILES:
        u = todo.pop(0)
        if u in seen:
            continue
        seen.add(u)
        body, _ = await reader.fetch(u, most=FILE_BYTES)
        x = _xml(body)
        if "<sitemapindex" in x[:3000]:
            todo += [loc for loc in LOC.findall(x) if loc.startswith(SITE + "/") and "product" in loc.lower()]
        else:
            got = products_in(x)
            files += bool(got)
            found.update(got)
        await asyncio.sleep(pause)
    if not files:
        raise SitemapError("John Lewis's sitemap has no product files any more")
    return found


async def state(engine: AsyncEngine) -> dict[str, Any]:
    async with engine.connect() as conn:
        v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": STATE_KEY})).scalar()
    s = (json.loads(v) if isinstance(v, str) else v) or {}
    ok_at = s.get("ok_at")
    s["stale"] = bool(ok_at) and datetime.now(UTC) - datetime.fromisoformat(ok_at) > STALE
    return s


async def _save(engine: AsyncEngine, s: dict[str, Any]) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
                                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
                           {"k": STATE_KEY, "v": json.dumps({k: v for k, v in s.items() if k != "stale"})})  # fmt: skip


async def refresh(engine: AsyncEngine, reader: Any = None, pause: float = 0.5) -> dict[str, Any]:
    """Read John Lewis's product sitemap into the index, or keep the last good one and say why not."""
    before = await state(engine)
    s = {**before, "tried_at": datetime.now(UTC).isoformat()}
    own = reader is None
    r = reader or PG.Reader()
    try:
        found = await _read_products(r, pause)
        last = int(before.get("products") or 0)
        if not found or (last and len(found) < last * SHRINK):
            raise SitemapError(f"it listed only {len(found):,} products (the last good index had {last:,}): kept that one")
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM wishlist_jl"))
            rows = [{"p": p, "s": slug} for p, slug in found.items()]
            for i in range(0, len(rows), 5000):
                await conn.execute(text("INSERT INTO wishlist_jl (pid, slug) VALUES (:p, :s)"), rows[i : i + 5000])
        s.update(ok_at=s["tried_at"], products=len(found), error=None)
    except (SitemapError, PG.PageError, OSError, EOFError) as exc:
        s["error"] = str(exc)
    finally:
        if own:
            await r.__aexit__(None, None, None)
    await _save(engine, s)
    return {**s, "stale": bool(s.get("ok_at")) and datetime.now(UTC) - datetime.fromisoformat(s["ok_at"]) > STALE}


def _words(s: str) -> list[str]:
    return [w for w in re.sub(r"[^a-z0-9]+", " ", s.lower()).split() if len(w) > 1]


async def suggest(engine: AsyncEngine, query: str, must: list[str] | None = None, skip: list[str] | None = None,
                  most: int = 3) -> list[dict[str, Any]]:  # fmt: skip
    """John Lewis products whose link has every word of a wish (as the wish's own matching does), the shortest
    (closest) first; not those already linked."""
    want = [w for m in (must or []) for w in _words(m)] or _words(query)
    if not want:
        return []
    cond = " AND ".join(f"slug LIKE :w{i}" for i in range(len(want)))
    params: dict[str, Any] = {f"w{i}": f"%{w}%" for i, w in enumerate(want)}
    async with engine.connect() as conn:
        sql = f"SELECT pid, slug FROM wishlist_jl WHERE {cond} ORDER BY length(slug) LIMIT 60"  # nosec B608
        rows = (await conn.execute(text(sql),
                                   params)).all()  # fmt: skip
    have = {re.sub(r"\D", "", u.rsplit("/p", 1)[-1]) for u in skip or [] if PG.shop_of(u)[0] == "johnlewis"}
    out = []
    for pid, slug in rows:
        words = slug.replace("-", " ")
        if pid in have or not C.matches(words, query, must):
            continue
        out.append({"url": f"{SITE}/{slug}/p{pid}", "name": words.capitalize()[:160], "shop": "John Lewis"})
        if len(out) >= most:
            break
    return out


async def _main(args: list[str]) -> None:
    from app.config import get_settings
    from app.db import make_engine

    engine = make_engine(get_settings().database_url)
    try:
        if args[:1] == ["--refresh"]:
            print(json.dumps(await refresh(engine), indent=2))
        else:
            print(json.dumps(await state(engine), indent=2))
            if args:
                print(json.dumps(await suggest(engine, " ".join(args), most=10), indent=2))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_main(sys.argv[1:]))
