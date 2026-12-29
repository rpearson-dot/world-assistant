"""People's profiles and schools: adult or child is the one thing asked; schools hold their own calendars, and the days
ahead say who needs a lunch. The bus route log's saved calendar becomes the first school."""

from __future__ import annotations

import importlib
import json
import os
from collections.abc import Iterator
from datetime import date

import pytest
import sqlalchemy as sa
from sqlalchemy import text

from app.people import profiles, schools

URL = os.environ.get("WA_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")


def test_ages_and_school_days_without_a_database() -> None:
    assert profiles.age("2012-06-30", date(2026, 6, 29)) == 13 and profiles.age("2012-06-30", date(2026, 6, 30)) == 14
    assert profiles.age(None, date(2026, 1, 1)) is None
    cal = {"terms": [{"name": "Spring term", "from": "2027-01-05", "to": "2027-03-25"}], "inset": ["2027-01-06"]}
    assert schools.school_day(date(2027, 1, 5), cal) == (True, "Spring term")
    assert schools.school_day(date(2027, 1, 6), cal) == (False, "INSET day")
    assert schools.school_day(date(2027, 1, 4), cal) == (False, "outside term")


@pytest.fixture
def db() -> Iterator[str]:
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    mig = importlib.import_module("migrations.versions.0114_profiles")
    sync = sa.create_engine(URL)  # type: ignore[arg-type]

    def drop(conn: sa.Connection) -> None:
        for t in ("person_profile", "household_school", "person", "app_setting"):
            conn.execute(text(f"DROP TABLE IF EXISTS {t} CASCADE"))

    with sync.begin() as conn:
        drop(conn)
        conn.execute(text("CREATE TABLE app_setting (key text primary key, value jsonb not null, updated_at timestamptz not null default now())"))
        conn.execute(text("CREATE TABLE person (id uuid PRIMARY KEY DEFAULT gen_random_uuid(), name text NOT NULL, role text NOT NULL, "
                          "login text, created_at timestamptz NOT NULL DEFAULT now(), disabled_at timestamptz)"))  # fmt: skip
        saved = {"school": "Example School", "terms": [{"name": "Spring term", "from": "2027-01-05", "to": "2027-03-25"}],
                 "breaks": [{"name": "Spring half term", "from": "2027-02-15", "to": "2027-02-19"}], "inset": [], "notes": []}  # fmt: skip
        conn.execute(text("INSERT INTO app_setting (key, value) VALUES ('buslog.calendar', CAST(:v AS jsonb))"), {"v": json.dumps(saved)})
        with Operations.context(MigrationContext.configure(conn)):
            mig.upgrade()
    yield URL  # type: ignore[misc]
    with sync.begin() as conn:
        drop(conn)
    sync.dispose()


def test_profiles_schools_and_the_days_ahead(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    from app.main import app

    monkeypatch.setenv("API_TOKEN", "s3cret")
    h = {"Authorization": "Bearer s3cret"}
    app.state.engine = create_async_engine(db, poolclass=NullPool)
    c = TestClient(app)
    sc = c.get("/v1/people/schools", headers=h).json()["schools"]
    assert [x["name"] for x in sc] == ["Example School"] and sc[0]["calendar"]["terms"][0]["name"] == "Spring term"  # from the bus log
    sid = sc[0]["id"]
    other = c.post("/v1/people/schools", json={"name": "Other School", "calendar": {"terms": [{"name": "Term", "from": "2027-01-11", "to": "2027-03-26"}]}},
                   headers=h).json()["id"]  # fmt: skip
    assert c.post("/v1/people/schools", json={"name": "Bad", "calendar": {"terms": [{"from": "2027-02-01", "to": "2027-01-01"}]}},
                  headers=h).status_code == 422  # fmt: skip

    sync = sa.create_engine(db)
    with sync.begin() as conn:
        ids = {n: str(conn.execute(text("INSERT INTO person (name, role) VALUES (:n, 'user') RETURNING id"), {"n": n}).scalar_one())
               for n in ("Person A", "Child B", "Child C")}  # fmt: skip
    sync.dispose()
    assert c.put(f"/v1/people/{ids['Person A']}/profile", json={"diet": "vegetarian"}, headers=h).status_code == 422  # adult or child is required
    assert c.put(f"/v1/people/{ids['Person A']}/profile", json={"kind": "adult", "diet": "vegetarian"}, headers=h).status_code == 200
    assert c.put(f"/v1/people/{ids['Child B']}/profile", json={"kind": "child", "school_id": sid, "lunch": "packed", "allergies": "nuts"},
                 headers=h).status_code == 200  # fmt: skip
    assert c.put(f"/v1/people/{ids['Child C']}/profile", json={"kind": "child", "school_id": other, "lunch": "school"}, headers=h).status_code == 200
    assert c.put(f"/v1/people/{ids['Child C']}/profile", json={"kind": "child", "school_id": 9999}, headers=h).status_code == 422
    assert c.put(f"/v1/people/{ids['Child C']}/profile", json={"kind": "child", "born": "2999-01-01"}, headers=h).status_code == 422

    assert _profile(db, "Child B")["lunch"] == "packed" and _profile(db, "Person A")["kind"] == "adult"

    d = c.get("/v1/people/days?start=2027-01-08&days=4", headers=h).json()  # Fri 8th, the weekend, Mon 11th
    fri, mon = d["days"][0], d["days"][3]
    assert fri["lunches"] == {"packed": ["Child B"]}  # Child C's school has not started
    assert {x["name"]: x["why"] for x in fri["schools"]}["Other School"] == "outside term"
    assert mon["lunches"] == {"packed": ["Child B"], "school": ["Child C"]} and d["days"][1]["lunches"] == {}
    assert {x["name"] for x in d["diets"]} == {"Person A", "Child B"}

    assert c.delete(f"/v1/people/schools/{other}", headers=h).json() == {"removed": other}
    assert _profile(db, "Child C")["school_id"] is None  # their school went


def _profile(db: str, name: str) -> dict[str, object]:
    sync = sa.create_engine(db)
    with sync.connect() as conn:
        r = conn.execute(text("SELECT pp.* FROM person_profile pp JOIN person p ON p.id = pp.person_id WHERE p.name = :n"), {"n": name}).mappings().one()
    sync.dispose()
    return dict(r)
