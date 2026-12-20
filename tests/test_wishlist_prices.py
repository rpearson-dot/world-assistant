"""Wishlist prices at other shops: a product page's schema.org price (a shop's Offer, or a comparison's AggregateOffer),
John Lewis's search, reading only public pages that allow it, and a notification at or under a wish's price or at its
lowest yet."""

from __future__ import annotations

import asyncio
import json
import os
from datetime import date
from typing import Any

import httpx
import pytest

from app.modules.wishlist import wishlist as W
from app.modules.wishlist.sources.wishlist import pages as PG


def _page(*blocks: Any, raw: str = "") -> str:
    return "<html><head>" + "".join(f'<script type="application/ld+json">{json.dumps(b)}</script>' for b in blocks) + raw + "</head></html>"


JL = _page({"@context": "https://schema.org", "@type": "Product", "name": "Epson EcoTank ET-8500 Three-In-One Wi-Fi Photo Printer",
            "brand": {"@type": "Brand", "name": "Epson"},
            "offers": {"@type": "Offer", "price": "599.99", "priceCurrency": "GBP", "availability": "https://schema.org/InStock",
                       "url": "https://www.johnlewis.com/epson-ecotank-et-8500/p5552092"}},
           {"@type": "Organization", "name": "John Lewis & Partners"}, raw='<script type="application/ld+json">{not json</script>')  # fmt: skip
SPY = _page({"@type": "Product", "name": "Epson EcoTank ET-8500",
             "offers": {"@type": "AggregateOffer", "lowPrice": "596.89", "highPrice": "745", "priceCurrency": "GBP", "offerCount": "7"}})  # fmt: skip


def test_a_shops_price_and_a_comparisons_lowest_are_read() -> None:
    p = PG.product_of(JL, "https://www.johnlewis.com/-/p5552092")
    assert p and (p["retailer"], p["shop"], p["price"], p["status"], p["brand"]) == ("johnlewis", "John Lewis", 599.99, "on sale", "Epson")
    s = PG.product_of(SPY, "https://pricespy.co.uk/x--p5774961")
    assert s and (s["price"], s["high"], s["offers"], s["shop"]) == (596.89, 745.0, 7, "PriceSpy")
    gone = _page({"@type": "Product", "name": "X", "offers": [{"price": "10", "availability": "https://schema.org/OutOfStock"}]})
    assert PG.product_of(gone, "https://shop.example/x")["status"] == "unavailable"  # type: ignore[index]
    assert PG.product_of(_page({"@type": "Product", "name": "X", "offers": {"price": "10", "priceCurrency": "EUR"}}), "https://x.example/") is None
    assert PG.product_of("<html>no data</html>", "https://x.example/") is None
    graph = _page({"@graph": [{"@type": "WebPage"}, {"@type": ["Product", "Thing"], "name": "Y", "offers": {"price": "1,299.00"}}]})
    assert PG.product_of(graph, "https://y.example/p")["price"] == 1299.0  # type: ignore[index]


def test_links_in_a_description_and_john_lewiss_search() -> None:
    assert PG.links_in("under £550 https://www.johnlewis.com/-/p5552092, and https://pricespy.co.uk/a--p1.") == [
        "https://www.johnlewis.com/-/p5552092", "https://pricespy.co.uk/a--p1"]
    must, top = W.rules("under £550 https://www.johnlewis.com/-/p5552092")
    assert top == 550.0 and must == []  # a link's digits are not the price
    html = _page({"@type": "ItemList", "itemListElement": [
        {"@type": "ListItem", "url": "https://www.johnlewis.com/epson-ecotank-et-8500-three-in-one-wi-fi-photo-printer/p5552092"},
        {"@type": "ListItem", "url": "https://www.johnlewis.com/epson-ecotank-et-2956-three-in-one/p6000000"}]})  # fmt: skip
    got = PG.jl_links(html)
    assert got[0][1].startswith("epson ecotank et 8500") and len(got) == 2
    assert PG.shop_of("https://www.currys.co.uk/x") == ("currys", "Currys") and PG.shop_of("https://shop.example/x")[1] == "shop.example"


def _reader(routes: dict[str, httpx.Response], addr: str = "93.184.216.34") -> PG.Reader:
    def handler(request: httpx.Request) -> httpx.Response:
        for k, v in routes.items():
            if str(request.url).startswith(k):
                return v
        return httpx.Response(404)

    async def resolve(host: str) -> list[str]:
        return ["10.0.2.49"] if host.endswith(".lan.example") else [addr]

    return PG.Reader(transport=httpx.MockTransport(handler), resolve=resolve)


def test_only_public_pages_that_allow_it_are_read() -> None:
    async def go() -> None:
        async with _reader({"https://shop.example/robots.txt": httpx.Response(200, text="User-agent: *\nDisallow: /secret"),
                            "https://shop.example/p": httpx.Response(200, text=JL),
                            "https://shop.example/moved": httpx.Response(302, headers={"location": "https://box.lan.example/p"}),
                            "https://blocked.example/": httpx.Response(403, text="Access Denied")}) as r:  # fmt: skip
            assert (await r.product("https://shop.example/p"))["price"] == 599.99
            for url, why in (("https://shop.example/secret/x", "asks robots not to read"), ("http://shop.example/p", "https"),
                             ("https://shop.example/moved", "not a public address"), ("https://blocked.example/x", "blocks automated visits"),
                             ("https://shop.example/none", "HTTP 404")):  # fmt: skip
                with pytest.raises(PG.PageError, match=why):
                    await r.product(url)

    asyncio.run(go())


class Fake:
    """A reader that gives set prices: what the shops say today."""

    def __init__(self, prices: dict[str, float], jl: list[dict[str, Any]] | None = None) -> None:
        self.prices, self.jl = prices, jl or []

    async def product(self, url: str) -> dict[str, Any]:
        if url not in self.prices:
            raise PG.PageError("Shop turned World Assistant away (HTTP 403): it blocks automated visits")
        p = PG.product_of(SPY if "pricespy" in url else JL, url)
        assert p
        return {**p, "price": self.prices[url]}

    async def jl_search(self, query: str, keep: Any, most: int = 3) -> list[dict[str, Any]]:
        return [p for p in self.jl if keep(p["name"])]


DB = os.environ.get("WA_TEST_DATABASE_URL")


@pytest.mark.skipif(not DB, reason="WA_TEST_DATABASE_URL not set")
def test_prices_are_kept_and_a_good_one_is_told(monkeypatch: pytest.MonkeyPatch) -> None:
    import sqlalchemy as sa
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    from app import notify

    sync = sa.create_engine(DB)  # type: ignore[arg-type]
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS wishlist_seen, wishlist_price, app_setting"))
        conn.execute(text("CREATE TABLE app_setting (key text primary key, value jsonb not null, updated_at timestamptz not null default now())"))
        conn.execute(text("""CREATE TABLE wishlist_seen (item_key text, retailer text, product_id text, item_name text not null,
            name text not null, brand text, price numeric(10,2), high numeric(10,2), offers int, url text, on_sale date,
            status text not null, availability text, first_seen timestamptz not null default now(),
            last_seen timestamptz not null default now(), PRIMARY KEY (item_key, retailer, product_id))"""))
        conn.execute(text("""CREATE TABLE wishlist_price (item_key text, retailer text, product_id text, day date, price numeric(10,2) not null,
            PRIMARY KEY (item_key, retailer, product_id, day))"""))
    told: list[tuple[str, str, str]] = []

    async def send(engine: Any, kind: str, key: str, title: str, body: str, **k: Any) -> dict[str, Any]:
        told.append((kind, key, body))
        return {"sent": True}

    async def nap(s: float) -> None:
        return None

    monkeypatch.setattr(notify, "send", send)
    monkeypatch.setattr(W.asyncio, "sleep", nap)
    jl_link, spy_link = "https://www.johnlewis.com/-/p5552092", "https://pricespy.co.uk/x--p5774961"
    wish = {"key": "ko:5", "name": "Epson ET-8500", "query": "Epson ET-8500", "must": [], "max_price": 550.0,
            "links": [jl_link, spy_link, "https://www.currys.co.uk/x"]}  # fmt: skip

    async def go() -> None:
        engine = create_async_engine(DB, poolclass=NullPool)  # type: ignore[arg-type]
        try:
            async with httpx.AsyncClient() as c:
                # day 1: nothing at or under £550, and no earlier price to beat
                out = await W.check(engine, c, [wish], date(2026, 12, 20), supermarkets=False, record_last=False,
                                    reader=Fake({jl_link: 599.99, spy_link: 596.89}))  # fmt: skip
                assert out["matched"] == 2 and "Currys" in out["errors"] and not told
                # day 2: PriceSpy's lowest falls: the lowest yet, but not yet under £550
                await W.check(engine, c, [wish], date(2026, 12, 21), supermarkets=False, record_last=False,
                              reader=Fake({jl_link: 599.99, spy_link: 579.00}))  # fmt: skip
                assert told[-1][0] == "wishlist" and "lowest yet (was £596.89)" in told[-1][2] and "lowest of 7 shops" in told[-1][2]
                # day 3: John Lewis at £549: at or under your £550
                await W.check(engine, c, [wish], date(2026, 12, 22), supermarkets=False, record_last=False,
                              reader=Fake({jl_link: 549.00, spy_link: 579.00}))  # fmt: skip
                assert "£549.00 at John Lewis" in told[-1][2] and "under your £550" in told[-1][2]
            async with engine.connect() as conn:
                days = (await conn.execute(text("SELECT count(*) FROM wishlist_price WHERE item_key = 'ko:5'"))).scalar()
                spy = (await conn.execute(text("SELECT high, offers FROM wishlist_seen WHERE retailer = 'pricespy'"))).one()
            assert days == 6 and (float(spy.high), spy.offers) == (745.0, 7)
            best = W.summary(wish, await W.sightings(engine, wish))["best"]
            assert best["retailer"] == "johnlewis" and best["price"] == 549.0
        finally:
            await engine.dispose()
            with sync.begin() as conn:
                conn.execute(text("DROP TABLE IF EXISTS wishlist_seen, wishlist_price, app_setting"))
            sync.dispose()

    asyncio.run(go())
