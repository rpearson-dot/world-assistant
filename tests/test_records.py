"""Scanned post and records: the scan listener on the printer's panel (WS-Scan, against a pretend printer), pages put
together into letters, review dates by UK guidance, the "File" suggestion, filing into the archive (against a pretend
Paperless-ngx), and reviewing records: keep, keep longer, hold, destroy."""

from __future__ import annotations

import asyncio
import io
import json
import os
import re
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from app.modules.archive import paperless, records
from app.modules.scans import letters as scans
from app.modules.scans import listener as scanner
from tests.test_inbox import PA, _people, db  # noqa: F401 - db is a fixture

# --- review dates -------------------------------------------------------------------------------------------------------


def test_review_dates_follow_uk_guidance() -> None:
    today = date(2026, 12, 16)
    # Self Assessment records: 22 months after the end of the tax year (2025/26 ends 5 April 2026: 31 January 2028)
    assert records.review_on("statement", date(2025, 6, 1), today) == date(2028, 1, 31)
    assert records.review_on("statement", date(2026, 4, 5), today) == date(2028, 1, 31)
    assert records.review_on("statement", date(2026, 4, 6), today) == date(2029, 1, 31)
    # self-employed or a landlord: five years after the 31 January deadline
    assert records.review_on("payslip", date(2025, 6, 1), today, self_employed=True) == date(2032, 1, 31)
    assert records.review_on("bill", date(2024, 2, 29), today) == date(2026, 2, 28)
    assert records.review_on("certificate", None, today) is None and records.review_on("medical", None, today) is None
    assert records.review_on("letter", None, today) == date(2027, 12, 16)


def test_what_a_document_is_and_whether_it_is_worth_filing() -> None:
    assert records.classify("Your annual statement. Closing balance £1,204.10") == "statement"
    assert records.classify("HM Revenue & Customs: your tax code for 2027 to 2028") == "tax"
    assert records.classify("Council tax bill. Amount due: £1,840.00 by direct debit") == "bill"
    assert records.classify("Dear Person A, an outpatient appointment at the hospital") == "medical"
    assert records.classify("Thank you for your order", "shopping") == "receipt"
    assert records.classify("Hello there", "school") == "school" and records.classify("Hello there") == "letter"
    assert records.suggested("letter", "post", False) and records.suggested("bill", "email", False)
    assert not records.suggested("school", "email", False) and records.suggested("school", "email", False, "Your child's report")
    assert records.suggested("letter", "email", True)  # it asks for something by a date
    with pytest.raises(ValueError, match="review date"):
        records.checked({"title": "x", "type": "bill", "review_on": None})
    ok = records.checked({"title": " Bill ", "type": "bill", "keep": True, "review_on": "2027-01-01", "source": "post"})
    assert (ok["title"], ok["review_on"], ok["keep"], ok["source"]) == ("Bill", None, True, "post")


def test_a_letter_s_file_suggestion() -> None:
    m = {"id": 1, "mailbox": "scan", "body_text": "", "orig_subject": "Post scanned Wed 16 Dec 10:42", "category": "unsorted",
         "parts": [{"pages": 1, "texts": ["Anytown Council\nCouncil tax bill 2027/28\nAmount due £1,840.00"]}, {"pages": 1, "texts": []}],
         "collected_at": datetime(2026, 12, 16, 10, 42, tzinfo=UTC), "orig_name": "", "orig_from": ""}  # fmt: skip
    f = records.proposal_for(m, {"actions": [], "decisions": []}, date(2026, 12, 16), False)
    assert f and (f["type"], f["source"], f["suggested"], f["pages"], f["date"]) == ("bill", "post", True, 2, "2026-12-16")
    doc = {"kind": "bill", "sender": "Anytown Council", "title": "Council tax bill 2027/28", "date": "2026-12-10", "reference": "CT-1"}
    f = records.proposal_for(m, {"document": doc, "actions": [], "decisions": []}, date(2026, 12, 16), False)
    assert (f["title"], f["correspondent"], f["review_on"], f["reference"]) == ("Council tax bill 2027/28", "Anytown Council", "2028-12-10", "CT-1")
    newsletter = {**m, "mailbox": "INBOX", "parts": [], "category": "school", "body_text": "News this week"}
    assert records.proposal_for(newsletter, {"actions": [], "decisions": []}, date(2026, 12, 16), False) is None
    assert records.proposal_for(newsletter, {"actions": [], "decisions": []}, date(2026, 12, 16), False, force=True)["suggested"] is False


# --- the scan listener, against a pretend printer -------------------------------------------------------------------------


def _jpeg(words: str = "", size: tuple[int, int] = (1240, 1754), noise: bool = True) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    font = ImageFont.load_default(size=44)
    for i, line in enumerate(words.splitlines()):
        d.text((90, 120 + i * 70), line, fill="black", font=font)
    if noise:  # a scan's speckle at the edges (it also makes the file a scan's size)
        rnd = os.urandom(200_000)
        for i in range(0, len(rnd) - 2, 3):
            x, y = rnd[i] * 4 % size[0], size[1] - 1 - rnd[i + 1] % 60
            d.point((x, y), fill=(rnd[i + 2], rnd[i + 2], rnd[i + 2]))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85, dpi=(150, 150))
    return out.getvalue()


def _mtom(img: bytes) -> tuple[str, bytes]:
    ctype = 'multipart/related; type="application/xop+xml"; boundary="b0"; start="<root>"; start-info="application/soap+xml"'
    soap = (f'<soap:Envelope xmlns:soap="{scanner.NS["soap"]}" xmlns:wscn="{scanner.SCAN}"><soap:Body><wscn:RetrieveImageResponse>'
            '<wscn:ScanData><xop:Include xmlns:xop="http://www.w3.org/2004/08/xop/include" href="cid:img"/></wscn:ScanData>'
            "</wscn:RetrieveImageResponse></soap:Body></soap:Envelope>").encode()  # fmt: skip
    body = (b"--b0\r\nContent-Type: application/xop+xml; charset=utf-8\r\nContent-ID: <root>\r\n\r\n" + soap
            + b"\r\n--b0\r\nContent-Type: application/binary\r\nContent-ID: <img>\r\nContent-Transfer-Encoding: binary\r\n\r\n"
            + img + b"\r\n--b0--\r\n")  # fmt: skip
    return ctype, body


class Printer:
    """Answers WS-Scan as an Epson does."""

    def __init__(self, pages: list[bytes]) -> None:
        self.pages, self.seen, self.subscribed = list(pages), [], 0

    def __call__(self, req: httpx.Request) -> httpx.Response:
        body = req.content.decode()
        action = re.search(r"<wsa:Action>([^<]+)</wsa:Action>", body).group(1).rsplit("/", 1)[-1]
        self.seen.append((action, body))
        ns = f'xmlns:soap="{scanner.NS["soap"]}" xmlns:wse="{scanner.NS["wse"]}" xmlns:wscn="{scanner.SCAN}"'
        if action == "Subscribe":
            self.subscribed += 1
            ctxs = re.findall(r"<wscn:ClientContext>([^<]+)<", body)
            dests = "".join(f"<wscn:DestinationResponse><wscn:ClientContext>{c}</wscn:ClientContext><wscn:DestinationToken>tok-{c}</wscn:DestinationToken></wscn:DestinationResponse>" for c in ctxs)
            return httpx.Response(200, content=f"<soap:Envelope {ns}><soap:Body><wse:SubscribeResponse><wse:SubscriptionManager>"
                                  f"<wse:Identifier>uuid:sub-{self.subscribed}</wse:Identifier></wse:SubscriptionManager><wse:Expires>PT15M</wse:Expires>"
                                  f"<wscn:DestinationResponses>{dests}</wscn:DestinationResponses></wse:SubscribeResponse></soap:Body></soap:Envelope>".encode())  # fmt: skip
        if action == "Renew":
            return httpx.Response(200, content=f"<soap:Envelope {ns}><soap:Body><wse:RenewResponse/></soap:Body></soap:Envelope>".encode())
        if action == "CreateScanJob":
            assert "<wscn:DestinationToken>tok-glass</wscn:DestinationToken>" in body and "<wscn:Width>300</wscn:Width>" in body
            return httpx.Response(200, content=f"<soap:Envelope {ns}><soap:Body><wscn:CreateScanJobResponse><wscn:JobId>7</wscn:JobId>"
                                  "<wscn:JobToken>jt7</wscn:JobToken></wscn:CreateScanJobResponse></soap:Body></soap:Envelope>".encode())  # fmt: skip
        if action == "RetrieveImage" and self.pages:
            ctype, data = _mtom(self.pages.pop(0))
            return httpx.Response(200, content=data, headers={"content-type": ctype})
        return httpx.Response(500, content=f"<soap:Envelope {ns}><soap:Body><soap:Fault><soap:Reason><soap:Text>ClientErrorNoImagesAvailable"
                              "</soap:Text></soap:Reason></soap:Fault></soap:Body></soap:Envelope>".encode())  # fmt: skip


def test_the_listener_is_on_the_panel_and_saves_what_is_scanned(tmp_path: Path) -> None:
    page = _jpeg("A page", noise=False)
    printer = Printer([page])
    lis = scanner.Listener("192.168.1.30", "http://192.168.1.5:6390/wsd-scan", tmp_path, "World Assistant",
                           client=httpx.Client(transport=httpx.MockTransport(printer)))  # fmt: skip
    lis.subscribe()
    sub = printer.seen[0][1]
    assert "<wscn:ClientDisplayName>World Assistant</wscn:ClientDisplayName>" in sub and "http://192.168.1.5:6390/wsd-scan" in sub
    assert "<wscn:ClientContext>feeder" not in sub  # a flatbed: the glass only
    assert lis.tokens == {"glass": "tok-glass"} and json.loads((tmp_path / "status.json").read_text())["subscribed"] is True
    assert lis.renew() and printer.seen[-1][0] == "Renew" and "uuid:sub-1" in printer.seen[-1][1]
    event = (f'<soap:Envelope xmlns:soap="{scanner.NS["soap"]}" xmlns:wscn="{scanner.SCAN}"><soap:Body><wscn:ScanAvailableEvent>'
             "<wscn:ClientContext>glass</wscn:ClientContext><wscn:ScanIdentifier>scan-1</wscn:ScanIdentifier>"
             "</wscn:ScanAvailableEvent></soap:Body></soap:Envelope>").encode()  # fmt: skip
    saved = lis.scan("glass", "scan-1")
    assert len(saved) == 1 and saved[0].read_bytes() == page and saved[0].parent.name == "incoming"
    assert [a for a, _ in printer.seen[-2:]] == ["CreateScanJob", "RetrieveImage"]
    assert lis.scan("somewhere-else", "scan-2") == []  # not a destination it registered
    assert scanner.find(event, ".//wscn:ScanIdentifier") == "scan-1"
    assert lis.allowed("192.168.1.30") and not lis.allowed("192.168.1.99")
    lis.refused("192.168.1.99")
    assert "192.168.1.99" in json.loads((tmp_path / "status.json").read_text())["error"]
    with pytest.raises(ValueError):
        scanner.parse(b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>')


def test_an_event_from_the_printer_starts_a_scan_and_others_are_refused(tmp_path: Path) -> None:
    import http.client
    import threading
    from http.server import ThreadingHTTPServer

    printer = Printer([_jpeg("x", noise=False)])
    lis = scanner.Listener("127.0.0.1", "http://127.0.0.1/wsd-scan", tmp_path, client=httpx.Client(transport=httpx.MockTransport(printer)))
    lis.subscribe()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), scanner.handler_for(lis))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        event = (f'<soap:Envelope xmlns:soap="{scanner.NS["soap"]}" xmlns:wscn="{scanner.SCAN}"><soap:Body><wscn:ScanAvailableEvent>'
                 "<wscn:ClientContext>glass</wscn:ClientContext><wscn:ScanIdentifier>s9</wscn:ScanIdentifier></wscn:ScanAvailableEvent>"
                 "</soap:Body></soap:Envelope>")  # fmt: skip
        c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
        c.request("POST", "/wsd-scan", body=event, headers={"Content-Type": "application/soap+xml"})
        assert c.getresponse().status == 202
        for _ in range(50):
            if list((tmp_path / "incoming").glob("*.jpg")) if (tmp_path / "incoming").exists() else []:
                break
            time.sleep(0.05)
        assert len(list((tmp_path / "incoming").glob("*.jpg"))) == 1
        lis.printer_ips = {"192.168.1.30"}  # now the event comes from somewhere that is not the printer
        c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
        c.request("POST", "/wsd-scan", body=event, headers={"Content-Type": "application/soap+xml"})
        assert c.getresponse().status == 403
    finally:
        srv.shutdown()


# --- pages into letters -----------------------------------------------------------------------------------------------------


def test_pages_scanned_close_together_are_one_letter(tmp_path: Path) -> None:
    inc = tmp_path / "incoming"
    inc.mkdir()
    t0 = time.time() - 3600
    for i, at in enumerate([0, 40, 100, 600, 640]):  # three pages, a pause of eight minutes, two more
        p = inc / f"2026-{i}.jpg"
        p.write_bytes(b"x")
        os.utime(p, (t0 + at, t0 + at))
    groups = scans.batches(sorted(inc.iterdir()), timedelta(minutes=3))
    assert [[p.name for p in g] for g in groups] == [["2026-0.jpg", "2026-1.jpg", "2026-2.jpg"], ["2026-3.jpg", "2026-4.jpg"]]


def test_pages_turn_and_become_one_pdf() -> None:
    a, b = _jpeg("one", (400, 600), noise=False), _jpeg("two", (400, 600), noise=False)
    from PIL import Image

    with Image.open(io.BytesIO(scans.turned(a, 90))) as im:
        assert im.size == (600, 400)
    pdf = scans.pdf_of([a, b])
    assert pdf.startswith(b"%PDF-") and pdf.count(b"/Type /Page\n") + pdf.count(b"/Type/Page\n") + pdf.count(b"/Type /Page ") >= 2 or b"/Count 2" in pdf
    m = scans.message_of([a, b], datetime(2026, 12, 16, 10, 42, tzinfo=UTC))
    assert scans.pages_of(bytes(m)) == [a, b] and str(m["Subject"]) == "Post scanned Wed 16 Dec 10:42"


def test_a_page_is_cropped_after_turning_and_keeps_its_resolution() -> None:
    from PIL import Image

    src = io.BytesIO()
    Image.new("RGB", (1200, 1800), "white").save(src, "JPEG", dpi=(600, 600))
    with Image.open(io.BytesIO(scans.turned(src.getvalue(), 90, [0.5, 0.0, 1.0, 0.5]))) as im:
        assert im.size == (900, 600) and round(im.info["dpi"][0]) == 600  # turned to 1800 x 1200, then the top right quarter
    with Image.open(io.BytesIO(scans.turned(src.getvalue(), 0, [0.1, 0.1, 0.9, 0.6]))) as im:
        assert im.size == (960, 900)


def test_a_crop_must_be_on_the_page() -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.auth import require_token
    from app.modules.scans import api as scans_api

    app = FastAPI()
    app.include_router(scans_api.router)
    app.dependency_overrides[require_token] = lambda: None
    c = TestClient(app)
    for bad in ([0.5, 0, 0.4, 1], [0, 0, 1.2, 1], [0, 0, 0.01, 1], [0, 0, 1]):
        r = c.post("/v1/scans/1/pages", json={"order": [0], "crop": {"0": bad}})
        assert r.status_code == 422, bad


# --- the archive, against a pretend Paperless-ngx ----------------------------------------------------------------------------


class Archive:
    """Answers the parts of Paperless-ngx's API (version 10) World Assistant uses."""

    def __init__(self) -> None:
        self.objects: dict[str, dict[int, dict[str, Any]]] = {"correspondents": {}, "document_types": {}, "tags": {}, "custom_fields": {}}
        self.docs: dict[int, dict[str, Any]] = {}
        self.tasks: dict[str, dict[str, Any]] = {}
        self.sums: dict[bytes, int] = {}
        self.trash_emptied: list[int] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        assert req.headers["accept"] == "application/json; version=10"
        path = req.url.path
        if path == "/api/token/":
            return httpx.Response(200, json={"token": "tok"}) if b"password=pw" in req.content else httpx.Response(400, json={})
        assert req.headers.get("authorization") == "Token tok"
        kind = path.strip("/").split("/")[1]
        if kind in self.objects and req.method == "GET":
            name = req.url.params.get("name__iexact", "").lower()
            hits = [{"id": i, **o} for i, o in self.objects[kind].items() if o["name"].lower() == name]
            return httpx.Response(200, json={"count": len(hits), "results": hits})
        if kind in self.objects and req.method == "POST":
            o = json.loads(req.content)
            i = len(self.objects[kind]) + 1
            self.objects[kind][i] = o
            return httpx.Response(201, json={"id": i, **o})
        if path == "/api/documents/post_document/":
            data = req.content
            start = data.index(b"\r\n\r\n", data.index(b'name="document"')) + 4
            payload = data[start:data.index(b"\r\n--", start)]
            task = f"task-{len(self.tasks) + 1}"
            if payload in self.sums:
                self.tasks[task] = {"task_id": task, "status": "FAILURE", "result": f"Not consuming x: It is a duplicate of y (#{self.sums[payload]})."}
            else:
                doc = len(self.docs) + 1
                self.docs[doc] = {"id": doc, "custom_fields": [], "form": data}
                self.sums[payload] = doc
                self.tasks[task] = {"task_id": task, "status": "SUCCESS", "related_document": doc}
            return httpx.Response(200, json=task)
        if path == "/api/tasks/":
            return httpx.Response(200, json={"count": 1, "results": [self.tasks[req.url.params["task_id"]]]})
        m = re.fullmatch(r"/api/documents/(\d+)/", path)
        if m:
            doc = int(m.group(1))
            if req.method == "GET":
                return httpx.Response(200, json={k: v for k, v in self.docs[doc].items() if k != "form"})
            if req.method == "PATCH":
                self.docs[doc]["custom_fields"] = json.loads(req.content)["custom_fields"]
                return httpx.Response(200, json={"id": doc})
            if req.method == "DELETE":
                self.docs.pop(doc, None)
                return httpx.Response(204)
        if path == "/api/trash/":
            self.trash_emptied += json.loads(req.content)["documents"]
            return httpx.Response(200, json={"result": "OK"})
        return httpx.Response(404, json={})


def _settings(tmp: Path | None = None) -> SimpleNamespace:
    return SimpleNamespace(paperless_url="http://paperless:8000", paperless_public_url="https://paperless.tail1234.ts.net", paperless_user="admin",
                           scans_dir=str(tmp) if tmp else "", local_tz="Europe/London", ollama_url="", ollama_model="")  # fmt: skip


def _archive(monkeypatch: pytest.MonkeyPatch, tmp: Path | None = None) -> Archive:
    arch = Archive()
    transport = httpx.MockTransport(arch)

    class Fake(paperless.Client):
        def __init__(self, *a: Any, **k: Any) -> None:
            super().__init__(*a, password="pw", transport=transport, **k)

    s = _settings(tmp)
    monkeypatch.setattr(paperless, "Client", Fake)
    monkeypatch.setattr(paperless, "get_settings", lambda: s)
    monkeypatch.setattr(scans, "get_settings", lambda: s)
    return arch


def test_the_archive_client(monkeypatch: pytest.MonkeyPatch) -> None:
    arch = _archive(monkeypatch)

    async def go() -> None:
        async with paperless.Client() as c:
            assert await c.id_of("tags", "Post") == 1 and await c.id_of("tags", "post") == 1 and len(arch.objects["tags"]) == 1
            t = await c.upload("Bill.pdf", "application/pdf", b"%PDF-1 one", "Council tax bill", "2026-12-10", "Anytown Council", "Bill", ["Post", "Person A"])
            assert await c.wait(t, poll=0) == (1, False)
            form = arch.docs[1]["form"].decode("latin-1")
            assert 'name="title"\r\n\r\nCouncil tax bill' in form and 'name="created"\r\n\r\n2026-12-10' in form and form.count('name="tags"') == 2
            assert arch.objects["correspondents"][1] == {"name": "Anytown Council", "matching_algorithm": 0}
            again = await c.upload("Bill.pdf", "application/pdf", b"%PDF-1 one", "Council tax bill", None, None, None, [])
            assert await c.wait(again, poll=0) == (1, True)  # the same file: it is there already
            await c.set_fields(1, {"Review on": "2028-12-10", "Legal hold": False})
            assert arch.objects["custom_fields"][1] == {"name": "Review on", "data_type": "date"}
            assert arch.docs[1]["custom_fields"] == [{"field": 1, "value": "2028-12-10"}, {"field": 2, "value": False}]
            await c.destroy(1)
            assert 1 not in arch.docs and arch.trash_emptied == [1]
        assert paperless.link(5) == "https://paperless.tail1234.ts.net/documents/5/details"

    asyncio.run(go())


# --- the whole path, with a database ------------------------------------------------------------------------------------------


@pytest.mark.skipif(not __import__("shutil").which("tesseract"), reason="needs Tesseract")
def test_post_scanned_is_read_filed_and_reviewed(db: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:  # noqa: F811
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import people
    from app.auth import require_token
    from app.modules.archive import api as records_api
    from app.modules.inbox import api as A
    from app.modules.inbox import pipeline as P
    from app.modules.scans import api as scans_api

    arch = _archive(monkeypatch, tmp_path)

    async def tell(*a: Any, **k: Any) -> None:
        return None

    async def current(request: Any) -> Any:
        return people.Person(PA, "Person A", "admin")

    monkeypatch.setattr(P, "_tell", tell)
    monkeypatch.setattr(people, "current_person", current)
    inc = tmp_path / "incoming"
    inc.mkdir()
    page1 = _jpeg("Anytown Council\nCouncil Tax Bill 2027/28\nAmount due: 1,840.00\nPayment due by 1 April 2027")
    page2 = _jpeg("Page two\nHow to pay\nDirect debit")
    old = time.time() - 600
    for i, data in enumerate([page1, page2]):
        (inc / f"20261216-104200-{i}.jpg").write_bytes(data)
        os.utime(inc / f"20261216-104200-{i}.jpg", (old + i * 30, old + i * 30))
    (inc / "20261216-110000-0.jpg").write_bytes(_jpeg("A second letter\nYour annual statement"))  # just now: more pages may come

    async def go() -> None:
        engine = create_async_engine(db)
        app = FastAPI()
        app.state.engine = engine
        app.include_router(A.router)
        app.include_router(scans_api.router)
        app.include_router(records_api.router)
        app.dependency_overrides[require_token] = lambda: None
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
            await P.save_settings(engine, {**P.DEFAULTS})
            got = await scans.take(engine)
            assert got["letters"] == 1 and [p.name for p in inc.iterdir()] == ["20261216-110000-0.jpg"]
            assert scans.status()["waiting_pages"] == 1
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
                assert not [m for m in (await c.get("/v1/inbox")).json()["messages"] if m["scanned"]]  # post is on the Scans tab
                o = (await c.get("/v1/scans")).json()
                letter = next(m for m in o["messages"] if m["scanned"])
                assert letter["n_parts"] == 2 and o["archive"]["configured"] and o["scanner"]["installed"]
                files = [p for p in letter["proposals"] if p["kind"] == "file"]
                assert len(files) == 1
                f = files[0]
                assert (f["data"]["type"], f["data"]["source"], f["data"]["pages"]) == ("bill", "post", 2)
                assert any(p["kind"] == "action" for p in letter["proposals"])  # pay by 1 April
                # pages: turned and put in another order (nothing accepted yet), then split and joined back
                r = await c.post(f"/v1/scans/{letter['id']}/pages", json={"order": [1, 0], "turn": {"1": 90}})
                assert r.status_code == 200, r.text
                mid = r.json()["id"]
                r = await c.post(f"/v1/scans/{mid}/split", json={"at": 1})
                a, b = r.json()["ids"]
                r = await c.post(f"/v1/scans/{b}/join", json={"other": a})
                mid = r.json()["id"]
                assert r.json()["pages"] == 2
                o = (await c.get("/v1/scans")).json()
                letter = next(m for m in o["messages"] if m["id"] == mid)
                f = next(p for p in letter["proposals"] if p["kind"] == "file")
                # filed with changes: a title, kept for good, for Person A
                r = await c.post(f"/v1/inbox/proposals/{f['id']}/accept", json={"data": {"title": "Council tax 2027/28", "type": "bill",
                                  "correspondent": "Anytown Council", "date": "2026-12-10", "review_on": "2028-12-10", "keep": False}, "people": [PA]})  # fmt: skip
                assert r.status_code == 200 and r.json()["record"], r.text
                r = await c.post(f"/v1/scans/{mid}/pages", json={"order": [0]})
                assert r.status_code == 409  # accepted: its pages stay as they are
                assert (await records.file_waiting(engine)) == {"filed": 1, "not_yet": 0}
                rec = (await c.get("/v1/records")).json()["recent"][0]
                assert (rec["state"], rec["title"], rec["review_on"], rec["type_label"]) == ("filed", "Council tax 2027/28", "2028-12-10", "Bill")
                assert rec["links"] == ["https://paperless.tail1234.ts.net/documents/1/details"]
                doc = arch.docs[1]
                assert doc["form"].startswith(b"--") and b"%PDF-" in doc["form"] and b"Person A" not in doc["form"]
                fields = {arch.objects["custom_fields"][x["field"]]["name"]: x["value"] for x in doc["custom_fields"]}
                assert fields == {"Review on": "2028-12-10", "Legal hold": False, "Reference": None, "World Assistant record": rec["id"]}
                assert [o["name"] for o in arch.objects["tags"].values()] == ["Post", "Person A"]
                o = (await c.get("/v1/scans")).json()
                assert next(m for m in o["messages"] if m["id"] == mid)["record"]["state"] == "filed"
                # its review: not due yet; a year on, it is
                async with engine.begin() as conn:
                    await conn.execute(text("UPDATE record SET review_on = '2026-12-01'"))
                due = (await c.get("/v1/records")).json()["due"]
                assert [d["id"] for d in due] == [rec["id"]]
                r = await c.post(f"/v1/records/{rec['id']}/review", json={"action": "extend"})
                assert r.json()["review_on"] == records._plus_years(records._today(), 1).isoformat()
                assert arch.docs[1]["custom_fields"][0]["value"] == r.json()["review_on"]
                await c.post(f"/v1/records/{rec['id']}/review", json={"action": "hold"})
                assert (await c.post(f"/v1/records/{rec['id']}/review", json={"action": "destroy"})).status_code == 409
                await c.post(f"/v1/records/{rec['id']}/review", json={"action": "release"})
                r = await c.post(f"/v1/records/{rec['id']}/review", json={"action": "destroy"})
                assert r.json() == {"id": rec["id"], "destroyed": True, "archive": [1]} and 1 not in arch.docs
                async with engine.connect() as conn:
                    st, by, raw = (await conn.execute(text("SELECT r.state, r.destroyed_by::text, m.raw FROM record r JOIN inbox_message m ON m.id = r.message_id"))).one()
                assert (st, by, raw) == ("destroyed", PA, None)
                assert (await c.put("/v1/records/settings", json={"self_employed": True})).json() == {"self_employed": True}
                assert (await c.get("/v1/records")).json()["self_employed"] is True
                # the second letter: finished by hand; an unfiled scan is kept past the inbox's usual time
                assert (await c.post("/v1/scans/finish")).json()["letters"] == 1
                async with engine.begin() as conn:
                    await conn.execute(text("UPDATE inbox_message SET collected_at = now() - interval '60 days'"))
                await P.daily(engine)
                async with engine.connect() as conn:
                    kept = (await conn.execute(text("SELECT count(*) FROM inbox_message WHERE mailbox = 'scan' AND raw IS NOT NULL"))).scalar()
                assert kept == 1
        finally:
            await engine.dispose()

    asyncio.run(go())


def test_an_email_can_be_filed_on_request_with_its_attachments(db: str, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.inbox import pipeline as P

    arch = _archive(monkeypatch)

    async def tell(*a: Any, **k: Any) -> None:
        return None

    monkeypatch.setattr(P, "_tell", tell)

    async def go() -> None:
        engine = create_async_engine(db)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
            await P.save_settings(engine, {**P.DEFAULTS})
            got = await P.paste(engine, PA, "From: Cubs <leader@scouts.example>\nSubject: Camp kit\n\nCamp kit list attached. Bring a torch.",
                                files=[("kit.pdf", "application/pdf", b"%PDF-1.4 not really"), ("logo.png", "image/png", b"\x89PNG small")])
            mid = got["id"]
            async with engine.connect() as conn:
                kinds = [k for (k,) in await conn.execute(text("SELECT kind FROM inbox_proposal WHERE message_id = :m"), {"m": mid})]
            assert "file" not in kinds  # a club's note: not filed by itself
            pid = (await P.file_suggestion(engine, mid))["id"]
            with pytest.raises(ValueError, match="already"):
                await P.file_suggestion(engine, mid)
            r = await P.accept(engine, pid, PA, data={"title": "Camp kit list", "type": "letter", "review_on": "2027-12-16"})
            assert r["record"]
            assert (await records.file_waiting(engine))["filed"] == 1
            names = [re.search(rb'filename="([^"]+)"', d["form"]).group(1) for d in arch.docs.values()]
            assert names == [b"Camp kit list.eml", b"kit.pdf"]  # the email itself and its letter; not the logo
            async with engine.connect() as conn:
                ids = (await conn.execute(text("SELECT archive_ids FROM record"))).scalar()
            assert ids == [1, 2]
        finally:
            await engine.dispose()

    asyncio.run(go())


def test_the_printer_is_changed_on_the_scans_page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.scans import api as scans_api

    # only an address on your own network
    assert scans_api.local_address(" 192.168.1.40 ") == "192.168.1.40" and scans_api.local_address("Epson-ET8500.lan") == "epson-et8500.lan"
    assert scans_api.local_address("epson") == "epson"
    for bad in ("8.8.8.8", "127.0.0.1", "169.254.1.1", "printer.example.com", "fe80::1", "a b", "http://192.168.1.40"):
        with pytest.raises(ValueError):
            scans_api.local_address(bad)
    # the page writes it; the status says which was chosen
    monkeypatch.setattr(scans, "folder", lambda: tmp_path)
    scans.choose_printer("192.168.1.40")
    assert scans.status()["chosen"] == "192.168.1.40" and scanner.chosen_printer(tmp_path, "192.168.1.30") == "192.168.1.40"
    assert scanner.chosen_printer(tmp_path / "none", "192.168.1.30") == "192.168.1.30"  # until then, setup's
    # the listener, on the old printer, moves to the new one: off the old panel, onto the new
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.host + " " + request.content.decode().split("Action>")[1].split("<")[0].rsplit("/", 1)[-1])
        return httpx.Response(200, content=b"<x/>")

    lis = scanner.Listener("192.168.1.30", "http://192.168.1.5:6390/wsd-scan", tmp_path, client=httpx.Client(transport=httpx.MockTransport(handler)))
    lis.sub_id = "old-sub"
    monkeypatch.setattr(scanner, "LOOK_S", 0.01)
    import threading

    assert lis._wait(threading.Event(), 1) is True
    assert lis.printer == "192.168.1.40" and lis.url == "http://192.168.1.40:80/WDP/SCAN" and lis.sub_id is None
    assert seen == ["192.168.1.30 Unsubscribe"]
    st = json.loads((tmp_path / "status.json").read_text())
    assert st["printer"] == "192.168.1.40" and not st["subscribed"]
    assert lis._wait(threading.Event(), 0.05) is False  # no change: waits it out


CAPS = ('<soap:Envelope xmlns:soap="http://www.w3.org/2003/05/soap-envelope" xmlns:wscn="http://schemas.microsoft.com/windows/2006/08/wdp/scan">'
        "<soap:Body><wscn:GetScannerElementsResponse><wscn:ScannerElements><wscn:ElementData><wscn:ScannerConfiguration>"
        "<wscn:Platen><wscn:PlatenResolutions><wscn:Widths><wscn:Width>100</wscn:Width><wscn:Width>300</wscn:Width>"
        "<wscn:Width>600</wscn:Width><wscn:Width>1200</wscn:Width></wscn:Widths><wscn:Heights><wscn:Height>100</wscn:Height>"
        "<wscn:Height>300</wscn:Height><wscn:Height>600</wscn:Height><wscn:Height>1200</wscn:Height></wscn:Heights>"
        "</wscn:PlatenResolutions></wscn:Platen></wscn:ScannerConfiguration></wscn:ElementData></wscn:ScannerElements>"
        "</wscn:GetScannerElementsResponse></soap:Body></soap:Envelope>")  # fmt: skip


def test_archive_is_a_name_on_the_panel_at_a_resolution_the_printer_offers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import threading

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.auth import require_token
    from app.modules.scans import api as scans_api

    # the panel's names: the high-resolution twin only when it is offered
    body = scanner.subscribe_body("http://192.168.1.5:6390/wsd-scan", "World Assistant", ["glass"], high=True)
    assert "<wscn:ClientContext>glass:archive</wscn:ClientContext>" in body and "World Assistant (archive)" in body
    assert ":high" not in scanner.subscribe_body("http://x", "World Assistant", ["glass"])
    t = scanner.ticket("glass", 1200, "World Assistant", high=True)
    assert "<wscn:Width>1200</wscn:Width>" in t and "<wscn:ContentType>Mixed</wscn:ContentType>" in t and "<wscn:CompressionQualityFactor>85" in t
    # the printer says what it offers; the page's choice is kept in the scans folder; the listener follows it
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        action = request.content.decode().split("Action>")[1].split("<")[0].rsplit("/", 1)[-1]
        asked.append(action)
        return httpx.Response(200, content=CAPS.encode() if action == "GetScannerElements" else b"<x/>")

    lis = scanner.Listener("192.168.1.30", "http://192.168.1.5:6390/wsd-scan", tmp_path, client=httpx.Client(transport=httpx.MockTransport(handler)))
    lis.capabilities()
    assert json.loads((tmp_path / "status.json").read_text())["resolutions"] == {"glass": [100, 300, 600, 1200]}
    monkeypatch.setattr(scans, "folder", lambda: tmp_path)
    app = FastAPI()
    app.include_router(scans_api.router)
    app.dependency_overrides[require_token] = lambda: None
    c = TestClient(app)
    assert c.put("/v1/scans/settings", json={"high_dpi": 2400}).status_code == 422  # beyond 1200
    r = c.put("/v1/scans/settings", json={"high_dpi": 900})
    assert r.status_code == 422 and "100, 300, 600, 1200" in r.json()["detail"]  # not one the printer offers
    assert c.put("/v1/scans/settings", json={"high_dpi": 200}).status_code == 422  # less than an ordinary scan
    r = c.put("/v1/scans/settings", json={"high_dpi": 1200}).json()["scanner"]
    assert r["high_dpi"] == 1200 and r["resolutions"] == {"glass": [100, 300, 600, 1200]}
    # offering it changes the panel: off the old subscription, so the next one carries both names
    lis.sub_id = "sub-1"
    monkeypatch.setattr(scanner, "LOOK_S", 0.01)
    assert lis._wait(threading.Event(), 1) is True and lis.high_dpi == 1200 and lis.sub_id is None and asked[-1] == "Unsubscribe"
    # a different high resolution needs no new subscription
    c.put("/v1/scans/settings", json={"high_dpi": 600})
    assert lis._wait(threading.Event(), 0.1) is False and lis.high_dpi == 600
    # "Check the printer's resolutions": the scanner is asked again, once, and the choices stay as they were
    n = asked.count("GetScannerElements")
    assert c.post("/v1/scans/look").json() == {"asked": True}
    lis._wait(threading.Event(), 0.1)
    lis._wait(threading.Event(), 0.1)
    assert asked.count("GetScannerElements") == n + 1 and lis.high_dpi == 600
    # a scan from the high-resolution name asks for that resolution; one from a name never offered is ignored
    lis.tokens = {"glass": "t1", "glass:archive": "t2"}
    sent: list[str] = []
    monkeypatch.setattr(lis, "post", lambda action, body, header="": (sent.append(body), ("", b"<x/>"))[1])
    lis.scan("glass:archive", "scan-1")
    assert "<wscn:Width>600</wscn:Width>" in sent[0] and "<wscn:DestinationToken>t2</wscn:DestinationToken>" in sent[0]
    lis.high_dpi = 0
    assert lis.scan("glass:archive", "scan-2") == [] and len(sent) == 1


def test_a_pdf_keeps_each_page_as_scanned() -> None:
    import io as _io
    import subprocess
    import tempfile

    from PIL import Image

    big, odd = _io.BytesIO(), _io.BytesIO()
    Image.new("RGB", (4960, 7016), (10, 120, 200)).save(big, "JPEG", dpi=(600, 600))
    Image.new("RGB", (60, 60)).save(odd, "PNG")
    pdf = scans.pdf_of([big.getvalue(), odd.getvalue()])
    assert big.getvalue() in pdf  # the scanner's JPEG as it came: not decoded or compressed again
    import shutil

    if shutil.which("pdfinfo") is None:  # poppler: in the image, not always where the tests run
        assert pdf.count(b"/Type /Page ") == 2 and b"/MediaBox [0 0 595.20 841.92]" in pdf
        return
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(pdf)
        f.flush()
        info = subprocess.run(["pdfinfo", f.name], capture_output=True, text=True, check=True).stdout
        assert "Pages:           2" in info and "595.2 x 841.92 pts (A4)" in info


def test_recipe_is_a_name_on_the_panel_whose_pages_are_kept_apart(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import threading

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.auth import require_token
    from app.modules.scans import api as scans_api

    body = scanner.subscribe_body("http://x", "World Assistant", ["glass"], high=True, recipe=True)
    assert "<wscn:ClientContext>glass:recipe</wscn:ClientContext>" in body and "World Assistant (recipe)" in body and "glass:archive" in body
    assert ":recipe" not in scanner.subscribe_body("http://x", "World Assistant", ["glass"])
    asked: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(request.content.decode().split("Action>")[1].split("<")[0].rsplit("/", 1)[-1])
        return httpx.Response(200, content=b"<x/>")

    lis = scanner.Listener("192.168.1.30", "http://192.168.1.5:6390/wsd-scan", tmp_path, client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert lis.recipe is False
    monkeypatch.setattr(scans, "folder", lambda: tmp_path)
    app = FastAPI()
    app.include_router(scans_api.router)
    app.dependency_overrides[require_token] = lambda: None
    c = TestClient(app)
    c.put("/v1/scans/settings", json={"high_dpi": 600})
    r = c.put("/v1/scans/settings", json={"recipe": True}).json()["scanner"]
    assert r["recipe"] is True and r["high_dpi"] == 600  # one leaves the other as it was
    lis.high_dpi = 600
    lis.sub_id = "sub-1"
    monkeypatch.setattr(scanner, "LOOK_S", 0.01)
    assert lis._wait(threading.Event(), 1) is True and lis.recipe and lis.sub_id is None and asked[-1] == "Unsubscribe"
    # a scan from the recipe name: at the ordinary resolution, its pages marked as a recipe's
    lis.tokens = {"glass": "t1", "glass:recipe": "t3"}
    sent: list[str] = []
    ctype, mtom = _mtom(_jpeg("Scones", (400, 600), noise=False))
    monkeypatch.setattr(lis, "post", lambda action, body, header="": (sent.append(body), (ctype, mtom) if "RetrieveImage" in action
                                                                                          else ("", b"<x><wscn:JobId xmlns:wscn='" + scanner.SCAN.encode() + b"'>1</wscn:JobId><wscn:JobToken xmlns:wscn='" + scanner.SCAN.encode() + b"'>j</wscn:JobToken></x>"))[1])  # fmt: skip
    saved = lis.scan("glass:recipe", "scan-1")
    assert "<wscn:DestinationToken>t3</wscn:DestinationToken>" in sent[0] and "<wscn:Width>300</wscn:Width>" in sent[0]
    assert saved and saved[0].name.endswith("-recipe.jpg")
    lis.recipe = False
    assert lis.scan("glass:recipe", "scan-2") == []
