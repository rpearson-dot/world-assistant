"""The Gazette: only company and place notices are read in (never notices about people, never the submitter's name),
one request every 10 seconds across processes, a 429 respected, the nightly search kept to The Gazette's crawling hours,
and what is kept answering Here, the tool and Tell me about."""

from __future__ import annotations

import asyncio
import importlib
import json
import os
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
import sqlalchemy as sa
from sqlalchemy import text

from app.modules.gazette import client as GZ

URL = os.environ.get("WA_TEST_DATABASE_URL")


def entry(nid: str, code: int, title: str, lat: float | None = 51.5, lon: float | None = -0.1, content: str = "<div><p>Text</p></div>") -> str:
    geo = f'"geo:Point": {{"geo:lat": "{lat}", "geo:long": "{lon}"}}, "geo:Point": {{"geo:lat": "52.0", "geo:long": "-1.0"}},' if lat is not None else ""
    return (f'{{"id": "https://www.thegazette.co.uk/id/notice/{nid}", "f:notice-code": "{code}", "f:name": "Donna", '
            f'"f:familyName": "Charles", "title": "{title}", "published": "2026-12-04T15:20:25", '
            f'"category": {{"@term": "Cat {code}"}}, {geo} "content": {json.dumps(content)}}}')  # fmt: skip


def feed(*entries: str, total: int | None = None) -> str:
    n = total if total is not None else len(entries)
    return '{"f:total": "' + str(n) + '", "entry": [' + ", ".join(entries) + "]}"


def test_only_company_and_place_notices_are_read_in_and_never_a_person_s_name() -> None:
    body = feed(entry("1", 1601, "Town and Country Planning"), entry("2", 2450, "ACME LTD"), entry("3", 2503, "John Smith"),
                entry("4", 2903, "Jane Doe deceased"), entry("5", 2604, "Trustee Act"), entry("6", 2702, "Smith & Jones"),
                entry("7", 1501, "Road Traffic Acts", content="<div><p>A &amp; B <b>road</b></p></div>"), total=9)  # fmt: skip
    total, got = GZ.parse(body)
    assert total == 9 and [n["id"] for n in got] == ["1", "2", "7"]
    assert {n["kind"] for n in got} == {"place", "company"} and got[1]["kind"] == "company"
    assert got[0]["lat"] == 51.5 and got[0]["url"] == "https://www.thegazette.co.uk/notice/1"  # the first point of two
    assert got[2]["excerpt"] == "A & B road"
    assert "Donna" not in json.dumps(got) and "Charles" not in json.dumps(got)  # the submitter is never kept


def test_the_crawling_hours() -> None:
    uk = ZoneInfo("Europe/London")
    assert GZ.night(datetime(2026, 12, 6, 2, 23, tzinfo=uk)) and GZ.night(datetime(2026, 12, 6, 21, 0, tzinfo=uk))
    assert not GZ.night(datetime(2026, 12, 6, 7, 0, tzinfo=uk)) and not GZ.night(datetime(2026, 12, 6, 13, 0, tzinfo=uk))


class FakeRedis:
    def __init__(self) -> None:
        self.d: dict[str, Any] = {}
        self.refused = 0

    async def get(self, k: str) -> Any:
        return self.d.get(k)

    async def set(self, k: str, v: Any, ex: Any = None, px: Any = None, nx: bool = False) -> bool:
        if nx and k in self.d:
            self.refused += 1
            if self.refused >= 2:  # the slot runs out
                del self.d[k]
            return False
        self.d[k] = v
        return True

    async def pttl(self, k: str) -> int:
        return 1


async def test_one_request_at_a_time_with_an_identifying_user_agent_and_a_429_is_respected() -> None:
    seen: list[httpx.Request] = []
    answers = [httpx.Response(200, text=feed(entry("1", 1601, "Planning"))), httpx.Response(429, headers={"Retry-After": "120"})]

    def answer(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return answers.pop(0)

    r = FakeRedis()
    async with httpx.AsyncClient(transport=httpx.MockTransport(answer), headers={"User-Agent": GZ.UA}) as c:
        total, got = await GZ.search(r, {"categorycode": "16"}, c)
        assert total == 1 and got[0]["id"] == "1"
        with pytest.raises(GZ.GazetteError, match="wait 120 seconds"):
            await GZ.search(r, {"categorycode": "16"}, c)  # waits for the slot first: the first request still holds it
    assert r.refused >= 1  # the second waited its turn
    assert float(r.d[GZ.WAIT_KEY]) > 0  # and nothing is sent until Retry-After has passed
    assert seen[0].headers["User-Agent"] == GZ.UA and GZ.UA.startswith("WorldAssistant/") and GZ.UA.endswith("world-assistant)")
    assert seen[0].url.path == "/all-notices/notice/data.json" and seen[0].url.params["sort-by"] == "latest-date"


@pytest.fixture
def db() -> Any:
    mig = importlib.import_module("migrations.versions.0092_gazette")
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    sync = sa.create_engine(URL)  # type: ignore[arg-type]
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS gazette_notice, gazette_search, place, enrich_org, job_run CASCADE"))
        conn.execute(text("CREATE TABLE place (id text primary key, name text, kind text, postcode text, lat float, lon float)"))
        conn.execute(text("CREATE TABLE enrich_org (id text primary key, name text)"))
        conn.execute(text("CREATE TABLE job_run (id bigserial primary key, job text, started_at timestamptz default now(), "
                          "finished_at timestamptz, status text default 'running', result jsonb, error text, process text, progress text)"))  # fmt: skip
        mig.op = Operations(MigrationContext.configure(conn))  # type: ignore[attr-defined]
        mig.upgrade()
        conn.execute(text("INSERT INTO place VALUES ('home', 'Home', 'home', 'KT17 4AA', 51.334, -0.269)"))
        conn.execute(text("INSERT INTO enrich_org VALUES ('ch:01234567', 'ACME LIMITED')"))
    yield URL
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS gazette_notice, gazette_search, place, enrich_org, job_run CASCADE"))
    sync.dispose()


@pytest.mark.skipif(not URL, reason="needs WA_TEST_DATABASE_URL")
def test_kept_notices_answer_here_the_tool_and_tell_me_about_and_a_week_old_search_is_not_asked_again(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.gazette import api as A

    asked: list[dict[str, Any]] = []

    async def search(redis: Any, params: dict[str, Any], client: Any = None) -> Any:
        asked.append(params)
        if "text" in params:  # a company: one of its own notices, and one that only mentions another number
            return 2, GZ.parse(feed(entry("c1", 2450, "ACME LIMITED", content="<p>Company Number: 01234567</p>"),
                                    entry("c2", 2433, "OTHER LTD", content="<p>Company Number: 07654321</p>")))[1]  # fmt: skip
        return 2, GZ.parse(feed(entry("p1", 1601, "Planning: 2 High Street", lat=51.3345, lon=-0.2685),
                                entry("p2", 1501, "Road Traffic Acts", lat=51.40, lon=-0.10)))[1]  # fmt: skip (the second is 15 km away)

    monkeypatch.setattr(GZ, "search", search)

    async def go() -> tuple[Any, ...]:
        engine = create_async_engine(db)
        req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine, redis=None)))
        try:
            near = await A.get_near(req, 51.334, -0.269, "KT17 4AA")
            again = await A.get_near(req, 51.334, -0.269, "KT17 4AA")
            co = await A.get_company(req, "01234567", "Acme Ltd")
            secs = await A.subject_sections(req, "organisation", {"name": "ACME LIMITED", "ch_number": "01234567"})
            return near, again, co, secs
        finally:
            await engine.dispose()

    near, again, co, secs = asyncio.run(go())
    assert again["notices"] == near["notices"]  # the same, from what is kept
    assert [n["id"] for n in near["notices"]] == ["p1"] and not near["blank"]  # within a mile only
    assert near["sections"][0]["title"] == "Notices nearby in The Gazette" and "1 planning" in near["text"]
    assert len([a for a in asked if "location-postcode-1" in a]) == 1  # asked again within a week: answered from what is kept
    assert [n["id"] for n in co["notices"]] == ["c1"]  # only the notice that is the company's own
    assert secs[0]["title"] == "Notices in The Gazette" and secs[0]["items"][0]["url"].endswith("/notice/c1")


@pytest.mark.skipif(not URL, reason="needs WA_TEST_DATABASE_URL")
def test_the_nightly_search_covers_places_and_companies_and_only_runs_at_night(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.gazette import api as A

    asked: list[dict[str, Any]] = []

    async def search(redis: Any, params: dict[str, Any], client: Any = None) -> Any:
        asked.append(params)
        return 0, []

    monkeypatch.setattr(GZ, "search", search)
    uk = ZoneInfo("Europe/London")

    async def go() -> tuple[Any, Any]:
        engine = create_async_engine(db)
        try:
            return (await A.sync(engine, None, datetime(2026, 12, 6, 13, 0, tzinfo=uk)),
                    await A.sync(engine, None, datetime(2026, 12, 6, 2, 23, tzinfo=uk)))  # fmt: skip
        finally:
            await engine.dispose()

    day, night = asyncio.run(go())
    assert "skipped" in day and night["places"] == 1 and night["companies"] == 1
    assert asked[0]["location-postcode-1"] == "KT17 4AA" and asked[1]["text"] == "01234567"
    assert "25" not in asked[0]["categorycode"].split("+") and "29" not in asked[0]["categorycode"].split("+")


async def test_tell_me_about_asks_every_module_that_offers_sections(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules import registry
    from app.modules.subject import plan as PL

    got: list[tuple[str, dict[str, Any]]] = []

    async def sections(request: Any, kind: str, about: dict[str, Any]) -> list[dict[str, Any]]:
        got.append((kind, about))
        return [{"title": "Notices in The Gazette", "text": "", "items": [{"label": "Petitions to Wind Up: 2026-12-04", "text": "x", "url": "https://www.thegazette.co.uk/notice/1"}], "conf": "high"}]

    monkeypatch.setattr(registry, "provided", lambda point: [("gazette", sections)] if point == "subject.sections" else [])
    found = await PL.module_sections(None, "ch", "01234567", "ACME LTD", {})
    assert got == [("organisation", {"name": "ACME LTD", "ch_number": "01234567"})]
    assert [f["title"] for f in found] == ["Notices in The Gazette", "Petitions to Wind Up: 2026-12-04"] and found[1]["under"]
    assert await PL.module_sections(None, "wd", "Q1", "Topic", {}) == []  # nothing to go on: nobody is asked
