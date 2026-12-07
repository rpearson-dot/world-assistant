"""Books, films, TV, music and games in Tell me about: a work is tied to a person or company only by a record (a Wikidata
statement naming them, or their own id on the service), never by a shared name; a credit is followed on only when it
carries a Wikidata id."""

from __future__ import annotations

import asyncio
from typing import Any

from app.modules.subject import plan_media as PM
from app.modules.subject import resolve as R
from app.modules.subject.sources.media import normalise as M
from app.modules.subject.sources.wikidata import normalise as WN


def _stmt(pid: str, q: str) -> dict[str, Any]:
    return {pid: [{"mainsnak": {"datavalue": {"value": {"id": q}}}}]}


def test_an_isbn_is_checked_and_ids_parse() -> None:
    assert M.isbn_of("978-0-14-103614-4") == "9780141036144"
    assert M.isbn_of("ISBN 0-306-40615-2") == "0306406152"
    assert M.isbn_of("9780141036145") is None and M.isbn_of("Lemmings") is None
    assert R.parse("isbn:9780141036144") == ("isbn", "9780141036144")
    assert R.parse("ol:OL45883W") == ("ol", "OL45883W") and R.parse("tmdb:movie:550") == ("tmdb", ("movie", "550"))
    assert R.parse("tmdb:game:1") is None
    assert R.from_isbn("978-0-14-103614-4")[0]["id"] == "isbn:9780141036144"


def test_a_game_or_a_film_on_wikidata_is_a_work() -> None:
    game = {"instance_of": ["Q7889"], "description": "1991 video game", "claims": {"P178": [{"value": "Q1"}]}, "article": "Lemmings"}
    assert WN.kind_of(game) == "work"
    film = {"instance_of": ["Q11424"], "description": "1999 film by David Fincher", "claims": {}, "article": "Fight Club"}
    assert WN.kind_of(film) == "work"
    assert WN.props_for("work")["P178"] == "developer" and WN.props_for("work")["P287"] == "designer"


def test_only_a_statement_naming_them_ties_a_work_to_them() -> None:
    ents = {
        "Q10": {"labels": {"en": {"value": "Lemmings"}}, "descriptions": {"en": {"value": "1991 video game"}},
                "claims": {**_stmt("P178", "Q1"), "P577": [{"mainsnak": {"datavalue": {"value": {"time": "+1991-02-14T00:00:00Z"}}}}]}},
        "Q11": {"labels": {"en": {"value": "A namesake's book"}}, "claims": _stmt("P50", "Q999")},  # the search matched, the statement does not
        "Q12": {"labels": {"en": {"value": "A history of the company"}}, "claims": _stmt("P921", "Q1")},
    }  # fmt: skip
    got = M.linked_works(ents, "Q1", M.ORG_ROLES)
    assert [(w["qid"], w["did"], w["year"]) for w in got] == [("Q10", ["developed"], "1991"), ("Q12", ["is about them"], "")]


class FakeWd:
    def __init__(self, ents: dict[str, Any]) -> None:
        self.ents = ents
        self.asked: list[Any] = []

    async def statements_naming(self, qid: str, props: list[str], limit: int = 40) -> dict[str, Any]:
        self.asked.append((qid, tuple(props)))
        return self.ents


class FakeOl:
    async def author_works(self, olid: str) -> dict[str, Any]:
        return {"entries": [{"key": "/works/OL1W", "title": "A Novel", "first_publish_date": "2001"}]}

    async def isbn(self, isbn: str) -> dict[str, Any]:
        return {"key": "/books/OL9M", "title": "A Novel", "publishers": ["Example Press"], "publish_date": "2001",
                "works": [{"key": "/works/OL1W"}], "authors": [{"key": "/authors/OL1A"}]}  # fmt: skip

    async def work(self, olid: str) -> dict[str, Any]:
        return {"title": "A Novel", "first_publish_date": "2001", "authors": [{"author": {"key": "/authors/OL1A"}}, {"author": {"key": "/authors/OL2A"}}],
                "subjects": ["Fiction"]}  # fmt: skip

    async def author(self, olid: str) -> dict[str, Any]:
        return {"name": "Person A", "remote_ids": {"wikidata": "Q5000"}} if olid == "OL1A" else {"name": "Person B"}


class FakeTmdb:
    async def person_credits(self, pid: str) -> dict[str, Any]:
        return {"cast": [{"media_type": "movie", "id": 1, "title": "Film One", "release_date": "2010-01-01", "character": "Someone", "popularity": 5}],
                "crew": [{"media_type": "movie", "id": 1, "title": "Film One", "job": "Producer", "popularity": 5},
                         {"media_type": "tv", "id": 2, "name": "Show Two", "first_air_date": "2015-05-05", "job": "Director", "popularity": 9}]}  # fmt: skip

    async def title(self, kind: str, tid: str) -> dict[str, Any]:
        return {"title": "Film One", "release_date": "2010-01-01", "overview": "A film.", "genres": [{"name": "Drama"}],
                "production_companies": [{"name": "Example Films Ltd"}], "external_ids": {"imdb_id": "tt0000001", "wikidata_id": "Q700"},
                "credits": {"crew": [{"id": 31, "name": "Person C", "job": "Director"}], "cast": [{"id": 32, "name": "Person D", "character": "Lead"}]}}  # fmt: skip

    async def person_ids(self, pid: str) -> dict[str, Any]:
        return {"wikidata_id": "Q31"} if pid == "31" else {}


class FakeMb:
    async def release_groups(self, mbid: str) -> dict[str, Any]:
        return {"release-groups": [{"id": "rg1", "title": "First Album", "first-release-date": "1999-03-01", "primary-type": "Album"}]}


def test_a_persons_works_come_from_statements_and_their_own_ids_only() -> None:
    ents = {"Q20": {"labels": {"en": {"value": "Film One"}}, "claims": _stmt("P57", "Q1")},
            "Q21": {"labels": {"en": {"value": "Namesake's film"}}, "claims": _stmt("P57", "Q2")}}  # fmt: skip
    ent = {"id": "Q1", "claims": {"P648": [{"value": "OL1A"}], "P4985": [{"value": "77"}], "P434": [{"value": "a" * 8 + "-" + "b" * 4 + "-" + "c" * 4 + "-" + "d" * 4 + "-" + "e" * 12}],
                                  "P345": [{"value": "nm0000001"}]}}  # fmt: skip
    wd = FakeWd(ents)
    found, problems = asyncio.run(PM.works_of(wd, PM.Media(ol=FakeOl(), tmdb=FakeTmdb(), mb=FakeMb()), ent, "person"))
    titles = [f["title"] for f in found]
    assert "Film One" in titles and not any("Namesake" in t for t in titles)
    assert wd.asked[0][0] == "Q1" and "P57" in wd.asked[0][1] and "P921" in wd.asked[0][1]
    assert next(f for f in found if f["title"] == "Film One")["subject"] == "wd:Q20"
    assert "A Novel (2001)" in titles and next(f for f in found if f["title"] == "A Novel (2001)")["subject"] == "ol:OL1W"
    show = next(f for f in found if f["title"].startswith("Show Two"))
    assert show["subject"] == "tmdb:tv:2" and titles.index(show["title"]) < titles.index("Film One (2010)")  # best known first
    assert "Appeared in as someone; producer." == next(f for f in found if f["title"] == "Film One (2010)")["text"]
    assert "First Album (1999)" in titles and any(f["source"] == "imdb" and "nm0000001" in (f["url"] or "") for f in found)
    assert problems == []
    _, p2 = asyncio.run(PM.works_of(FakeWd({}), PM.Media(ol=None, tmdb=None, mb=None), {"id": "Q1", "claims": {"P4985": [{"value": "77"}]}}, "person"))
    assert p2 == ["Films and TV need a TMDB key (Settings)."]


def test_a_books_and_a_films_credits_are_followed_only_with_a_wikidata_id() -> None:
    name, _p, found, _pr = asyncio.run(PM.about_book(PM.Media(ol=FakeOl()), "isbn", "9780141036144"))
    a = {f["title"]: f for f in found if f["title"].startswith("Author:")}
    assert name == "A Novel" and a["Author: Person A"]["subject"] == "wd:Q5000" and a["Author: Person B"]["subject"] is None
    name, _p, found, _pr = asyncio.run(PM.about_title(PM.Media(tmdb=FakeTmdb()), "movie", "1"))
    c = {f["title"]: f for f in found}
    assert name == "Film One" and c["Person C: Director"]["subject"] == "wd:Q31" and c["Person D: plays Lead"]["subject"] is None
    assert c["On Wikidata"]["subject"] == "wd:Q700" and "tt0000001" in c["IMDb page"]["url"]
    _n, _p, f3, pr3 = asyncio.run(PM.about_title(PM.Media(tmdb=None), "movie", "1"))
    assert f3 == [] and pr3 == ["Films and TV need a TMDB key (Settings)."]
