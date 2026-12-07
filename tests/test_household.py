"""Home and life: jobs added, ticked off with who did it (or "someone"), taking turns, taken back, skipped; jobs other
modules know (a car's MOT) joining by themselves; and reminders going to each assigned person's own topic."""

from __future__ import annotations

import asyncio
import importlib
import os
from datetime import UTC, date, datetime
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy import text

from app.modules.household import api as A

URL = os.environ.get("WA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="needs WA_TEST_DATABASE_URL")
TODAY = date(2026, 12, 6)


@pytest.fixture
def db() -> Any:
    migs = [importlib.import_module("migrations.versions.0093_household"), importlib.import_module("migrations.versions.0094_household_rooms")]
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    sync = sa.create_engine(URL)  # type: ignore[arg-type]
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS household_room, household_done, household_job, person CASCADE"))
        conn.execute(text("CREATE TABLE IF NOT EXISTS app_setting (key text primary key, value jsonb not null, updated_at timestamptz not null default now())"))
        conn.execute(text("DELETE FROM app_setting WHERE key = 'household.settings'"))
        conn.execute(text("CREATE TABLE person (id text primary key, name text, role text, login text, created_at timestamptz default now(), disabled_at timestamptz)"))
        conn.execute(text("INSERT INTO person (id, name, role) VALUES ('pa', 'Person A', 'admin'), ('pb', 'Person B', 'user')"))
        for mig in migs:
            mig.op = Operations(MigrationContext.configure(conn))  # type: ignore[attr-defined]
            mig.upgrade()
        # jobs are made "on" the tests' fixed day, whatever day the tests run (a job's first due date counts from when it was made)
        conn.execute(text(f"ALTER TABLE household_job ALTER COLUMN created_at SET DEFAULT '{TODAY.isoformat()} 09:00+00'"))
        # ticks too, in the order they are made (seconds into the hour added to 10:00, so a later tick is later)
        conn.execute(text(f"ALTER TABLE household_done ALTER COLUMN at SET DEFAULT '{TODAY.isoformat()} 10:00+00'::timestamptz + "
                          "make_interval(secs => mod(extract(epoch from clock_timestamp())::numeric, 3600)::double precision)"))
    yield URL
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS household_room, household_done, household_job, person CASCADE"))
    sync.dispose()


def _setup(monkeypatch: pytest.MonkeyPatch, who: dict[str, Any], offered: list[dict[str, Any]] | None = None) -> None:
    from app import people
    from app.modules import registry

    async def current(request: Any) -> Any:
        return people.Person(who["id"], "x", "user") if who.get("id") else None

    async def mot(engine: Any) -> list[dict[str, Any]]:
        return list(offered or [])

    monkeypatch.setattr(people, "current_person", current)
    monkeypatch.setattr(registry, "provided", lambda point: [("vehiclechecks", mot)] if point == "household.due" else [])
    monkeypatch.setattr(A, "_today", lambda: TODAY)
    monkeypatch.setattr(A, "_now", lambda: datetime(TODAY.year, TODAY.month, TODAY.day, 12, tzinfo=UTC))

    async def listing(engine: Any) -> list[dict[str, Any]]:
        return [{"area_id": "bed_a", "name": "Person A's bedroom", "floor": "First", "merged_into": None},
                {"area_id": "bath", "name": "Bathroom", "floor": "First", "merged_into": None},
                {"area_id": "landing", "name": "Landing", "floor": "First", "merged_into": "bath"},
                {"area_id": "gf_room", "name": "Ground floor room", "floor": "Ground", "merged_into": None},
                {"area_id": "dl", "name": "Downstairs loo", "floor": "Ground", "merged_into": "gf_room"}]  # fmt: skip

    from app import rooms

    monkeypatch.setattr(rooms, "listing", listing)


def test_a_job_is_ticked_off_by_whoever_is_acting_and_comes_round_again(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    who: dict[str, Any] = {"id": "pa"}
    _setup(monkeypatch, who)

    async def go() -> dict[str, Any]:
        engine = create_async_engine(db)
        req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine)))
        try:
            out: dict[str, Any] = {}
            j = await A.add_job(req, A.JobIn(title="Vacuum", rule={"every": 1, "unit": "week"}, assignees=["pa"]))
            out["new"] = j
            out["done"] = await A.done(req, j["id"], A.DoneIn(note="upstairs too"))
            out["undone"] = await A.undo(req, j["id"])
            who["id"] = None  # not signed in: "someone"
            out["someone"] = await A.done(req, j["id"])
            bins = await A.add_job(req, A.JobIn(title="Bins", rule={"every": 1, "unit": "week", "from": "schedule", "start": "2026-12-01", "weekdays": [1]},
                                                assignees=["pa", "pb"], rotate=True))  # fmt: skip
            out["bins"] = bins
            who["id"] = "pa"
            out["bins_done"] = await A.done(req, bins["id"])
            out["bins_skip"] = await A.skip(req, bins["id"], A.DoneIn(note="bank holiday"))
            with pytest.raises(HTTPException):
                await A.add_job(req, A.JobIn(title="X", rule={"every": 1, "unit": "week"}, assignees=["nobody"]))
            with pytest.raises(HTTPException):
                await A.add_job(req, A.JobIn(title="X", rule={"every": 1, "unit": "fortnight"}))
            out["history"] = (await A.history(req, bins["id"]))["history"]
            return out
        finally:
            await engine.dispose()

    o = asyncio.run(go())
    assert o["new"]["status"] == "today" and o["new"]["now_for"] == [{"id": "pa", "name": "Person A"}]  # never done: due now
    assert o["done"]["last"]["by_name"] == "Person A" and o["done"]["last"]["note"] == "upstairs too" and o["done"]["status"] == "later"
    assert o["done"]["due"] == "2026-12-13" and o["undone"]["last"] is None and o["undone"]["status"] == "today"
    assert o["someone"]["last"]["by_name"] == "someone" and o["someone"]["last"]["by"] is None
    assert o["bins"]["status"] == "overdue" and o["bins"]["due"] == "2026-12-01" and o["bins"]["now_for"][0]["name"] == "Person A"
    assert o["bins_done"]["due"] == "2026-12-08" and o["bins_done"]["now_for"][0]["name"] == "Person B"  # the next one's turn
    assert o["bins_skip"]["due"] == "2026-12-15" and o["bins_skip"]["last"]["skipped"]
    assert [h["skipped"] for h in o["history"]] == [True, False]


def test_a_car_s_mot_joins_by_itself_can_be_ticked_and_comes_back_when_the_date_moves(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    offered = [{"key": "car:mot", "title": "Book Car's MOT (it runs out 2027-01-10)", "area": "car", "due": "2027-01-10", "lead_days": 42, "link": "/vehicles"}]
    _setup(monkeypatch, {"id": "pb"}, offered)

    async def go() -> tuple[Any, ...]:
        engine = create_async_engine(db)
        req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine)))
        try:
            first = (await A.overview(engine, TODAY))["jobs"]
            mot = first[0]
            ticked = await A.done(req, mot["id"], A.DoneIn(note="booked for 2 Jan"))
            with pytest.raises(HTTPException):
                await A.delete_job(req, mot["id"])  # it is the module's, not ours to delete
            offered[0].update(due="2028-01-10", title="Book Car's MOT (it runs out 2028-01-10)")  # the MOT was passed: a new date
            moved = (await A.overview(engine, TODAY))["jobs"][0]
            offered.clear()
            gone = (await A.overview(engine, TODAY))["jobs"][0]
            return mot, ticked, moved, gone
        finally:
            await engine.dispose()

    mot, ticked, moved, gone = asyncio.run(go())
    assert mot["source"] == "vehiclechecks" and mot["status"] == "soon" and mot["days"] == 35 and mot["link"] == "/vehicles"
    assert ticked["status"] == "done" and ticked["last"]["by_name"] == "Person B"
    assert moved["status"] == "later" and moved["due"] == "2028-01-10"  # due again, for the new date
    assert gone["active"] is False


def test_reminders_go_once_each_to_the_assigned_person_s_own_topic(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import notify

    _setup(monkeypatch, {"id": "pa"})
    sent: list[dict[str, Any]] = []

    async def send(engine: Any, kind: str, key: str, title: str, body: str, **kw: Any) -> dict[str, Any]:
        sent.append({"kind": kind, "key": key, "title": title, "body": body, "person": kw.get("person")})
        return {"sent": True}

    monkeypatch.setattr(notify, "send", send)
    monkeypatch.setattr(A, "notify_link", lambda: None)

    async def go() -> Any:
        engine = create_async_engine(db)
        req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine)))
        try:
            await A.add_job(req, A.JobIn(title="Wash the bed linen", rule={"every": 1, "unit": "week"}, assignees=["pa", "pb"]))
            await A.add_job(req, A.JobIn(title="Bins", rule={"every": 1, "unit": "week", "from": "schedule", "start": "2026-12-01", "weekdays": [1]}))
            await A.add_job(req, A.JobIn(title="Tax return", rule={"once": "2026-12-09"}, lead_days=3, notify="lead"))
            await A.add_job(req, A.JobIn(title="Quiet one", rule={"every": 1, "unit": "week"}, notify="none"))
            early = await A.remind(engine, datetime(2026, 12, 6, 7, 30, tzinfo=UTC))
            on_time = await A.remind(engine, datetime(2026, 12, 6, 8, 7, tzinfo=UTC))
            return early, on_time
        finally:
            await engine.dispose()

    early, on_time = asyncio.run(go())
    assert "not_yet" in early and on_time["sent"] == 4
    by = {(s["title"], s["person"]) for s in sent}
    assert by == {("Wash the bed linen", "pa"), ("Wash the bed linen", "pb"), ("Bins", None), ("Tax return", None)}
    bins = next(s for s in sent if s["title"] == "Bins")
    assert "overdue since Tue 1 Dec" in bins["body"] and bins["key"].endswith(":2026-12-06")  # once a day while overdue
    assert next(s for s in sent if s["title"] == "Tax return")["body"].startswith("Tax return: due Wed 9 Dec, in 3 days")
    assert all(s["kind"] == "household" for s in sent)


def test_the_starter_library_adds_concrete_rules_once(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    _setup(monkeypatch, {"id": "pa"})

    async def go() -> Any:
        engine = create_async_engine(db)
        req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine)))
        try:
            first = await A.add_starters(req, A.StartersIn(keys=["tax_return", "bins", "smoke", "vacuum"], assignees=["pb"]))
            again = await A.add_starters(req, A.StartersIn(keys=["vacuum"]))
            return first, again, (await A.overview(engine, TODAY))["jobs"], (await A.starters(req))["starters"]
        finally:
            await engine.dispose()

    first, again, jobs, lib = asyncio.run(go())
    assert first["added"] == 4 and again["added"] == 0
    tax = next(j for j in jobs if j["title"].startswith("Self Assessment"))
    assert tax["due"] == "2027-01-31" and tax["rule_words"] == "every year on 31 January" and tax["assignees"][0]["name"] == "Person B"
    assert next(j for j in jobs if j["title"] == "Test the smoke and CO alarms")["due"] == "2027-01-01"
    assert next(s for s in lib if s["key"] == "vacuum")["added"]


def test_the_menu_job_ticks_itself_once_kitchenowl_has_a_recipe_for_each_day_until_the_next(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Twice a week (Sunday and Wednesday): Sunday's planning covers Monday to Wednesday."""
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules import registry
    from app.people import Person

    asked: list[tuple[date, date]] = []
    planned = {"done": False}

    async def menu(engine: Any, start: date, end: date) -> dict[str, Any]:
        asked.append((start, end))
        return {"done": planned["done"], "words": "every day has a recipe in KitchenOwl"}

    _setup(monkeypatch, {"id": "pa"})
    monkeypatch.setattr(registry, "provided", lambda point: [("shopping", {"menu": ("the menu is planned in KitchenOwl", menu)})]
                        if point == "household.checks" else [])  # fmt: skip
    _ = Person

    async def go() -> tuple[Any, ...]:
        engine = create_async_engine(db)
        req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine)))
        try:
            j = await A.add_job(req, A.JobIn(title="Plan the menu", rule={"every": 1, "unit": "week", "from": "schedule", "start": "2026-12-06", "weekdays": [2, 6]},
                                             ticks_when="menu", lead_days=1))  # fmt: skip
            with pytest.raises(HTTPException):
                await A.add_job(req, A.JobIn(title="X", rule={"every": 1, "unit": "week"}, ticks_when="no-such-check"))
            before = next(x for x in (await A.overview(engine, TODAY))["jobs"] if x["id"] == j["id"])
            planned["done"] = True
            after = next(x for x in (await A.overview(engine, TODAY))["jobs"] if x["id"] == j["id"])
            lib = await A.add_starters(req, A.StartersIn(keys=["menu"]))
            d = await A.overview(engine, TODAY)
            starter = next(x for x in d["jobs"] if x["title"] == "Plan the menu (KitchenOwl)")
            return before, after, (lib, starter), d["checks"]
        finally:
            await engine.dispose()

    before, after, lib, offered = asyncio.run(go())
    assert before["status"] == "today" and before["ticks_when"] == "menu"  # Sunday 6 Dec, nothing planned yet
    assert asked[0] == (date(2026, 12, 7), date(2026, 12, 9))  # Monday to the next planning day, Wednesday
    assert after["last"]["by_name"] == "World Assistant (shopping)" and after["due"] == "2026-12-09"
    assert after["last"]["note"] == "every day has a recipe in KitchenOwl"
    assert lib[0]["added"] == 1 and lib[1]["ticks_when"] == "menu" and lib[1]["rule_words"] == "every week on Sun"
    assert offered == {"menu": "the menu is planned in KitchenOwl"}


def test_a_rooms_people_do_its_jobs_and_a_room_gets_cleaning_that_suits_it(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    _setup(monkeypatch, {"id": "pa"})

    async def go() -> dict[str, Any]:
        engine = create_async_engine(db)
        req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine)))
        try:
            out: dict[str, Any] = {"rooms0": await A.get_rooms(req)}
            out["owner"] = await A.put_room(req, "bed_a", A.RoomIn(people=["pa"]))
            out["added"] = await A.add_cleaning(req, "bed_a", A.CleaningIn(tasks=[A.CleaningTask(key="vacuum"), A.CleaningTask(key="bedlinen", often="fortnightly")]))
            out["again"] = await A.add_cleaning(req, "bed_a", A.CleaningIn(tasks=[A.CleaningTask(key="vacuum")]))
            out["bath"] = await A.add_cleaning(req, "bath", A.CleaningIn(tasks=[A.CleaningTask(key="vacuum")]))
            twice = await A.add_job(req, A.JobIn(title="Water the plants", rule=dict(A.OFTEN["twice_week"][1]), room="bath", assignees=["pb"]))
            out["twice"] = twice
            out["merged_owner"] = await A.put_room(req, "dl", A.RoomIn(people=["pb"]))  # the area merged away: its room
            out["merged_job"] = await A.add_job(req, A.JobIn(title="Restock the loo roll", rule={"every": 1, "unit": "week"}, room="dl"))
            out["merged_clean"] = await A.add_cleaning(req, "dl", A.CleaningIn(tasks=[A.CleaningTask(key="bathroom")]))
            out["view"] = await A.overview(engine, TODAY)
            out["rooms1"] = await A.get_rooms(req)
            for bad in (lambda: A.put_room(req, "nowhere", A.RoomIn(people=["pa"])),
                        lambda: A.add_cleaning(req, "bath", A.CleaningIn(tasks=[A.CleaningTask(key="vacuum", often="hourly")])),
                        lambda: A.add_job(req, A.JobIn(title="X", rule={"every": 1, "unit": "week"}, room="nowhere"))):  # fmt: skip
                try:
                    await bad()
                    out.setdefault("errors", []).append(None)
                except HTTPException as exc:
                    out.setdefault("errors", []).append(exc.status_code)
            return out
        finally:
            await engine.dispose()

    out = asyncio.run(go())
    r0 = {r["id"]: r for r in out["rooms0"]["rooms"]}
    assert set(r0) == {"bed_a", "bath", "gf_room"}  # a merged room is not offered: it is part of the one it was merged into
    assert r0["gf_room"]["also"] == ["Downstairs loo"] and r0["bath"]["also"] == ["Landing"]
    gf = {t["key"]: t for t in r0["gf_room"]["cleaning"]}
    assert gf["bathroom"]["suggested"]  # by the merged-in name ("loo")
    bed = {t["key"]: t for t in r0["bed_a"]["cleaning"]}
    bath = {t["key"]: t for t in r0["bath"]["cleaning"]}
    assert bed["bedlinen"]["suggested"] and not bath["bedlinen"]["suggested"]
    assert bath["bathroom"]["suggested"] and not bed["bathroom"]["suggested"] and bed["vacuum"]["suggested"]
    assert out["added"] == {"added": 2} and out["again"] == {"added": 0} and out["bath"] == {"added": 1}
    jobs = {(j["room"], j["title"]): j for j in out["view"]["jobs"]}
    vac = jobs[("bed_a", "Vacuum")]
    assert vac["room_name"] == "Person A's bedroom" and [p["name"] for p in vac["now_for"]] == ["Person A"] and vac["from_room"]
    assert vac["assignees"] == [] and vac["rule_words"]
    assert jobs[("bed_a", "Change the bed linen")]["rule"]["every"] == 2
    assert jobs[("bath", "Vacuum")]["now_for"] == []  # nobody looks after the bathroom: anyone's
    tw = out["twice"]
    assert tw["rule"]["weekdays"] == [0, 3] and tw["rule"]["start"] == TODAY.isoformat() and [p["id"] for p in tw["now_for"]] == ["pb"]
    assert not tw["from_room"]
    r1 = {r["id"]: r for r in out["rooms1"]["rooms"]}
    assert [p["name"] for p in r1["bed_a"]["people"]] == ["Person A"]
    assert {t["key"] for t in r1["bed_a"]["cleaning"] if t["added"]} == {"vacuum", "bedlinen"}
    assert out["errors"] == [404, 422, 422]
    assert {r["id"] for r in out["view"]["rooms"]} == {"bed_a", "bath", "gf_room"} and "weekly" in out["view"]["often"]
    assert out["merged_owner"] == {"room": "gf_room", "people": ["pb"]}
    mj = out["merged_job"]
    assert mj["room"] == "gf_room" and mj["room_name"] == "Ground floor room" and [p["id"] for p in mj["now_for"]] == ["pb"]
    assert out["merged_clean"] == {"added": 1}


def test_the_assistant_tools_ask_for_a_named_person_add_jobs_and_tick_off_for_someone(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Over MCP from outside nobody is signed in: the tools name the person instead."""
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.assistant_base import ToolError
    from app.modules.household import tools as T

    _setup(monkeypatch, {"id": None})

    async def go() -> dict[str, Any]:
        engine = create_async_engine(db)
        req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine)))
        try:
            out: dict[str, Any] = {}
            await A.put_room(req, "bed_a", A.RoomIn(people=["pa"]))
            await A.add_cleaning(req, "bed_a", A.CleaningIn(tasks=[A.CleaningTask(key="tidy")]))
            out["add"] = await T.household_add_tool(req, {"title": "Renew the passports", "often": "once", "date": "2026-12-10", "for": ["person b"]})
            out["add_room"] = await T.household_add_tool(req, {"title": "Water the plants", "often": "twice_week", "room": "bedroom"})
            out["b"] = await T.household_due_tool(req, {"person": "Person B", "days": 7})
            out["a_room"] = await T.household_due_tool(req, {"person": "Person A", "room": "Person A's"})
            out["done"] = await T.household_done_tool(req, {"job": "passports", "by": "Person B"})
            for bad in ({"title": "X", "often": "hourly"}, {"title": "X", "often": "once"}, {"title": "X", "for": ["Person"]}):
                try:
                    await T.household_add_tool(req, bad)
                    out.setdefault("errors", []).append(None)
                except ToolError as exc:
                    out.setdefault("errors", []).append(str(exc))
            return out
        finally:
            await engine.dispose()

    out = asyncio.run(go())
    assert out["add"]["data"]["rule"] == {"once": "2026-12-10"} and [p["name"] for p in out["add"]["data"]["now_for"]] == ["Person B"]
    assert "for Person B" in out["add"]["text"]
    plants = out["add_room"]["data"]
    assert plants["room_name"] == "Person A's bedroom" and plants["from_room"] and plants["rule"]["weekdays"] == [0, 3]
    assert out["b"]["text"].startswith("For Person B") and "Renew the passports" in out["b"]["text"] and "Tidy" not in out["b"]["text"]
    assert "Tidy in Person A's bedroom" in out["a_room"]["text"] and "passports" not in out["a_room"]["text"]
    assert "(Person B)" in out["done"]["text"]
    errs = out["errors"]
    assert "How often" in errs[0] and "date" in errs[1] and "Which person?" in errs[2]
