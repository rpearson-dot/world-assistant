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
    assert len(got) == 1 and set(got[0]) == {"at", "text", "uri", "by"} and got[0]["by"] == "did:plc:abc123"
    assert N.link(got[0]["uri"]) == "https://bsky.app/profile/did:plc:abc123/post/3kabc" and N.link("junk") is None


def test_counting_keeps_only_posts_that_name_the_area_and_leaves_out_a_partly_read_slot() -> None:
    posts = [{"at": NOW - timedelta(minutes=m), "text": t, "uri": f"at://did:plc:a{m}/app.bsky.feed.post/r{m}", "by": f"did:plc:a{m}"}
             for m, t in [(2, "Police and fire engines in Epsom"), (6, "Epsom is lovely today"), (9, "Police in Leatherhead"), (200, "Epsom old news")]]  # fmt: skip
    slots, hot, mine = V.slot_counts(posts, "Epsom", NOW, truncated=False)
    assert sum(c["n"] for c in slots.values()) == 3 and sum(c["incident"] for c in slots.values()) == 1 and sum(c["positive"] for c in slots.values()) == 1
    assert sum(c["accounts"] for c in slots.values()) == 3 and sum(c["incident_accounts"] for c in slots.values()) == 1 and len(mine) == 3
    assert [h["kinds"] for h in hot] == [["police", "fire"]]
    cut, _, _ = V.slot_counts(posts, "Epsom", NOW, truncated=True)  # the oldest post's slot was cut off by the page, so it is not counted
    assert sum(c["n"] for c in cut.values()) == 2
    kept, _, _ = V.slot_counts(posts, "Epsom", NOW, truncated=True, drop_oldest=False)
    assert sum(c["n"] for c in kept.values()) == 3


def test_one_account_posting_ten_times_is_one_account_in_the_spike_count() -> None:
    posts = [{"at": NOW - timedelta(minutes=i), "text": f"Police outside Epsom station number {i}", "uri": "", "by": "did:plc:same"} for i in range(10)]
    slots, _, _ = V.slot_counts(posts, "Epsom", NOW, truncated=False)
    assert sum(c["incident"] for c in slots.values()) == 10 and sum(c["incident_accounts"] for c in slots.values()) == len(slots)
    assert sum(V.spike_counts(slots).values()) == len(slots)
    old = {NOW: {"n": 3, "incident": 3, "positive": 0, "negative": 0}}  # a slot kept before accounts were counted falls back to its posts
    assert V.spike_counts(old) == {NOW: 3}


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
        for t in ("buzz_alert", "buzz_flag", "buzz_slot", "buzz_area"):
            conn.execute(text(f"DROP TABLE IF EXISTS {t} CASCADE"))
        with Operations.context(MigrationContext.configure(conn)):
            for n, f in (("m0078", "0078_buzz.py"), ("m0079", "0079_buzz_signals.py")):
                spec = importlib.util.spec_from_file_location(n, VERSIONS / f)
                assert spec and spec.loader
                m = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(m)
                m.upgrade()
    yield
    with engine.begin() as conn:
        for t in ("buzz_alert", "buzz_flag", "buzz_slot", "buzz_area"):
            conn.execute(text(f"DROP TABLE IF EXISTS {t} CASCADE"))
    engine.dispose()


@pytest.fixture
async def engine(schema: None) -> AsyncIterator[AsyncEngine]:
    e = create_async_engine(URL)  # type: ignore[arg-type]
    yield e
    await e.dispose()


class FakeBluesky:
    def __init__(self, posts: list[dict[str, Any]] | None = None, problem: str | None = None, history: list[dict[str, Any]] | None = None) -> None:
        self.posts, self.problem, self.queries, self.history = posts or [], problem, [], history or []

    async def profiles(self, dids: list[str]) -> list[dict[str, Any]]:
        return [{"created": NOW - timedelta(days=3), "avatar": False, "bio": False, "followers": 0} for _ in dids]

    async def search(self, q: str, since: datetime, limit: int = 100, until: datetime | None = None) -> list[dict[str, Any]]:
        self.queries.append(q)
        if until is not None and not self.history:
            return []
        if until is not None:
            return [p for p in self.history if since <= p["at"] < until][:limit]
        if self.problem:
            raise BlueskyError(self.problem)
        return self.posts


_SAYS = ["Police and fire engines in Epsom", "Sirens all over Epsom, ambulance by the station", "Road closed near Epsom, police cordon up",
         "Big smoke over Epsom, anyone know what is happening", "Helicopter circling Epsom with police everywhere", "Epsom high street closed, police and ambulance",
         "Something going on in Epsom, lots of blue lights", "Fire brigade just raced through Epsom", "Police everywhere in Epsom town centre"]  # fmt: skip


def _posts(n: int, now: datetime | None = None, same: bool = False) -> list[dict[str, Any]]:
    """n incident posts from n different accounts, each in its own words (or all the same words)."""
    now = now or NOW
    return [{"at": now - timedelta(minutes=i % 50), "text": ("Police and fire engines in Epsom" if same else _SAYS[i % len(_SAYS)] + (" " * 0) + f" {i}"),
             "uri": f"at://did:plc:a{i}/app.bsky.feed.post/r{i}", "by": f"did:plc:a{i}"} for i in range(n)]


@needs_db
async def test_a_poll_keeps_counts_not_posts_and_raises_one_flag_with_links(engine: AsyncEngine, notes: list[dict[str, Any]]) -> None:
    a = {"key": "epsom", "name": "Epsom", "lat": 51.33, "lon": -0.27}
    async with engine.begin() as conn:
        await S.ensure_area(conn, a["key"], a["name"], a["lat"], a["lon"])
        # a quiet day before: one incident post an hour
        await S.save_slots(conn, "epsom", {SP.slot_of(NOW - timedelta(hours=h)): {"n": 2, "incident": 1 if h % 3 == 0 else 0, "positive": 1, "negative": 0} for h in range(2, 40)})
    got = await V.poll_area(engine, FakeBluesky(_posts(9)), a, NOW)
    assert got["flagged"] and "police" in got["flagged"]["terms"] and got["flagged"]["confidence"] in ("low", "medium")  # social talk alone is never high
    again = await V.poll_area(engine, FakeBluesky(_posts(9)), a, NOW + timedelta(minutes=15))
    assert not again["flagged"]  # one flag per quiet period, not one per poll
    async with engine.connect() as conn:
        fl = await S.flags(conn, 36500)
        cols = {r[0] for r in (await conn.execute(text("SELECT column_name FROM information_schema.columns WHERE table_name IN ('buzz_slot','buzz_flag','buzz_area')"))).all()}
    assert len(fl) == 1 and fl[0]["links"][0].startswith("https://bsky.app/profile/did:plc:a") and fl[0]["area"] == "Epsom"
    assert not cols & {"text", "body", "author", "handle", "content", "did", "account"}
    d = await V.read(engine, "epsom", NOW + timedelta(minutes=15))
    assert d["verdict"]["level"] == "unusual" and "Unusual chatter about" in V.words("Epsom", d) and "Unverified." in V.words("Epsom", d)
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
    now = datetime.now(UTC)  # tidying goes by the database's clock
    async with engine.begin() as conn:
        await S.ensure_area(conn, "epsom", "Epsom", 0.0, 0.0)
        slot = SP.slot_of(now)
        await S.save_slots(conn, "epsom", {slot: {"n": 3, "incident": 1, "positive": 0, "negative": 0}})
        await S.save_slots(conn, "epsom", {slot: {"n": 2, "incident": 1, "positive": 0, "negative": 0}})
        await S.save_slots(conn, "epsom", {slot - timedelta(days=40): {"n": 5, "incident": 0, "positive": 0, "negative": 0}})
        await S.tidy(conn)
        got = await S.slots(conn, "epsom", now, days=60)
    assert list(got) == [slot] and (got[slot]["n"], got[slot]["incident"]) == (3, 1)


# --- how it is declared ---------------------------------------------------------------------------------------------------
def test_the_module_is_declared_and_reaches_here_the_assistant_and_the_key_test() -> None:
    m = registry.get("buzz")
    assert m and m.sdk == 4 and m.prefixes == ("/v1/buzz",) and set(m.keys) == {"bluesky_handle", "bluesky_app_password"}
    assert set(m.provides) == {"assistant.tools", "key.test", "here.parts"} and set(m.tools) == {"area_chatter", "watch_trip", "chatter_alerts"} and {t.name for t in BT.TOOLS} == set(m.tools)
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
    r = SimpleNamespace(id="x", seen_at=NOW, recent=5, usual=1.0, terms=json.dumps(["fire"]), links=["u"], confidence=None, signals="{}")
    assert S._flag(r)["terms"] == ["fire"] and S._flag(r)["links"] == ["u"]


# --- repeated wording ---------------------------------------------------------------------------------------------------
from app.modules.buzz import similar as SM
from app.modules.buzz import trust as TR


def _tweaked(n: int, minutes_apart: float = 1.0) -> list[dict[str, Any]]:
    swap = ["so", "still", "now", "yet", "here", "sadly", "again", "truly", "once more"]
    return [{"text": f"The Conservative psychodrama continues {swap[i % len(swap)]} today #politics", "by": f"did:plc:b{i}", "at": NOW - timedelta(minutes=i * minutes_apart)} for i in range(n)]


def test_slightly_reworded_copies_from_many_accounts_are_one_cluster_but_people_describing_one_event_are_not() -> None:
    c = SM.clusters(_tweaked(6))
    assert len(c) == 1 and c[0]["n"] == 6 and len(c[0]["accounts"]) == 6
    event = [{"text": t, "by": f"x{i}", "at": NOW} for i, t in enumerate(_SAYS[:6])]
    assert SM.clusters(event) == []


def test_a_cluster_is_called_what_was_seen_and_nothing_more() -> None:
    assert SM.label(None) == {"level": None}
    assert SM.label(SM.clusters(_tweaked(3, 90))[0])["level"] == "repeated"  # three accounts, spread over hours
    assert SM.label(SM.clusters(_tweaked(6))[0])["level"] == "coordinated"  # six accounts within minutes
    new = SM.account_signs([{"created": NOW - timedelta(days=3), "avatar": False, "bio": False, "followers": 0}] * 6, NOW)
    assert SM.label(SM.clusters(_tweaked(6))[0], new)["level"] == "automation"
    old = SM.account_signs([{"created": NOW - timedelta(days=900), "avatar": True, "bio": True, "followers": 200}] * 6, NOW)
    assert SM.label(SM.clusters(_tweaked(6))[0], old)["level"] == "coordinated"
    assert "6 near-identical posts from 6 accounts" in SM.describe(SM.label(SM.clusters(_tweaked(6))[0], new)) and "under a month old" in SM.describe(SM.label(SM.clusters(_tweaked(6))[0], new))


def test_a_catchphrase_used_by_many_accounts_is_found_and_the_areas_own_name_is_not_one() -> None:
    got = SM.phrases(_tweaked(8), skip="Epsom", min_accounts=5)
    assert got and "conservative psychodrama" in got[0]["phrase"] and got[0]["accounts"] == 8
    plain = [{"text": t, "by": f"u{i}", "at": NOW} for i, t in enumerate(_SAYS)]
    assert SM.phrases(plain, skip="Epsom", min_accounts=5) == []


# --- the usual hour of the week -------------------------------------------------------------------------------------------
def test_the_same_hour_of_the_week_is_the_usual_when_there_are_weeks_of_history() -> None:
    counts: dict[datetime, int] = {}
    for k in range(4):  # every Monday at this time was busy: 6 an hour
        for j in range(4):
            counts[SP.slot_of(NOW) - timedelta(minutes=15 * j) - timedelta(weeks=k)] = 2 if j < 2 else 1
    for h in range(1, 24 * 27):  # and the rest of the time quiet
        counts.setdefault(SP.slot_of(NOW) - timedelta(hours=h), 0)
    now_busy = {**counts, **{SP.slot_of(NOW) - timedelta(minutes=15 * j): 2 for j in range(4)}}  # 8 now: ordinary for a Monday at this time
    got = SP.assess(now_busy, NOW)
    assert got["basis"] == "hour of the week" and got["usual"] == 6 and not got["flagged"] and not got["learning"]
    spike = {**counts, **{SP.slot_of(NOW) - timedelta(minutes=15 * j): 6 for j in range(4)}}  # 24 now
    assert SP.assess(spike, NOW)["flagged"]
    assert SP.assess({s: n for s, n in counts.items() if s > NOW - timedelta(days=3)}, NOW)["basis"] == "overall"


# --- trust -----------------------------------------------------------------------------------------------------------------
def _fc(**kw: Any) -> dict[str, Any]:
    base = {"accounts": 12, "history_hours": 400.0, "learning": False, "name": "Southwark", "repeated_share": 0.0, "label": None, "news": None, "official": 0, "fresh": True}
    return TR.flag_confidence(**{**base, **kw})


def test_social_talk_alone_is_never_high_and_agreement_from_other_sources_raises_it() -> None:
    alone = _fc()
    assert alone["level"] == "medium" and any("news coverage not checked" in r for r in alone["reasons"])
    both = _fc(news={"n": 9, "incident": 4}, official=1)
    assert both["level"] == "high" and both["score"] > alone["score"]
    assert _fc(accounts=3, learning=True, history_hours=2)["level"] == "low"


def test_repeated_wording_ambiguous_names_and_automation_count_against() -> None:
    assert _fc(label="automation")["score"] < _fc(label="coordinated")["score"] < _fc()["score"]
    assert _fc(name="Newport")["score"] < _fc()["score"] and TR.ambiguous("Newport") and not TR.ambiguous("Epsom and Ewell")
    assert any("repeat the same wording" in r for r in _fc(repeated_share=0.7)["reasons"])


# --- news ------------------------------------------------------------------------------------------------------------------
def test_news_is_counted_by_when_and_whether_the_headline_is_about_an_incident() -> None:
    from app.modules.buzz.sources.news import normalise as NN

    g = NN.parse_gdelt({"articles": [{"seendate": "20261130T130000Z", "title": "Police cordon off Southwark street"}, {"seendate": "20261130T120000Z", "title": "Council budget"},
                                     {"seendate": "bad", "title": "x"}]})  # fmt: skip
    u = NN.parse_guardian({"response": {"results": [{"webPublicationDate": "2026-11-30T13:30:00Z", "webTitle": "Stabbing in Southwark"}]}})
    assert len(g) == 2 and len(u) == 1
    assert NN.summary(g + u, NOW - timedelta(hours=3)) == {"n": 3, "incident": 2}
    assert NN.summary(g + u, NOW - timedelta(minutes=30)) == {"n": 0, "incident": 0}


async def test_the_news_client_asks_both_sources_and_never_repeats_the_key() -> None:
    from app.modules.buzz.sources.news.client import News, NewsError

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "api.gdeltproject.org":
            assert req.url.params["query"] == '"Southwark" sourcecountry:UK'
            return httpx.Response(200, json={"articles": [{"seendate": "20261130T133000Z", "title": "Police in Southwark"}]})
        assert req.url.params["api-key"] == "gkey"
        return httpx.Response(500)

    async with News("gkey", transport=httpx.MockTransport(handler)) as n:
        assert len(await n.gdelt("Southwark")) == 1
        with pytest.raises(NewsError) as e:
            await n.guardian("Southwark", NOW)
    assert "gkey" not in str(e.value)
    async with News("", transport=httpx.MockTransport(handler)) as n2:
        assert await n2.guardian("Southwark", NOW) == []


# --- history, alerts and trips -------------------------------------------------------------------------------------------------
@pytest.fixture
def notes(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """What would have been sent to the phone."""
    from app import notify

    sent: list[dict[str, Any]] = []

    async def fake(engine: Any, kind: str, key: str, title: str, body: str, **kw: Any) -> dict[str, Any]:
        sent.append({"kind": kind, "key": key, "title": title, "body": body})
        return {"sent": True}

    monkeypatch.setattr(notify, "send", fake)
    return sent


def _history(days: int) -> list[dict[str, Any]]:
    """A post every 20 minutes for `days` days, newest first, each from its own account."""
    return [{"at": NOW - timedelta(minutes=20 * i), "text": f"Nice evening in Epsom number {i}", "uri": f"at://did:plc:h{i}/app.bsky.feed.post/r{i}", "by": f"did:plc:h{i}"}
            for i in range(days * 72)]  # fmt: skip


@needs_db
async def test_history_is_read_back_a_few_pages_at_a_time_and_ready_is_said_once(engine: AsyncEngine, notes: list[dict[str, Any]]) -> None:
    a = {"key": "epsom", "name": "Epsom", "lat": 0.0, "lon": 0.0}
    async with engine.begin() as conn:
        await S.ensure_area(conn, "epsom", "Epsom", 0.0, 0.0)
    fake = FakeBluesky(history=_history(28))
    got = await V.poll_area(engine, fake, {**a, **(await _area(engine))}, NOW, backfill_pages=3)
    assert got["backfill"] == "reading" and not notes
    for i in range(1, 12):
        got = await V.poll_area(engine, fake, {**a, **(await _area(engine))}, NOW + timedelta(minutes=15 * i), backfill_pages=3)
        if got["backfill"] == "done":
            break
    assert got["backfill"] == "done" and [n["kind"] for n in notes] == ["chatter"] and "28 days of history" in notes[0]["body"]
    async with engine.connect() as conn:
        kept = await S.slots(conn, "epsom", NOW, days=40)
        row = await S.area(conn, "epsom")
    assert len(kept) > 28 * 70 and row["ready_sent"] and row["backfilled_at"]
    await V.poll_area(engine, fake, {**a, **(await _area(engine))}, NOW + timedelta(hours=9), backfill_pages=3)
    assert len(notes) == 1  # said once


async def _area(engine: AsyncEngine) -> dict[str, Any]:
    async with engine.connect() as conn:
        return await S.area(conn, "epsom") or {}


async def _quiet_week(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await S.save_slots(conn, "epsom", {SP.slot_of(NOW - timedelta(hours=h)): {"n": 2, "incident": 1 if h % 3 == 0 else 0, "positive": 1, "negative": 0,
                                                                                  "accounts": 2, "incident_accounts": 1 if h % 3 == 0 else 0} for h in range(2, 200)})  # fmt: skip


@needs_db
async def test_an_alert_is_logged_but_not_sent_until_the_area_is_switched_on(engine: AsyncEngine, notes: list[dict[str, Any]]) -> None:
    async with engine.begin() as conn:
        await S.ensure_area(conn, "epsom", "Epsom", 0.0, 0.0)
    await _quiet_week(engine)
    first = await V.poll_area(engine, FakeBluesky(_posts(12)), await _area(engine), NOW, backfill_pages=0)
    assert first["flagged"] and not [n for n in notes if n["key"].startswith("chatter:")]
    async with engine.connect() as conn:
        log_ = await S.alerts(conn, 36500)
    assert len(log_) == 1 and log_[0]["would_notify"] and not log_[0]["sent"] and "shadow" in log_[0]["why"] and log_[0]["level"] in ("medium", "high")
    async with engine.begin() as conn:
        assert await S.set_notify(conn, "epsom", True)
    later = NOW + timedelta(hours=4)  # a new quiet period, so a new flag
    await _quiet_week_at(engine, later)
    again = await V.poll_area(engine, FakeBluesky(_posts(12, later)), await _area(engine), later, backfill_pages=0)
    assert again["flagged"]
    sent = [n for n in notes if n["key"].startswith("chatter:")]
    assert len(sent) == 1 and "Unverified" in sent[0]["body"] and "Epsom" in sent[0]["title"]


async def _quiet_week_at(engine: AsyncEngine, now: datetime) -> None:
    async with engine.begin() as conn:
        await S.save_slots(conn, "epsom", {SP.slot_of(now - timedelta(hours=h)): {"n": 2, "incident": 0, "positive": 1, "negative": 0, "accounts": 2, "incident_accounts": 0}
                                           for h in range(2, 6)})  # fmt: skip


@needs_db
async def test_the_same_words_from_many_new_accounts_are_labelled_and_lower_the_confidence(engine: AsyncEngine, notes: list[dict[str, Any]]) -> None:
    async with engine.begin() as conn:
        await S.ensure_area(conn, "epsom", "Epsom", 0.0, 0.0)
    await _quiet_week(engine)
    got = await V.poll_area(engine, FakeBluesky(_posts(12, same=True)), await _area(engine), NOW, backfill_pages=0)
    assert got["flagged"]
    async with engine.connect() as conn:
        fl = (await S.flags(conn, 36500))[0]
    assert fl["signals"]["label"]["level"] == "automation" and fl["signals"]["label"]["accounts"] == 12 and fl["signals"]["repeated_share"] == 1.0
    assert fl["confidence"]["level"] == "low" and any("automated" in r for r in fl["confidence"]["reasons"])
    d = await V.read(engine, "epsom", NOW)
    assert "possible automation" in V.words("Epsom", d).lower()


@needs_db
async def test_the_http_side_checks_a_named_place_watches_a_trip_and_switches_alerts(engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch, notes: list[dict[str, Any]]) -> None:
    from contextlib import asynccontextmanager

    from fastapi import FastAPI

    from app.auth import require_token
    from app.modules.buzz import buzz as B

    app = FastAPI()
    app.state.engine, app.state.redis = engine, None
    app.include_router(B.router)
    app.dependency_overrides[require_token] = lambda: None

    @asynccontextmanager
    async def fake_bsky(redis: Any, settings: Any = None) -> Any:
        yield FakeBluesky(_posts(12, datetime.now(UTC)))

    @asynccontextmanager
    async def no_news(redis: Any, settings: Any = None) -> Any:
        yield None

    async def where(request: Any, q: str) -> dict[str, Any]:
        assert q == "London Bridge"
        return {"label": "London Bridge Station, Southwark", "lat": 51.505, "lon": -0.086}

    async def area_name(engine_: Any, lat: float, lon: float) -> str:
        return "Epsom"

    async def official(request: Any, lat: float, lon: float) -> list[dict[str, str]]:
        return [{"part": "roads", "title": "Roads (London)", "text": "Closure on Borough High Street."}]

    monkeypatch.setattr(B, "open_bluesky", fake_bsky)
    monkeypatch.setattr(B, "open_news", no_news)
    monkeypatch.setattr(B, "resolve", where)
    monkeypatch.setattr(B.V, "find_area", area_name)
    monkeypatch.setattr(B, "official_signals", official)
    await _quiet_week_for_http(engine)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/v1/buzz/check", params={"q": "London Bridge"})
        d = r.json()
        assert r.status_code == 200 and d["place"].startswith("London Bridge") and d["unusual"] and d["official"][0]["part"] == "roads"
        assert d["confidence"]["level"] == "high" or any("official" in x for x in d["confidence"]["reasons"])
        assert [s["title"] for s in d["sections"]][:2] == ["Possible incident", f"Confidence: {d['confidence']['level']}"]
        t = await c.post("/v1/buzz/trip", json={"q": "London Bridge", "minutes": 90})
        assert t.status_code == 200 and t.json()["watching_until"]
        assert [x["area"] for x in (await c.get("/v1/buzz/trips")).json()["trips"]] == ["Epsom"]
        assert (await c.post("/v1/buzz/trip", json={"q": "London Bridge", "arrive_at": "2020-01-01T00:00:00Z"})).status_code == 422
        assert (await c.put("/v1/buzz/area/epsom", json={"notify": True})).json() == {"key": "epsom", "notify": True}
        assert (await c.put("/v1/buzz/area/nowhere", json={"notify": True})).status_code == 404
        assert (await c.delete("/v1/buzz/trip/epsom")).json()["watching"] is False and (await c.get("/v1/buzz/trips")).json()["trips"] == []
        st = (await c.get("/v1/buzz/status")).json()
        assert st["areas"][0]["alerts_on"] is True and st["areas"][0]["history"] in ("reading", "ready")
        assert "alerts" in (await c.get("/v1/buzz/alerts")).json()


async def _quiet_week_for_http(engine: AsyncEngine) -> None:
    now = datetime.now(UTC)
    async with engine.begin() as conn:
        await S.ensure_area(conn, "epsom", "Epsom", 51.505, -0.086)
        await S.save_slots(conn, "epsom", {SP.slot_of(now - timedelta(hours=h)): {"n": 2, "incident": 0, "positive": 1, "negative": 0, "accounts": 2, "incident_accounts": 0}
                                           for h in range(2, 200)})  # fmt: skip


@needs_db
async def test_the_assistant_can_watch_a_trip_and_switch_alerts(engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.assistant_base import ToolError
    from app.modules.buzz import buzz as B

    async def fake_post(request: Any, body: Any) -> dict[str, Any]:
        assert body.q == "London Bridge" and body.minutes == 45
        return {"area": "Southwark", "text": "Nothing unusual.", "unusual": False, "confidence": None, "watching_until": "2026-11-30T14:45:00+00:00"}

    monkeypatch.setattr(B, "post_trip", fake_post)
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine)))
    got = await BT.watch_trip_tool(req, {"where": "London Bridge", "minutes": 45})
    assert got["text"].startswith("Watching Southwark until about 14:45") and got["data"]["watching_until"]
    with pytest.raises(ToolError, match="Where are you going"):
        await BT.watch_trip_tool(req, {})
    with pytest.raises(ToolError, match="not being watched"):
        await BT.chatter_alerts_tool(req, {"area": "Nowhere"})
    async with engine.begin() as conn:
        await S.ensure_area(conn, "southwark", "Southwark", 0.0, 0.0)
    on = await BT.chatter_alerts_tool(req, {"area": "Southwark", "on": True})
    assert on["data"] == {"area": "Southwark", "on": True} and "at most twice a day" in on["text"]
