"""Enrich: matching a business to a register entry. A match says how sure it is, and a name alone is never more than 'possible'."""

from __future__ import annotations

from app.modules.enrich import match as M


def test_postcodes_are_compared_without_their_space_and_case() -> None:
    assert M.compact_pc("kt17 4aa") == "KT174AA" == M.compact_pc(" KT17  4AA ")
    assert M.pretty_pc("kt174aa") == "KT17 4AA" and M.outward("KT17 4AA") == "KT17"
    assert M.compact_pc("not a postcode") is None and M.compact_pc(None) is None


def test_a_name_loses_its_company_suffix_and_filler_words() -> None:
    assert M.tokens("The Crown Inn (Epsom) Ltd") == ["crown", "inn", "epsom"]
    assert M.tokens("Smith & Sons Limited") == ["smith", "sons"]
    assert M.tokens("The Pub") == []  # nothing left that tells it apart
    assert M.tokens("The Pub", drop_stop=False) == ["the", "pub"]


def test_a_shorter_name_inside_a_longer_one_scores_well_but_not_perfectly() -> None:
    assert M.name_score("The Crown Inn", "THE CROWN INN (EPSOM) LTD") == 0.9
    assert M.name_score("Crown", "Crown Inns of Epsom") == 0.8
    assert M.name_score("Crown", "Anchor") == 0.0 and M.name_score("", "Anchor") == 0.0


def test_a_postcode_in_common_matters_most() -> None:
    assert M.confidence(0.9, True) == "exact"
    assert M.confidence(0.6, True) == "likely"
    assert M.confidence(0.3, True) is None  # same postcode, different name: a neighbour
    assert M.confidence(0.9, False, same_outward=True) == "likely"
    assert M.confidence(0.9, False) == "possible"
    assert M.confidence(0.7, False) is None


CANDIDATES = [
    {"number": "01234567", "name": "THE CROWN INN (EPSOM) LTD", "postcode": "KT17 4AA"},
    {"number": "09999999", "name": "CROWN HOLDINGS LIMITED", "postcode": "M1 1AA"},
    {"number": "07777777", "name": "CROWN INN TRADING LTD", "postcode": "BS1 1AA"},
]


def test_the_best_matches_come_first_and_each_says_how_sure() -> None:
    got = M.best("The Crown Inn", "KT17 4AA", CANDIDATES)
    assert [(c["number"], c["confidence"]) for c in got] == [("01234567", "exact"), ("07777777", "possible")]
    assert got[0]["score"] == 0.9


def test_without_a_postcode_a_name_alone_is_only_possible() -> None:
    got = M.best("The Crown Inn", None, CANDIDATES)
    assert {c["confidence"] for c in got} == {"possible"}


def test_a_subject_key_is_the_name_words_and_where() -> None:
    assert M.subject_key("The Crown Inn", "KT17 4AA") == "the-crown-inn@kt17"
    assert M.subject_key("The Crown Inn", "Epsom") == "the-crown-inn@epsom"
    assert M.subject_key("", None) == "unnamed@"
