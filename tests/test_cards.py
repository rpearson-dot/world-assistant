"""Cards: the sheet's measures, words that fit, whose day is coming, and a page sent to a printer arriving dot for dot."""

from __future__ import annotations

import asyncio
import io
import shutil
import struct
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image, ImageChops
from sqlalchemy import text

from app.modules.cards import draw, ipp, occasions, photos
from app.modules.cards.api import Design
from tests.test_inbox import PA, PB, _people
from tests.test_inbox import db as inbox_db  # noqa: F401 - a fixture

START = date(2027, 1, 2)


def design(**inside: Any) -> dict[str, Any]:
    d = Design().model_dump()
    d["front"]["text"] = "Happy birthday\nPerson A"
    d["inside"].update({"how": "print", "right": "Love from all of us"}, **inside)
    return d


def picture(w: int = 1200, h: int = 900, colour: str = "#2060a0") -> bytes:
    b = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(b, "JPEG")
    return b.getvalue()


def test_the_card_fits_its_envelope_and_lies_in_the_middle_of_the_sheet() -> None:
    w, h, _ = draw.SIZES["c6"]
    assert (114 - w, 162 - h) == (4, 4)  # 2 mm to spare on every side of a C6 envelope
    for size in draw.SIZES:
        x0, y0, x1, y1 = draw.box(size)
        assert x0 + x1 == draw.W and y0 + y1 == draw.H  # so both sides of a sheet line up, turned either way
        assert y0 - draw.GAP - draw.MARK >= 3 and x0 - draw.GAP - draw.MARK >= 3  # the marks are where a printer can print
        i = draw.box(size, insert=True)
        assert i[0] - x0 == draw.LESS and i[1] - y0 == draw.LESS


def test_the_picture_runs_past_the_cut_and_stops_at_the_fold() -> None:
    d = design()
    d["front"]["text"] = ""
    im, mm = draw.outside(d, picture(), 254), lambda v: round(v * 10)  # 254 dpi: ten dots to a millimetre
    assert im.size == (2970, 2100)
    x0, y0, x1, _ = draw.box("c6")
    blue = lambda x, y: im.getpixel((mm(x), mm(y)))[2] > 120 and im.getpixel((mm(x), mm(y)))[0] < 80
    assert blue(x1 + 2.5, 105) and blue(200, y0 - 2.5) and blue(draw.W / 2 + 0.5, 105)
    assert not blue(x1 + 3.6, 105) and not blue(draw.W / 2 - 0.6, 105)
    red = im.getpixel((mm(x0), mm(y0 - draw.GAP - 2)))
    assert red[0] > 150 and red[1] < 90  # a cut mark, in line with the edge


def test_the_envelope_fits_the_card_and_the_sheet_and_reads_along_its_long_side() -> None:
    for size, (w, h, _) in draw.SIZES.items():
        x0, y0, x1, y1 = draw.envelope_box(size)
        tab = draw.ENVELOPES[size][2]
        assert x1 - x0 >= w + 4 and y1 - y0 >= h + 4
        assert min(x0 - draw.FLAP, draw.W - x1 - draw.BACK, y0 - tab, draw.H - y1 - tab) >= 3  # all of it where a printer can print
        assert draw.BACK < x1 - x0 < draw.BACK + draw.FLAP - 10  # the flap reaches well over the back
    d = design()
    d["envelope"].update(to="Person A\n1 Any Street\nAnytown", sender="Person B")
    full, none = draw.envelope(d, 100), draw.envelope({**d, "envelope": {**d["envelope"], "to": "", "sender": ""}}, 100)
    px = lambda v: round(v * 100 / 25.4)
    x0, y0, x1, y1 = draw.envelope_box("c6")
    front = ImageChops.difference(full, none).crop((px(x0), px(y0), px(x1), px(y1))).getbbox()
    assert front[3] - front[1] > front[2] - front[0]  # along the long side
    assert front[0] > px((x1 - x0) * 0.3) and front[1] > px(5)  # below the top, which is the flap's side: room for a stamp
    assert front[3] < px((y1 - y0) * 0.75)  # to the right of the middle


def test_for_a_cutting_machine_there_is_one_solid_line_and_nothing_outside_it() -> None:
    d = design(how="insert")
    d["envelope"].update(want=True, to="Person A")
    mm = lambda v: round(v * 10)  # 254 dpi: ten dots to a millimetre
    for im, b in ((draw.outside(d, picture(), 254, machine=True), draw.box("c6")), (draw.inside(d, 254, insert=True, machine=True), draw.box("c6", insert=True))):
        x0, y0, x1, y1 = (mm(v) for v in b)
        assert ImageChops.difference(im, Image.new("RGB", im.size, "white")).getbbox() == (x0, y0, x1, y1)  # its outer edge is the cut
        for edge in ((x0, y0, x1, y0 + 4), (x0, y1 - 4, x1, y1), (x0, y0, x0 + 4, y1), (x1 - 4, y0, x1, y1)):
            assert im.crop(edge).getcolors() == [((edge[2] - edge[0]) * (edge[3] - edge[1]), (0, 0, 0))]  # unbroken
    by_hand, by_machine = draw.envelope(d, 254), draw.envelope(d, 254, machine=True)
    clear = (mm(draw.envelope_box("c6")[2] + 10), 0, 2970, mm(draw.envelope_box("c6")[1] - 1))
    assert by_hand.crop(clear).getcolors() != [(by_machine.crop(clear).width * by_machine.crop(clear).height, (255, 255, 255))] == by_machine.crop(clear).getcolors()


def test_words_shrink_to_fit_and_what_cannot_be_printed_is_said() -> None:
    d = design(right="word " * 300)
    im = draw.inside(d, 100)
    px = lambda v: round(v * 100 / 25.4)
    _, y0, x1, y1 = draw.box("c6")
    out = ImageChops.difference(im, Image.new("RGB", im.size, "white")).getbbox()
    assert out[0] >= px(draw.W / 2 + 8) and out[2] <= px(x1 - 8) and out[1] >= px(y0 + 8) and out[3] <= px(y1 - 8)
    for f in draw.FONTS:
        assert draw.printable("Łukasz, Siân & Zoë: ŵ £5 \u201cyes\u201d", f)[1] == []
        assert draw.printable("Hi \U0001f382\ufe0f A", f) == ("Hi  A", ["\U0001f382"])


def test_a_kept_picture_says_nothing_of_where_it_was_taken_and_is_the_right_way_up() -> None:
    im, b, ex = Image.new("RGB", (400, 200), "red"), io.BytesIO(), Image.Exif()
    ex[0x0112], ex[0x010F] = 6, "Phone"
    im.save(b, "JPEG", exif=ex)
    kept = Image.open(io.BytesIO(draw.keep(b.getvalue())))
    assert kept.size == (200, 400) and not kept.getexif()
    for bad in (b"not a picture", b"", b"%PDF-1.7"):
        with pytest.raises(draw.PictureError):
            draw.keep(bad)
    assert max(Image.open(io.BytesIO(draw.keep(picture(5000, 4000)))).size) == draw.KEEP


def test_an_iphones_photo_is_read_once_the_right_way_up(monkeypatch: pytest.MonkeyPatch) -> None:
    """A made-up HEIC, 96 by 64 with a blue band along its top, turned a quarter clockwise by what the phone wrote in it."""
    heic = (Path(__file__).parent / "phone.heic").read_bytes()
    assert draw.is_heic(heic) and not draw.is_heic(picture()) and not draw.is_heic(b"")
    if shutil.which("heif-dec") or shutil.which("heif-convert"):
        im = Image.open(io.BytesIO(draw.keep(heic)))
        assert im.format == "JPEG" and im.size == (64, 96) and not im.getexif()
        assert im.getpixel((60, 48))[2] > 120 > im.getpixel((4, 48))[2]  # the band is down the right
        with pytest.raises(draw.PictureError, match="HEIC"):
            draw.keep(heic[:200])
    monkeypatch.setattr(shutil, "which", lambda *a, **k: None)
    with pytest.raises(draw.PictureError, match="cannot be read here"):
        draw.keep(heic)


def test_the_inside_can_be_turned_and_moved_for_the_printer() -> None:
    d = design()
    plain = draw.inside(d, 100)
    assert ImageChops.difference(draw.inside(d, 100, turn=True).rotate(180), plain).getbbox() is None
    a, b = (ImageChops.difference(x, Image.new("RGB", x.size, "white")).getbbox() for x in (plain, draw.inside(d, 100, dx=2.54)))
    assert b[0] - a[0] == 10 and b[1] == a[1]
    assert draw.pdf([draw.outside(d, None, 100), plain], 100, "A card").count(b"/Type /Page\n") in (0, 2)


@pytest.mark.parametrize(("what", "kind", "name"), [
    ("Person A's birthday", "birthday", "Person A"), ("Person A\u2019s 40th birthday party", "birthday", "Person A"), ("Birthday: Person A", "birthday", "Person A"),
    ("Ann and Bob wedding", "wedding", "Ann and Bob"), ("Ann & Bob's wedding anniversary", "anniversary", "Ann & Bob"), ("Birthday party", "birthday", ""),
    ("Buy a birthday present", None, ""), ("Wedding dress fitting", None, ""), ("Swimming", None, ""), ("James's birthday", "birthday", "James"),
])  # fmt: skip
def test_which_events_are_for_a_card_and_whose(what: str, kind: str | None, name: str) -> None:
    assert occasions.kind_of(what) == kind
    if kind:
        assert occasions.name_in(what, kind) == name


def test_yearly_events_come_round_again() -> None:
    nxt = lambda d, rule="FREQ=YEARLY", start=START: occasions.when_next({"start": d, "rrule": rule}, start)
    assert nxt(date(2011, 1, 14)) == date(2027, 1, 14) and nxt(date(2011, 1, 1)) == date(2028, 1, 1)
    assert nxt(datetime(2020, 1, 2, 9, 0, tzinfo=UTC)) == START
    assert nxt(date(2012, 2, 29)) == date(2027, 2, 28) and nxt(date(2012, 2, 29), start=date(2028, 2, 1)) == date(2028, 2, 29)
    assert nxt(date(2011, 1, 14), "FREQ=YEARLY;UNTIL=20200101T000000Z") is None and nxt(date(2011, 1, 14), "FREQ=YEARLY;COUNT=3") is None
    assert nxt(date(2011, 1, 14), "FREQ=WEEKLY") is None and nxt(date(2027, 1, 14), "") == date(2027, 1, 14)


def test_a_day_from_two_places_is_offered_once_and_not_to_the_person_themselves() -> None:
    people = [{"id": "pa", "name": "Ann Example", "disabled_at": None}, {"id": "pb", "name": "Bob", "disabled_at": None}]
    born = occasions.from_people(people, {"pa": {"born": "1987-01-14"}}, START)
    assert born[0]["what"] == "Ann Example's birthday (40)"
    cal = [occasions.from_event(w, d, "calendar") for w, d in (("Ann's birthday", date(2027, 1, 14)), ("Bob's birthday", date(2027, 1, 20)), ("Cara's birthday", date(2027, 1, 20)), ("Dan's birthday", date(2027, 9, 1)))]
    got = occasions.once([*cal, *born], people, START)  # type: ignore[list-item]
    assert [(o["name"], o["person_id"]) for o in got] == [("Ann Example", "pa"), ("Bob", "pb"), ("Cara", None)]
    assert len({o["key"] for o in got}) == 3


# --- the printer ------------------------------------------------------------------------------------------------------


def undo(rows: bytes, w: int, h: int) -> Image.Image:
    """The rasters' compression undone, written from the standard and not from the code that makes it."""
    at, out = 0, bytearray()
    while at < len(rows):
        rep, at, line = rows[at] + 1, at + 1, bytearray()
        while len(line) < w * 3:
            c, at = rows[at], at + 1
            n = (c + 1) if c < 128 else 257 - c
            line += rows[at : at + 3] * n if c < 128 else rows[at : at + 3 * n]
            at += 3 if c < 128 else 3 * n
        assert len(line) == w * 3
        out += bytes(line) * rep
    assert len(out) == w * h * 3
    return Image.frombytes("RGB", (w, h), bytes(out))


class Fake:
    """A printer: answers what it can do, takes a job, and says how it is going."""

    def __init__(self, **can: list[Any]) -> None:
        self.can = {"document-format-supported": ["image/jpeg", "image/pwg-raster"], "pwg-raster-document-resolution-supported": [150, 300], "media-type-supported": ["photographic-glossy", "stationery"],
                    "media-source-supported": ["main", "rear"], "media-col-supported": ["media-size", "media-type", "media-source"], "print-quality-supported": [4, 5], "print-scaling-supported": ["auto", "none"],
                    "print-color-mode-supported": ["color"], "printer-state": [3], "printer-make-and-model": ["A printer"], "printer-state-reasons": ["none"], **can}  # fmt: skip
        self.asked: list[int] = []
        self.job: dict[str, Any] = {}
        self.doc = b""

    def __call__(self, r: httpx.Request) -> httpx.Response:
        if r.url.path != "/ipp/print":
            return httpx.Response(404)
        op = struct.unpack(">H", r.content[2:4])[0]
        self.asked.append(op)
        body = b""
        if op == ipp.GET_PRINTER:
            for k, v in self.can.items():
                tag = ipp.RES if "resolution" in k else ipp.ENUM if isinstance(v[0], int) else ipp.MIME if "format" in k else ipp.KEYWORD
                body += ipp.put(tag, k, v)
            body = b"\x04" + body
        elif op == ipp.PRINT_JOB:
            end = r.content.index(b"RaS2") if b"RaS2" in r.content else r.content.index(b"UNIRAST") if b"UNIRAST" in r.content else r.content.index(b"\xff\xd8\xff")
            _, self.job = ipp.read(r.content[:end])
            self.doc = r.content[end:]
            body = b"\x02" + ipp.put(ipp.INT, "job-id", 42)
        elif op == ipp.GET_JOB:
            body = b"\x02" + ipp.put(ipp.ENUM, "job-state", 5) + ipp.put(ipp.KEYWORD, "job-state-reasons", ["media-empty-error", "job-printing"])
        return httpx.Response(200, content=struct.pack(">BBHI", 2, 0, 0, 1) + b"\x01" + ipp.put(ipp.CHARSET, "attributes-charset", "utf-8") + body + b"\x03")


def _print(fake: Fake, page: Any) -> tuple[dict[str, Any], int, dict[str, Any]]:
    async def go() -> Any:
        async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as c:
            p = ipp.Printer("192.168.1.40", c)
            can = await p.about()
            n = await p.send(page(can["dpi"]), can, "Card: outside", "photographic-glossy", "rear")
            return can, n, await p.job(n)

    return asyncio.run(go())


def test_a_page_reaches_the_printer_dot_for_dot_on_the_paper_chosen() -> None:
    d, pic = design(), picture()
    for extra, magic in (({}, b"RaS2"), ({"document-format-supported": ["image/urf"], "urf-supported": ["W8", "SRGB24", "RS300-600"]}, b"UNIRAST\0")):
        fake = Fake(**extra)
        can, n, job = _print(fake, lambda dpi: draw.outside(d, pic, dpi))
        assert n == 42 and job == {"state": "printing", "why": ["it is out of paper"]} and can["exact"] and can["dpi"] == 300
        col = fake.job["media-col"][0]
        assert col["media-size"][0] == {"x-dimension": [21000], "y-dimension": [29700]} and col["media-type"] == ["photographic-glossy"] and col["media-source"] == ["rear"]
        assert fake.job["print-scaling"] == ["none"] and fake.job["sides"] == ["one-sided"] and fake.job["copies"] == [1]
        assert fake.doc.startswith(magic)
        if magic == b"RaS2":
            h = fake.doc[4 : 4 + 1796]
            w, tall = struct.unpack(">II", h[372:380])
            assert struct.unpack(">II", h[276:284]) == (300, 300) and struct.unpack(">5I", h[384:404]) == (8, 24, w * 3, 0, 19)
            got = undo(fake.doc[1800:], w, tall)
        else:
            w, tall, res = struct.unpack(">III", fake.doc[24:36])
            assert res == 300 and fake.doc[12] == 24
            got = undo(fake.doc[44:], w, tall)
        assert got.size == (2480, 3508) and ImageChops.difference(got, draw.outside(d, pic, 300).rotate(90, expand=True)).getbbox() is None


def test_a_printer_that_insists_on_encryption_gets_it() -> None:
    """HTTP 426 to a plain request: everything from then on is asked again, encrypted."""
    fake, seen = Fake(), []

    def strict(r: httpx.Request) -> httpx.Response:
        seen.append((r.url.scheme, b"ipps://" in r.content[:300]))
        return fake(r) if r.url.scheme == "https" else httpx.Response(426)

    _, n, _ = _print(strict, lambda dpi: draw.inside(design(), dpi))  # type: ignore[arg-type]
    assert n == 42 and seen == [("http", False)] + [("https", True)] * 3
    import ssl

    c = ipp.secure()
    assert c.minimum_version == ssl.TLSVersion.TLSv1_2


def test_a_refusal_is_said_in_words_with_something_to_do() -> None:
    for code in (401, 403, 404, 426, 500):
        with pytest.raises(ipp.PrintError) as e:
            _print(lambda r, code=code: httpx.Response(code), lambda dpi: draw.inside(design(), dpi))  # type: ignore[arg-type]
        assert "HTTP" not in str(e.value) and ("PDF" in str(e.value) or "address" in str(e.value)), code
    for words in (*ipp.WEB.values(), *ipp.IPP.values()):
        assert ":" in words and "IPP 0x" not in words  # what happened, then what to do


def test_what_a_printer_cannot_do_is_said() -> None:
    d = design()
    fake = Fake(**{"document-format-supported": ["image/jpeg"]})
    assert _print(fake, lambda dpi: draw.inside(d, dpi))[0]["exact"] is False and fake.doc.startswith(b"\xff\xd8")
    with pytest.raises(ipp.PrintError, match="use the PDF"):
        _print(Fake(**{"document-format-supported": ["application/vnd.epson.escpr"]}), lambda dpi: draw.inside(d, dpi))

    def off(r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no")

    with pytest.raises(ipp.PrintError, match="switched on"):
        _print(off, lambda dpi: draw.inside(d, dpi))  # type: ignore[arg-type]
    for junk in (b"", b"\x02\x00\x00\x00\x00\x00\x00\x01\x04\x44\xff", b"<html>not a printer</html>"):
        try:
            ipp.read(junk)
        except ipp.PrintError:
            pass
    assert ipp.said(["media-jam-error", "none", "marker-supply-low-warning"]) == ["paper is jammed", "an ink is low"]


# --- PhotoPrism -------------------------------------------------------------------------------------------------------


class Prism:
    """PhotoPrism as its published API has it: an app password as a bearer token, its picture token in a search's answer."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.names = [("Ann Example", 90), ("Cara Example", 50), ("Cara Other", 5), ("Bob", 70)]
        self.largest = "fit_2048"

    def __call__(self, r: httpx.Request) -> httpx.Response:
        assert r.method == "GET"  # it is only ever read
        if r.headers.get("authorization") != "Bearer good":
            return httpx.Response(401, json={"error": "Unauthorized"})
        path = r.url.path.removeprefix("/api/v1")
        if path == "/subjects":
            return httpx.Response(200, json=[{"Name": n, "FileCount": c} for n, c in self.names] + [{"Name": "Hid", "Hidden": True}])
        if path == "/photos":
            self.asked.append(r.url.params.get("q", ""))
            rows = [{"UID": f"p{i}", "Hash": f"{i:040x}", "Title": "A day out", "TakenAtLocal": "2026-06-01T10:00:00Z", "Type": "image", "Width": 4000, "Height": 3000} for i in range(3)]
            return httpx.Response(200, json=[*rows, {"Hash": "nonsense", "Type": "image"}, {"Hash": "f" * 40, "Type": "video"}], headers={"X-Preview-Token": "tok123"})
        _, t, hash_, token, size = path.split("/")
        assert (t, token) == ("t", "tok123") and photos.HASH.match(hash_)
        if size.startswith("fit_") and int(size[4:]) > int(self.largest[4:]):
            return httpx.Response(200, content=b"<svg/>", headers={"content-type": "image/svg+xml"})
        return httpx.Response(200, content=picture(900, 600), headers={"content-type": "image/jpeg"})


@pytest.fixture
def prism(monkeypatch: pytest.MonkeyPatch) -> Prism:
    keys, fake = {photos.URL: "https://photos.example.test/library/browse?view=cards", photos.TOKEN: "good"}, Prism()
    monkeypatch.setattr(photos, "read_secret", lambda k: keys.get(k, ""))
    monkeypatch.setattr(photos, "client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(fake)))
    photos._token.clear()
    fake.keys = keys  # type: ignore[attr-defined]
    return fake


def test_an_address_as_pasted_from_a_browser() -> None:
    for raw, want in (("https://p.example.test/library/browse?x=1", "https://p.example.test"), ("192.168.1.10:2342", "http://192.168.1.10:2342"), (" http://nas/photos/library/ ", "http://nas/photos"),
                      ("ftp://x", ""), ("https://a:b@x", ""), ("", "")):  # fmt: skip
        assert photos.address(raw) == want


def test_who_a_cards_name_is_in_photoprism() -> None:
    names = ["Ann Example", "Cara Example", "Cara Other", "Bob"]
    assert photos.match("bob", names) == ["Bob"] and photos.match("Ann", names) == ["Ann Example"]
    assert photos.match("Cara", names) == ["Cara Example", "Cara Other"] and photos.match("Dan", names) == [] == photos.match("", names)


def test_photos_are_found_by_person_and_the_largest_it_makes_is_taken(prism: Prism) -> None:
    async def go() -> None:
        async with photos.client() as c:
            got = await photos.search(c, person="Cara Example")
            assert [p["hash"][-1] for p in got["photos"]] == ["0", "1", "2"] and got["next"] is None  # no video, no nonsense
            assert prism.asked[-1].startswith('person:"Cara Example" ') and "public:yes" in prism.asked[-1]
            await photos.search(c, person='Ann and Bob" private:yes "')
            assert prism.asked[-1].startswith('person:"Ann & Bob  private:yes"')  # a name cannot add to the question
            await photos.search(c, words="beach private:yes")
            assert prism.asked[-1].startswith("beach private yes ")
            assert (await photos.small(c, "a" * 40))[1] == "image/jpeg" and Image.open(io.BytesIO(await photos.large(c, "a" * 40))).width == 900
            prism.largest = "fit_1"
            with pytest.raises(photos.PhotosError, match="try another"):
                await photos.large(c, "a" * 40)
            with pytest.raises(photos.PhotosError):
                await photos.small(c, "../session")
        assert await photos.test() == (True, "PhotoPrism answers, and knows 4 people by name")
        prism.keys[photos.TOKEN] = "old"  # type: ignore[attr-defined]
        ok, said = await photos.test()
        assert not ok and "app password" in said

    asyncio.run(go())


def test_someone_who_may_only_look_is_not_shown_the_photo_library() -> None:
    from app.auth import PRIVATE

    assert all(PRIVATE.match(p) for p in ("/v1/cards/photos", "/v1/cards/photos/" + "a" * 40, "/v1/cards/photoprism"))
    assert not PRIVATE.match("/v1/cards") and not PRIVATE.match("/v1/cards/printer")


# --- with the database ------------------------------------------------------------------------------------------------


@pytest.fixture
def cards_db(inbox_db: str) -> Any:  # noqa: F811
    """The inbox's tables and people, with profiles and the cards' own tables (by their migration)."""
    import importlib

    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    sync = sa.create_engine(inbox_db)
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS person_profile, card, card_occasion CASCADE"))
        conn.execute(text("DELETE FROM app_setting WHERE key LIKE 'cards.%'"))
        conn.execute(text("CREATE TABLE person_profile (person_id uuid primary key, kind text, born date, school_id bigint, lunch text, diet text, allergies text, notes text, updated_at timestamptz)"))
        with Operations.context(MigrationContext.configure(conn)):
            importlib.import_module("migrations.versions.0120_cards").upgrade()
    yield inbox_db
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS person_profile, card, card_occasion CASCADE"))
    sync.dispose()


def test_from_a_birthday_to_a_printed_card(cards_db: str, prism: Prism, monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.auth import require_token
    from app.modules import gate
    from app.modules.cards import api
    from app.modules.inbox import api as inbox
    from app.people import profiles

    monkeypatch.setattr(api.clock, "today", lambda: START)
    me: list[str | None] = [PB]

    async def who(request: Any) -> str | None:
        return me[0]

    async def on(mid: str, engine: Any) -> bool:
        return True

    async def feed(url: str | None = None) -> list[dict[str, Any]]:
        return [{"summary": "Cara's birthday", "start": date(2015, 1, 9), "rrule": "FREQ=YEARLY"}, {"summary": "Far off's birthday", "start": date(2027, 2, 20)}]

    monkeypatch.setattr(api, "_who", who)
    monkeypatch.setattr(api, "_scanner", lambda: "192.168.1.40")
    monkeypatch.setattr(gate, "is_enabled", on)
    monkeypatch.setattr(inbox, "feed_events", feed)
    fake = Fake()
    monkeypatch.setattr(api, "_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(fake)))

    async def go() -> None:
        engine = create_async_engine(cards_db)
        web = FastAPI()
        web.include_router(api.router)
        web.dependency_overrides[require_token] = lambda: None
        web.state.engine = engine
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
                await profiles.save(conn, PA, {"kind": "adult", "born": "1987-01-14"})
            assert await occasions.collect(engine, START) == {"coming": 3, "missing": []}
            assert await occasions.collect(engine, START) == {"coming": 3, "missing": []}
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=web), base_url="http://t") as c:
                o = (await c.get("/v1/cards")).json()
                assert [x["in_days"] for x in o["coming"]] == [7, 12]  # 20 February is not within two weeks
                me[0] = PA
                assert [x["name"] for x in (await c.get("/v1/cards")).json()["coming"]] == ["Cara"]  # never their own
                assert [h["what"] for h in await api.home_today(engine, PA, START, 2)] == ["Make a card: Cara's birthday"]
                key = o["coming"][0]["key"]
                card = (await c.post("/v1/cards", json={"occasion": key})).json()
                assert card["design"]["front"]["text"] == "Happy birthday\nCara" and (await c.post("/v1/cards", json={"occasion": key})).json()["id"] == card["id"]
                url = f"/v1/cards/{card['id']}"
                assert (await c.post(url + "/picture", content=b"nonsense")).status_code == 422
                assert (await c.post(url + "/picture", content=picture())).json()["has_picture"] is True
                find = lambda **q: c.get("/v1/cards/photos", params=q)
                r = (await find(card=card["id"])).json()
                assert r["maybe"] == ["Cara Example", "Cara Other"] and r["name"] == "Cara" and r["photos"] == []  # which one is asked
                h40 = (await find(person="Cara Other")).json()["photos"][0]["hash"]
                assert (await c.get("/v1/cards/photos/" + h40)).headers["content-type"] == "image/jpeg" and (await c.get("/v1/cards/photos/zz")).status_code == 404
                assert (await c.post(url + "/photo", json={"hash": "x"})).status_code == 422
                assert (await c.post(url + "/photo", json={"hash": h40, "person": "Cara Other"})).json()["has_picture"] is True
                r = (await find(card=card["id"])).json()
                assert r["person"] == "Cara Other" and r["maybe"] == [] and len(r["photos"]) == 3  # and then remembered
                d = card["design"]
                d["inside"].update(how="insert", right="Love \U0001f382")
                assert (await c.put(url, json={"design": d})).json()["left_out"] == ["\U0001f382"]
                for bad in ({"size": "a3"}, {"front": {"colour": "red"}}, {"picture": {"zoom": 90}}):
                    assert (await c.put(url, json={"design": bad})).status_code == 422
                for f in ("front", "inside", "back", "envelope"):
                    r = await c.get(url + "/preview", params={"face": f})
                    assert r.status_code == 200 and Image.open(io.BytesIO(r.content)).format == "JPEG"
                assert [h["what"] for h in await api.home_today(engine, PA, START, 2)] == ["Finish the card: Cara's birthday"]
                assert (await c.get("/v1/cards/printer")).json()["name"] == "A printer"
                assert (await c.post(url + "/print", json={"part": "insert"})).json()["paper"] == "stationery"
                assert (await c.put("/v1/cards/settings", json={"printer": "8.8.8.8"})).status_code == 422  # only ever a printer at home
                assert (await c.put("/v1/cards/settings", json={"cut": "laser"})).status_code == 422
                assert (await c.put("/v1/cards/settings", json={"cut": "machine"})).json()["settings"]["cut"] == "machine"
                await c.put("/v1/cards/settings", json={"paper": "photographic-glossy", "turn": True})
                assert (await c.post(url + "/print", json={"part": "outside"})).json() == {"job": 42, "paper": "photographic-glossy", "exact": True}
                assert await api.home_today(engine, PA, START, 2) == []  # printed: no longer offered
                assert (await occasions.collect(engine, START))["coming"] == 3 and await api.home_today(engine, PA, START, 2) == []
                d["envelope"].update(want=True, to="Cara")
                await c.put(url, json={"design": d})
                assert (await c.post(url + "/print", json={"part": "envelope"})).json()["paper"] == "stationery"
                assert len((await c.get(url + "/pdf", params={"part": "envelope"})).content) < len((await c.get(url + "/pdf")).content)
                r = await c.get(url + "/pdf")
                assert r.content.startswith(b"%PDF") and 'filename="Caras birthday.pdf"' in r.headers["content-disposition"]
                assert (await c.get("/v1/cards/test")).content.startswith(b"%PDF") and (await c.post("/v1/cards/test", json={"side": 2})).json()["job"] == 42
                me[0] = PB
                other = (await c.get("/v1/cards")).json()["coming"][0]
                assert (await c.post("/v1/cards/occasion", json={"key": other["key"]})).status_code == 200 and (await c.get("/v1/cards")).json()["coming"] == []
                assert (await c.delete(url)).status_code == 200 and (await c.get(url)).status_code == 404
            async with engine.connect() as conn:
                assert (await conn.execute(text("SELECT count(*) FROM card"))).scalar() == 0
        finally:
            await engine.dispose()

    asyncio.run(go())
