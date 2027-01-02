"""Term dates, INSET days and exam dates read from a school's own website, and exam boards from its documents: every layout
here is one a real school uses, with a made-up school. Nothing is guessed: what is not certain is under `unsure`."""

from __future__ import annotations

import asyncio
import io
import shutil
import zipfile
from datetime import date
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import HTTPException

from app.modules.schools import boards as B
from app.modules.schools import calendar as C
from app.modules.schools import pages as P
from app.modules.schools.site import BoardError, Site

TODAY = date(2027, 1, 2)


def got(page: P.Page, **k: Any) -> dict[str, Any]:
    return C.gather([C.read(page, "https://school.example.test/term-dates", **k)], TODAY)


def spans(rows: list[dict[str, Any]]) -> list[tuple[str, str, str]]:
    return [(r["name"], r["from"], r["to"]) for r in rows]


STACKED = """<nav><a href="/old">Term dates 2024-25</a></nav><h1>Term Dates</h1><h2>2026/27</h2><h3>Autumn Term</h3>
<p>First day of term</p><p>7<sup>th</sup> Sep 2026</p><p>Half Term</p><p>26th Oct 2026 - 4th Nov 2026</p><p>Last day of term</p><p>18th Dec 2026</p>
<p>Winter holidays</p><p>21st Dec 2026 - 4th Jan 2027</p><p>Further Information</p><p>Thursday 3rd September 2026 - INSED Day, Staff only</p>
<p>Monday 7th September 2026 - Year 7 and Year 12 only</p><p>Tuesday 8th September 2026 - Whole school returns</p><p>Wednesday 4th November 2026 - INSED Day</p>
<h3>Summer Term</h3><p>First day of term</p><p>12th Apr 2027</p><p>Last day of term</p><p>23rd Jul 2027</p><p>Friday, Jul 2nd, 2027 - INSED Day</p>"""


def test_a_label_with_its_date_on_the_next_line() -> None:
    g = got(P.read_html(STACKED))
    assert spans(g["terms"]) == [("Autumn term", "2026-09-07", "2026-12-18"), ("Summer term", "2027-04-12", "2027-07-23")]
    assert spans(g["breaks"]) == [("Autumn half term", "2026-10-26", "2026-11-04"), ("Winter holidays", "2026-12-21", "2027-01-04")]
    assert [x["date"] for x in g["inset"]] == ["2026-09-03", "2026-11-04", "2027-07-02"]
    assert not g["unsure"] and g["years"] == ["2026-27"] and g["terms"][0]["year"] == "2026-27"
    assert g["terms"][0]["line"] == "First day of term: 7th Sep 2026 / Last day of term: 18th Dec 2026"
    assert g["terms"][0]["page"] == "https://school.example.test/term-dates"


def test_a_label_and_its_date_in_one_list_item() -> None:
    g = got(P.read_html("""<label for="id_7"><i></i>2026/27</label><ul><li><h2>Autumn Term</h2><ul><li><span>First day of term</span> <div>7th Sep 2026</div></li>
      <li><span>Half Term</span> <div>26th Oct 2026 - 4th Nov 2026</div></li><li><span>Last day of term</span> <div>18th Dec 2026</div></li>
      <li><span>Further Information</span> <div>Thursday 3rd September 2026 - INSED Day, Staff only<br> Monday 7th September 2026 - Year 7 and Year 12 only</div></li></ul></li></ul>"""))
    assert spans(g["terms"]) == [("Autumn term", "2026-09-07", "2026-12-18")] and spans(g["breaks"]) == [("Autumn half term", "2026-10-26", "2026-11-04")]
    assert [x["date"] for x in g["inset"]] == ["2026-09-03"] and not g["unsure"]


def test_a_table_is_read_by_row_and_column() -> None:
    across = """<h2>Term dates 2026-27</h2><table><tr><th></th><th>Autumn</th><th>Spring</th><th>Summer</th></tr>
      <tr><td>Term starts</td><td>2 Sep</td><td>5 Jan</td><td>12 Apr</td></tr><tr><td>Half term</td><td>26 - 30 Oct</td><td>15 - 19 Feb</td><td>31 May - 4 Jun</td></tr>
      <tr><td>Term ends</td><td>18 Dec</td><td>25 Mar</td><td>21 Jul</td></tr></table>"""
    g = got(P.read_html(across))
    assert spans(g["terms"]) == [("Autumn term", "2026-09-02", "2026-12-18"), ("Spring term", "2027-01-05", "2027-03-25"), ("Summer term", "2027-04-12", "2027-07-21")]
    assert [(r["from"], r["to"]) for r in g["breaks"]] == [("2026-10-26", "2026-10-30"), ("2027-02-15", "2027-02-19"), ("2027-05-31", "2027-06-04")]
    down = """<h2>2026-2027</h2><table><tr><th>Term</th><th>Start Date</th><th>End Date</th><th>INSET</th></tr>
      <tr><td>1</td><td>1/09/26</td><td>23/10/26</td><td rowspan="2">1/09/26</td></tr><tr><td>2</td><td>2/11/26</td><td>18/12/26</td></tr></table>"""
    g = got(P.read_html(down))
    assert spans(g["terms"]) == [("Term 1", "2026-09-01", "2026-10-23"), ("Term 2", "2026-11-02", "2026-12-18")] and [x["date"] for x in g["inset"]] == ["2026-09-01"]


def test_a_pdf_with_years_only_on_its_headings() -> None:
    g = got(P.read_layout("""TERM DATES 2026-27

Autumn term 2026            Date
Staff INSED        Wednesday 2 September & Thursday 3 September (school
                   closed to pupils)
Term begins        Friday 4 September
Half term          Monday 19 October – Friday 30 October
Autumn             Year 13 Mock Exams #1      Monday 9 Nov – Friday 20 Nov
Term ends          Tuesday 15 December (School finishes at midday)
Spring term 2027
Term begins        Wednesday 6 January
Term ends          Thursday 25 March
Summer term 2027
Bank holiday       Monday 3 May
INSET days: 4th & 7th June, 25th June and 26th July"""))
    assert spans(g["terms"]) == [("Autumn term", "2026-09-04", "2026-12-15"), ("Spring term", "2027-01-06", "2027-03-25")]
    assert spans(g["breaks"]) == [("Autumn half term", "2026-10-19", "2026-10-30"), ("Bank holiday", "2027-05-03", "2027-05-03")]
    assert [x["date"] for x in g["inset"]] == ["2026-09-02", "2026-09-03", "2027-06-04", "2027-06-07", "2027-06-25", "2027-07-26"]
    assert [(n["date"], n["to"], n["note"]) for n in g["notes"]] == [("2026-11-09", "2026-11-20", "Autumn Year 13 Mock Exams #1")]


def test_bank_holidays_by_name() -> None:
    g = got(P.read_html("<p>(Good Friday and Easter Monday fall on 26 and 29 March 2027 respectively)</p>"))
    assert spans(g["breaks"]) == [("Good Friday", "2027-03-26", "2027-03-26"), ("Easter Monday", "2027-03-29", "2027-03-29")]


def test_nothing_is_guessed() -> None:
    def why(html: str, **k: Any) -> list[str]:
        g = got(P.read_html(html), **k)
        assert not (g["terms"] or g["breaks"] or g["inset"] or g["notes"]), g
        return [u["why"] for u in g["unsure"]]

    assert why("<p>Spring term starts 5 January</p>") == ["no year on the page"]
    assert why("<p>2026-27</p><p>Half term: Monday 27 October</p>") == ["27 October 2026 is a Tuesday, not the day it says"]
    assert why("<p>2026-27</p><p>Spring term starts 5 January</p>") == ["the start of a term, but its end was not found"]
    assert why("<p>2026-27</p><p>Half term: 26 October</p>") == ["one date, where a start and an end are needed"]
    assert why("<p>2026-27</p><p>Spring break 03/04/2027 - 03/12/2027</p>", british=False) == ["day and month could be either way round"]
    # a menu of other years does not say which year this page is
    assert why("<a href='/a'>Term dates 2025-26</a><a href='/b'>Term dates 2027-28</a><p>Half term: 15 - 19 February</p>") == ["no year on the page"]
    assert why("<p>2026-27</p><p>New staff start 1 September</p><p>Autumn term concert 3 December</p><p>Enrolment starts 20 August</p>") == []


def test_two_pages_that_disagree_and_years_that_are_over() -> None:
    a = C.read(P.read_html("<p>Autumn half term: 26 October 2026 to 30 October 2026</p><p>Half term: 27 October 2025 to 31 October 2025</p>"), "https://a.example.test/")
    b = C.read(P.read_html("<p>Autumn half term: 19 October 2026 to 30 October 2026</p>"), "https://b.example.test/")
    g = C.gather([a, b], TODAY)
    assert g["breaks"] == [] and [u["why"] for u in g["unsure"]] == ["the school gives two sets of dates for Autumn half term"] * 2


def test_dates_as_schools_write_them() -> None:
    def d(t: str, year: int | None = None) -> list[str]:
        return [x.isoformat() for x in C.settle(C.dates(t), year, "?")]

    assert d("Mon 2 - Fri 6 November 2026") == ["2026-11-02", "2026-11-06"]
    assert d("21 December to 4 January 2027") == ["2026-12-21", "2027-01-04"]
    assert d("21 December 2026 to 4 January") == ["2026-12-21", "2027-01-04"]
    assert d("2 September to 18 December", 2026) == ["2026-09-02", "2026-12-18"]
    assert d("Staff Training 17August 2027*") == ["2027-08-17"]
    assert d("02/09/26 and 2027-01-05") == ["2026-09-02", "2027-01-05"]
    assert C.dates("8.30am, 12:15, Room 14, 2026-27, £3.50") == []
    with pytest.raises(C.Doubt):
        d("31 November 2026")


def test_it_can_be_saved_as_a_school_calendar() -> None:
    cal = C.plain(got(P.read_html(STACKED)))
    assert cal["inset"] == ["2026-09-03", "2026-11-04", "2027-07-02"] and cal["terms"][0] == {"name": "Autumn term", "from": "2026-09-07", "to": "2026-12-18"}


# --- a site, with its documents elsewhere ------------------------------------------------------------------------------


def xlsx(sheets: dict[str, list[list[str]]]) -> bytes:
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("xl/workbook.xml", f"<workbook {ns}><sheets>" + "".join(f'<sheet name="{n}" sheetId="{i}" r:id="r{i}"/>' for i, n in enumerate(sheets, 1)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", "<Relationships>" + "".join(f'<Relationship Id="r{i}" Target="worksheets/s{i}.xml"/>' for i in range(1, len(sheets) + 1)) + "</Relationships>")
        for i, rows in enumerate(sheets.values(), 1):
            cells = "".join("<row>" + "".join(f'<c r="{chr(65 + c)}{r}" t="inlineStr"><is><t>{v}</t></is></c>' for c, v in enumerate(row)) + "</row>" for r, row in enumerate(rows, 1))
            z.writestr(f"xl/worksheets/s{i}.xml", f"<worksheet {ns}><sheetData>{cells}</sheetData></worksheet>")
    return out.getvalue()


def pdf(lines: list[str]) -> bytes:
    """A one-page PDF of these lines, written by hand."""
    body = "BT /F1 10 Tf 12 TL 40 800 Td " + " ".join(f"({x}) Tj T*" for x in lines) + " ET"
    objs = ["<</Type/Catalog/Pages 2 0 R>>", "<</Type/Pages/Kids[3 0 R]/Count 1>>", "<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            f"<</Length {len(body)}>>stream\n{body}\nendstream", "<</Type/Font/Subtype/Type1/BaseFont/Courier>>"]
    out, at = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += f"{i} 0 obj{o}endobj\n"
    x = len(out)
    return (out + f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{a:010d} 00000 n \n" for a in at) + f"trailer<</Size {len(objs) + 1}/Root 1 0 R>>\nstartxref\n{x}\n%%EOF").encode()


SHEET = "https://docs.google.com/spreadsheets/d/abcdefghijklmnopqrstuvwxyz"
FILES: dict[str, tuple[str, Any]] = {
    "school.example.test/": ("text/html", f"""<a href='/77/term-dates'>Term Dates</a><a href="/99/calendar/event/12/trip">Trip</a><a href="/68/exams-office">Exams Office</a>
        <a href="/news">News</a><a href="https://www.google.com/url?q={SHEET}/edit%3Fusp%3Dsharing&amp;sa=D">here</a>"""),
    "school.example.test/robots.txt": ("text/plain", "User-agent: WorldAssistant\nDisallow: /\n\nUser-agent: *\nDisallow:\n"),
    "school.example.test/77/term-dates": ("text/html", "<h2>2026-27</h2><p>Term dates</p><a href='https://files.example.test/Term-Dates-2026-2027.pdf?ts=1'>Table</a><a href='https://files.example.test/Term-Dates-2024-2025.pdf'>Old</a>"),
    "school.example.test/68/exams-office": ("text/html", """<a href="https://files.example.test/SUBJECTS-BOARDS-2026-2027.pdf">Subject Codes 2026-27</a>
        <a href="https://files.example.test/Year-11-Mock-Timetable-2026.pdf">Year 11 mock timetable</a><a href="https://files.example.test/GCSE-Summer-Timetable-2026.pdf">GCSE Timetable 2026</a>"""),
    "files.example.test/Term-Dates-2026-2027.pdf": ("application/pdf", pdf(["Autumn Term     1 September to 18 December", "Half Term       26 October to 30 October", "INSET           Tuesday 1 September"])),
    "files.example.test/SUBJECTS-BOARDS-2026-2027.pdf": ("application/pdf", pdf(["GCSE", "Biology         AQA      8461", "A Level", "Biology         OCR      H420", "History         Edexcel  9HI0", "Drama           Eduqas"])),
    "docs.google.com/spreadsheets/d/abcdefghijklmnopqrstuvwxyz/export": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", xlsx({
        "GCSE": [["Academic year 2026 - 2027"], ["Subject", "Exam Board", "Level", "Entry Code", "QAN"], ["Design &amp; Technology", "AQA", "GCSE", "8552", "603/0984/9"], ["Maths", "AQA", "GCSE", "8300 H", "601/4608/3"]],
        "A Level": [["Subject", "Exam Board", "Code"], ["Maths", "Edexcel", "9MA0"]]})),
}


def serve(asked: list[str]) -> httpx.MockTransport:
    def answer(req: httpx.Request) -> httpx.Response:
        assert req.url.host == "93.184.216.34" and req.extensions["sni_hostname"] == req.headers["host"]  # the address that was checked
        at = req.headers["host"] + req.url.path
        asked.append(at)
        ctype, body = FILES.get(at, ("", None))
        return httpx.Response(404) if body is None else httpx.Response(200, content=body if isinstance(body, bytes) else body.encode(), headers={"content-type": ctype})

    return httpx.MockTransport(answer)


async def public(host: str) -> list[str]:
    return ["2606:2800:220:1::1", "93.184.216.34"]


@pytest.mark.skipif(not shutil.which("pdftotext"), reason="needs poppler")
def test_term_dates_in_a_pdf_on_another_host() -> None:
    asked: list[str] = []

    async def go() -> dict[str, Any]:
        s = Site(transport=serve(asked), resolve=public, pause=0)
        try:
            return await C.look(s, "https://school.example.test/", TODAY)
        finally:
            await s.aclose()

    g = asyncio.run(go())
    assert spans(g["terms"]) == [("Autumn Term", "2026-09-01", "2026-12-18")] and spans(g["breaks"]) == [("Autumn half term", "2026-10-26", "2026-10-30")]
    assert g["terms"][0]["page"] == "https://files.example.test/Term-Dates-2026-2027.pdf?ts=1" and [x["date"] for x in g["inset"]] == ["2026-09-01"]
    assert [d["label"] for d in g["documents"]] == ["Year 11 mock timetable"]  # its address is given; it is not read, nor last summer's
    assert not any("Mock" in a or "2024" in a or "event" in a or "news" in a for a in asked)


@pytest.mark.skipif(not shutil.which("pdftotext"), reason="needs poppler")
def test_exam_boards_and_codes_in_a_pdf_and_a_google_sheet() -> None:
    async def go(obey: bool) -> dict[str, Any]:
        r = B.Reader(transport=serve([]), resolve=public, pause=0)
        try:
            return await r.read("https://school.example.test/", obey=obey)
        finally:
            await r.aclose()

    by = {(x["subject"], x["level"]): (x["boards"], x["codes"]) for x in asyncio.run(go(False))["summary"]}
    assert by[("Biology", "GCSE")] == (["AQA"], ["8461"]) and by[("Biology", "A level")] == (["OCR"], ["H420"])
    assert by[("History", "A level")] == (["Pearson Edexcel"], ["9HI0"]) and by[("Drama", "A level")] == (["WJEC Eduqas"], [])
    assert by[("Design and Technology", "GCSE")] == (["AQA"], ["8552"])
    assert by[("Mathematics", "GCSE")] == (["AQA"], ["8300"]) and by[("Mathematics", "A level")] == (["Pearson Edexcel"], ["9MA0"])
    with pytest.raises(BoardError, match="asks not to be read"):  # the job that reads again by itself keeps to robots.txt
        asyncio.run(go(True))


@pytest.mark.skipif(not shutil.which("pdftotext"), reason="needs poppler")
def test_the_exams_offices_list_is_believed_over_passing_mentions(monkeypatch: pytest.MonkeyPatch) -> None:
    subjects = ["Biology", "Chemistry", "Physics", "Geography", "French", "Spanish", "Sociology", "Business"]
    monkeypatch.setitem(FILES, "big.example.test/", ("text/html", "<style>" + "x" * 600_000 + """</style><a href="/exams">Exams</a><a href="/sixth-form">Sixth form</a>"""))
    monkeypatch.setitem(FILES, "big.example.test/exams", ("text/html", '<a href="https://files.example.test/SUBJECT-CODES.pdf">Subject codes</a><a href="https://files.example.test/GCSE-Timetable.pdf">GCSE timetable</a>'))
    monkeypatch.setitem(FILES, "big.example.test/sixth-form", ("text/html", "<p>In 2019 GCSE Biology was OCR</p>"))
    monkeypatch.setitem(FILES, "files.example.test/SUBJECT-CODES.pdf", ("application/pdf", pdf([f"{s:<16}GCSE    AQA" for s in subjects])))
    asked: list[str] = []

    async def go() -> dict[str, Any]:
        r = B.Reader(transport=serve(asked), resolve=public, pause=0)
        try:
            return await r.read("https://big.example.test/")
        finally:
            await r.aclose()

    got_ = asyncio.run(go())["summary"]
    assert "big.example.test/sixth-form" in asked and not any("Timetable" in a for a in asked)
    assert [(x["subject"], x["boards"]) for x in got_] == [(s, ["AQA"]) for s in sorted(subjects)]


def test_gcse_and_a_level_boards_side_by_side() -> None:
    page = P.read_layout("Subject          GCSE       A Level\nBiology          AQA        OCR\nFrench AQA 8652     Music OCR J536")
    assert [(f["subject"], f["level"], f["board"]) for f in B.find(B.board_lines(page, True), "u", under=True)] == [("Biology", "GCSE", "AQA"), ("Biology", "A level", "OCR"), ("French", "GCSE", "AQA"), ("Music", "GCSE", "OCR")]


def test_subjects_and_levels_as_an_exams_office_lists_them() -> None:
    page = P.read_layout("""Qualification                Level             Dept   Awarding Body               Units
Art & Design (Photography)   A Level           AR     Pearson Edexcel   9PY0      9PY0/01
Art, Craft & Design          GCSE              AR     Pearson Edexcel   1AD0      1AD0/01
Core Maths                   Level 3           MA     AQA               1350      1350A/1
Criminology                  Applied Diploma   CR     WJEC              4543QD    4543U1
Further Maths                Level 2           MA     AQA               8365      8365/1
English Lang & Lit           A Level           EN     Pearson Edexcel   9EL0      9EL0/1
Music                        GCSE              MU     Eduqas            C660QS    C660QS/3""")
    assert [(f["subject"], f["level"], f["codes"]) for f in B.find(B.board_lines(page, True), "u", under=True)] == [
        ("Photography", "A level", ["9PY0"]), ("Art and Design", "GCSE", ["1AD0"]), ("Core Mathematics", "Level 3", []), ("Criminology", "Vocational", []),
        ("Further Mathematics", "Level 2", ["8365"]), ("English Language and Literature", "A level", ["9EL0"]), ("Music", "GCSE", ["C660QS"])]


def test_only_public_addresses_and_web_ones() -> None:
    async def go(url: str, addrs: list[str]) -> None:
        async def resolve(host: str) -> list[str]:
            return addrs

        s = Site(transport=serve([]), resolve=resolve, pause=0)
        try:
            await C.look(s, url, TODAY)
        finally:
            await s.aclose()

    for addrs in (["10.0.0.5"], ["93.184.216.34", "192.168.1.2"], ["127.0.0.1"], ["::1"]):
        with pytest.raises(BoardError, match="not a public address"):
            asyncio.run(go("https://school.example.test/", addrs))
    with pytest.raises(BoardError, match="plain web address"):
        asyncio.run(go("https://school.example.test:8443/", ["93.184.216.34"]))


def test_an_address_is_checked_before_anything_is_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.schools import api as A

    for bad in ("ftp://school.example.test", "https://a:b@school.example.test", "nodots", "https://school.example.test/" + "x" * 300):
        with pytest.raises(HTTPException) as e:
            A._plain_url(bad)
        assert e.value.status_code == 422
    assert A._plain_url("school.example.test/sixth") == "https://school.example.test/sixth"

    async def made(engine: Any, s: dict[str, Any], refresh: bool = False, *, before: Any = None) -> dict[str, Any]:
        g = got(P.read_html(STACKED + "<p>Half term: 15 - 19 February 2021 to</p>"))
        return {**g, "pages": ["https://school.example.test/"], "documents": [{"label": "Mock timetable", "url": "https://x.example.test/m.pdf", "kind": "exam timetable"}], "partial": False}

    monkeypatch.setattr(A, "calendar_for", made)
    req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=None, redis=None)))
    d = asyncio.run(A.get_calendar_by_address(req, "https://www.school.example.test/", 0))
    assert d["school"] == "school.example.test" and d["problem"] is None and "Autumn term: 7 Sep to 18 Dec 2026" in d["text"] and "To read yourself: Mock timetable." in d["text"]
    assert d["calendar"]["inset"][0] == "2026-09-03" and [s["title"] for s in d["sections"]] == ["Terms", "Holidays", "INSET days", "To read yourself"]

    async def refused(*a: Any, **k: Any) -> dict[str, Any]:
        raise BoardError("the school's website answered HTTP 403")

    monkeypatch.setattr(A, "calendar_for", refused)
    d = asyncio.run(A.get_calendar_by_address(req, "https://www.school.example.test/", 0))
    assert d["terms"] == [] and "403" in d["problem"]
