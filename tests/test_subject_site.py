"""Reading a company's own website: what is taken from a page, and the limits on fetching it."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app.modules.subject import plan as PL
from app.modules.subject.sources.site import normalise as N
from app.modules.subject.sources.site.client import Site, SiteError
from app.modules.subject.sources.wikidata import normalise as WN

LD = {"@context": "https://schema.org", "@graph": [
    {"@type": "Restaurant", "name": "The Ivy Bloomsbury", "url": "https://x.example/bloomsbury", "address": {"streetAddress": "1 High St", "addressLocality": "London", "postalCode": "WC1A 1AA"},
     "geo": {"latitude": 51.52, "longitude": -0.12}, "hasMenu": "https://x.example/menus/bloomsbury.pdf"},
    {"@type": ["Restaurant", "FoodEstablishment"], "name": "The Ivy Canary Wharf", "address": {"streetAddress": "2 Quay", "postalCode": "E14 5AB"}},
    {"@type": "Restaurant", "name": "The Ivy Bloomsbury", "address": {"streetAddress": "1 High St", "postalCode": "WC1A 1AA"}},  # a repeat
    {"@type": "Restaurant", "name": "No address"},
    {"@type": "WebSite", "name": "X"}]}
HOME = f"""<html><head><script type="application/ld+json">{json.dumps(LD)}</script></head><body>
<a href="/our-restaurants">Our restaurants</a> <a href="/menus">Menus</a> <a href="https://x.example/services/spa">Services</a> <a href="mailto:a@b.c">mail</a>
<a href="javascript:void(0)">x</a></body></html>"""


def test_a_page_gives_its_branches_menus_and_the_page_of_locations() -> None:
    page = N.parse_page(HOME, "https://x.example/")
    b = N.branches(page["ld"])
    assert [x["name"] for x in b] == ["The Ivy Bloomsbury", "The Ivy Canary Wharf"]  # the repeat and the one with no address are left out
    assert b[0]["lat"] == 51.52 and b[1]["lat"] is None and b[1]["postcode"] == "E14 5AB"
    assert [m["url"] for m in N.menus_in_ld(page["ld"])] == ["https://x.example/menus/bloomsbury.pdf"]
    picks = N.pick_links(page["links"], "https://x.example/")
    assert picks["locations"] == "https://x.example/our-restaurants"
    assert [m["url"] for m in picks["menus"]] == ["https://x.example/menus", "https://x.example/services/spa"]
    assert all(ln["url"].startswith("http") for ln in page["links"])  # mailto and javascript links are dropped


def test_a_page_with_no_structured_list_gives_no_branches_and_broken_markup_is_survived() -> None:
    page = N.parse_page('<a href="/x">Locations</a><script type="application/ld+json">{not json</script><p>', "https://y.example/")
    assert N.branches(page["ld"]) == [] and N.pick_links(page["links"], "https://y.example/")["locations"] == "https://y.example/x"


def test_wikipedia_infobox_locations_are_read_only_when_they_start_with_a_number() -> None:
    assert WN.parse_locations("{{Infobox company\n| num_locations = 46 (2023)<ref>x</ref>\n}}") == {"count": 46, "plus": False, "year": "2023", "key": "num_locations"}
    assert WN.parse_locations("| num_locations = {{increase}} 1,200+")["count"] == 1200
    assert WN.parse_locations("| locations = [[London]], [[Leeds]]") is None
    assert WN.parse_locations("<!-- a comment\nover two lines -->\n| num_locations = 7<ref>a\nb</ref>")["count"] == 7  # comments and references can span lines


def routes(pages: dict[str, tuple[int, str]]) -> httpx.MockTransport:
    seen: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(str(req.url))
        code, body = pages.get(str(req.url), (404, ""))
        return httpx.Response(code, text=body, headers={"content-type": "text/plain" if req.url.path == "/robots.txt" else "text/html"})

    t = httpx.MockTransport(handler)
    t.seen = seen  # type: ignore[attr-defined]
    return t


async def public(host: str) -> list[str]:
    return ["93.184.216.34"]


async def test_a_site_is_read_for_its_branches_and_menus_and_the_answer_is_kept() -> None:
    t = routes({"https://x.example/robots.txt": (404, ""), "https://x.example/": (200, HOME)})

    class Redis:
        def __init__(self) -> None:
            self.d: dict[str, str] = {}

        async def get(self, k: str) -> str | None:
            return self.d.get(k)

        async def set(self, k: str, v: str, ex: int) -> None:
            self.d[k] = v

    r = Redis()
    async with Site(redis=r, transport=t, resolve=public) as s:
        got = await s.read("https://x.example/")
        again = await s.read("https://x.example/")
    assert [b["name"] for b in got["branches"]] == ["The Ivy Bloomsbury", "The Ivy Canary Wharf"] and got["locations_page"] == "https://x.example/our-restaurants"
    assert again["cached"] and len(t.seen) == 2  # robots.txt and the home page, once: a week's answer is kept  # type: ignore[attr-defined]


async def test_with_no_branches_on_the_home_page_the_locations_page_is_read() -> None:
    home = '<a href="/find-us">Find us</a><a href="/menu">Menu</a>'
    loc = f'<script type="application/ld+json">{json.dumps(LD)}</script>'
    t = routes({"https://x.example/robots.txt": (404, ""), "https://x.example/": (200, home), "https://x.example/find-us": (200, loc)})
    async with Site(transport=t, resolve=public) as s:
        got = await s.read("https://x.example/")
    assert len(got["branches"]) == 2 and got["pages"] == ["https://x.example/", "https://x.example/find-us"] and got["menus"][0]["url"] == "https://x.example/menu"


async def test_a_site_that_asks_not_to_be_read_is_not_read() -> None:
    t = routes({"https://x.example/robots.txt": (200, "User-agent: *\nDisallow: /"), "https://x.example/": (200, HOME)})
    async with Site(transport=t, resolve=public) as s:
        with pytest.raises(SiteError, match="robots"):
            await s.read("https://x.example/")
    assert "https://x.example/" not in t.seen  # type: ignore[attr-defined]


async def test_a_server_error_on_robots_means_do_not_read() -> None:
    t = routes({"https://x.example/robots.txt": (503, ""), "https://x.example/": (200, HOME)})
    async with Site(transport=t, resolve=public) as s:
        with pytest.raises(SiteError, match="robots.txt could not be read"):
            await s.read("https://x.example/")


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://192.168.1.10/", "http://[::1]/", "http://169.254.169.254/latest", "https://user:pw@x.example/", "ftp://x.example/", "https://x.example:8443/", "file:///etc/passwd"])
async def test_a_private_or_odd_address_is_never_fetched(url: str) -> None:
    t = routes({})
    async with Site(transport=t, resolve=public) as s:
        with pytest.raises(SiteError):
            await s.read(url)
    assert not t.seen  # type: ignore[attr-defined]


async def test_a_name_that_resolves_to_a_private_address_and_a_redirect_into_one_are_refused() -> None:
    async def inside(host: str) -> list[str]:
        return ["10.0.0.5"]

    async with Site(transport=routes({}), resolve=inside) as s:
        with pytest.raises(SiteError, match="public"):
            await s.read("https://sneaky.example/")

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(302, headers={"location": "http://localhost/admin"})

    async def by_name(host: str) -> list[str]:
        return ["127.0.0.1"] if host == "localhost" else ["93.184.216.34"]

    async with Site(transport=httpx.MockTransport(handler), resolve=by_name) as s:
        with pytest.raises(SiteError, match="public"):
            await s.read("https://x.example/")


class FakeSite:
    def __init__(self, result: dict[str, Any] | None = None, error: str | None = None) -> None:
        self.result, self.error = result, error

    async def read(self, url: str) -> dict[str, Any]:
        if self.error:
            raise SiteError(self.error)
        assert self.result
        return self.result


def test_the_sites_answer_becomes_findings_with_links_and_a_count_beside_the_others() -> None:
    got = PL.site_findings({"url": "https://www.x.example/", "pages": [], "locations_page": "https://www.x.example/our-restaurants", "menus": [{"text": "Menus", "url": "https://www.x.example/menus"}],
                            "branches": [{"name": "The Ivy Bloomsbury", "street": "1 High St", "locality": "London", "postcode": "WC1A 1AA", "lat": 51.52, "lon": -0.12, "url": None},
                                         {"name": "The Ivy Canary Wharf", "street": "2 Quay", "locality": "", "postcode": "E14 5AB", "lat": None, "lon": None, "url": "https://www.x.example/cw"}]})
    assert got[0]["title"] == "Locations listed on www.x.example: 2" and got[0]["url"] == "https://www.x.example/our-restaurants"
    assert got[1]["url"] == "/here?lat=51.52000&lon=-0.12000" and got[2]["url"] == "https://www.x.example/cw"
    assert got[-1]["title"] == "Menu or services: Menus" and got[-1]["url"] == "https://www.x.example/menus"
    none = PL.site_findings({"url": "https://y.example/", "pages": [], "locations_page": None, "menus": [], "branches": []})
    assert none[0]["title"].startswith("No list of locations found")
    only_page = PL.site_findings({"url": "https://y.example/", "pages": [], "locations_page": "https://y.example/find", "menus": [], "branches": []})
    assert only_page[0]["url"] == "https://y.example/find" and "open it" in only_page[0]["text"]


def test_the_wikipedia_count_is_shown_with_its_year_and_its_link() -> None:
    f = PL.infobox_finding({"count": 46, "plus": True, "year": "2023", "key": "num_locations"}, "https://en.wikipedia.org/wiki/The_Ivy")
    assert f and f["title"] == "Locations (Wikipedia infobox): 46+ (2023)" and f["url"].endswith("The_Ivy")
    assert PL.infobox_finding(None, None) is None


class OrgWd:
    """A Wikidata item for a chain: an article, a website, and an infobox."""

    def __init__(self, box: dict[str, Any] | None) -> None:
        self.box = box
        self.ent = {"id": "Q1", "label": "The Ivy", "description": "restaurant chain", "instance_of": ["Q2"], "article": "The Ivy", "coords": None,
                    "claims": {"P856": [{"value": "https://www.x.example/", "start": None, "end": None}], "P159": [{"value": "Q9", "start": None, "end": None}]}}

    async def entity(self, qid: str) -> dict[str, Any]:
        return self.ent

    async def labels(self, ids: list[str]) -> dict[str, str]:
        return {i: "label " + i for i in ids}

    async def summary(self, title: str) -> dict[str, str]:
        return {"text": "A chain.", "url": "https://en.wikipedia.org/wiki/The_Ivy"}

    async def infobox(self, title: str) -> dict[str, Any] | None:
        return self.box


async def test_an_organisation_shows_wikipedia_and_its_own_site_side_by_side_and_one_failing_loses_only_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_osm(name: str, near: Any = None) -> list[Any]:
        return []

    monkeypatch.setattr(PL, "branches", no_osm)
    site = FakeSite({"url": "https://www.x.example/", "pages": [], "locations_page": None, "menus": [{"text": "Menu", "url": "https://www.x.example/menu"}], "branches": []})
    _n, kind, _p, found, _pr = await PL.about_item(OrgWd({"count": 46, "plus": False, "year": "2023", "key": "num_locations"}), "Q1", site)
    titles = [f["title"] for f in found]
    assert kind == "organisation" and "Locations (Wikipedia infobox): 46 (2023)" in titles and any(t.startswith("No list of locations found") for t in titles)
    assert any(f["url"] == "https://www.x.example/menu" for f in found)
    _n, _k, _p, found, _pr = await PL.about_item(OrgWd(None), "Q1", FakeSite(error="robots.txt could not be read, so the site was not read"))
    assert any(f["title"] == "The company's website could not be read" for f in found) and any(f["title"] == "Summary" for f in found)
