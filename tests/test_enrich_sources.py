"""Enrich: each source's answers as plain dicts, and each client's manners (the key in the right place, never in an error)."""

from __future__ import annotations

import base64
from datetime import date

import httpx
import pytest

from app.modules.enrich.sources.charity import normalise as CN
from app.modules.enrich.sources.charity.client import CharityCommission, CharityError
from app.modules.enrich.sources.companieshouse import normalise as N
from app.modules.enrich.sources.companieshouse.client import CompaniesHouse, CompaniesHouseError
from app.modules.enrich.sources.landregistry import normalise as LN
from app.modules.enrich.sources.planning import normalise as PN
from app.modules.enrich.sources.planning.client import Planning, PlanningError
from app.modules.enrich.sources.press import normalise as RN
from app.modules.enrich.sources.press.client import Press, PressError

KEY = "sekret-key-123"

# --- Companies House -------------------------------------------------------------------------------------------------
SEARCH = {"items": [
    {"company_number": "1234567", "title": "THE CROWN INN (EPSOM) LTD", "company_status": "active", "company_type": "ltd",
     "date_of_creation": "2009-03-04", "address": {"postal_code": "KT17 4AA"}, "address_snippet": "1 High Street, Epsom"},
    {"company_number": "bad", "title": "NOT A NUMBER"},
]}  # fmt: skip
PROFILE = {"company_number": "01234567", "company_name": "THE CROWN INN (EPSOM) LTD", "company_status": "active", "type": "ltd",
           "date_of_creation": "2009-03-04", "registered_office_address": {"address_line_1": "1 High Street", "locality": "Epsom", "postal_code": "KT17 4AA"},
           "sic_codes": ["56302"], "has_charges": True, "accounts": {"last_accounts": {"made_up_to": "2025-03-31"}},
           "previous_company_names": [{"name": "CROWN LEISURE LTD", "ceased_on": "2020-01-02"}]}  # fmt: skip
OFFICERS = {"items": [
    {"name": "SMITH, Jane", "officer_role": "director", "appointed_on": "2015-02-01", "address": {"premises": "1", "address_line_1": "High Street", "locality": "Epsom", "postal_code": "KT1 1AA"}, "date_of_birth": {"month": 1, "year": 1970},
     "links": {"officer": {"appointments": "/officers/AbCdEfGhIjKlMnOp_123/appointments"}}},
    {"name": "BROWN, Tom", "officer_role": "corporate-secretary", "appointed_on": "2010-01-01", "resigned_on": "2026-10-01"},
]}  # fmt: skip
PSCS = {"items": [
    {"name": "Ms Jane Smith", "kind": "individual-person-with-significant-control", "natures_of_control": ["ownership-of-shares-75-to-100-percent"],
     "notified_on": "2016-04-06", "address": {"premises": "1", "address_line_1": "High Street", "locality": "Epsom", "postal_code": "KT1 1AA"}},
    {"name": "Acme Holdings Ltd", "kind": "corporate-entity-person-with-significant-control", "natures_of_control": ["right-to-appoint-and-remove-directors"],
     "notified_on": "2026-10-05", "ceased_on": "2026-11-01", "ceased": True},
]}  # fmt: skip


def test_a_company_number_is_eight_characters() -> None:
    assert N.number("1234567") == "01234567" and N.number("sc123456") == "SC123456" and N.number("bad") is None and N.number(None) is None


def test_a_search_keeps_valid_numbers_and_the_registered_postcode() -> None:
    got = N.parse_search(SEARCH)
    assert len(got) == 1 and got[0]["number"] == "01234567" and got[0]["postcode"] == "KT17 4AA" and got[0]["created"] == "2009-03-04"
    assert N.parse_search(None) == []


def test_a_profile_says_its_status_in_words_and_its_signs_of_trouble() -> None:
    p = N.parse_profile(PROFILE)
    assert p["status_words"] == "active" and not p["troubled"] and p["has_charges"] and p["sic"] == ["56302"]
    assert p["address"] == "1 High Street, Epsom, KT17 4AA" and p["previous_names"][0]["until"] == "2020-01-02"
    assert p["url"].endswith("/company/01234567") and p["last_accounts"] == "2025-03-31"
    assert N.parse_profile({"company_number": "01234567", "company_status": "liquidation"})["troubled"]
    assert N.parse_profile({"company_number": "01234567", "has_insolvency_history": True})["troubled"]


def test_officers_and_controllers_are_public_roles_with_the_registers_address_and_no_birth_dates() -> None:
    off = N.parse_officers(OFFICERS)
    psc = N.parse_pscs(PSCS)
    assert off[0] == {"name": "SMITH, Jane", "role": "director", "appointed": "2015-02-01", "resigned": None, "corporate": False,
                      "address": off[0]["address"], "officer_id": off[0]["officer_id"]}  # fmt: skip
    assert "High Street" in off[0]["address"] and "KT1 1AA" in psc[0]["address"] and off[1]["address"] is None
    assert off[0]["officer_id"] == "AbCdEfGhIjKlMnOp_123" and off[1]["officer_id"] is None
    assert off[1]["resigned"] == "2026-10-01" and off[1]["role"] == "corporate secretary" and off[1]["corporate"]
    assert psc[0]["control"] == ["owns 75% or more of the shares"] and psc[0]["person"] and psc[0]["kind"] == "individual"
    assert psc[1]["ceased"] and psc[1]["kind"] == "corporate-entity" and not psc[1]["person"]
    assert "1970" not in repr(off) and "month" not in repr(off)  # never a birth date


def test_officers_and_controllers_are_one_list_each_person_once() -> None:
    from app.modules.enrich import profile as P

    c = {"address": "2 Market Place, Epsom, KT1 1AB", "officers": N.parse_officers(OFFICERS)[:1], "in_control": N.parse_pscs(PSCS)[:1],
         "no_longer_in_control": N.parse_pscs(PSCS)[1:]}  # fmt: skip
    secs = P.card_sections(c)
    assert secs[0]["title"] == "Registered office: 2 Market Place, Epsom, KT1 1AB"
    people = next(s for s in secs if s["title"] == "Directors, officers and who controls it")
    assert [i["label"] for i in people["items"]] == ["Jane Smith", "Acme Holdings Ltd"]  # "SMITH, Jane" and "Ms Jane Smith" are one
    jane = people["items"][0]
    assert jane["text"].startswith("director since 2015-02-01; controls it: owns 75% or more of the shares, since 2016-04-06; address on the register: ")
    assert jane["text"].count("High Street") == 1 and jane["conf"]["level"] == "high" and "named twice" in " ".join(jane["conf"]["reasons"])
    assert people["items"][1]["text"].startswith("no longer in control (ceased 2026-11-01)")
    assert jane["subject"] == "officer:AbCdEfGhIjKlMnOp_123" and "subject" not in people["items"][1]  # an officer opens their appointments


def test_an_officers_appointments_are_read_without_birth_dates() -> None:
    a = N.parse_appointments({"name": "SMITH, Jane", "total_results": 3, "date_of_birth": {"month": 1, "year": 1970}, "items": [
        {"appointed_to": {"company_name": "ACME LIMITED", "company_number": "01234567", "company_status": "active"}, "officer_role": "director",
         "appointed_on": "2015-02-01"},
        {"appointed_to": {"company_name": "OLD CO LTD", "company_number": "07654321", "company_status": "dissolved"}, "officer_role": "secretary",
         "appointed_on": "2001-01-01", "resigned_on": "2009-05-05"},
        {"appointed_to": {}, "officer_role": "director"}]})  # fmt: skip
    assert a["name"] == "SMITH, Jane" and a["total"] == 3 and len(a["items"]) == 2 and "1970" not in repr(a)
    assert a["items"][1] == {"company": "OLD CO LTD", "number": "07654321", "status": "dissolved", "role": "secretary",
                             "appointed": "2001-01-01", "resigned": "2009-05-05"}  # fmt: skip
    assert N.officer_id({"appointments": "/officers/../x/appointments"}) is None
    from app.modules.enrich import profile as P

    assert P.person_key("JONES, Alex James") == P.person_key("Mr Alex Jones") == ("jones", "alex")


def test_filings_and_charges() -> None:
    f = N.parse_filings({"items": [{"date": "2026-10-01", "category": "gazette", "description": "gazette-notice-compulsory", "type": "GAZ1", "transaction_id": "t1"}]})
    assert f[0]["description"] == "gazette notice compulsory" and f[0]["category"] == "gazette"
    c = N.parse_charges({"items": [{"status": "outstanding", "created_on": "2024-05-01", "persons_entitled": [{"name": "Bank plc"}],
                                    "classification": {"description": "A registered charge"}}]})  # fmt: skip
    assert c[0]["holders"] == ["Bank plc"] and c[0]["satisfied"] is None


def _transport(seen: list[httpx.Request], status: int = 200, body: object = None) -> httpx.MockTransport:
    def handler(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return httpx.Response(status, json=body if body is not None else {})

    return httpx.MockTransport(handler)


async def test_the_companies_house_key_is_basic_auth_not_in_the_url() -> None:
    seen: list[httpx.Request] = []
    async with CompaniesHouse(KEY, transport=_transport(seen, body=SEARCH)) as ch:
        got = await ch.search("the crown inn")
    assert got[0]["number"] == "01234567"
    r = seen[0]
    assert r.headers["authorization"] == "Basic " + base64.b64encode(f"{KEY}:".encode()).decode()
    assert KEY not in str(r.url) and r.url.path == "/search/companies" and r.url.params["q"] == "the crown inn"


async def test_companies_house_errors_never_carry_the_key() -> None:
    for status in (401, 429, 500):
        async with CompaniesHouse(KEY, transport=_transport([], status)) as ch:
            with pytest.raises(CompaniesHouseError) as e:
                await ch.profile("01234567")
        assert KEY not in str(e.value)
    async with CompaniesHouse(KEY, transport=_transport([], 404)) as ch:
        assert (await ch.profile("01234567"))["name"] is None  # no such company: an empty entry, not an error
    async with CompaniesHouse("") as ch:
        with pytest.raises(CompaniesHouseError, match="not set up"):
            await ch.search("x")


# --- the Charity Commission -----------------------------------------------------------------------------------------
async def test_a_charity_is_found_by_name_and_read_with_its_trustees() -> None:
    seen: list[httpx.Request] = []

    def handler(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        if "searchCharityName" in r.url.path:
            return httpx.Response(200, json=[{"reg_charity_number": 1234, "group_subsid_suffix": 0, "charity_name": "EPSOM COMMUNITY TRUST", "reg_status": "Registered",
                                              "date_of_registration": "1990-01-01T00:00:00", "date_of_removal": None}])  # fmt: skip
        if "charitydetails" in r.url.path:
            return httpx.Response(200, json={"reg_charity_number": 1234, "charity_name": "EPSOM COMMUNITY TRUST", "reg_status": "Registered", "latest_income": 250000.5,
                                             "latest_expenditure": 240000, "address_line_one": "1 High St", "address_line_two": "Epsom", "address_post_code": "KT17 4AA",
                                             "web": "https://example.org", "insolvent": False})  # fmt: skip
        return httpx.Response(200, json=[{"trustee_name": "A Trustee", "organisation_number": 1}])

    async with CharityCommission(KEY, transport=httpx.MockTransport(handler)) as cc:
        found = await cc.search("epsom community trust")
        d = await cc.details(found[0]["number"], found[0]["suffix"])
        t = await cc.trustees("1234")
    assert found[0]["name"] == "EPSOM COMMUNITY TRUST" and found[0]["registered"] == "1990-01-01"
    assert d["income"] == 250000 and d["address"] == "1 High St, Epsom" and d["postcode"] == "KT17 4AA" and d["url"].endswith("regid=1234")
    assert t == [{"name": "A Trustee"}]
    assert seen[0].headers["ocp-apim-subscription-key"] == KEY and KEY not in str(seen[0].url)
    assert CN.parse_details(None)["number"] is None


async def test_a_charity_error_never_carries_the_key() -> None:
    async with CharityCommission(KEY, transport=_transport([], 403)) as cc:
        with pytest.raises(CharityError) as e:
            await cc.search("x")
    assert KEY not in str(e.value)


# --- planning.data.gov.uk -------------------------------------------------------------------------------------------
ENTITIES = {"entities": [
    {"entity": 11, "dataset": "listed-building-outline", "name": "The Crown Inn", "reference": "1234", "start-date": "1950-01-01"},
    {"entity": 12, "dataset": "conservation-area", "name": "Epsom Town Centre", "reference": "CA1", "start-date": "1975-06-01"},
    {"entity": 13, "dataset": "conservation-area", "name": "Epsom Town Centre", "reference": "CA1"},  # a repeat
    {"entity": 14, "dataset": "tree-preservation-zone", "name": "TPO 4"},
    {"entity": 15, "dataset": "something-else", "name": "ignored"},
]}  # fmt: skip


def test_constraints_are_named_in_words_without_repeats_and_important_ones_first() -> None:
    got = PN.parse_entities(ENTITIES)
    assert [g["kind"] for g in got] == ["Conservation area", "Listed building", "Tree preservation order"]
    assert got[0]["url"].endswith("/entity/12")
    assert PN.constraint_words(got).startswith("Conservation area: Epsom Town Centre; Listed building: The Crown Inn")
    assert "coverage varies" in PN.constraint_words([])  # an empty answer is never 'none'


def test_a_search_square_is_closed_and_centred_on_the_point() -> None:
    wkt = PN.square(51.33, -0.27, 0.3)
    pts = wkt.removeprefix("POLYGON((").removesuffix("))").split(",")
    assert pts[0] == pts[-1] and len(pts) == 5
    xs = [float(p.split()[0]) for p in pts]
    assert min(xs) < -0.27 < max(xs)


async def test_planning_asks_every_dataset_at_the_point_in_one_request() -> None:
    seen: list[httpx.Request] = []
    async with Planning(transport=_transport(seen, body=ENTITIES)) as pl:
        got = await pl.constraints(51.33, -0.27)
    q = seen[0].url.params
    assert q["latitude"] == "51.330000" and q["longitude"] == "-0.270000" and "conservation-area" in q.get_list("dataset") and len(got) == 3
    async with Planning(transport=_transport([], 422)) as pl:
        with pytest.raises(PlanningError, match="too long"):
            await pl.constraints(51.0, 0.0)


# --- HM Land Registry -----------------------------------------------------------------------------------------------
CSV = '''Title Number,Tenure,Property Address,District,County,Region,Postcode,Multiple Address Indicator,Price Paid,Proprietor Name (1),Company Registration No. (1),Proprietorship Category (1),Proprietor (1) Address (1),Proprietor Name (2),Company Registration No. (2),Proprietorship Category (2),Date Proprietor Added,Additional Proprietor Indicator
SY123456,Freehold,"The Crown Inn, 1 High Street, Epsom (KT17 4AA)",EPSOM,SURREY,SOUTH EAST,KT17 4AA,N,"1,250,000",CROWN ESTATES LIMITED,1234567,Limited Company or Public Limited Company,"1 High St",SECOND OWNER LTD,SC123456,Limited Company or Public Limited Company,04-03-2021,Y
SY000001,Leasehold,"Flat 1, Somewhere",EPSOM,SURREY,SOUTH EAST,KT17 1AA,N,,ACME PLC,,Corporate Body,"x",,,,,N
,Freehold,"no title number",,,,,,,,,,,,,,,
'''


def test_a_land_registry_file_becomes_titles_with_their_owners() -> None:
    got = list(LN.parse_csv(CSV.splitlines(), "ccod"))
    assert [t["title_no"] for t in got] == ["SY123456", "SY000001"]  # the row without a title number is skipped
    t = got[0]
    assert t["pc"] == "KT174AA" and t["price"] == 1250000 and t["added_on"] == "2021-03-04" and t["tenure"] == "Freehold"
    assert [o["name"] for o in t["owners"]] == ["CROWN ESTATES LIMITED", "SECOND OWNER LTD"] and t["company_no"] == "1234567"
    assert got[1]["company_no"] is None and got[1]["price"] is None and got[1]["owners"][0]["category"] == "Corporate Body"
    assert "held by CROWN ESTATES LIMITED; SECOND OWNER LTD, since 2021-03-04, price paid £1,250,000" in LN.title_words(t)


def test_the_dataset_comes_from_the_files_name() -> None:
    assert LN.dataset_of("CCOD_FULL_2026_11.csv") == "ccod" and LN.dataset_of("OCOD_COU_2026_11.csv") == "ocod"


def test_a_price_paid_file_has_no_heading_and_each_row_is_a_sale_a_change_or_a_deletion() -> None:
    from app.modules.enrich.sources.landregistry import pricepaid as PP

    rows = (
        '"{ABC-1}","350000","2025-03-14 00:00","KT17 4AA","D","N","F","12","","HIGH STREET","","EPSOM","E","S","A","A"\n'
        '"{ABC-2}","180000","2024-06-01 00:00","kt17 4aa","F","Y","L","3","FLAT 2","HIGH STREET","","EPSOM","E","S","A","C"\n'
        '"{ABC-3}","1","2020-01-01 00:00","KT17 4AA","O","N","F","","","","","","","","B","D"\n'
        '"{ABC-4}","oops","2020-01-01 00:00","KT17 4AA","O","N","F","","","","","","","","B","A"\n'
        "short,row\n"
    ).splitlines()
    got = list(PP.parse_csv(rows))
    assert [(a, s["tx_id"]) for a, s in got] == [("A", "ABC-1"), ("A", "ABC-2"), ("D", "ABC-3")]  # an unreadable price and a short row are skipped
    s = got[1][1]
    assert s["pc"] == "KT174AA" and s["address"] == "Flat 2, 3 High Street, Epsom" and s["new_build"] is True
    assert PP.sale_words(got[0][1]) == "£350,000, 14 Mar 2025, detached freehold"
    assert PP.sale_words(s) == "£180,000, 1 Jun 2024, new build flat or maisonette leasehold"
    assert next(PP.parse_csv(["Transaction unique identifier,Price", rows[0]]))[1]["tx_id"] == "ABC-1"  # a heading row someone added is skipped


def test_the_query_tools_export_is_read_too() -> None:
    from app.modules.enrich.sources.landregistry import pricepaid as PP

    url = "http://landregistry.data.gov.uk/data/ppi/transaction/{}/current"
    rows = [
        "\t".join(["2DD2616C-1", "41000", "03/05/1996", "B76 1LF", "F", "N", "L", "", "25", "TRIDENT CLOSE", "SUTTON COLDFIELD", "SUTTON COLDFIELD", "BIRMINGHAM", "WEST MIDLANDS", "A", url.format("2DD2616C-1")]),
        "\t".join(["99FD9C12-2", "105000", "12/09/1996", "B92 8BF", "D", "Y", "F", "FLAT 3", "10", "BURLISH AVENUE", "SOLIHULL", "SOLIHULL", "SOLIHULL", "WEST MIDLANDS", "A", url.format("99FD9C12-2")]),
    ]
    got = list(PP.parse_csv(rows))
    assert [(a, s["tx_id"]) for a, s in got] == [("A", "2DD2616C-1"), ("A", "99FD9C12-2")]
    a, b = got[0][1], got[1][1]
    assert a["sold_on"] == "1996-05-03" and a["pc"] == "B761LF" and a["address"] == "25 Trident Close, Sutton Coldfield" and a["tenure"] == "L"
    assert b["address"] == "Flat 3, 10 Burlish Avenue, Solihull" and b["new_build"] is True  # the flat comes first in this layout


def test_the_sales_around_a_point_are_summed_up_in_words() -> None:
    from app.modules.enrich.sources.landregistry import pricepaid as PP

    assert PP.summary_words({"n": 0}, 150, 10) == "No sales recorded within 150 m in the last 10 years."
    assert PP.summary_words({"n": 2, "median": 265000, "low": 180000, "high": 350000}, 150, 10) == "2 sales within 150 m in the last 10 years, median £265,000 (from £180,000 to £350,000)."


# --- the press ------------------------------------------------------------------------------------------------------
GUARDIAN = {"response": {"results": [
    {"webTitle": "Restaurant review: The Crown Inn, Epsom – a proper Sunday roast", "webUrl": "https://www.theguardian.com/food/2026/nov/22/crown-inn", "webPublicationDate": "2026-11-22T06:00:00Z", "sectionName": "Food"},
    {"webTitle": "Council budget talks", "webUrl": "https://www.theguardian.com/politics/x", "webPublicationDate": "2026-11-01T06:00:00Z", "sectionName": "Politics"},
    {"webTitle": "", "webUrl": "https://x"},
]}}  # fmt: skip
GDELT = {"articles": [{"url": "https://example.com/a", "title": "The Crown Inn reopens under new owners", "seendate": "20261128T093000Z", "domain": "example.com"}]}


def test_press_items_keep_only_the_headline_outlet_date_and_link() -> None:
    g = RN.parse_guardian(GUARDIAN, "the-crown-inn@kt17")
    assert len(g) == 2 and g[0]["kind"] == "review" and g[0]["published"] == "2026-11-22" and g[0]["outlet"] == "The Guardian" and g[1]["kind"] == "mention"
    d = RN.parse_gdelt(GDELT, "the-crown-inn@kt17")
    assert d[0]["published"] == "2026-11-28" and d[0]["outlet"] == "example.com" and d[0]["source"] == "gdelt"
    assert set(g[0]) == {"id", "subject", "source", "title", "outlet", "url", "published", "kind"}  # no article text


def test_a_headline_must_carry_the_business_name_to_count() -> None:
    g = RN.parse_guardian(GUARDIAN, "s")
    assert [RN.mentions_title(i, "The Crown Inn") for i in g] == [True, False]
    assert RN.query_for("The Crown Inn", "Epsom") == '"the crown inn" Epsom'
    assert RN.words([]) == "No newspaper coverage found." and "review" not in RN.words(g).split(":")[0] and "Restaurant review" in RN.words(g)


async def test_the_guardian_key_is_a_parameter_and_an_error_never_repeats_the_url() -> None:
    seen: list[httpx.Request] = []
    async with Press(KEY, transport=_transport(seen, body=GUARDIAN)) as p:
        got = await p.guardian("The Crown Inn", "Epsom", "s")
    assert len(got) == 2 and seen[0].url.params["api-key"] == KEY and seen[0].url.params["q"] == '"the crown inn" Epsom'
    async with Press(KEY, transport=_transport([], 403)) as p:
        with pytest.raises(PressError) as e:
            await p.guardian("x", None, "s")
    assert KEY not in str(e.value)
    async with Press("", transport=_transport([], 500)) as p:
        assert await p.guardian("x", None, "s") == []  # no key: nothing asked


async def test_gdelt_needs_no_key_and_is_asked_for_uk_sources() -> None:
    seen: list[httpx.Request] = []
    async with Press("", transport=_transport(seen, body=GDELT)) as p:
        got = await p.gdelt("The Crown Inn", "Epsom", "s")
    q = seen[0].url.params
    assert len(got) == 1 and "sourcecountry:UK" in q["query"] and q["mode"] == "ArtList" and q["format"] == "json"
    assert date(2026, 11, 28).isoformat() == got[0]["published"]
