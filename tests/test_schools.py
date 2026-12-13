"""Schools: the GIAS register read from its Windows-1252 file (no person's name kept), positions from British National
Grid, nearby and by name; a school's results from Explore Education Statistics (the newest year, all pupils,
suppressed values left out, kept for a month); and planning applications from PlanIt."""

from __future__ import annotations

import asyncio
import csv
import importlib
import io
import json
import os
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
import sqlalchemy as sa
from sqlalchemy import text

from app.modules.enrich.sources.planit import client as PI
from app.modules.schools import ees as E
from app.modules.schools import gias as G

URL = os.environ.get("WA_TEST_DATABASE_URL")
HEAD = ["URN", "LA (code)", "LA (name)", "EstablishmentName", "TypeOfEstablishment (name)", "EstablishmentTypeGroup (name)",
        "EstablishmentStatus (name)", "PhaseOfEducation (name)", "StatutoryLowAge", "StatutoryHighAge", "Gender (name)",
        "ReligiousCharacter (name)", "AdmissionsPolicy (name)", "OfficialSixthForm (name)", "SchoolCapacity", "NumberOfPupils",
        "PercentageFSM", "Trusts (name)", "Street", "Town", "Postcode", "SchoolWebsite", "HeadFirstName", "HeadLastName",
        "OfstedLastInsp", "OpenDate", "Easting", "Northing"]  # fmt: skip


def gias_csv(*rows: dict[str, Any]) -> str:
    out = io.StringIO()
    w = csv.DictWriter(out, HEAD)
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in HEAD})
    return out.getvalue()


PRIMARY = {"URN": "100001", "LA (name)": "Somewhere", "EstablishmentName": "St Mary’s CofE Primary School",
           "TypeOfEstablishment (name)": "Voluntary aided school", "EstablishmentTypeGroup (name)": "Local authority maintained schools",
           "EstablishmentStatus (name)": "Open", "PhaseOfEducation (name)": "Primary", "StatutoryLowAge": "4", "StatutoryHighAge": "11",
           "Gender (name)": "Mixed", "ReligiousCharacter (name)": "Church of England", "OfficialSixthForm (name)": "Does not have a sixth form",
           "SchoolCapacity": "420", "NumberOfPupils": "415", "PercentageFSM": "12.3", "Street": "Church Road", "Town": "Testtown",
           "Postcode": "KT1 1AA", "SchoolWebsite": "www.stmarys.example.test", "HeadFirstName": "Person", "HeadLastName": "A",
           "OfstedLastInsp": "12-03-2024", "OpenDate": "01-09-1960", "Easting": "518000", "Northing": "169000"}  # fmt: skip
SECONDARY = {**PRIMARY, "URN": "100002", "EstablishmentName": "Testtown Academy", "TypeOfEstablishment (name)": "Academy converter",
             "PhaseOfEducation (name)": "Secondary", "StatutoryLowAge": "11", "StatutoryHighAge": "18", "ReligiousCharacter (name)": "Does not apply",
             "OfficialSixthForm (name)": "Has a sixth form", "Trusts (name)": "Example Learning Trust", "Easting": "518600", "Northing": "169300"}  # fmt: skip
CLOSED = {**PRIMARY, "URN": "100003", "EstablishmentName": "Old Board School", "EstablishmentStatus (name)": "Closed"}


def test_a_register_line_is_a_school_and_never_a_person() -> None:
    rows = G.read_text(gias_csv(PRIMARY, SECONDARY, {"URN": ""}))
    assert [r["urn"] for r in rows] == [100001, 100002]
    p = rows[0]
    assert p["name"] == "St Mary’s CofE Primary School" and p["low_age"] == 4 and p["fsm_pct"] == 12.3
    assert p["website"] == "https://www.stmarys.example.test" and str(p["ofsted_date"]) == "2024-03-12"
    assert p["sixth_form"] == "Does not have a sixth form" and rows[1]["religion"] is None  # "Does not apply" is nothing
    assert "Person" not in json.dumps(rows, default=str)  # the headteacher's name is never kept


def test_the_file_is_windows_1252(tmp_path: Any) -> None:
    f = tmp_path / "g.csv"
    f.write_bytes(gias_csv(PRIMARY).encode("cp1252"))
    assert next(G.read_rows(f))["name"] == "St Mary’s CofE Primary School"


@pytest.fixture
def db() -> Any:
    mig = importlib.import_module("migrations.versions.0099_schools")
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    sync = sa.create_engine(URL)  # type: ignore[arg-type]
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS school, school_cache CASCADE"))
        mig.op = Operations(MigrationContext.configure(conn))  # type: ignore[attr-defined]
        mig.upgrade()
    yield URL
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS school, school_cache CASCADE"))
    sync.dispose()


META = {
    "filters": [{"id": "F1", "label": "Breakdown", "options": [{"id": "tot", "label": "Total"}, {"id": "dis", "label": "Disadvantaged"}]}],
    "indicators": [{"id": "A8", "label": "Average Attainment 8 score", "unit": "", "decimalPlaces": 1},
                   {"id": "P8", "label": "Progress 8 score", "unit": "", "decimalPlaces": 2},
                   {"id": "G5", "label": "Percentage of pupils achieving grade 5 or above in English and maths", "unit": "%", "decimalPlaces": 0},
                   {"id": "EB", "label": "EBacc average point score", "unit": "", "decimalPlaces": 2}],
    "timePeriods": [{"code": "AY", "period": "2024/2025", "label": "2024/25"}, {"code": "AY", "period": "2023/2024", "label": "2023/24"}],
}  # fmt: skip
ROWS = [
    {"timePeriod": {"code": "AY", "period": "2023/2024"}, "filters": {"F1": "tot"}, "values": {"A8": "40.0", "P8": "0.1", "G5": "40", "EB": "3.5"}},
    {"timePeriod": {"code": "AY", "period": "2024/2025"}, "filters": {"F1": "dis"}, "values": {"A8": "30.1", "P8": "-0.4", "G5": "20", "EB": "2.9"}},
    {"timePeriod": {"code": "AY", "period": "2024/2025"}, "filters": {"F1": "tot"}, "values": {"A8": "46.2", "P8": "0.31", "G5": "52", "EB": "c"}},
]  # fmt: skip


def test_results_are_the_newest_year_for_all_pupils_without_suppressed_values() -> None:
    period, values = E.pick(ROWS, META)
    assert period == "2024/25" and values["A8"] == "46.2"
    ks4 = next(d for d in E.DATASETS if d["key"] == "ks4")
    head = E.headline(ks4, META, values)
    assert [h["value"] for h in head] == ["46.2", "0.31", "52%"]  # EBacc suppressed ("c"): left out, not shown as a number
    assert head[0]["label"] == "Average Attainment 8 score"


def test_which_results_apply_to_which_school() -> None:
    p, s = G.read_text(gias_csv(PRIMARY, SECONDARY))
    assert [d["key"] for d in E.for_school(p)] == ["ks2", "census"]
    assert [d["key"] for d in E.for_school(s)] == ["ks4", "1618", "census"]
    assert "census" not in [d["key"] for d in E.for_school({**s, "type_group": "Independent schools"})]


@pytest.mark.skipif(not URL, reason="needs WA_TEST_DATABASE_URL")
def test_nearby_by_name_and_one_school_with_its_results_kept_a_month(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.schools import api as A

    asked: list[str] = []

    def answer(req: httpx.Request) -> httpx.Response:
        asked.append(req.url.path)
        if req.url.path.endswith("/meta"):
            return httpx.Response(200, json=META)
        if req.url.path.endswith("/query"):
            body = json.loads(req.content)
            assert body["criteria"]["locations"]["eq"] == {"level": "SCH", "urn": "100002"}
            return httpx.Response(200, json={"results": ROWS})
        return httpx.Response(404)

    real = E.Ees
    monkeypatch.setattr(E, "Ees", lambda **kw: real(transport=httpx.MockTransport(answer)))

    async def go() -> tuple[Any, ...]:
        engine = create_async_engine(db)
        req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine, redis=None)))
        try:
            loaded = await G.load(engine, G.read_text(gias_csv(PRIMARY, SECONDARY, CLOSED)))
            near = await A.get_near(req, 51.4075, -0.3045, 2.0, None, 15)
            found = await A.get_search(req, "testtown academy")
            one = await A.get_school(req, 100002)
            again = await A.get_school(req, 100002)
            secs = await A.subject_sections(req, "place", {"name": "x", "lat": 51.4075, "lon": -0.3045})
            return loaded, near, found, one, again, secs
        finally:
            await engine.dispose()

    loaded, near, found, one, again, secs = asyncio.run(go())
    assert loaded["schools"] == 3 and not loaded["whole"] and loaded["removed"] == 0  # a short file removes nothing
    names = [s["name"] for s in near["schools"]]
    assert names == ["St Mary’s CofE Primary School", "Testtown Academy"]  # nearest first; the closed one left out
    assert 51.3 < near["schools"][0]["lat"] < 51.5 and -0.4 < near["schools"][0]["lon"] < -0.2  # from British National Grid
    assert [s["title"] for s in near["sections"]] == ["Primary within 2 km", "Secondary within 2 km"]
    assert found["schools"][0]["urn"] == 100002
    assert one["performance"][0]["title"].startswith("Key stage 4") and one["performance"][0]["period"] == "2024/25"
    assert "Average Attainment 8 score 46.2" in one["text"] and "Example Learning Trust" in one["summary"]
    assert again["performance"] == one["performance"]
    assert asked.count("/statistics/v1/data-sets/19e39901-a96c-be76-b9c2-6af54ae076d2/query") == 1  # kept: asked once
    assert secs[0]["title"] == "Schools within 1.5 km" and secs[0]["items"][0]["more"] == "/v1/schools/100001"


def test_planit_applications_nearest_first_linking_to_the_council() -> None:
    d = {"records": [
        {"name": "Kingston/26/01234/HOU", "uid": "26/01234/HOU", "area_name": "Kingston", "description": "Rear extension",
         "address": "2 High Street", "app_state": "Undecided", "start_date": "2026-11-01", "location_y": 51.4110, "location_x": -0.2950,
         "link": "https://publicaccess.kingston.example.test/app?ref=26/01234/HOU"},
        {"name": "Kingston/26/00999/FUL", "uid": "26/00999/FUL", "area_name": "Kingston", "description": "Six flats",
         "app_state": "Permitted", "decision": "Grant", "start_date": "2026-06-01", "location_y": 51.4140, "location_x": -0.2945},
    ]}  # fmt: skip
    got = PI.parse(d, 51.4105, -0.2945)
    assert [a["reference"] for a in got] == ["26/01234/HOU", "26/00999/FUL"]
    assert got[0]["council_url"].startswith("https://publicaccess.") and got[1]["url"].endswith("/planapplic/Kingston/26/00999/FUL/")
    assert "1 not yet decided" in PI.words(got, 0.5, 365) and "(Kingston)" in PI.words(got, 0.5, 365)
    assert PI.item(got[0])["url"].startswith("https://publicaccess.")


def test_planit_is_asked_gently_and_a_429_pauses_everyone() -> None:
    sent: list[httpx.Request] = []
    paused: list[float] = []

    class Cool:
        async def blocked(self) -> str | None:
            return "asked too often" if paused else None

        async def start(self, s: float) -> None:
            paused.append(s)

    def answer(req: httpx.Request) -> httpx.Response:
        sent.append(req)
        return httpx.Response(429)

    async def go() -> list[str]:
        out = []
        async with PI.PlanIt(transport=httpx.MockTransport(answer), cooldown=Cool()) as p:
            for _ in range(2):
                try:
                    await p.near(51.41051, -0.29449)
                except PI.PlanItError as exc:
                    out.append(str(exc))
        return out

    errs = asyncio.run(go())
    assert len(sent) == 1 and paused == [PI.PAUSE_S] and "not being asked" in errs[1]
    assert sent[0].url.params["lat"] == "51.411" and "WorldAssistant/" in sent[0].headers["User-Agent"]
