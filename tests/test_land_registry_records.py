"""Registered Leases and Restrictive Covenants: reading the files, and what a place profile says about them."""

from __future__ import annotations

import io
from typing import Any

from app.modules.enrich import profile as P
from app.modules.enrich.sources.landregistry import normalise as LN
from app.modules.enrich.sources.landregistry import records as R

LEASES = '''"Unique Identifier","Tenure","Register Property Description","County","Region","Associated Property Description ID","Associated Property Description","UPRN","Price Paid","Reg Order","Date of Lease","Term","Alienation Clause Indicator"
"SY1234","Leasehold","Flat 3, 10 High Street, Epsom (KT17 4AA)","SURREY","SOUTH EAST","1","Flat 3, 10 High Street, Epsom, KT17 4AA","100061234567","250000","1","2015-03-12","125 years from 1 January 2015","Y"
"SY1234","Leasehold","Flat 3, 10 High Street, Epsom (KT17 4AA)","SURREY","SOUTH EAST","","","","","2","2016-01-01","999 years","N"
"3"
'''
COVENANTS = '''"Unique Identifier","Tenure","Register Property Description","County","Region","Associated Property ID","Associated Property Description","Change Indicator","Change Date"
"SY9","Freehold","12 Park Road, Epsom KT18 5BB","SURREY","SOUTH EAST","7","12 Park Road, Epsom, KT18 5BB","",""
"SY9","Freehold","12 Park Road, Epsom KT18 5BB","SURREY","SOUTH EAST","8","12a Park Road, Epsom, KT18 5BB","",""
"2"
'''


def test_a_leases_file_is_read_with_its_postcodes_terms_and_clause_flag_and_the_footer_skipped() -> None:
    got = list(R.parse_csv(io.StringIO(LEASES), "leases"))
    assert len(got) == 2  # the footer row count is not a lease
    a, b = got
    assert (a["title_no"], a["pc"], a["dated"], a["alienation"], a["price"], a["uprn"]) == ("SY1234", "KT174AA", "2015-03-12", True, 250000, "100061234567")
    assert a["address"].startswith("Flat 3, 10 High Street") and a["term"].startswith("125 years")
    assert b["pc"] == "KT174AA" and b["reg_order"] == 2 and b["alienation"] is False  # no associated address: the register's description, with its postcode


def test_a_covenants_file_gives_a_title_and_an_address_per_row() -> None:
    got = list(R.parse_csv(io.StringIO(COVENANTS), "res_cov"))
    assert [g["address"] for g in got] == ["12 Park Road, Epsom, KT18 5BB", "12a Park Road, Epsom, KT18 5BB"]
    assert {g["pc"] for g in got} == {"KT185BB"} and {g["title_no"] for g in got} == {"SY9"}


def test_the_file_name_says_which_dataset_it_is() -> None:
    assert [LN.dataset_of(n) for n in ("CCOD_FULL_2026_11.csv", "OCOD_FULL_2026_11.zip", "LEASES_FULL_2026_11.csv", "RES_COV_FULL_2026_11.csv")] == ["ccod", "ocod", "leases", "res_cov"]
    assert R.postcode_in("nothing here") is None and R.postcode_in("Land at (ec1a 1bb)") == "EC1A1BB"


def test_the_words_never_claim_what_the_data_does_not_hold() -> None:
    lease = {"dated": "2015-03-12", "term": "125 years", "alienation": True, "price": 250000}
    assert R.lease_words(lease) == "lease dated 2015-03-12, term: 125 years, the register limits selling or subletting it, price paid £250,000"
    assert "not what it restricts" in R.covenant_summary(3, 120) and "3 registered titles" in R.covenant_summary(3, 120)


def _profile(**extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"constraints": [], "titles": [], "changes": [], "businesses": [], "sales": [], "problems": [], "sales_summary": {"n": 0},
                            "leases": [], "lease_n": 0, "covenants": [], "covenant_n": 0}
    return {**base, **extra}


def test_a_place_lists_its_leases_and_covenants_and_says_when_a_file_is_not_loaded() -> None:
    o = _profile(lease_n=2, leases=[{"title_no": "SY1234", "address": "Flat 3", "dated": "2015-03-12", "term": "125 years"}],
                 covenant_n=1, covenants=[{"title_no": "SY9", "address": "12 Park Road"}], leases_loaded=5, covenants_loaded=5)
    secs = {s["title"]: s for s in P.place_sections(o)}
    assert secs["Registered leases here (Land Registry)"]["items"][0]["label"] == "Flat 3"
    assert "not what it restricts" in secs["Restrictive covenants recorded here (Land Registry)"]["text"]
    assert "2 registered leases" in P.place_words(o)
    empty = {s["title"]: s["text"] for s in P.place_sections(_profile(leases_loaded=0, covenants_loaded=0))}
    assert "No Registered Leases file" in empty["Registered leases here"] and "No Restrictive Covenants file" in empty["Restrictive covenants recorded here"]
