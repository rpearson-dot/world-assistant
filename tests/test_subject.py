"""Tell me about: resolving what is meant, the Wikidata rules for people, and the graph a subject becomes."""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from app.assistant_base import ToolError
from app.modules.subject import graph as G
from app.modules.subject import plan as PL
from app.modules.subject import resolve as R
from app.modules.subject import tools as ST
from app.modules.subject.sources.wikidata import normalise as WN


def _claim(value: Any, **q: Any) -> dict[str, Any]:
    snak = {
        "snaktype": "value",
        "datavalue": {"type": "wikibase-entityid", "value": {"id": value}}
        if str(value).startswith("Q")
        else {"type": "string", "value": value},
    }
    return {"mainsnak": snak, "qualifiers": {}}


def _entity(
    qid: str, label: str, desc: str, claims: dict[str, list[Any]], article: str | None = "Someone"
) -> dict[str, Any]:
    e: dict[str, Any] = {
        "labels": {"en": {"value": label}},
        "descriptions": {"en": {"value": desc}},
        "claims": claims,
        "sitelinks": {},
    }
    if article:
        e["sitelinks"] = {"enwiki": {"title": article}}
    return {"entities": {qid: e}}


PERSON = _entity("Q1", "A. Politician", "British politician",
                 {"P31": [_claim("Q5")], "P106": [_claim("Q82955")], "P102": [_claim("Q9")],
                  "P21": [_claim("Q6581097")], "P140": [_claim("Q3333")], "P91": [_claim("Q1")], "P569": [_claim("1970-01-01")]})  # fmt: skip


def test_a_person_has_only_the_allowlisted_public_facts_and_never_the_sensitive_ones() -> None:
    ent = WN.parse_entity(PERSON, "Q1")
    assert WN.kind_of(ent) == "person"
    assert set(ent["claims"]) == {"P106", "P102"}  # not gender, religion, orientation or birth date
    out = WN.facts(ent, "person", {"Q82955": "politician", "Q9": "a party"})
    assert {f["what"] for f in out} == {"occupation", "political party"}


def test_a_human_without_an_english_wikipedia_article_is_private_and_not_shown() -> None:
    ent = WN.parse_entity(
        _entity("Q2", "J. Bloggs", "man", {"P31": [_claim("Q5")]}, article=None), "Q2"
    )
    assert WN.kind_of(ent) == "private"


def test_subject_ids_say_what_they_are_and_reject_the_rest() -> None:
    assert R.parse("ch:01234567") == ("ch", "01234567")
    assert R.parse("cc:123456") == ("cc", "123456")
    assert R.parse("wd:Q42") == ("wd", "Q42")
    assert R.parse(R.place_id(51.5, -0.08, "London Bridge")) == (
        "place",
        (51.5, -0.08, "London Bridge"),
    )
    for bad in ("ch:1", "place:91,0:x", "wd:42", "anything", "ch:0123456'; DROP"):
        assert R.parse(bad) is None


def test_a_subject_becomes_a_node_with_findings_whose_links_carry_the_confidence() -> None:
    fs = [
        G.finding(
            "enrich", "Owned land", "text", conf={"level": "high", "reasons": ["register entry"]}
        ),
        G.finding("buzz", "Talk", "t", conf={"level": "low", "reasons": ["few accounts"]}),
        G.finding("here:roads", "Roads", "r"),
    ]
    g = G.build(
        "ch:01234567",
        "organisation",
        "Acme Ltd",
        fs,
        linked={
            "nodes": [{"key": "4:x:1", "label": "Place", "id": "p", "name": "Epsom", "props": {}}],
            "edges": [],
            "same": ["4:x:1"],
        },
    )
    assert g["nodes"][0]["label"] == "Subject" and len(g["nodes"]) == 5
    levels = {e["props"]["source"]: e["props"]["level"] for e in g["edges"] if e["type"] == "ABOUT"}
    assert levels == {"enrich": "high", "buzz": "low", "here:roads": "unrated"}
    assert any(e["type"] == "IS" for e in g["edges"])
    keys = {n["key"] for n in g["nodes"]}
    assert all(e["from"] in keys and e["to"] in keys for e in g["edges"])
    assert "low or unrated" in G.summary("Acme Ltd", "organisation", fs, [])


class FakeWd:
    def __init__(self, doc: dict[str, Any], qid: str) -> None:
        self.ent, self.calls = WN.parse_entity(doc, qid), []

    async def entity(self, qid: str) -> dict[str, Any]:
        return self.ent

    async def labels(self, ids: list[str]) -> dict[str, str]:
        return {i: "label " + i for i in ids}

    async def summary(self, title: str) -> dict[str, str]:
        return {"text": "A politician. Born somewhere.", "url": "https://en.wikipedia.org/wiki/X"}

    async def infobox(self, title: str) -> None:
        return None

    async def search(self, q: str, limit: int = 5) -> list[dict[str, Any]]:
        return [{"id": "Q1", "label": "A. Politician", "description": "British politician"}]


async def test_a_public_figure_gets_a_summary_and_facts_with_credit_and_no_chatter_lookup() -> None:
    name, kind, props, found, problems = await PL.about_item(FakeWd(PERSON, "Q1"), "Q1")
    assert (name, kind, problems) == ("A. Politician", "person", [])
    assert {f["source"] for f in found} == {"wikipedia", "wikidata"}
    assert any("(Wikipedia)" in f["text"] for f in found) and props["url"]


async def test_a_private_individual_gives_nothing() -> None:
    doc = _entity("Q2", "J. Bloggs", "man", {"P31": [_claim("Q5")]}, article=None)
    _name, kind, _props, found, problems = await PL.about_item(FakeWd(doc, "Q2"), "Q2")
    assert kind == "private" and found == [] and "private" in problems[0]


@pytest.fixture
def app_with_fakes(monkeypatch: pytest.MonkeyPatch) -> Any:
    from fastapi import FastAPI

    from app.auth import require_token
    from app.modules.enrich import enrich as E
    from app.modules.subject import subject as SJ

    @asynccontextmanager
    async def wd(redis: Any) -> Any:
        yield FakeWd(PERSON, "Q1")

    @asynccontextmanager
    async def clients(redis: Any, settings: Any = None) -> Any:
        yield SimpleNamespace(ch=None, cc=None)

    async def cands(request: Any, q: str) -> list[dict[str, str]]:
        return R.from_wikidata(await FakeWd(PERSON, "Q1").search(q)) + [
            R.candidate(
                "ch:01234567", "organisation", "Politician Ltd", "active", "Companies House"
            )
        ]

    monkeypatch.setattr(SJ, "open_wikidata", wd)
    monkeypatch.setattr(E, "open_clients", clients)
    monkeypatch.setattr(SJ, "candidates", cands)
    app = FastAPI()
    app.state.engine, app.state.redis = None, None
    app.include_router(SJ.router)
    app.dependency_overrides[require_token] = lambda: None
    return app


async def test_resolve_lists_typed_candidates_and_graph_draws_the_chosen_one(
    app_with_fakes: Any,
) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app_with_fakes), base_url="http://t"
    ) as c:
        r = (await c.get("/v1/subject/resolve", params={"q": "politician"})).json()
        assert [x["id"] for x in r["candidates"]] == ["wd:Q1", "ch:01234567"]
        g = (await c.get("/v1/subject/graph", params={"id": "wd:Q1"})).json()
        assert g["kind"] == "person" and g["nodes"][0]["label"] == "Subject" and len(g["nodes"]) > 2
        assert all(e["props"]["level"] in ("high", "medium", "low") for e in g["edges"])
        assert (await c.get("/v1/subject/graph", params={"id": "nonsense"})).status_code == 422
        assert (await c.get("/v1/subject/resolve", params={"q": ""})).status_code == 422


async def test_the_assistant_asks_which_when_unsure_and_answers_when_it_is_clear(
    app_with_fakes: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    req = SimpleNamespace(app=app_with_fakes)
    with pytest.raises(ToolError):
        await ST.tell_me_about_tool(req, {"what": "x"})
    got = await ST.tell_me_about_tool(req, {"what": "politician"})
    assert "Which do you mean" in got["text"] and len(got["data"]["candidates"]) == 2
    done = await ST.tell_me_about_tool(req, {"what": "politician", "id": "wd:Q1"})
    assert done["data"]["kind"] == "person" and done["data"]["findings"]


def test_a_kind_of_thing_on_the_end_of_a_name_is_dropped_when_nothing_matched() -> None:
    assert R.loosen("The IVY restaurant") == "The IVY"
    assert R.loosen("Red Lion pub") == "Red Lion"
    assert R.loosen("restaurant") == "restaurant"  # never to nothing
    assert R.loosen("The Ivy") == "The Ivy"


async def test_nothing_found_is_tried_again_without_the_kind_of_thing(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from app.modules.subject import subject as SJ

    asked: list[str] = []

    async def fake_places(q: str, limit: int = 4) -> list[Any]:
        asked.append(q)
        return [SimpleNamespace(lat=51.5, lon=-0.1, label="The Ivy, Bloomsbury", kind="restaurant")] if q == "The IVY" else []

    class Open:
        async def __aenter__(self) -> Any:
            return SimpleNamespace(ch=None, cc=None)

        async def __aexit__(self, *a: object) -> None:
            return None

    class W:
        async def __aenter__(self) -> Any:
            return SimpleNamespace(search=lambda q, n: _empty())

        async def __aexit__(self, *a: object) -> None:
            return None

    async def _empty() -> list[Any]:
        return []

    monkeypatch.setattr("app.geo.search_places", fake_places)
    monkeypatch.setattr("app.modules.enrich.enrich.open_clients", lambda redis: Open())
    monkeypatch.setattr(SJ, "open_wikidata", lambda redis: W())

    class Media:  # a book called "The IVY restaurant" does not stop the restaurant being found
        async def __aenter__(self) -> Any:
            async def books(q: str, n: int) -> dict[str, Any]:
                return {"docs": [{"key": "/works/OL1W", "title": "The Ivy Restaurant Cookbook"}]} if q == "The IVY restaurant" else {}

            return SimpleNamespace(ol=SimpleNamespace(search=books), tmdb=None)

        async def __aexit__(self, *a: object) -> None:
            return None

    monkeypatch.setattr("app.modules.subject.plan_media.open_media", lambda redis: Media())
    got = await SJ.candidates(SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(redis=None))), "The IVY restaurant")  # type: ignore[arg-type]
    assert asked == ["The IVY restaurant", "The IVY"] and [c["label"] for c in got] == ["The Ivy, Bloomsbury", "The Ivy Restaurant Cookbook"]


async def test_several_places_with_the_same_name_suggest_a_chain_and_each_opens_in_here(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    hits = [SimpleNamespace(lat=51.52, lon=-0.12, label="The Ivy, Bloomsbury", kind="restaurant"),
            SimpleNamespace(lat=51.50, lon=-0.02, label="The Ivy, Canary Wharf", kind="restaurant"),
            SimpleNamespace(lat=51.4, lon=-0.3, label="Ivy House, Kingston", kind="house")]  # not the same name

    async def fake(q: str, near: Any = None, limit: int = 6) -> list[Any]:
        return hits

    monkeypatch.setattr("app.geo.search_places", fake)
    found = await PL.branches("The Ivy")
    assert found[0]["title"] == "OpenStreetMap shows 2 places called The Ivy" and "chain" in found[0]["text"]
    assert [f["url"] for f in found[1:]] == ["/here?lat=51.52000&lon=-0.12000", "/here?lat=51.50000&lon=-0.02000"]
    hits[:] = hits[:1]
    assert await PL.branches("The Ivy") == []  # one place is not a chain


def test_a_section_can_word_itself_for_the_graph() -> None:
    secs = [{"title": "Who is behind the businesses nearby", "text": "Tap one to look it up.", "graph_text": "Type one into Tell me about.",
             "items": [{"label": "A Cafe", "text": "cafe"}]}]
    out = PL.from_sections("enrich", secs)
    assert out[0]["text"] == "Type one into Tell me about." and "Tap one" not in out[0]["text"]
    assert PL.from_sections("enrich", [{"title": "T", "text": "plain", "items": []}])[0]["text"] == "plain"


def test_a_heading_lists_its_items_one_node_each_and_only_the_same_item_is_merged() -> None:
    """6 Dec: each lease hung off the place beside "Registered leases here" (which showed 1 connection), and one address
    appeared twice in different capitals. Each lease is now its own node under its heading."""
    from app.modules.subject.plan import from_sections

    secs = [
        {"title": "Registered leases here (Land Registry)", "text": "6 registered leases within 120 m.", "conf": "medium",
         "items": [{"label": "110 UPPER THAMES STREET, LONDON", "text": "dated 2019, 125 years"},
                   {"label": "110 UPPER THAMES STREET, LONDON", "text": "dated 2021, 10 years"},
                   {"label": "Upper Deck, Fishmongers Chambers", "text": "dated 2020, 15 years"},
                   {"label": "UPPER DECK, FISHMONGERS CHAMBERS", "text": "Dated 2020, 15 years."}]},
        {"title": "Company-owned land nearby (Land Registry)", "text": "", "items": [{"label": "1 Fish Hill", "text": "Freehold"}]},
    ]  # fmt: skip
    g = G.build("place:1", "place", "London Bridge", from_sections("enrich", secs))
    heads = {n["name"]: n["key"] for n in g["nodes"] if any(e["from"] == n["key"] and e["type"] == "ABOUT" for e in g["edges"])}
    assert set(heads) == {"Registered leases here (Land Registry)", "Company-owned land nearby (Land Registry)"}
    under_leases = [e["to"] for e in g["edges"] if e["type"] == "LISTS" and e["from"] == heads["Registered leases here (Land Registry)"]]
    assert len(under_leases) == 3  # two leases at one address stay two; the same lease in capitals is one
    assert not any(e["type"] == "ABOUT" and e["from"] in under_leases for e in g["edges"])  # items hang off their heading only
    keys = {n["key"] for n in g["nodes"]}
    assert all(e["from"] in keys and e["to"] in keys for e in g["edges"])


def test_the_same_thing_twice_is_one_finding_and_two_sources_agreeing_say_so() -> None:
    """6 Dec, The Ivy: the same website and menu links came back several times. Duplicates are one finding; the same
    thing from two different sources is one finding that names both and is trusted a level more."""
    from app.confidence import rate

    own = rate([(2, "a link on the company's own website")])
    fs = [
        G.finding("wikidata", "official website: https://www.theivy.com/", "", conf=rate([(3, "a statement on Wikidata")])),
        G.finding("wikidata", "official website: http://theivy.com", ""),
        G.finding("website", "Menu or services: Menus", "A link on the company's own website.", conf=own, url="https://theivy.com/menus/"),
        G.finding("website", "Menu or services: Our menus", "A link on the company's own website.", conf=own, url="https://www.theivy.com/menus#top"),
        G.finding("website", "Location: The Ivy Canary Wharf, London", "1 Wharf Road", conf=own, url="/here?lat=51.50540&lon=-0.01900"),
        G.finding("openstreetmap", "Location: The Ivy, Canary Wharf", "restaurant", conf={"level": "low", "reasons": []}, url="/here?lat=51.50550&lon=-0.01910"),
        G.finding("openstreetmap", "Location: The Ivy, Kensington", "restaurant", url="/here?lat=51.50100&lon=-0.19300"),
    ]  # fmt: skip
    m = G.merge_same(fs)
    assert len(m) == 4  # one website, one menu page, Canary Wharf once, Kensington
    wharf = next(f for f in m if "Canary Wharf" in f["title"])
    assert wharf["sources"] == ["website", "openstreetmap"] and wharf["conf"]["level"] == "high"
    assert "confirmed by 2 sources: website, openstreetmap" in wharf["conf"]["reasons"]
    menus = next(f for f in m if f["title"].startswith("Menu"))
    assert menus["sources"] == ["website"] and "confirmed by" not in " ".join(menus["conf"]["reasons"])
    g = G.build("wd:Q1", "organisation", "The Ivy", m)
    node = next(n for n in g["nodes"] if n["name"] == wharf["title"])
    assert node["props"]["confirmed by"] == "website, openstreetmap"
    assert "1 confirmed by more than one source" in G.summary("The Ivy", "organisation", m, [])


def test_a_business_near_a_place_is_a_subject_of_its_own() -> None:
    from app.modules.subject import plan as PL
    from app.modules.subject import resolve as R

    sid = PL.subject_of({"more": "/v1/enrich/lookup?name=Costa+Coffee&postcode=EC4R+3TE&lat=51.5098&lon=-0.0877"})
    assert sid == "biz:51.50980,-0.08770:Costa Coffee|EC4R 3TE"
    assert R.parse(sid) == ("biz", (51.5098, -0.0877, "Costa Coffee", "EC4R 3TE"))
    assert PL.subject_of({"more": "/v1/enrich/company/01234567"}) == "ch:01234567"
    assert PL.subject_of({"label": "110 Upper Thames Street"}) is None  # a lease is not a subject
    fs = PL.from_sections("enrich", [{"title": "Who is behind the businesses nearby", "text": "", "items": [
        {"label": "Costa Coffee", "text": "Coffee shop", "more": "/v1/enrich/lookup?name=Costa+Coffee&postcode=EC4R+3TE&lat=51.5098&lon=-0.0877"}]}])  # fmt: skip
    g = G.build("place:1,1:X", "place", "X", fs)
    assert any(n.get("subject") == sid for n in g["nodes"])  # the page tells about it when it is selected


def test_the_graph_page_script_compiles() -> None:
    import subprocess
    import tempfile

    from app.modules.graph.graph_page import PAGE

    for js in (part.split("</script>", 1)[0] for part in PAGE.split("<script>")[1:]):  # the page's own scripts, as written
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
            f.write(js)
        subprocess.run(["node", "--check", f.name], check=True)
    assert "MAX_STEPS = 2" in PAGE and "Show the ' + kids.nodes.length + ' listed" in PAGE


def _holder(qid: str, start: str, end: str | None = None, rank: str = "normal") -> dict[str, Any]:
    def snak(v: Any) -> dict[str, Any]:
        return {"datavalue": {"value": v}}

    q = {"P580": [snak({"time": f"+{start}-07-05T00:00:00Z"})]}
    if end:
        q["P582"] = [snak({"time": f"+{end}-07-05T00:00:00Z"})]
    return {"mainsnak": snak({"id": qid}), "qualifiers": q, "rank": rank}


def test_an_office_says_who_holds_it_now_and_who_held_it_before() -> None:
    """6 Dec: "Tell me about the UK Prime Minister" did not give their name. An office lists every holder, oldest first."""
    from app.modules.subject.sources.wikidata import normalise as N

    doc = {"entities": {"Q14211": {
        "labels": {"en": {"value": "Prime Minister of the United Kingdom"}},
        "descriptions": {"en": {"value": "head of government of the United Kingdom"}},
        "sitelinks": {"enwiki": {"title": "Prime Minister of the United Kingdom"}},
        "claims": {"P31": [{"mainsnak": {"datavalue": {"value": {"id": "Q4164871"}}}}],
                   "P1308": [_holder("Q1", "1721", "1742"), _holder("Q2", "2022", "2024"), _holder("Q3", "2024", rank="preferred")]},
    }}}  # fmt: skip
    ent = N.parse_entity(doc, "Q14211")
    kind = N.kind_of(ent)
    assert kind == "topic" and N.qids_in(ent, kind) == ["Q2", "Q3"]
    facts = N.facts(ent, kind, {"Q2": "Rishi Sunak", "Q3": "Keir Starmer"})
    assert facts[0] == {"what": "held by", "value": "Keir Starmer", "qid": "Q3", "when": "since 2024"}
    assert facts[1]["what"] == "before that" and facts[1]["value"] == "Rishi Sunak" and facts[1]["when"] == "2022–2024"
    fs = [G.finding("wikidata", f"{f['what']}: {f['value']}", f["when"], subject="wd:" + f["qid"]) for f in facts]
    assert "held by: Keir Starmer, since 2024" in G.summary("Prime Minister of the United Kingdom", kind, fs, [])
    assert G.build("wd:Q14211", kind, "PM", fs)["nodes"][1]["subject"] == "wd:Q3"  # the holder can be followed


def test_a_company_s_leadership_is_who_does_the_job_now() -> None:
    """Wikidata keeps every chief executive, chair and board member there has been; the first statements are the oldest."""
    from app.modules.subject.sources.wikidata import normalise as N

    def ceo(qid: str, start: str, end: str | None = None) -> dict[str, Any]:
        return _holder(qid, start, end)

    doc = {"entities": {"Q9": {
        "labels": {"en": {"value": "Acme plc"}}, "descriptions": {"en": {"value": "British retailer"}},
        "claims": {"P169": [ceo("Q11", "1990", "2001"), ceo("Q12", "2001", "2015"), ceo("Q13", "2015", "2020"), ceo("Q14", "2020")],
                   "P3320": [ceo("Q21", "2018"), ceo("Q22", "2019"), ceo("Q23", "2010", "2016")],
                   "P2622": [{"mainsnak": {"datavalue": {"value": "445790"}}}]},
    }}}  # fmt: skip
    ent = N.parse_entity(doc, "Q9")
    kind = N.kind_of(ent)
    facts = N.facts(ent, kind, {f"Q{i}": f"Person {i}" for i in range(10, 30)})
    whats = [(f["what"], f["value"], f["when"]) for f in facts]
    assert ("chief executive", "Person 14", "since 2020") in whats and ("chief executive, before", "Person 13", "2015–2020") in whats
    assert not any(v == "Person 11" for _w, v, _t in whats)  # 1990 is history, not leadership
    assert {v for w, v, _t in whats if w == "board member"} == {"Person 21", "Person 22"}
    assert kind == "organisation" and N.ch_number(ent) == "00445790"  # the register adds its directors and controllers


async def test_an_organisation_on_wikidata_gets_its_register_entry(monkeypatch: pytest.MonkeyPatch) -> None:
    async def company(request: Any, number: str, clients: Any) -> Any:
        return "ACME PLC", {}, [
            G.finding("companies-house", "Directors and officers", ""),
            G.finding("companies-house", "A. Director", "director, since 2019", under="Directors and officers"),
            G.finding("buzz", "talk", "", rel=PL.NEAR_OFFICE),
        ], []

    monkeypatch.setattr(PL, "about_company", company)
    got = await PL.register_of(None, "00445790", SimpleNamespace(ch=object()))
    titles = [f["title"] for f in got]
    assert titles[0] == "Companies House number: 00445790" and got[0]["subject"] == "ch:00445790"
    assert "A. Director" in titles and "talk" not in titles
    assert next(f for f in got if f["title"] == "A. Director").get("subject") is None  # a director is not followed as a person


MP = _entity("Q3", "Person A", "British politician", {
    "P31": [_claim("Q5")], "P10428": [_claim("4321")],
    "P39": [{**_claim("Q100"), "qualifiers": {"P768": [{"snaktype": "value", "datavalue": {"type": "wikibase-entityid", "value": {"id": "Q200"}}}],
                                               "P580": [{"snaktype": "value", "datavalue": {"type": "time", "value": {"time": "+2024-07-04T00:00:00Z"}}}]}}],
})  # fmt: skip


class FakeParl:
    def __init__(self) -> None:
        self.asked: list[str] = []

    async def member(self, mid: str) -> dict[str, Any]:
        self.asked.append(mid)
        return {"member": {"id": 4321, "nameDisplayAs": "Person A", "latestParty": {"name": "A Party"},
                           "latestHouseMembership": {"membershipFrom": "Somewhere", "membershipStartDate": "2024-07-04T00:00:00",
                                                     "house": 1, "membershipStatus": {"statusIsActive": True, "statusDescription": "Current Member"}}},
                "biography": {"governmentPosts": [{"name": "Minister for Things", "startDate": "2025-09-06T00:00:00", "endDate": None},
                                                  {"name": "Old post", "startDate": "2024-07-08T00:00:00", "endDate": "2025-09-05T00:00:00"}],
                              "committeeMemberships": [{"name": "A Committee", "startDate": "2024-10-21T00:00:00", "endDate": None}]}}  # fmt: skip


async def test_a_member_of_parliament_gets_their_seat_party_and_posts_from_parliament_by_the_id_wikidata_gives() -> None:
    parl = FakeParl()
    _name, kind, _props, found, _p = await PL.about_item(FakeWd(MP, "Q3"), "Q3", None, parl)
    assert kind == "person" and parl.asked == ["4321"]  # by id, never by name
    titles = [f["title"] for f in found]
    assert "Member of Parliament for Somewhere" in titles and "party: A Party" in titles
    assert "government post: Minister for Things" in titles and "committee: A Committee" in titles
    assert not any("Old post" in t for t in titles)  # only the posts held now
    assert any(t.startswith("position held: label Q100, for label Q200") for t in titles)  # the constituency from Wikidata too
    assert found[[f["source"] for f in found].index("parliament")]["url"] == "https://members.parliament.uk/member/4321/career"
    merged = G.merge_same(found)
    assert len([f for f in merged if f["source"] == "parliament"]) == 4  # seat, party, post, committee: none folded together
    text = G.summary("Person A", "person", merged, [])
    assert "Member of Parliament for Somewhere" in text and "since 2024-07-04" in text and "party: A Party" in text
    assert "government post: Minister for Things" in text
    # without a parliament.uk id nothing is asked
    parl2 = FakeParl()
    await PL.about_item(FakeWd(PERSON, "Q1"), "Q1", None, parl2)
    assert parl2.asked == []


def test_a_title_or_letters_after_a_name_are_searched_without_too() -> None:
    assert R.plain("Antonia Bance MP") == "Antonia Bance"
    assert R.plain("The Rt Hon Person A MP") == "Person A"
    assert R.plain("Sir Person A") == "Person A"
    assert R.plain("The Ivy") == "The Ivy" and R.plain("MP") == "MP"


def test_property_a_company_owns_is_found_by_its_number() -> None:
    import asyncio

    from app.modules.subject import plan as PL

    class Conn:
        def __init__(self) -> None:
            self.calls = 0

        async def __aenter__(self) -> Any:
            return self

        async def __aexit__(self, *a: object) -> None:
            return None

        async def execute(self, q: Any, p: dict[str, Any] | None = None) -> Any:
            from types import SimpleNamespace

            self.calls += 1
            sql = str(q)
            if "count(*)" in sql:
                assert p == {"n": ["00012345", "12345"]}
                return SimpleNamespace(scalar=lambda: 2)
            if "EXISTS" in sql:
                return SimpleNamespace(scalar=lambda: True)
            rows = [{"title_no": "NGL1", "dataset": "ccod", "tenure": "Freehold", "address": "1 High Street, London", "postcode": "EC1A 1AA",
                     "owners": [{"name": "EXAMPLE LIMITED"}], "company_no": "12345", "price": None, "added_on": "2001-02-03"}]  # fmt: skip
            return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: rows))

    class Engine:
        def connect(self) -> Conn:
            return Conn()

    found = asyncio.run(PL.owned_property(Engine(), "00012345"))
    assert found[0]["title"] == "Property it owns (Land Registry): 2 titles" and "the first 1" in found[0]["text"]
    assert found[1]["title"] == "1 High Street, London" and found[1]["under"] == found[0]["title"]
    assert found[1]["text"] == "Freehold held by EXAMPLE LIMITED, since 2001-02-03 (title NGL1)"


def test_the_same_outside_page_from_two_sources_is_one_finding() -> None:
    from app.modules.subject import graph as G

    fs = [G.finding("wikidata", "Website: example.co.uk", "Its official website.", url="https://www.example.co.uk/", subject="web:example.co.uk"),
          G.finding("website", "Home: Example", "A link on the company's own website.", url="https://www.example.co.uk")]  # fmt: skip
    out = G.merge_same(fs)
    assert len(out) == 1 and out[0]["subject"] == "web:example.co.uk" and out[0]["sources"] == ["wikidata", "website"]


def test_the_sites_own_navigation_is_not_a_menu() -> None:
    from app.modules.subject.sources.site.normalise import pick_links

    got = pick_links([{"url": "https://x.example/", "text": "Back to main menu"}, {"url": "https://x.example/payments/banking-services", "text": "Banking services"},
                      {"url": "https://x.example/menu", "text": "Menu"}, {"url": "https://x.example/x", "text": "Skip to main menu"}], "https://x.example/")  # fmt: skip
    assert [m["text"] for m in got["menus"]] == ["Banking services", "Menu"]


def test_a_chartered_body_without_a_number_in_the_file_is_found_by_its_exact_name() -> None:
    import asyncio
    from types import SimpleNamespace

    from app.modules.subject import plan as PL

    asked: list[Any] = []

    class Conn:
        async def __aenter__(self) -> Any:
            return self

        async def __aexit__(self, *a: object) -> None:
            return None

        async def execute(self, q: Any, p: dict[str, Any] | None = None) -> Any:
            sql = str(q)
            asked.append((sql, p))
            if "count(*)" in sql:
                return SimpleNamespace(scalar=lambda: 1 if "names" in (p or {}) else 0)
            if "EXISTS" in sql:
                return SimpleNamespace(scalar=lambda: True)
            rows = [{"title_no": "LN1", "dataset": "ccod", "tenure": "Freehold", "address": "Threadneedle Street, London", "postcode": "EC2R 8AH",
                     "owners": [{"name": "THE GOVERNOR AND COMPANY OF THE BANK OF ENGLAND"}], "company_no": None, "price": None, "added_on": None}]  # fmt: skip
            return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: rows))

    class Engine:
        def connect(self) -> Conn:
            return Conn()

    found = asyncio.run(PL.owned_property(Engine(), "RC000042", name="BANK OF ENGLAND"))
    assert found[0]["title"] == "Property it owns (Land Registry): 1 title" and "exact name" in found[0]["text"]
    names = next(p for s, p in asked if p and "names" in p)["names"]
    assert "THE GOVERNOR AND COMPANY OF THE BANK OF ENGLAND" in names and "BANK OF ENGLAND" in names
    assert all("company_no IS NULL" in s for s, p in asked if p and "names" in p)  # never a numbered company's land
    assert PL.formal_names("Ab") == []


async def test_any_subjects_official_website_opens_as_a_website_subject() -> None:
    doc = _entity("Q7", "The Example Awards", "annual comedy awards", {"P31": [_claim("Q618779")], "P856": [_claim("http://www.example.co.uk/awards")]})
    _name, kind, _props, found, _p = await PL.about_item(FakeWd(doc, "Q7"), "Q7")
    assert kind != "organisation"
    site = [f for f in found if f["title"].lower().startswith("website")]
    assert len(site) == 1 and site[0]["title"] == "Website: example.co.uk" and site[0]["subject"] == "web:example.co.uk"
    assert site[0]["url"] == "http://www.example.co.uk/awards"


def test_the_line_to_the_company_says_near_its_registered_office() -> None:
    fs = [G.finding("here:air", "Air quality", "Good.", rel=PL.NEAR_OFFICE), G.finding("companies-house", "Status", "active")]
    g = G.build("ch:01234567", "organisation", "Acme Ltd", G.merge_same(fs))
    labels = {e["props"].get("label") for e in g["edges"] if e["type"] == "ABOUT"}
    assert labels == {"near its registered office", None}
    from app.modules.subject import report as RP

    md = RP.markdown(RP.build({"id": "ch:01234567", "name": "Acme Ltd", "kind": "organisation", "findings": G.merge_same(fs), "problems": []}))
    assert "Air quality, near its registered office" in md


async def test_a_director_opens_the_companies_they_serve_by_the_registers_id_only() -> None:
    asked: list[str] = []

    class Ch:
        async def appointments(self, officer: str) -> dict[str, Any]:
            asked.append(officer)
            return {"name": "SMITH, Jane Anne", "total": 2, "items": [
                {"company": "OLD CO LTD", "number": "07654321", "status": "dissolved", "role": "secretary", "appointed": "2001-01-01", "resigned": "2009-05-05"},
                {"company": "ACME LIMITED", "number": "01234567", "status": "active", "role": "director", "appointed": "2015-02-01", "resigned": None}]}  # fmt: skip

    assert R.parse("officer:AbCdEfGhIjKlMnOp_123") == ("officer", "AbCdEfGhIjKlMnOp_123") and R.parse("officer:../x") is None
    name, props, found, problems = await PL.about_officer("AbCdEfGhIjKlMnOp_123", SimpleNamespace(ch=Ch()))
    assert name == "Jane Anne Smith" and problems == [] and asked == ["AbCdEfGhIjKlMnOp_123"]
    assert found[0]["title"] == "Companies they serve: 1 now, 1 before" and props["url"].endswith("/officers/AbCdEfGhIjKlMnOp_123/appointments")
    assert [f["title"] for f in found[1:]] == ["ACME LIMITED", "OLD CO LTD"]  # current first
    assert found[1]["subject"] == "ch:01234567" and found[2]["text"] == "secretary, 2001-01-01 to 2009-05-05, dissolved"
    assert {f["source"] for f in found} == {"companies-house"}  # nothing else is looked up about a private individual
