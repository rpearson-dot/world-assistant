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

from app import xlsx as X
from app.modules.enrich.sources.planit import client as PI
from app.modules.schools import ees as E
from app.modules.schools import gias as G
from app.modules.schools import nations as N
from app.modules.schools import sync as SY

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
        for m in (mig, importlib.import_module("migrations.versions.0100_school_funding_boards")):
            m.op = Operations(MigrationContext.configure(conn))  # type: ignore[attr-defined]
            m.upgrade()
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
ROWS_DIS = [
    {"timePeriod": {"code": "AY", "period": "2024/2025"}, "filters": {"F1": "dis"}, "values": {"A8": "30.1", "P8": "-0.4", "G5": "20", "EB": "2.9"}},
]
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
            loaded = await SY.load(engine, "eng", G.read_text(gias_csv(PRIMARY, SECONDARY, CLOSED)), 30_000)
            wal = await SY.load(engine, "wal", N.wales_rows(WALES), 1_000)
            near = await A.get_near(req, 51.4075, -0.3045, 2.0, None, 15)
            found = await A.get_search(req, "testtown academy")
            one = await A.get_school(req, "100002")
            again = await A.get_school(req, "100002")
            welsh = await A.get_school(req, "wal-6622001")
            secs = await A.subject_sections(req, "place", {"name": "x", "lat": 51.4075, "lon": -0.3045})
            return loaded, near, found, one, again, secs, wal, welsh
        finally:
            await engine.dispose()

    loaded, near, found, one, again, secs, wal, welsh = asyncio.run(go())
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
    assert wal["schools"] == 2 and wal["placed"] == 2  # one by latitude and longitude, one by British National Grid
    assert welsh["school"]["language"] == "Welsh medium" and welsh["performance"] == []
    assert "England only" in welsh["problems"][0] and "Estyn" in welsh["links"][0]["label"]


WALES = {"type": "FeatureCollection", "features": [
    {"id": "maintained_schools_wg.1", "geometry": {"type": "Point", "coordinates": [-3.1791, 51.4816]},
     "properties": {"school_code": "6622001", "school_name": "Ysgol Gymraeg Example", "sector": "Primary", "governance": "Community",
                    "welsh_medium": "Welsh medium", "religious_character": "Non-denominational", "address_1": "Heol Example",
                    "address_4": "Cardiff", "postcode": "CF10 1AA", "pupils": "210", "local_authority": "Cardiff"}},
    {"geometry": {"type": "Point", "coordinates": [318000, 176000]},
     "properties": {"school_code": "6624002", "school_name": "Example High", "sector": "Secondary", "pupils": "900"}},
    {"properties": {"school_name": "No code"}},
]}  # fmt: skip


def xlsx_of(sheets: dict[str, list[list[Any]]]) -> bytes:
    """A small spreadsheet built by hand, as a government list would be (inline strings and numbers)."""
    import zipfile
    from xml.sax.saxutils import escape

    def col(i: int) -> str:
        return chr(65 + i)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        wb = "".join(f'<sheet name="{escape(n)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, n in enumerate(sheets))
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>' + wb + "</sheets></workbook>")
        rels = "".join(f'<Relationship Id="rId{i + 1}" Target="worksheets/sheet{i + 1}.xml" Type="x"/>' for i in range(len(sheets)))
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">' + rels + "</Relationships>")
        for i, rows in enumerate(sheets.values()):
            body = ""
            for r, row in enumerate(rows):
                cells = "".join((f'<c r="{col(c)}{r + 1}"><v>{v}</v></c>' if isinstance(v, (int, float))
                                 else f'<c r="{col(c)}{r + 1}" t="inlineStr"><is><t>{escape(str(v))}</t></is></c>') for c, v in enumerate(row) if v != "")
                body += f'<row r="{r + 1}">{cells}</row>'
            z.writestr(f"xl/worksheets/sheet{i + 1}.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
                       + body + "</sheetData></worksheet>")  # fmt: skip
    return buf.getvalue()


def test_wales_from_its_map_service_in_either_coordinate_system() -> None:
    rows = N.wales_rows(WALES)
    assert [r["id"] for r in rows] == ["wal-6622001", "wal-6624002"]
    assert rows[0]["lat"] == 51.4816 and rows[0]["phase"] == "Primary" and rows[0]["language"] == "Welsh medium"
    assert rows[1]["easting"] == 318000 and rows[1]["lat"] is None and rows[1]["pupils"] == 900


def test_scotland_from_its_spreadsheet_found_on_the_publication_page() -> None:
    book = X.sheets(xlsx_of({
        "Notes": [["School contact details, September 2026"]],
        "Open Schools": [["School contact details"], [],
                         ["SeedCode", "LA Name", "School Name", "Address 1", "Post Code", "Primary Department", "Secondary Department",
                          "Special Department", "Denomination", "Pupil Roll", "Gaelic Unit"],
                         [5244439, "Aberdeen City", "Aberdeen Grammar School", "Skene Street", "AB10 1HT", "No", "Yes", "No", "Non-denominational", 1100, "No"],
                         [5500000, "Example Council", "St Example's Primary", "Main Street", "G1 1AA", "Yes", "No", "No", "Roman Catholic", 300, "Yes"]],
        "Closed Schools": [["SeedCode", "School Name"], [1234567, "Gone School"]],
    }))  # fmt: skip
    rows = N.scotland_rows(book)
    assert [(r["id"], r["phase"]) for r in rows] == [("sco-5244439", "Secondary"), ("sco-5500000", "Primary")]
    assert rows[0]["pupils"] == 1100 and rows[0]["postcode"] == "AB10 1HT" and rows[1]["language"] == "Gaelic medium"
    assert rows[1]["religion"] == "Roman Catholic"
    page = '<a href="/binaries/content/documents/govscot/publications/factsheet/2026/09/contact.xlsx">Excel</a><a href="/x.pdf">pdf</a>'
    assert N.links(page, N.SCOTLAND_PAGE) == ["https://www.gov.scot/binaries/content/documents/govscot/publications/factsheet/2026/09/contact.xlsx"]


def test_northern_ireland_from_its_school_level_spreadsheets() -> None:
    book = X.sheets(xlsx_of({"Primary": [["Table 1: primary schools 2025/26"],
                                          ["DE ref", "School name", "Management type", "Address 1", "Town", "Postcode", "Total enrolment"],
                                          ["101-1234", "Example Primary School", "Controlled", "1 Road", "Belfast", "BT1 1AA", 250]]}))  # fmt: skip
    rows = N.ni_rows(book, "primary")
    assert rows[0]["id"] == "ni-1011234" and rows[0]["phase"] == "Primary" and rows[0]["pupils"] == 250
    pages = N.ni_pages(__import__("datetime").datetime(2026, 12, 13))
    assert pages[0].endswith("school-enrolment-school-level-data-20262027") and pages[1].endswith("-202627")


def test_a_spreadsheet_too_large_to_be_a_school_list_is_refused() -> None:
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", "0" * (X.MAX_PART + 1))
    with pytest.raises(ValueError):
        X.sheets(buf.getvalue())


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


def test_northern_ireland_postcodes_are_placed_through_postcodes_io_a_hundred_at_a_time() -> None:
    rows = [{**N.blank("ni", str(i), f"School {i}"), "postcode": f"BT{i} 1AA"} for i in range(150)]
    calls: list[int] = []

    def answer(req: httpx.Request) -> httpx.Response:
        asked = json.loads(req.content)["postcodes"]
        calls.append(len(asked))
        return httpx.Response(200, json={"result": [{"query": p, "result": {"latitude": 54.6, "longitude": -5.9}} for p in asked]})

    async def go() -> int:
        async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as c:
            return await N.geocode_ni(c, rows)

    assert asyncio.run(go()) == 150 and calls == [100, 50] and rows[0]["lat"] == 54.6


def test_disadvantaged_pupils_results_for_the_same_year() -> None:
    period, _ = E.pick(ROWS, META)
    dis = E.disadvantaged(ROWS, META, period)
    assert dis["A8"] == "30.1"
    assert E.disadvantaged([r for r in ROWS if r["filters"]["F1"] == "tot"], META, period) == {}


def test_pupil_premium_and_pupil_development_grant_spreadsheets() -> None:
    from app.modules.schools import funding as F

    eng = X.sheets(xlsx_of({"LA": [["LA", "Total"], ["Somewhere", 1000]],
                            "Schools": [["Pupil premium allocations 2025 to 2026"], [],
                                        ["URN", "School name", "Number of FSM6 pupils", "Total pupil premium allocation (£)"],
                                        [100001, "St Mary's", 98, "142,100"], [100002, "Testtown Academy", 300, 435000]]}))  # fmt: skip
    rows = F.allocations(eng, "urn")
    assert rows == [{"ref": "100001", "amount": 142100.0, "pupils": 98}, {"ref": "100002", "amount": 435000.0, "pupils": 300}]
    wal = X.sheets(xlsx_of({"PDG": [["LA code", "School number", "School name", "Total allocation"], [662, 2001, "Ysgol Example", 25300]]}))
    assert F.allocations(wal, "schoolnumber") == [{"ref": "6622001", "amount": 25300.0, "pupils": None}]


@pytest.mark.skipif(not URL, reason="needs WA_TEST_DATABASE_URL")
def test_allocations_land_on_their_schools(db: str) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.schools import api as A
    from app.modules.schools import funding as F

    async def go() -> tuple[int, Any]:
        engine = create_async_engine(db)
        try:
            await SY.load(engine, "eng", G.read_text(gias_csv(PRIMARY, SECONDARY)), 30_000)
            n = await F.apply(engine, "eng", "2025 to 2026", [{"ref": "100001", "amount": 142100.0, "pupils": 98}])
            req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine, redis=None)))
            return n, (await A.get_search(req, "100001"))["schools"][0]
        finally:
            await engine.dispose()

    n, s = asyncio.run(go())
    assert n == 1 and "pupil premium (deprivation element) £142,100 in 2025 to 2026 for 98 pupils" in s["summary"]


def test_exam_boards_named_by_subject_on_the_schools_pages() -> None:
    from app.modules.schools import boards as B

    lines = B.text_lines("<h2>Biology</h2><p>GCSE Biology follows the AQA specification.</p><h3>Further Maths</h3><p>We use Edexcel.</p>"
                         "<li>BTEC Sport (Pearson BTEC)</li><p>Our school is wonderful.</p><script>OCR</script>")  # fmt: skip
    got = B.summarise(B.find(lines, "https://school.example.test/curriculum"))
    assert [(g["subject"], g["level"], g["boards"]) for g in got] == [
        ("Biology", "GCSE", ["AQA"]), ("Sport", "Vocational", ["Pearson (BTEC)"]), ("Further Mathematics", None, ["Pearson Edexcel"])]


def test_exam_boards_read_politely_from_public_addresses_only() -> None:
    from app.modules.schools import boards as B

    pages = {
        "/": '<a href="/curriculum/science">Curriculum: Science</a><a href="/news">News</a><a href="/private/exams">Exams</a>',
        "/robots.txt": "User-agent: *\nDisallow: /private/",
        "/curriculum/science": "<p>A level Chemistry: OCR A</p>",
    }
    asked: list[str] = []

    def answer(req: httpx.Request) -> httpx.Response:
        asked.append(req.url.path)
        body = pages.get(req.url.path)
        if body is None:
            return httpx.Response(404)
        ctype = "text/plain" if req.url.path.endswith(".txt") else "text/html"
        return httpx.Response(200, text=body, headers={"content-type": ctype})

    async def public(host: str) -> list[str]:
        return ["93.184.216.34"]

    async def private(host: str) -> list[str]:
        return ["10.0.0.5"]

    async def go(resolve: Any, obey: bool = True) -> Any:
        r = B.Reader(transport=httpx.MockTransport(answer), resolve=resolve, pause=0)
        try:
            return await r.read("https://school.example.test/", obey=obey)
        finally:
            await r.aclose()

    got = asyncio.run(go(public))
    assert [(g["subject"], g["boards"]) for g in got["summary"]] == [("Chemistry", ["OCR"])]
    assert "/private/exams" not in asked and "/news" not in asked  # robots.txt obeyed; only curriculum-like links
    asyncio.run(go(public, obey=False))
    assert "/private/exams" in asked and "/news" not in asked  # when a person asks about this one school
    asked.clear()
    with pytest.raises(B.BoardError, match="not a public address"):
        asyncio.run(go(private))
    assert asked == []


def test_exam_boards_are_kept_until_the_next_summer_window() -> None:
    from datetime import UTC, datetime

    from app.modules.schools import boards as B

    def at(*a: int) -> datetime:
        return datetime(*a, tzinfo=UTC)

    assert B.checkpoint(at(2026, 12, 14)) == at(2026, 10, 1)
    assert B.checkpoint(at(2027, 3, 1)) == at(2026, 10, 1)
    assert B.checkpoint(at(2027, 8, 15)) == at(2027, 8, 1)
    assert B.fresh(at(2026, 10, 5), at(2027, 6, 30))  # read in October: good until July
    assert not B.fresh(at(2026, 10, 5), at(2027, 7, 1))  # July: read again
    assert not B.fresh(at(2027, 7, 20), at(2027, 8, 2))  # and each month to October
    assert not B.fresh(None, at(2027, 1, 1))


@pytest.mark.skipif(not URL, reason="needs WA_TEST_DATABASE_URL")
def test_term_dates_are_kept_and_an_unknown_school_is_not_found(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import HTTPException
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.schools import api as A
    from app.modules.schools import calendar as C

    asked: list[str] = []

    async def look(site: Any, home: str, today: Any, *, british: bool = True) -> dict[str, Any]:
        asked.append(home)
        term = {"name": "Autumn term", "from": "2026-09-02", "to": "2026-12-18", "page": home, "line": "x", "year": "2026-27"}
        return {**A.EMPTY, "terms": [term], "pages": [home], "partial": False}

    monkeypatch.setattr(C, "look", look)

    async def go() -> None:
        engine = create_async_engine(db)
        req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine, redis=None)))
        try:
            await SY.load(engine, "eng", G.read_text(gias_csv({**PRIMARY, "SchoolWebsite": ""}, {**SECONDARY, "SchoolWebsite": "www.school.example.test"})), 30_000)
            with pytest.raises(HTTPException) as e:
                await A.get_calendar(req, "999999", 0)
            assert e.value.status_code == 404 and "No school with that id" in str(e.value.detail)
            none = await A.get_calendar(req, "100001", 0)
            assert none["terms"] == [] and none["problem"] is None and "has no website" in none["text"]
            d = await A.get_calendar(req, "100002", 0)
            assert d["calendar"]["terms"] == [{"name": "Autumn term", "from": "2026-09-02", "to": "2026-12-18"}]
            await A.get_calendar(req, "100002", 0)
            assert len(asked) == 1  # kept
            await A.get_calendar(req, "100002", 1)
            assert len(asked) == 2
            for _ in range(2):
                await A.get_calendar_by_address(req, "sixth.example.test", 0)
            assert asked[2:] == ["https://sixth.example.test"]
        finally:
            await engine.dispose()

    asyncio.run(go())
