"""John Lewis's product index for wishlist suggestions: found through robots.txt, its sitemap indexes followed to
their product files, colours counted once, a bad refresh keeping the last good index, and suggestions for a wish."""

from __future__ import annotations

import asyncio
import gzip
import os
from typing import Any

import pytest

from app.modules.wishlist.sources.wishlist import jl_index as JL
from app.modules.wishlist.sources.wishlist import pages as PG

J = "https://www.johnlewis.com"


def _index(*locs: str) -> bytes:
    return ('<?xml version="1.0"?><sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            + "".join(f"<sitemap><loc>{u}</loc></sitemap>" for u in locs) + "</sitemapindex>").encode()  # fmt: skip


def _urls(*locs: str) -> bytes:
    return gzip.compress(('<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
                          + "".join(f"<url><loc>{u}</loc></url>" for u in locs) + "</urlset>").encode())  # fmt: skip


PRINTERS = [f"{J}/epson-ecotank-et-8500-three-in-one-wi-fi-photo-printer-white/p5552092",
            f"{J}/epson-ecotank-et-8500-three-in-one-wi-fi-photo-printer-white/white/p5552092",
            f"{J}/epson-ecotank-et-2956-three-in-one-wi-fi-printer/p6000000",
            f"{J}/epson-ecotank-104-ink-bottle-set-for-et-8500/p6100000"]  # fmt: skip
CLOTHES = [f"{J}/whistles-camilla-wide-leg-trousers/p5966220", f"{J}/whistles-camilla-wide-leg-trousers/navy/p5966220"]


class Site:
    """A John Lewis as its robots.txt and sitemaps would be: `files` by address."""

    def __init__(self, files: dict[str, bytes], maps: list[str] | None = None) -> None:
        self.files, self.maps, self.read = files, maps if maps is not None else [f"{J}/siteindex.xml"], []

    async def sitemaps(self, site: str) -> list[str]:
        return self.maps

    async def fetch(self, url: str, most: int = 0) -> tuple[bytes, str | None]:
        self.read.append(url)
        if url not in self.files:
            raise PG.PageError("John Lewis answered HTTP 404")
        return self.files[url], "utf-8"


def _site(products: list[str] | None = None) -> Site:
    return Site({f"{J}/siteindex.xml": _index(f"{J}/category.xml", f"{J}/sitemap/products/products.xml", "https://productsupport.johnlewis.com/sitemap.xml"),
                 f"{J}/sitemap/products/products.xml": _index(f"{J}/sitemap/products/products-00.xml.gz", f"{J}/sitemap/products/products-01.xml.gz"),
                 f"{J}/sitemap/products/products-00.xml.gz": _urls(*(products if products is not None else PRINTERS)),
                 f"{J}/sitemap/products/products-01.xml.gz": _urls(*CLOTHES)})  # fmt: skip


def test_a_sitemap_file_gives_each_product_once() -> None:
    got = JL.products_in(gzip.decompress(_urls(*PRINTERS, *CLOTHES)).decode())
    assert got["5552092"] == "epson-ecotank-et-8500-three-in-one-wi-fi-photo-printer-white" and len(got) == 4


DB = os.environ.get("WA_TEST_DATABASE_URL")


@pytest.mark.skipif(not DB, reason="WA_TEST_DATABASE_URL not set")
def test_the_index_is_kept_fresh_and_safe_and_suggests() -> None:
    import sqlalchemy as sa
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    sync = sa.create_engine(DB)  # type: ignore[arg-type]
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS wishlist_jl, app_setting"))
        conn.execute(text("CREATE TABLE app_setting (key text primary key, value jsonb not null, updated_at timestamptz not null default now())"))
        conn.execute(text("CREATE TABLE wishlist_jl (pid text primary key, slug text not null)"))

    async def go() -> None:
        engine = create_async_engine(DB, poolclass=NullPool)  # type: ignore[arg-type]
        try:
            site = _site()
            s = await JL.refresh(engine, site, pause=0)
            assert s["error"] is None and s["products"] == 4 and not s["stale"]
            assert "https://productsupport.johnlewis.com/sitemap.xml" not in site.read and f"{J}/category.xml" not in site.read
            got = await JL.suggest(engine, "Epson ET 8500")
            assert [g["url"].rsplit("/p", 1)[1] for g in got] == ["5552092"]  # not the ink for it: an accessory
            assert got[0]["shop"] == "John Lewis" and got[0]["name"].startswith("Epson ecotank et 8500")
            assert await JL.suggest(engine, "Epson ET 8500", skip=[f"{J}/-/p5552092"]) == []  # already linked
            assert len(await JL.suggest(engine, "epson ecotank")) == 2
            # a refresh finding under half as many: kept the last good index, said why
            s = await JL.refresh(engine, _site(products=[]), pause=0)
            assert "kept that one" in s["error"] and s["products"] == 4 and len(await JL.suggest(engine, "Epson ET 8500")) == 1
            # the sitemap gone from robots.txt: the same
            s = await JL.refresh(engine, Site({}, maps=[]), pause=0)
            assert "lists no sitemap" in s["error"] and (await JL.state(engine))["products"] == 4
            # an unreadable file: the same
            broken = _site()
            broken.files[f"{J}/sitemap/products/products-00.xml.gz"] = b"\x1f\x8bnot gzip"
            s = await JL.refresh(engine, broken, pause=0)
            assert s["error"] and s["products"] == 4
        finally:
            await engine.dispose()
            with sync.begin() as conn:
                conn.execute(text("DROP TABLE IF EXISTS wishlist_jl, app_setting"))
            sync.dispose()

    asyncio.run(go())


def test_how_old_an_index_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import UTC, datetime, timedelta

    old = (datetime.now(UTC) - timedelta(days=9)).isoformat()

    class E:
        def connect(self) -> Any:
            class C:
                async def __aenter__(self) -> Any:
                    return self

                async def __aexit__(self, *a: object) -> None:
                    return None

                async def execute(self, *a: Any) -> Any:
                    class R:
                        def scalar(self) -> Any:
                            return {"ok_at": old, "products": 120000}

                    return R()

            return C()

    assert asyncio.run(JL.state(E()))["stale"]  # type: ignore[arg-type]
