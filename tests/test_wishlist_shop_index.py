"""Shops' product lists for wishlist suggestions: found through robots.txt, sitemap indexes followed to their product
files, colours counted once, each shop's link pattern, a bad refresh keeping that shop's last good list, and
suggestions for a wish across shops."""

from __future__ import annotations

import asyncio
import gzip
import os
from typing import Any

import pytest

from app.modules.wishlist.sources.wishlist import pages as PG
from app.modules.wishlist.sources.wishlist import shop_index as SX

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


JLS = SX.BY_KEY["johnlewis"]


def test_a_sitemap_file_gives_each_product_once() -> None:
    got = SX.products_in(JLS, gzip.decompress(_urls(*PRINTERS, *CLOTHES)).decode())
    assert got["5552092"][1] == "epson ecotank et 8500 three in one wi fi photo printer white" and len(got) == 4


def test_each_shops_product_links_are_recognised() -> None:
    cases = {"overclockers": ("https://www.overclockers.co.uk/arctic-p12-pro-reverse-a-rgb-black-pwm-fan-120mm/COO-ARC-06336.html", "arctic p12"),
             "ebuyer": ("https://www.ebuyer.com/trust-gxt-716-rizza-rgb-led-chair-835800", "trust gxt 716"),
             "box": ("https://box.co.uk/53n95b-687-ag-hp-officejet-pro-9720e-all-in-one-printer", "hp officejet pro"),
             "mands": ("https://www.marksandspencer.com/ultimate-detangler-chrome-champagne-gold-90g/p/hbp60755000", "ultimate detangler"),
             "halfords": ("https://www.halfords.com/bikes/road-bikes/carrera-virtuoso-mens-road-bike-123456.html", "carrera virtuoso")}  # fmt: skip
    for k, (url, words) in cases.items():
        got = SX.products_in(SX.BY_KEY[k], f"<urlset><url><loc>{url}</loc></url><url><loc>{SX.BY_KEY[k].site}/help</loc></url></urlset>")
        assert len(got) == 1 and words in next(iter(got.values()))[1], k


DB = os.environ.get("WA_TEST_DATABASE_URL")


@pytest.mark.skipif(not DB, reason="WA_TEST_DATABASE_URL not set")
def test_the_index_is_kept_fresh_and_safe_and_suggests() -> None:
    import sqlalchemy as sa
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    sync = sa.create_engine(DB)  # type: ignore[arg-type]
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS wishlist_index, app_setting"))
        conn.execute(text("CREATE TABLE app_setting (key text primary key, value jsonb not null, updated_at timestamptz not null default now())"))
        conn.execute(text("CREATE TABLE wishlist_index (shop text, url text, words text not null, PRIMARY KEY (shop, url))"))

    async def go() -> None:
        engine = create_async_engine(DB, poolclass=NullPool)  # type: ignore[arg-type]
        try:
            site = _site()
            s = (await SX.refresh(engine, site, shops=(JLS,), pause=0))["johnlewis"]
            assert s["error"] is None and s["products"] == 4 and not s["stale"] and s["name"] == "John Lewis"
            assert "https://productsupport.johnlewis.com/sitemap.xml" not in site.read and f"{J}/category.xml" not in site.read
            got = await SX.suggest(engine, "Epson ET 8500")
            assert [g["url"].rsplit("/p", 1)[1] for g in got] == ["5552092"]  # not the ink for it: an accessory
            assert got[0]["shop"] == "John Lewis" and got[0]["name"].startswith("Epson ecotank et 8500")
            assert await SX.suggest(engine, "Epson ET 8500", skip_shops={"johnlewis"}) == []  # already has a JL link
            assert len(await SX.suggest(engine, "epson ecotank")) == 2
            # a refresh finding under half as many: kept the last good index, said why
            s = await SX.refresh_shop(engine, JLS, _site(products=[]), pause=0)
            assert "kept that one" in s["error"] and s["products"] == 4 and len(await SX.suggest(engine, "Epson ET 8500")) == 1
            # the sitemap gone from robots.txt: the same
            s = await SX.refresh_shop(engine, JLS, Site({}, maps=[]), pause=0)
            assert "lists no sitemap" in s["error"] and (await SX.state(engine))["johnlewis"]["products"] == 4
            # an unreadable file: the same
            broken = _site()
            broken.files[f"{J}/sitemap/products/products-00.xml.gz"] = b"\x1f\x8bnot gzip"
            s = await SX.refresh_shop(engine, JLS, broken, pause=0)
            assert s["error"] and s["products"] == 4
            # another shop's list beside it: each kept apart, suggestions from both
            ebuyer = Site({"https://www.ebuyer.com/sitemap.xml": _urls("https://www.ebuyer.com/epson-ecotank-et-8500-a4-photo-printer-123456")},
                          maps=["https://www.ebuyer.com/sitemap.xml"])  # fmt: skip
            await SX.refresh_shop(engine, SX.BY_KEY["ebuyer"], ebuyer, pause=0)
            st = await SX.state(engine)
            assert st["ebuyer"]["products"] == 1 and st["johnlewis"]["products"] == 4
            assert {g["shop"] for g in await SX.suggest(engine, "Epson ET 8500")} == {"John Lewis", "Ebuyer"}
        finally:
            await engine.dispose()
            with sync.begin() as conn:
                conn.execute(text("DROP TABLE IF EXISTS wishlist_index, app_setting"))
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
                            return {"johnlewis": {"ok_at": old, "products": 120000}}

                    return R()

            return C()

    assert asyncio.run(SX.state(E()))["johnlewis"]["stale"]  # type: ignore[arg-type]
