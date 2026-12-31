"""Home: what needs you, today and tomorrow (app/home_today.py), and what each module puts there."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from fastapi import HTTPException
from sqlalchemy import text

from app import home_today as H
from tests.test_household import TODAY, URL
from tests.test_household import _setup as household_setup
from tests.test_household import db as household_db  # noqa: F401 - a fixture
from tests.test_inbox import _people
from tests.test_inbox import db as inbox_db  # noqa: F401 - a fixture
from tests.test_people_profiles import db as people_db  # noqa: F401 - a fixture
from tests.test_recipes import db as recipes_db  # noqa: F401 - a fixture

DAY = date(2027, 1, 4)


def arrange(*items: dict[str, Any], admin: bool = True, pages: frozenset[str] | None = None) -> dict[str, Any]:
    return H.arrange(list(items), DAY, 2, admin=admin, pages=pages)


def test_things_are_sorted_into_what_needs_you_and_each_day() -> None:
    got = arrange(
        {"day": None, "what": "Bins out", "note": "due today", "link": "/household"},
        {"day": "2027-01-04", "time": "15:30", "what": "Swimming"},
        {"day": "2027-01-04", "time": "", "what": "Pasta", "note": "on the menu"},
        {"day": "2027-01-04", "weather": True, "what": "3° to 8°, cloudy"},
        {"day": "2027-01-05T09:00:00+00:00", "time": "09:00", "what": "Dentist"},
        {"day": "2027-01-06", "what": "Too far ahead"},
    )
    assert [x["what"] for x in got["need"]] == ["Bins out"] and got["more"] == 0
    today, tomorrow = got["days"]
    assert today["weather"] == "3° to 8°, cloudy" and [x["what"] for x in today["items"]] == ["Pasta", "Swimming"]
    assert tomorrow["date"] == "2027-01-05" and [x["what"] for x in tomorrow["items"]] == ["Dentist"] and tomorrow["weather"] is None


def test_an_accepted_event_already_in_the_shared_calendar_is_said_once() -> None:
    got = arrange({"day": "2027-01-04", "time": "15:30", "what": "Swimming", "note": "the pool"}, {"day": "2027-01-04", "time": "15:30", "what": "swimming "})
    assert [x["note"] for x in got["days"][0]["items"]] == ["the pool"]


def test_only_what_this_person_can_act_on() -> None:
    items = ({"day": None, "what": "2 emails to look at", "page": "inbox"}, {"day": None, "what": "Backups are old", "admin": True}, {"day": None, "what": "Vacuum"})
    seen = lambda **k: [x["what"] for x in arrange(*items, **k)["need"]]
    assert seen() == ["2 emails to look at", "Backups are old", "Vacuum"]
    assert seen(admin=False, pages=frozenset()) == ["Vacuum"]
    assert seen(admin=False, pages=frozenset({"inbox"})) == ["2 emails to look at", "Vacuum"]


def test_a_long_list_is_cut_and_says_so() -> None:
    got = arrange(*({"day": None, "what": f"Job {i}"} for i in range(H.MOST + 3)))
    assert len(got["need"]) == H.MOST and got["more"] == 3


class Redis:
    def __init__(self, found: list[str]) -> None:
        self.found = found

    async def get(self, _k: str) -> str:
        return json.dumps({"problems": [{"key": "x", "text": t} for t in self.found]})


def test_a_part_that_fails_or_hangs_is_named_and_the_rest_still_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules import registry

    async def none(*_a: Any) -> list[Any]:
        return []

    async def good(*_a: Any) -> list[dict[str, Any]]:
        return [{"day": None, "what": "Vacuum"}]

    async def refuses(*_a: Any) -> list[Any]:
        raise HTTPException(502, "KitchenOwl did not answer")

    async def hangs(*_a: Any) -> list[Any]:
        await asyncio.sleep(30)
        return []

    monkeypatch.setattr(H, "WAIT_S", 0.05)
    monkeypatch.setattr(H, "_days_off", none)
    monkeypatch.setattr(registry, "provided_on", lambda p: [("household", good), ("shopping", refuses), ("inbox", hangs)] if p == "home.today" else [])
    items, missing = asyncio.run(H.gather(None, Redis(["The worker has stopped"]), None, DAY, 2))
    assert [x["what"] for x in items] == ["The worker has stopped", "Vacuum"] and missing == ["Shopping", "Shared inbox"]


def _run(url: str, fn: Callable[[Any], Any]) -> Any:
    from sqlalchemy.ext.asyncio import create_async_engine

    async def go() -> Any:
        engine = create_async_engine(url)
        try:
            return await fn(engine)
        finally:
            await engine.dispose()

    return asyncio.run(go())


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
def test_jobs_due_are_this_persons_or_nobodys(household_db: str, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    from types import SimpleNamespace

    from app.modules.household import api as A

    household_setup(monkeypatch, {"id": "pa"})

    async def go(engine: Any) -> tuple[Any, ...]:
        req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine)))
        due = lambda n: {"once": (TODAY + timedelta(days=n)).isoformat()}
        for title, n, who in (("Late", -2, ["pa"]), ("Now", 0, []), ("Theirs", 0, ["pb"]), ("Soon", 1, ["pa"]), ("Later", 9, ["pa"])):
            await A.add_job(req, A.JobIn(title=title, rule=due(n), assignees=who))
        return await A.home_today(engine, "pa", TODAY, 2), await A.home_today(engine, None, TODAY, 2)

    mine, anyone = _run(household_db, go)
    assert {(x["what"], x["day"] and str(x["day"]), x["note"]) for x in mine} == {
        ("Late", None, "2 days late"), ("Now", None, "due today"), ("Soon", (TODAY + timedelta(days=1)).isoformat(), "to do")}  # fmt: skip
    assert "Theirs" in {x["what"] for x in anyone} and "Later" not in {x["what"] for x in anyone}


def test_suggestions_waiting_events_and_recipes(recipes_db: str, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    from app.modules.inbox import api as I
    from app.modules.inbox import pipeline as P
    from app.modules.recipes import api as R
    from app.modules.scans import api as S

    today = datetime.now(P.tz()).date()
    monkeypatch.setattr(P, "key_value", lambda _n: "https://calendar.google.com/calendar/ical/x/private-y/basic.ics")
    monkeypatch.setattr(I.invite, "feed_ok", lambda _u: True)

    async def feed(_u: str, _d: int) -> list[dict[str, Any]]:
        return [{"what": "Cubs", "when": f"{today}T18:30:00+00:00", "all_day": False, "where": "the hut"}, {"what": "Half term", "when": f"{today}", "all_day": True, "where": None}]

    monkeypatch.setattr(I, "_feed", feed)

    async def go(engine: Any) -> tuple[Any, ...]:
        async with engine.begin() as c:
            await c.run_sync(_people)
            for i, box in enumerate(("a@example.test", "a@example.test", "scan"), 1):
                mid = (await c.execute(text("INSERT INTO inbox_message (mailbox, uidvalidity, uid, from_addr, subject, status) VALUES (:b, 1, :u, 'a@example.test', 's', 'read') RETURNING id"),
                                       {"b": box, "u": i})).scalar_one()  # fmt: skip
                for state in ("proposed", "proposed", "accepted"):  # two suggestions in one email are one email to look at
                    await c.execute(text("INSERT INTO inbox_proposal (message_id, kind, data, state) VALUES (:m, 'event', CAST(:d AS jsonb), :s)"),
                                    {"m": mid, "s": state, "d": json.dumps({"what": f"Trip {i}", "date": str(today), "start_time": "09:00", "bring": "a coat"})})  # fmt: skip
            await c.execute(text("INSERT INTO recipe_draft (state, recipe) VALUES ('draft', '{\"title\": \"Fudge\"}'), ('sent', '{}'), ('queued', '{}')"))
        return (await I.home_today(engine, None, today, 2), await S.home_today(engine, None, today, 2), await R.home_today(engine, None, today, 2))

    inbox, scans, recipes = _run(recipes_db, go)
    assert inbox[0] == {"day": None, "what": "2 emails to look at", "link": "/inbox", "page": "inbox"}
    assert {(x["what"], x["time"], x["note"]) for x in inbox[1:]} >= {("Trip 1", "09:00", "bring a coat"), ("Cubs", "18:30", "the hut"), ("Half term", "", None)}
    assert scans[0]["what"] == "1 scanned document to look at" and scans[0]["page"] == "scans"
    assert len(recipes) == 1 and recipes[0]["what"] == "Fudge: check it" and recipes[0]["link"].startswith("/recipes?id=")


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
def test_a_day_off_school_is_said_only_for_a_school_a_child_here_goes_to(people_db: str, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    from app import bankholidays

    async def fresh(_e: Any) -> dict[str, str]:
        return {}

    monkeypatch.setattr(bankholidays, "ensure", fresh)

    async def go(engine: Any) -> tuple[Any, ...]:
        ask = lambda d: H._days_off(engine, None, d, 1)
        before = await ask(date(2027, 2, 16))  # nobody goes there yet
        async with engine.begin() as c:
            pid = (await c.execute(text("INSERT INTO person (name, role) VALUES ('Person C', 'user') RETURNING id"))).scalar_one()
            await c.execute(text("INSERT INTO person_profile (person_id, kind, school_id) SELECT :p, 'child', id FROM household_school"), {"p": pid})
        return before, await ask(date(2027, 2, 16)), await ask(date(2027, 1, 12)), await ask(date(2027, 2, 20)), await ask(date(2027, 3, 26))

    before, half_term, term, saturday, good_friday = _run(people_db, go)
    assert before == term == saturday == []
    assert [(x["what"], x["note"]) for x in half_term] == [("No school at Example School", "Spring half term")]
    assert [x["what"] for x in good_friday] == ["Good Friday"]


def test_the_weather_and_the_meals(monkeypatch: pytest.MonkeyPatch) -> None:
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    from app.modules.shopping import menu as M
    from app.modules.weather import api as W

    @asynccontextmanager
    async def connect() -> Any:
        yield None

    async def home(_c: Any) -> Any:
        return ("home", 51.5, -0.1)

    async def hours(_c: Any, _p: str, a: datetime, _b: datetime) -> list[dict[str, Any]]:
        return [{"at": a.astimezone(UTC) + timedelta(hours=h), "temp_c": 3 + h / 4, "precip_mm": 0.1, "radiation_wm2": 0, "code": 3} for h in range(24)]

    monkeypatch.setattr(W, "home", home)
    monkeypatch.setattr(W, "rows_between", hours)
    got = asyncio.run(W.home_today(SimpleNamespace(connect=connect), None, DAY, 2))
    assert len(got) == 1 and got[0]["weather"] and got[0]["what"].startswith("3° to 9°, ") and got[0]["what"].endswith("2.4 mm of rain")

    hh: dict[str, int | None] = {"v": None}

    async def household(_e: Any) -> int | None:
        return hh["v"]

    async def days(_e: Any, start: date, n: int) -> dict[str, Any]:
        return {"planner": "https://kitchen.example.test/planner", "days": [{"date": start.isoformat(), "recipes": [{"id": 1, "name": "Pasta"}]}] + [{"date": "x", "recipes": []}] * (n - 1)}

    monkeypatch.setattr(M, "get_settings", lambda: SimpleNamespace(kitchenowl_url="http://kitchenowl"))
    monkeypatch.setattr(M, "_household", household)
    monkeypatch.setattr(M, "menu_days", days)
    assert asyncio.run(M.home_today(None, None, DAY, 2)) == []  # not set up is not a fault
    hh["v"] = 1
    assert [(x["day"], x["what"]) for x in asyncio.run(M.home_today(None, None, DAY, 2))] == [("2027-01-04", "Pasta")]


def test_the_page_opens_and_escapes_nothing_twice() -> None:
    from app.home_page import PAGE

    assert "/v1/home'" in PAGE and r"^(\/(?!\/)|https?:\/\/)" in PAGE and "Networking" not in PAGE
