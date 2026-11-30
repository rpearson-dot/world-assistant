"""Buzz: reading a post, deciding an area is unusually busy, the Bluesky client, what is kept, and how it is declared."""

from __future__ import annotations

import importlib.util
import json
import os
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.modules import registry
from app.modules.buzz import service as V
from app.modules.buzz import spike as SP
from app.modules.buzz import store as S
from app.modules.buzz import tone as T
from app.modules.buzz import tools as BT
from app.modules.buzz.sources.bluesky import normalise as N
from app.modules.buzz.sources.bluesky.client import Bluesky, BlueskyError

NOW = datetime(2026, 11, 30, 14, 5, tzinfo=UTC)
URL = os.environ.get("WA_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
VERSIONS = Path(__file__).parent.parent / "migrations" / "versions"


# --- reading a post ---------------------------------------------------------------------------------------------------
def test_incident_words_are_found_as_kinds_and_jokes_are_not_incidents() -> None:
    assert T.incident_terms("Two fire engines and police on the High Street, road closed") == ["fire", "police", "road closed"]
    assert T.incident_terms("Sirens everywhere in Epsom") == ["sirens"]
    assert T.incident_terms("this is fire 🔥") == [] and T.incident_terms("a crash course in baking") == []
    assert T.incident_terms("Firefly is a good show") == []  # a word inside another word is not the word


def test_an_area_must_be_named_as_a_whole_word() -> None:
    assert T.mentions("Lovely day in Epsom!", "Epsom") and T.mentions("epsom downs", "Epsom")
    assert not T.mentions("Epsomite salts", "Epsom") and not T.mentions("nothing here", "Epsom")


def test_tone_reads_glad_and_unhappy_and_turns_a_negated_word_round() -> None:
    assert T.tone("Lovely brilliant evening, fantastic food") == "positive"
    assert T.tone("Rubbish service and the food was cold") == "negative"
    assert T.tone("not bad at all") == "positive" and T.tone("not good") == "negative"
    assert T.tone("Went to the shops") == "neutral"


# --- is it unusual ----------------------------------------------------------------------------------------------------
def _slots(per_hour: list[int], last_hour: int, now: datetime = NOW) -> dict[datetime, int]:
    """per_hour: counts for each earlier hour, oldest first, put in the first slot of that hour; last_hour spread over the last hour."""
    out: dict[datetime, int] = {}
    start = SP.slot_of(now) - timedelta(minutes=45) - timedelta(hours=len(per_hour))
    for i, n in enumerate(per_hour):
        out[start + timedelta(hours=i)] = n
    for j in range(4):
        out[SP.slot_of(now) - timedelta(minutes=15 * j)] = last_hour // 4 + (1 if j < last_hour % 4 else 0)
    return out


def test_a_busy_hour_against_a_quiet_history_is_unusual() -> None:
    got = SP.assess(_slots([0, 1, 0, 0, 1, 0] * 6, 8), NOW)  # 36 quiet hours
    assert got["flagged"] and got["level"] == "unusual" and not got["learning"] and got["recent"] == 8


def test_an_ordinary_busy_area_does_not_flag_itself() -> None:
    assert not SP.assess(_slots([6, 5, 7, 6, 5, 6] * 6, 8), NOW)["flagged"]  # about 6 an hour usually; 8 is not three times that


def test_a_new_area_needs_more_before_it_is_flagged() -> None:
    quiet = _slots([0, 0, 0], 4)
    assert SP.assess(quiet, NOW)["learning"] and not SP.assess(quiet, NOW)["flagged"]
    assert SP.assess(_slots([0, 0, 0], 7), NOW)["flagged"]


def test_a_few_posts_is_never_a_spike() -> None:
    assert not SP.assess(_slots([0] * 40, 2), NOW)["flagged"]


def test_the_mood_is_only_given_when_there_are_enough_posts() -> None:
    assert SP.share(1, 1, 4) == {"n": 6, "positive": None, "negative": None}
    assert SP.share(12, 4, 24) == {"n": 40, "positive": 30, "negative": 10}


# --- the Bluesky parts -------------------------------------------------------------------------------------------------
def _post(text_: str, minutes_ago: int, rkey: str = "3kabc") -> dict[str, Any]:
    at = (NOW - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return {"uri": f"at://did:plc:abc123/app.bsky.feed.post/{rkey}", "author": {"handle": "someone.bsky.social", "displayName": "Someone"},
            "record": {"text": text_, "createdAt": at}}  # fmt: skip


def test_posts_are_reduced_to_time_text_and_a_link_without_the_author() -> None:
    got = N.parse_posts({"posts": [_post("Police in Epsom", 5), {"uri": "x", "record": {"text": ""}}, {"record": {"createdAt": "nonsense", "text": "a"}}]})
    assert len(got) == 1 and set(got[0]) == {"at", "text", "uri"}
    assert N.link(got[0]["uri"]) == "https://bsky.app/profile/did:plc:abc123/post/3kabc" and N.link("junk") is None


def test_counting_keeps_only_posts_that_name_the_area_and_leaves_out_a_partly_read_slot() -> None:
    posts = [{"at": NOW - timedelta(minutes=m), "text": t, "uri": f"at://did:plc:a/app.bsky.feed.post/r{m}"}
             for m, t in [(2, "Police and fire engines in Epsom"), (6, "Epsom is lovely today"), (9, "Police in Leatherhead"), (200, "Epsom old news")]]  # fmt: skip
    slots, hot = V.slot_counts(posts, "Epsom", NOW, truncated=False)
    assert sum(c["n"] for c in slots.values()) == 3 and sum(c["incident"] for c in slots.values()) == 1 and sum(c["positive"] for c in slots.values()) == 1
    assert [h["kinds"] for h in hot] == [["police", "fire"]]
    cut, _ = V.slot_counts(posts, "Epsom", NOW, truncated=True)  # the oldest post's slot was cut off by the page, so it is not counted
    assert sum(c["n"] for c in cut.values()) == 2


def test_area_names_lose_the_council_words() -> None:
    assert V.clean_name("Epsom and Ewell District") == "Epsom and Ewell" and V.clean_name("City of Westminster") == "Westminster"
    assert V.clean_name("Sutton London Boro") == "Sutton" and V.key_of("Epsom and Ewell") == "epsom-and-ewell"


def _client(handler: Any, **kw: Any) -> Bluesky:
    return Bluesky(transport=httpx.MockTransport(handler), **kw)


async def test_the_client_signs_in_searches_with_the_session_and_never_repeats_the_password() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.url.path.endswith("createSession"):
            return httpx.Response(200, json={"accessJwt": "tok123"})
        assert req.headers["authorization"] == "Bearer tok123" and req.url.host == "bsky.social"
        assert req.url.params["q"] == '"Epsom"' and req.url.params["sort"] == "latest"
        return httpx.Response(200, json={"posts": [_post("Police in Epsom", 3)]})

    async with _client(handler, handle="@me.bsky.social", app_password="secret-pw") as b:
        got = await b.search('"Epsom"', NOW - timedelta(hours=3))
        again = await b.search('"Epsom"', NOW - timedelta(hours=3))
    assert len(got) == 1 and len(again) == 1 and [r.url.path.split(".")[-1] for r in seen].count("createSession") == 1


async def test_the_client_says_what_to_do_when_search_is_refused_and_leaks_nothing() -> None:
    async with _client(lambda r: httpx.Response(403)) as b:
        with pytest.raises(BlueskyError, match="needs a login"):
            await b.search("x", NOW)

    async with _client(lambda r: httpx.Response(401, json={"error": "AuthenticationRequired"}), handle="me", app_password="pw-secret") as b:
        with pytest.raises(BlueskyError) as e:
            await b.search("x", NOW)
    assert "pw-secret" not in str(e.value)


# --- what is kept --------------------------------------------------------------------------------------------------------
@pytest.fixture
def schema() -> Iterator[None]:
    engine = sa.create_engine(URL)  # type: ignore[arg-type]
    with engine.begin() as conn:
        for t in ("buzz_flag", "buzz_slot", "buzz_area"):
            conn.execute(text(f"DROP TABLE IF EXISTS {t} CASCADE"))
        with Operations.context(MigrationContext.configure(conn)):
            spec = importlib.util.spec_from_file_location("m0078", VERSIONS / "0078_buzz.py")
            assert spec and spec.loader
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            m.upgrade()
    yield
    with engine.begin() as conn:
        for t in ("buzz_flag", "buzz_slot", "buzz_area"):
            conn.execute(text(f"DROP TABLE IF EXISTS {t} CASCADE"))
    engine.dispose()


@pytest.fixture
async def engine(schema: None) -> AsyncIterator[AsyncEngine]:
    e = create_async_engine(URL)  # type: ignore[arg-type]
    yield e
    await e.dispose()


class FakeBluesky:
    def __init__(self, posts: list[dict[str, Any]] | None = None, problem: str | None = None) -> None:
        self.posts, self.problem, self.queries = posts or [], problem, []

    async def search(self, q: str, since: datetime, limit: int = 100) -> list[dict[str, Any]]:
        self.queries.append(q)
        if self.problem:
            raise BlueskyError(self.problem)
        return self.posts


def _posts(n: int, now: datetime = NOW) -> list[dict[str, Any]]:
    return [{"at": now - timedelta(minutes=i % 50), "text": "Police and fire engines in Epsom", "uri": f"at://did:plc:a/app.bsky.feed.post/r{i}"} for i in range(n)]


@needs_db
async def test_a_poll_keeps_counts_not_posts_and_raises_one_flag_with_links(engine: AsyncEngine) -> None:
    a = {"key": "epsom", "name": "Epsom", "lat": 51.33, "lon": -0.27}
    async with engine.begin() as conn:
        await S.ensure_area(conn, a["key"], a["name"], a["lat"], a["lon"])
        # a quiet day before: one incident post an hour
        await S.save_slots(conn, "epsom", {SP.slot_of(NOW - timedelta(hours=h)): {"n": 2, "incident": 1 if h % 3 == 0 else 0, "positive": 1, "negative": 0} for h in range(2, 40)})
    got = await V.poll_area(engine, FakeBluesky(_posts(9)), a, NOW)
    assert got["flagged"] and got["flagged"]["terms"][:2] == ["police", "fire"]
    again = await V.poll_area(engine, FakeBluesky(_posts(9)), a, NOW + timedelta(minutes=15))
    assert not again["flagged"]  # one flag per quiet period, not one per poll
    async with engine.connect() as conn:
        fl = await S.flags(conn, 1)
        cols = {r[0] for r in (await conn.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name IN ('buzz_slot','buzz_flag','buzz_area')"))).all()}
    assert len(fl) == 1 and fl[0]["links"][0].startswith("https://bsky.app/profile/did:plc:a/post/") and fl[0]["area"] == "Epsom"
    assert not cols & {"text", "body", "author", "handle", "content"}
    d = await V.read(engine, "epsom", NOW + timedelta(minutes=15))
    assert d["verdict"]["level"] == "unusual" and "Unusual chatter about police, fire in Epsom" in V.words("Epsom", d)
    assert V.sections("Epsom", d)[0]["title"] == "Possible incident" and V.sections("Epsom", d)[-1]["title"] == "How to read this"


@needs_db
async def test_a_failed_poll_is_remembered_and_said(engine: AsyncEngine) -> None:
    a = {"key": "epsom", "name": "Epsom", "lat": 0.0, "lon": 0.0}
    async with engine.begin() as conn:
        await S.ensure_area(conn, a["key"], a["name"], 0.0, 0.0)
    got = await V.poll_area(engine, FakeBluesky(problem="Bluesky search needs a login: add bluesky_handle"), a, NOW)
    assert "needs a login" in got["problem"]
    d = await V.read(engine, "epsom", NOW)
    assert "not available: Bluesky search needs a login" in V.words("Epsom", d)


@needs_db
async def test_repeat_polls_do_not_add_up_and_old_things_are_tidied(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await S.ensure_area(conn, "epsom", "Epsom", 0.0, 0.0)
        slot = SP.slot_of(NOW)
        await S.save_slots(conn, "epsom", {slot: {"n": 3, "incident": 1, "positive": 0, "negative": 0}})
        await S.save_slots(conn, "epsom", {slot: {"n": 2, "incident": 1, "positive": 0, "negative": 0}})
        await S.save_slots(conn, "epsom", {slot - timedelta(days=30): {"n": 5, "incident": 0, "positive": 0, "negative": 0}})
        await S.tidy(conn)
        got = await S.slots(conn, "epsom", NOW, days=60)
    assert got == {slot: {"n": 3, "incident": 1, "positive": 0, "negative": 0}}


# --- how it is declared ---------------------------------------------------------------------------------------------------
def test_the_module_is_declared_and_reaches_here_the_assistant_and_the_key_test() -> None:
    m = registry.get("buzz")
    assert m and m.sdk == 4 and m.prefixes == ("/v1/buzz",) and set(m.keys) == {"bluesky_handle", "bluesky_app_password"}
    assert set(m.provides) == {"assistant.tools", "key.test", "here.parts"} and {t.name for t in BT.TOOLS} == set(m.tools)
    assert [p[0] for p in registry.import_string(m.provides["here.parts"])] == ["buzz"]


def test_the_login_can_be_saved_from_settings() -> None:
    from app.config import Settings
    from app.secretstore import KNOWN, WEB_KEYS

    for k in ("bluesky_handle", "bluesky_app_password"):
        assert k in WEB_KEYS and k in {x.name for x in KNOWN} and isinstance(getattr(Settings, k), property)


async def test_the_key_test_with_no_login_says_what_to_add() -> None:
    from app.modules.buzz.keytest import test_key

    ok, said = await test_key(SimpleNamespace(bluesky_handle="", bluesky_app_password=""))  # type: ignore[arg-type]
    assert not ok and "app password" in said


async def test_the_tool_answers_for_a_named_area(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.buzz import buzz as B

    async def fake(request: Any, lat: Any, lon: Any, area: Any, poll: bool = True) -> dict[str, Any]:
        assert area == "Epsom and Ewell"
        return {"text": "Nothing unusual.", "area": area, "unusual": False, "verdict": {}, "mood": {}, "posts_24h": 3, "problem": None, "honest": "x"}

    monkeypatch.setattr(B, "here_answer", fake)
    got = await BT.area_chatter_tool(SimpleNamespace(), {"area": "Epsom and Ewell"})
    assert got["text"] == "Nothing unusual." and got["data"]["area"] == "Epsom and Ewell"
    from app.assistant_base import ToolError

    with pytest.raises(ToolError, match="Which area"):
        await BT.area_chatter_tool(SimpleNamespace(), {})


def test_json_in_the_flag_columns_comes_back_as_lists() -> None:
    r = SimpleNamespace(id="x", seen_at=NOW, recent=5, usual=1.0, terms=json.dumps(["fire"]), links=["u"])
    assert S._flag(r)["terms"] == ["fire"] and S._flag(r)["links"] == ["u"]
