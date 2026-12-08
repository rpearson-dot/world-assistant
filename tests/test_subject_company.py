"""A company's listing and group: where its shares trade (Wikidata, by its own item), its LEI with its parents and
subsidiaries (GLEIF, by LEI or company number, never by name), and a delayed share price (with a key)."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from app.modules.subject import resolve as R
from app.modules.subject.sources.markets import normalise as MN
from app.modules.subject.sources.wikidata import normalise as WN

LEI_A, LEI_P, LEI_K = "213800AAAAAAAAAAAA11", "213800PPPPPPPPPPPP22", "549300KKKKKKKKKKKK33"


def _rec(lei: str, name: str, juris: str = "GB", number: str = "", status: str = "ISSUED") -> dict[str, Any]:
    return {"id": lei, "attributes": {"entity": {"legalName": {"name": name}, "status": "ACTIVE", "jurisdiction": juris, "registeredAs": number,
            "legalAddress": {"addressLines": ["1 High Street"], "city": "LONDON", "postalCode": "EC1A 1AA", "country": "GB"}},
            "registration": {"status": status, "initialRegistrationDate": "2013-09-13T00:00:00Z", "nextRenewalDate": "2027-09-13T00:00:00Z"}}}  # fmt: skip


def test_an_lei_is_a_subject_of_its_own() -> None:
    assert R.parse("lei:" + LEI_A) == ("lei", LEI_A) and R.parse("lei:short") is None
    assert R.from_lei(LEI_A.lower())[0]["id"] == "lei:" + LEI_A and R.from_lei("Example Ltd") == []


def test_listings_are_read_with_their_tickers() -> None:
    raw = {"entities": {"Q1": {"claims": {
        "P414": [{"mainsnak": {"datavalue": {"value": {"id": "Q171240"}}}, "qualifiers": {"P249": [{"datavalue": {"value": "EXA"}}]}, "rank": "normal"},
                 {"mainsnak": {"datavalue": {"value": {"id": "Q13677"}}}, "qualifiers": {"P249": [{"datavalue": {"value": "EXA"}}],
                  "P582": [{"datavalue": {"value": {"time": "+2019-01-01T00:00:00Z"}}}]}, "rank": "normal"},
                 {"mainsnak": {"datavalue": {"value": {"id": "Q82059"}}}, "rank": "deprecated"}],
        "P1278": [{"mainsnak": {"datavalue": {"value": LEI_A}}, "rank": "normal"}],
        "P946": [{"mainsnak": {"datavalue": {"value": "GB00B0000001"}}, "rank": "normal"}]}}}}  # fmt: skip
    ent = WN.parse_entity(raw, "Q1")
    assert WN.listings(ent) == [{"exchange": "Q171240", "ticker": "EXA", "current": True, "since": None, "until": None},
                                {"exchange": "Q13677", "ticker": "EXA", "current": False, "since": None, "until": "2019"}]  # fmt: skip
    assert WN.lei_of(ent) == LEI_A and WN.isins(ent) == ["GB00B0000001"]
    assert MN.mic_of("London Stock Exchange") == "XLON" and MN.mic_of("NASDAQ") == "XNAS" and MN.mic_of("Bourse de Nowhere") is None


def test_prices_are_shown_in_pounds_and_by_change() -> None:
    q = MN.alpha_quote({"Global Quote": {"01. symbol": "EXA.LON", "05. price": "1234.5000", "07. latest trading day": "2026-12-07",
                                         "09. change": "6.4", "10. change percent": "0.5212%"}}, "XLON")  # fmt: skip
    assert q["currency"] == "GBX" and MN.quote_words(q) == "£12.35, up 0.52% on the day"
    t = MN.twelve_quote({"symbol": "EXA", "close": "101.10", "currency": "USD", "percent_change": "-1.2", "datetime": "2026-12-07"}, "XNAS")
    assert MN.quote_words(t) == "$101.10, down 1.20% on the day"
    assert MN.alpha_quote({"Global Quote": {}}, "XLON") == {} and MN.money(1500, "CHF") == "1,500.00 CHF"


def test_gleif_is_asked_by_number_and_lei_only() -> None:
    from app.modules.subject.sources.markets.client import Gleif

    asked: list[str] = []

    def handle(req: httpx.Request) -> httpx.Response:
        asked.append(str(req.url))
        p = req.url.path
        if p == "/api/v1/lei-records" and req.url.params.get("filter[entity.registeredAs]") == "01234567":
            return httpx.Response(200, json={"data": [_rec(LEI_A, "EXAMPLE PLC", number="01234567")]})
        if p.endswith("/direct-parent"):
            return httpx.Response(200, json={"data": _rec(LEI_P, "EXAMPLE HOLDINGS INC", "US-DE", "4808491")})
        if p.endswith("/ultimate-parent"):
            return httpx.Response(404, json={"errors": []})
        if p.endswith("/direct-children"):
            return httpx.Response(200, json={"data": [_rec(LEI_K, "EXAMPLE SERVICES LIMITED", number="7654321")], "meta": {"pagination": {"total": 12}}})
        return httpx.Response(404, json={})

    async def go() -> Any:
        async with Gleif(transport=httpx.MockTransport(handle)) as g:
            return await g.by_number("01234567"), await g.parent(LEI_A), await g.parent(LEI_A, "ultimate"), await g.children(LEI_A), await g.record("bad")

    rec, parent, top, (kids, total), bad = asyncio.run(go())
    assert rec["lei"] == LEI_A and rec["address"] == "1 High Street, LONDON, EC1A 1AA, GB" and rec["since"] == "2013-09-13"
    assert parent["name"] == "EXAMPLE HOLDINGS INC" and top == {} and total == 12 and kids[0]["name"] == "EXAMPLE SERVICES LIMITED"
    assert MN.ch_number(kids[0]) == "07654321" and MN.ch_number(parent) is None and bad == {}
    assert all("Example" not in u and "EXAMPLE" not in u for u in asked)  # never by name


def test_the_price_service_that_covers_the_exchange_is_asked_and_the_key_is_never_shown() -> None:
    from app.modules.subject.sources.markets.client import MarketsError, Prices

    asked: list[str] = []

    def handle(req: httpx.Request) -> httpx.Response:
        asked.append(req.url.host + " " + (req.url.params.get("symbol") or ""))
        if req.url.host == "api.twelvedata.com":
            if req.url.params.get("mic_code") == "XLON":
                return httpx.Response(200, json={"code": 403, "message": "plan", "status": "error"})
            return httpx.Response(200, json={"symbol": "EXA", "close": "10", "currency": "USD", "percent_change": "0"})
        if req.url.params.get("symbol") == "OUT.LON":
            return httpx.Response(200, json={"Information": "rate limit"})
        return httpx.Response(200, json={"Global Quote": {"05. price": "250", "10. change percent": "1%"}})

    async def go() -> Any:
        async with Prices(alpha_key="SECRET-A", twelve_key="SECRET-T", transport=httpx.MockTransport(handle)) as p:
            lon, us = await p.quote("EXA", "XLON"), await p.quote("EXA", "XNAS")
            try:
                await p.quote("OUT", "XLON")
                err = ""
            except MarketsError as exc:
                err = str(exc)
            return lon, us, err

    lon, us, err = asyncio.run(go())
    assert lon["source"] == "Alpha Vantage" and MN.quote_words(lon) == "£2.50, up 1.00% on the day"
    assert us["source"] == "Twelve Data" and asked[:2] == ["www.alphavantage.co EXA.LON", "api.twelvedata.com EXA"]
    assert "allowance" in err and "SECRET" not in err


class FakeWd:
    def __init__(self, ent: dict[str, Any]) -> None:
        self._ent = ent

    async def find(self, prop: str, value: str, limit: int = 5) -> list[str]:
        return [self._ent["id"]] if (prop, value) in (("P2622", "01234567"), ("P1278", LEI_A)) else []

    async def entities(self, ids: list[str]) -> dict[str, Any]:
        return {self._ent["id"]: self._ent}

    async def labels(self, ids: list[str]) -> dict[str, str]:
        return {"Q171240": "London Stock Exchange", "Q13677": "New York Stock Exchange"}


class FakeGleif:
    async def record(self, lei: str) -> dict[str, Any]:
        return MN.gleif_entity(_rec(LEI_A, "EXAMPLE PLC", number="01234567")) if lei == LEI_A else {}

    async def by_number(self, number: str, country: str = "GB") -> dict[str, Any]:
        return await self.record(LEI_A) if number == "01234567" else {}

    async def parent(self, lei: str, which: str = "direct") -> dict[str, Any]:
        return MN.gleif_entity(_rec(LEI_P, "EXAMPLE HOLDINGS INC", "US-DE", "4808491")) if which == "direct" else {}

    async def children(self, lei: str, size: int = 10) -> tuple[list[dict[str, Any]], int]:
        return [MN.gleif_entity(_rec(LEI_K, "EXAMPLE SERVICES LIMITED", number="7654321"))], 1


class FakePrices:
    ready = True

    async def quote(self, ticker: str, mic: str) -> dict[str, Any]:
        return {"price": 1234.5, "change_pct": 0.5, "currency": "GBX", "at": "2026-12-07", "source": "Alpha Vantage"}


ENT = {"id": "Q1", "label": "Example plc", "claims": {"P414": [{"value": "Q171240", "ticker": "EXA", "start": "2001", "end": None, "rank": "normal"},
                                                              {"value": "Q13677", "ticker": "EXA", "start": None, "end": "2019", "rank": "normal"}],
                                                      "P2622": [{"value": "01234567"}]}}  # fmt: skip


def test_a_company_shows_where_it_is_listed_its_price_and_its_group() -> None:
    from app.modules.subject.plan_company import Markets, company_markets

    found, problems = asyncio.run(company_markets(FakeWd(ENT), Markets(gleif=FakeGleif(), prices=FakePrices()), ch_number="01234567", link_item=True))
    t = {f["title"]: f for f in found}
    assert t["On Wikidata: Example plc"]["subject"] == "wd:Q1"
    assert "Listed on London Stock Exchange as EXA" in t and "Was listed on New York Stock Exchange as EXA" in t
    price = t["Share price (EXA): £12.35, up 0.50% on the day"]
    assert price["under"] == "Listed on London Stock Exchange as EXA" and "Not advice" in price["text"] and price["source"] == "prices"
    assert t[f"LEI: {LEI_A}"]["url"].endswith(LEI_A) and "found by its company number" in t[f"LEI: {LEI_A}"]["text"]
    assert t["Parent company: EXAMPLE HOLDINGS INC"]["subject"] == "lei:" + LEI_P
    assert t["Subsidiary: EXAMPLE SERVICES LIMITED"]["subject"] == "ch:07654321" and not problems


def test_without_a_price_key_it_says_which_key_to_add() -> None:
    from app.modules.subject.plan_company import Markets, company_markets

    found, _ = asyncio.run(company_markets(FakeWd(ENT), Markets(gleif=FakeGleif()), ent=ENT))
    listed = next(f for f in found if f["title"] == "Listed on London Stock Exchange as EXA")
    assert "Alpha Vantage or Twelve Data key" in listed["text"] and not any(f["source"] == "prices" for f in found)


def test_an_lei_opens_its_register_entry_and_wikidata_item() -> None:
    from app.modules.subject.plan_company import Markets, about_lei

    name, props, found, _ = asyncio.run(about_lei(FakeWd(ENT), Markets(gleif=FakeGleif()), LEI_A))
    t = {f["title"]: f for f in found}
    assert name == "EXAMPLE PLC" and props["url"].endswith(LEI_A)
    assert t["Companies House number: 01234567"]["subject"] == "ch:01234567" and t["On Wikidata: Example plc"]["subject"] == "wd:Q1"
    assert "Listed on London Stock Exchange as EXA" in t
    _, _, none, why = asyncio.run(about_lei(FakeWd(ENT), Markets(gleif=FakeGleif()), LEI_K))
    assert none == [] and why == ["GLEIF has no entity with that LEI."]
