"""Pages that are hard to read: Tesseract's word scores and a PDF's pictures measured per page, the doubtful lines kept
for highlighting, and those pages sent to a vision model (a pretend Ollama) before the message is read."""

from __future__ import annotations

import asyncio
import base64
import io
import json
from email.message import EmailMessage
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from app.modules.inbox import docs, llm
from tests.test_inbox import PA, _people, db  # noqa: F401 - db is a fixture

TSV = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


def _tsv(words: list[tuple[int, int, int, int, int, float, str]]) -> str:
    rows = [TSV, "1\t1\t0\t0\t0\t0\t0\t0\t1000\t2000\t-1\t"]
    for line, left, top, w, h, conf, word in words:
        rows.append("\t".join(["5", "1", "1", "1", str(line), "1", str(left), str(top), str(w), str(h), str(conf), word]))
    return "\n".join(rows)


def test_word_scores_make_a_page_s_quality() -> None:
    good = docs.tsv_quality(_tsv([(1, 100, 100, 80, 20, 96, "Council"), (1, 200, 100, 60, 20, 93, "tax")] * 8))
    assert (good["words"], good["mean"], good["low_share"], good["boxes"]) == (16, 94.5, 0.0, [])
    assert not docs.judge({"page": 1, **good})["poor"]
    bad = docs.tsv_quality(_tsv([(1, 100, 100, 80, 20, 95, "Summer")] * 10 + [(2, 100, 400, 300, 40, 31, "F@ir"), (2, 500, 420, 100, 40, 42, "Sat")] * 5))
    assert bad["low_share"] == 0.5 and bad["boxes"] == [[0.1, 0.2, 0.5, 0.03]]
    j = docs.judge({"page": 1, **bad})
    assert j["poor"] and "confidence" in j["why"] or "doubtful" in j["why"]
    assert docs.judge({"page": 1, "ocr": True, "words": 3, "mean": 99})["why"] == "next to no words found"
    # a flyer: its own text, but mostly pictures; a scan is all picture by nature and is judged by its words
    assert docs.judge({"page": 1, **good, "pictures": 0.8, "own_text": True})["why"] == "mostly pictures (80% of the page)"
    assert not docs.judge({"page": 1, **good, "pictures": 1.0, "own_text": False})["poor"]


def _png(lines: list[str], size: tuple[int, int] = (1240, 1754)) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    for i, line in enumerate(lines):
        d.text((90, 120 + i * 70), line, fill="black", font=ImageFont.load_default(size=44))
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()


@pytest.mark.skipif(not docs.available()["tesseract"], reason="needs Tesseract")
def test_a_clear_page_reads_well_and_a_pdf_page_can_be_drawn() -> None:
    d = docs.image("letter.png", _png(["Council Tax Bill 2027/28", "Amount due 1,840.00", "Pay by 1 April 2027", "Anytown Council"]))
    assert "Council Tax Bill" in d.pages[0] and d.quality[0]["words"] >= 10 and not d.quality[0]["poor"]
    from PIL import Image

    pdf = io.BytesIO()
    Image.open(io.BytesIO(_png(["A scanned letter", "Dear Person A, your appointment is on 3 March 2027"]))).convert("RGB").save(pdf, "PDF", resolution=150)
    p = docs.pdf("scan.pdf", pdf.getvalue())
    assert p.ocr_pages == [1] and p.quality[0]["pictures"] > 0.9 and not p.quality[0]["poor"]  # a scan: judged by its words
    png = docs.render_page(pdf.getvalue(), 1, 50)
    assert png and png.startswith(b"\x89PNG")


def test_the_vision_model_is_asked_for_the_page_s_words() -> None:
    seen: list[dict[str, Any]] = []

    def ollama(req: httpx.Request) -> httpx.Response:
        seen.append(json.loads(req.content))
        return httpx.Response(200, json={"message": {"content": "Summer Fair\nSaturday 20 June 2027, 12:00 to 16:00"}})

    async def go() -> str:
        async with httpx.AsyncClient(transport=httpx.MockTransport(ollama)) as c:
            return await llm.transcribe({"kind": "ollama", "url": "http://ollama:11434", "model": "granite3.2-vision:2b"}, "", b"PNG", client=c)

    assert asyncio.run(go()).startswith("Summer Fair")
    m = seen[0]["messages"][0]
    assert seen[0]["model"] == "granite3.2-vision:2b" and m["images"] == [base64.b64encode(b"PNG").decode()] and "exactly" in m["content"]
    with pytest.raises(llm.LLMError, match="I accept"):
        asyncio.run(llm.transcribe({"kind": "anthropic"}, "k", b"PNG"))
    assert llm.vision_cfg({"vision": {"kind": "off"}})["kind"] == "none"


def test_hard_pages_go_to_the_vision_model_before_the_message_is_read(db: str, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.auth import require_token
    from app.modules.inbox import api as A
    from app.modules.inbox import pipeline as P

    async def tell(*a: Any, **k: Any) -> None:
        return None

    monkeypatch.setattr(P, "_tell", tell)
    from PIL import Image

    noise = io.BytesIO()
    Image.frombytes("RGB", (300, 300), __import__("os").urandom(300 * 300 * 3)).save(noise, "PNG")  # a picture-heavy flyer
    flyer = noise.getvalue()

    def hard_image(name: str, data: bytes) -> docs.Doc:  # Tesseract made little of a picture-heavy flyer
        return docs.Doc(name, "image", pages=["s u m m e r"], ocr_pages=[1],
                        quality=[docs.judge({"page": 1, "ocr": True, "words": 30, "mean": 41.0, "low_share": 0.7, "boxes": [[0.1, 0.1, 0.8, 0.1]]})])

    monkeypatch.setattr(docs, "image", hard_image)
    asked: list[dict[str, Any]] = []

    def ollama(req: httpx.Request) -> httpx.Response:
        asked.append(json.loads(req.content))
        return httpx.Response(200, json={"message": {"content": "Summer Fair\nSaturday 20 June 2027, 12:00 to 16:00 on the school field"}})

    async def go() -> None:
        engine = create_async_engine(db)
        app = FastAPI()
        app.state.engine = engine
        app.include_router(A.router)
        app.dependency_overrides[require_token] = lambda: None
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
            st = {**P.DEFAULTS, "ai": {**P.DEFAULTS["ai"], "vision": {**P.DEFAULTS["ai"]["vision"], "kind": "ollama", "url": "http://ollama:11434", "model": "granite3.2-vision:2b"}}}
            await P.save_settings(engine, st)
            m = EmailMessage()
            m["From"], m["Subject"] = "PTA <pta@school.example>", "Flyer"
            m.set_content("See the flyer.")
            m.add_attachment(flyer, maintype="image", subtype="png", filename="flyer.png")
            got = await P.paste(engine, PA, "", raw=bytes(m))
            assert got["status"] == "looking"
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
                o = (await c.get("/v1/inbox")).json()
                msg = next(x for x in o["messages"] if x["id"] == got["id"])
                assert msg["status"] == "looking" and msg["hard"][0]["why"].startswith("words read with 41%") and msg["hard"][0]["boxes"]
                r = await c.get(f"/v1/inbox/messages/{got['id']}/attachments/0/pages/1")
                assert r.status_code == 200 and r.content.startswith(b"\x89PNG")
                async with httpx.AsyncClient(transport=httpx.MockTransport(ollama)) as client:
                    assert await P.look(engine, got["id"], client=client) == {"looked": 1, "failed": 0}
                assert asked[0]["messages"][0]["images"]
                o = (await c.get("/v1/inbox")).json()
                msg = next(x for x in o["messages"] if x["id"] == got["id"])
                assert msg["status"] == "read" and msg["hard"][0]["vision"] == "granite3.2-vision:2b"
                assert any(p["kind"] == "event" and p["data"]["date"] == "2027-06-20" for p in msg["proposals"])
                full = (await c.get(f"/v1/inbox/messages/{got['id']}")).json()
                assert "Summer Fair" in full["parts"][0]["text"] and full["parts"][0]["quality"][0]["ocr_text"] == "s u m m e r"
                # again, by hand: its waiting suggestions go, and it waits for the vision model
                assert (await c.post(f"/v1/inbox/messages/{got['id']}/look")).json()["status"] == "looking"
                async with engine.connect() as conn:
                    assert (await conn.execute(text("SELECT count(*) FROM inbox_proposal WHERE message_id = :i AND state = 'proposed'"), {"i": got["id"]})).scalar() == 0
                # with the vision model off, the hard page is only marked
                await P.save_settings(engine, {**st, "ai": {**st["ai"], "vision": {"kind": "off"}}})
                assert (await c.post(f"/v1/inbox/messages/{got['id']}/look")).status_code == 409
        finally:
            await engine.dispose()

    asyncio.run(go())
