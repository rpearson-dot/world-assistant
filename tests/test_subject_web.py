"""A website as a subject: its domain, its email protection, its registration (an organisation's or a sole trader's name
and address kept, a private person's not), its home page, and the other websites it shares an owner's details with."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

from app.modules.subject import resolve as R
from app.modules.subject.sources.web import normalise as N


def test_a_web_address_or_domain_is_a_website() -> None:
    assert N.domain_of("https://www.Example.co.uk/menu?x=1") == "example.co.uk"
    assert N.domain_of("shop.example.com") == "example.com"
    assert N.domain_of("example.org.uk") == "example.org.uk"
    for no in ("The Ivy", "a@example.com", "localhost", "192.168.1.1", "example", "http://"):
        assert N.domain_of(no) is None
    assert R.parse("web:example.co.uk") == ("web", "example.co.uk")
    assert R.parse("web:www.example.co.uk") is None and R.parse("web:not a domain") is None
    assert R.from_domain("example.co.uk")[0]["id"] == "web:example.co.uk" and R.from_domain("The Ivy") == []


def test_email_protection_is_read_from_spf_and_dmarc() -> None:
    s = N.spf(["v=spf1 include:spf.protection.outlook.com include:servers.mcsv.net -all", "other"])
    assert s["present"] and s["all"] == "fail" and s["senders"] == ["Microsoft 365", "Mailchimp"] and not s["problems"]
    weak = N.spf(["v=spf1 a mx ptr +all"])
    assert weak["all"] == "pass" and any("+all" in p for p in weak["problems"]) and any("ptr" in p for p in weak["problems"])
    assert not N.spf([])["present"]
    d = N.dmarc(["v=DMARC1; p=reject; rua=mailto:d@example.test"])
    assert d["policy"] == "reject" and d["reports"] and not d["problems"]
    mon = N.dmarc(["v=DMARC1; p=none"])
    assert mon["policy"] == "none" and len(mon["problems"]) == 2
    part = N.dmarc(["v=DMARC1; p=quarantine; pct=25; sp=none; rua=mailto:x@example.test"])
    assert any("25%" in p for p in part["problems"]) and any("Subdomains" in p for p in part["problems"])
    assert N.mail_grade(True, False, s, d, ["selector1"], True, True, True)[0] == "good"
    assert N.mail_grade(True, False, s, d, [], False, False, False)[0] == "fair"
    assert N.mail_grade(True, False, s, mon, ["k1"], False, False, False)[0] == "fair"
    assert N.mail_grade(True, False, N.spf([]), N.dmarc([]), [], False, False, False)[0] == "poor"
    assert N.mail_grade(False, True, N.spf(["v=spf1 -all"]), N.dmarc(["v=DMARC1; p=reject"]), [], False, False, False)[0] == "good"
    assert N.provider(N.MAIL, ["example-co-uk.mail.protection.outlook.com"]) == ["Microsoft 365"]
    assert N.provider(N.DNSHOST, ["ada.ns.cloudflare.com", "bob.ns.cloudflare.com"]) == ["Cloudflare"]


def _vc(*items: list[Any]) -> list[Any]:
    return ["vcard", [["version", {}, "text", "4.0"], *items]]


def test_the_registration_keeps_an_organisation_and_a_possible_person_apart() -> None:
    boot = {"services": [[["uk"], ["https://rdap.nominet.uk/uk/"]], [["com", "net"], ["https://rdap.verisign.com/com/v1/"]]]}
    assert N.rdap_base(boot, "example.co.uk") == "https://rdap.nominet.uk/uk/"
    assert N.rdap_base(boot, "example.com") == "https://rdap.verisign.com/com/v1/" and N.rdap_base(boot, "example.de") is None
    org = {"events": [{"eventAction": "registration", "eventDate": "2004-05-01T00:00:00Z"}, {"eventAction": "expiration", "eventDate": "2027-05-01T00:00:00Z"}],
           "entities": [{"roles": ["registrar"], "vcardArray": _vc(["fn", {}, "text", "Example Registrar Ltd"])},
                        {"roles": ["registrant"], "vcardArray": _vc(["fn", {}, "text", "Example Trading Limited"],
                                                                   ["adr", {"label": "1 High Street, Town, AB1 2CD"}, "text", ["", "", "", "", "", "", ""]])}],
           "nameservers": [{"ldhName": "NS1.EXAMPLE.TEST"}]}  # fmt: skip
    r = N.rdap(org)
    assert (r["registered"], r["expires"], r["registrar"]) == ("2004-05-01", "2027-05-01", "Example Registrar Ltd")
    assert r["registrant"] == "Example Trading Limited" and r["registrant_address"] == "1 High Street, Town, AB1 2CD"
    person = {"entities": [{"roles": ["registrant"], "vcardArray": _vc(["fn", {}, "text", "Person A"], ["adr", {"label": "2 Low Road"}, "text", []])}]}
    p = N.rdap(person)
    assert p["registrant"] is None and p["registrant_private"] and p["person_name"] == "Person A" and p["person_address"] == "2 Low Road"
    hidden = N.rdap({"entities": [{"roles": ["registrant"], "vcardArray": _vc(["fn", {}, "text", "REDACTED FOR PRIVACY"])}]})
    assert hidden["registrant"] is None and not hidden["registrant_private"] and hidden["person_name"] is None


def test_the_home_page_says_what_it_is_built_with_and_the_ids_that_tie_it_to_others() -> None:
    raw = {"title": "Example Bakery", "meta": {"generator": "WordPress 6.9"},
           "scripts": ["https://example.co.uk/wp-content/x.js", "https://www.googletagmanager.com/gtag/js?id=G-ABC1234XYZ", "https://js.stripe.com/v3"],
           "inline": ["gtag('config','G-ABC1234XYZ'); fbq('init', '123456789012345');"],
           "ld": [{"@type": "Bakery", "sameAs": ["https://www.instagram.com/examplebakery"]}],
           "links": [{"url": "https://facebook.com/examplebakery", "text": ""}, {"url": "https://example.co.uk/about", "text": ""}]}  # fmt: skip
    pg = N.page(raw, "example.co.uk")
    assert pg["platform"] == ["WordPress"] and "Google Analytics / Tag Manager" in pg["services"] and "Stripe" in pg["services"]
    assert pg["ids"] == ["G-ABC1234XYZ", "fb:123456789012345"]
    assert pg["social"] == ["https://www.instagram.com/examplebakery", "https://facebook.com/examplebakery"]
    assert N.trades(raw, pg)
    blog = {"ld": [{"@type": "Blog"}], "scripts": [], "inline": [], "links": []}
    assert not N.trades(blog, N.page(blog, "example.co.uk"))


class FakeWeb:
    def __init__(self, rdap: dict[str, Any]) -> None:
        self._rdap = rdap

    async def rdap(self, domain: str) -> dict[str, Any]:
        return self._rdap

    async def dns(self, domain: str) -> dict[str, Any]:
        return {"mx": ["0 example-co-uk.mail.protection.outlook.com"], "txt": ["v=spf1 include:spf.protection.outlook.com -all", "MS=ms123"],
                "dmarc": ["v=DMARC1; p=reject; rua=mailto:d@example.test"], "ns": ["a.ns.cloudflare.com"], "dkim": ["selector1"],
                "mta_sts": [], "tls_rpt": [], "bimi": [], "dnssec": False, "caa": [], "ptr": []}  # fmt: skip


class FakeSite:
    def __init__(self, page: dict[str, Any]) -> None:
        self._page = page

    async def home(self, url: str) -> dict[str, Any]:
        return {**self._page, "url": url}


def test_a_sole_traders_name_and_address_are_kept_only_when_the_site_is_their_business(monkeypatch: Any) -> None:
    person = {"entities": [{"roles": ["registrant"], "vcardArray": _vc(["fn", {}, "text", "Person A"], ["adr", {"label": "2 Low Road"}, "text", []])}]}
    shop = {"title": "Shop", "meta": {}, "scripts": ["https://cdn.shopify.com/x.js"], "inline": [], "ld": [], "links": []}
    blog = {"title": "Blog", "meta": {}, "scripts": [], "inline": [], "ld": [], "links": []}
    from app.modules.subject import plan_web as PW

    kept: list[Any] = []

    async def remember(engine: Any, domain: str, facts: list[Any]) -> list[dict[str, Any]]:
        kept.append(facts)
        return [{"kind": "registrant", "shown": "registrant Person A", "domain": "other.co.uk"}] if facts else []

    monkeypatch.setattr(PW, "_remember", remember)
    req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=None)))
    clients = SimpleNamespace(ch=None)
    _, _, f1, _ = asyncio.run(PW.about_website(req, "example.co.uk", web=FakeWeb(person), site=FakeSite(shop), clients=clients))
    t1 = [f["title"] for f in f1]
    assert "Registrant (trading through this website): Person A" in t1 and "Email: Microsoft 365" in t1
    assert "Email protection: good" in t1 and "DNS run by: Cloudflare" in t1 and "Has verified it uses: Microsoft 365" in t1
    assert ("registrant", "person a", "registrant Person A") in kept[0] and ("address", "2 low road", "registrant address 2 Low Road") in kept[0]
    share = next(f for f in f1 if f["title"].startswith("Shares"))
    assert share["subject"] == "web:other.co.uk"
    kept.clear()
    _, _, f2, _ = asyncio.run(PW.about_website(req, "example.co.uk", web=FakeWeb(person), site=FakeSite(blog), clients=clients))
    t2 = [f["title"] for f in f2]
    assert "Registrant: a private person (not shown)" in t2 and not any("Person A" in t for t in t2)
    assert kept == [[]] or kept == []  # nothing about them kept


def test_a_summary_report_groups_what_was_found_by_source() -> None:
    from datetime import UTC, datetime

    from app.modules.subject import report

    d = {"id": "web:example.co.uk", "name": "example.co.uk", "kind": "website", "text": "example.co.uk (website): 3 findings.",
         "findings": [{"source": "dns", "title": "Email protection: good", "text": "Forged email is rejected.", "conf": {"level": "high"}},
                      {"source": "dns", "title": "DMARC: p=reject", "text": "Enforced.", "conf": {"level": "high"}, "under": "Email protection: good"},
                      {"source": "rdap", "title": "Registered 2004-05-01", "text": "", "conf": {"level": "high"}, "url": "https://rdap.example.test/d",
                       "sources": ["rdap", "wikidata"]}],
         "problems": ["Its home page could not be read (robots.txt)."]}  # fmt: skip
    r = report.build(d, datetime(2026, 12, 7, 20, 0, tzinfo=UTC))
    assert [s["title"] for s in r["sections"]] == ["Domain registry (RDAP)", "DNS records"]
    assert r["sources"] == ["https://rdap.example.test/d"] and r["problems"]
    md = r["markdown"]
    assert md.startswith("# example.co.uk") and "## DNS records" in md and "  - **DMARC: p=reject** Enforced. _(high)_" in md
    assert "confirmed by rdap, wikidata" in md and "## Not available" in md and "2026-12-07 20:00" in md


def test_the_report_page_is_served_and_builds_no_html_from_data() -> None:
    from app.modules.subject.report_page import PAGE

    script = PAGE.split("<script>")[1]
    assert "innerHTML" not in script and "textContent" in script


def test_websites_that_share_a_registrant_or_an_id_find_each_other() -> None:
    import importlib
    import os

    import pytest
    import sqlalchemy as sa
    from sqlalchemy import text as sql

    url = os.environ.get("WA_TEST_DATABASE_URL")
    if not url:
        pytest.skip("needs WA_TEST_DATABASE_URL")
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.subject import plan_web as PW

    mig = importlib.import_module("migrations.versions.0096_web_fact")
    sync = sa.create_engine(url)
    with sync.begin() as conn:
        conn.execute(sql("DROP TABLE IF EXISTS web_fact"))
        mig.op = Operations(MigrationContext.configure(conn))  # type: ignore[attr-defined]
        mig.upgrade()

    async def go() -> tuple[Any, Any, Any]:
        engine = create_async_engine(url)
        try:
            a = await PW._remember(engine, "a.example", [("registrant", "example trading ltd", "registrant Example Trading Ltd"), ("id", "GTM-AAAAA", "Google Tag Manager container GTM-AAAAA")])
            b = await PW._remember(engine, "b.example", [("id", "GTM-AAAAA", "Google Tag Manager container GTM-AAAAA")])
            c = await PW._remember(engine, "c.example", [("registrant", "example trading ltd", "registrant Example Trading Ltd")])
            return a, b, c
        finally:
            await engine.dispose()

    try:
        a, b, c = asyncio.run(go())
    finally:
        with sync.begin() as conn:
            conn.execute(sql("DROP TABLE IF EXISTS web_fact"))
        sync.dispose()
    assert a == []  # the first seen has nobody to share with yet
    assert b == [{"kind": "id", "shown": "Google Tag Manager container GTM-AAAAA", "domain": "a.example"}]
    assert c == [{"kind": "registrant", "shown": "registrant Example Trading Ltd", "domain": "a.example"}]


def test_a_subject_is_kept_so_its_report_does_not_ask_every_source_again(monkeypatch: Any) -> None:
    import asyncio

    import httpx
    from fastapi import FastAPI

    from app.auth import require_token
    from app.modules.subject import subject as S
    from app.ratelimit import RateLimitExceeded

    class Redis:
        def __init__(self) -> None:
            self.d: dict[str, Any] = {}

        async def get(self, k: str) -> Any:
            return self.d.get(k)

        async def set(self, k: str, v: Any, ex: int | None = None) -> None:
            self.d[k] = v

    built: list[str] = []
    busy = {"now": False}

    async def build(request: Any, sid: str) -> dict[str, Any]:
        if busy["now"]:
            raise RateLimitExceeded("no slot for wa:ratelimit:wikidata within 30s")
        built.append(sid)
        return {"id": sid, "kind": "work", "name": "A Baking Show", "text": "A television series.", "problems": [],
                "findings": [{"source": "wikidata", "title": "Television series", "text": "", "conf": {"level": "high"}}]}  # fmt: skip

    monkeypatch.setattr(S, "_build_graph", build)
    app = FastAPI()
    app.state.redis = Redis()
    app.include_router(S.router)
    app.dependency_overrides[require_token] = lambda: None

    async def go() -> None:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
            assert (await c.get("/v1/subject/graph", params={"id": "wd:Q12345"})).json()["name"] == "A Baking Show"
            r = await c.get("/v1/subject/report", params={"id": "wd:Q12345"})
            assert r.status_code == 200 and "Television series" in r.json()["markdown"]
            assert built == ["wd:Q12345"]  # the report used what the graph had just found
            busy["now"] = True
            assert (await c.get("/v1/subject/graph", params={"id": "wd:Q12345"})).status_code == 200  # still kept
            r = await c.get("/v1/subject/graph", params={"id": "wd:Q12345", "fresh": "true"})
            assert r.status_code == 503 and "Try again in a minute" in r.json()["detail"]  # busy: said plainly, not a crash

    asyncio.run(go())
