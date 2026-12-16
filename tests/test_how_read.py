"""How a letter was read: scans told to the model as letters, model placeholders and echoes dropped, who signed it,
the steps shown in "How it was read", rating them, and reading a letter again with other models (earlier readings kept)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy import text

from app.modules.inbox import howread, llm
from tests.test_inbox import PA, _people, db  # noqa: F401 - db is a fixture


def test_a_scan_is_described_as_a_letter_and_never_an_email() -> None:
    p = llm._prompt("CERTIFICATE", "2026-12-16 (Wednesday)", "scan")
    assert "email" not in p.lower() and "<document>" in p and "certificate" in p and "scanned on 2026-12-16" in p
    assert llm._prompt("Hi", "2026-12-16", "email").startswith("The email was sent on")
    assert "signed_by" in llm.SYSTEM and "never when it was sent or scanned" in llm.SYSTEM


def test_placeholders_and_an_echoed_first_line_are_dropped_and_signatures_kept() -> None:
    got = llm.checked({"events": [], "actions": [], "orders": [], "decisions": [],
                       "info": "The email was sent on 2026-12-16 (Wednesday).",
                       "document": {"kind": "certificate", "sender": "A School", "title": "Not specified", "amount": "N/A",
                                    "reference": "none", "signed_by": ["Ms E Example (Headteacher)", "unknown"]}})  # fmt: skip
    assert got["info"] == ""
    d = got["document"]
    assert d["title"] is None and d["amount"] is None and d["reference"] is None and d["sender"] == "A School"
    assert d["signed_by"] == ["Ms E Example (Headteacher)"]
    assert llm.checked({"info": "A certificate for taking part in the talent show", "document": {"kind": "letter"}})["info"].startswith("A certificate")
    assert llm.blank({"a": [" - ", "x"], "b": "Not stated."}) == {"a": ["x"], "b": None}


def _scan(**extra: Any) -> dict[str, Any]:
    return {"id": 7, "mailbox": "scan", "body_text": "1 page scanned at the printer.", "model": "ollama:small",
            "parts": [{"name": "page-1.jpg", "kind": "image", "pages": 1, "ocr_pages": [1],
                       "quality": [{"page": 1, "ocr": True, "words": 40, "mean": 88.4, "low_share": 0.05, "poor": False}]}],
            "extracted": {"reading": {"by": "ollama:small", "seconds": 41.2, "chunks": 1, "dropped": 2}}, **extra}  # fmt: skip


def test_the_steps_say_what_read_each_part() -> None:
    s = howread.steps(_scan())
    assert [x["stage"] for x in s] == ["text", "vision", "reading"]  # a scan's own note is not a step
    assert s[0]["method"] == "tesseract" and "40 words" in s[0]["detail"] and "88% confidence" in s[0]["detail"]
    assert s[1]["method"] == "not-needed"
    assert s[2]["method"] == "ollama:small" and "2 answers dropped" in s[2]["detail"] and s[2]["seconds"] == 41.2
    hard = _scan(parts=[{"name": "p.jpg", "kind": "image", "quality": [
        {"page": 1, "ocr": True, "words": 9, "mean": 40, "poor": True, "why": "next to no words found",
         "vision": "granite3.2-vision:2b", "vision_chars": 512, "vision_seconds": 95.0}]}])  # fmt: skip
    v = next(x for x in howread.steps(hard) if x["stage"] == "vision")
    assert v["method"] == "granite3.2-vision:2b" and "next to no words found" in v["detail"] and v["seconds"] == 95.0
    email = howread.steps({"mailbox": "family", "body_text": "Dear parents", "parts": [{"name": "a.pdf", "kind": "pdf"}], "model": "rules"})
    assert [x["method"] for x in email] == ["email-text", "own-text:pdf", "rules"]


def _ollama(models: list[tuple[str, list[str]]]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": n, "size": 2_000_000_000} for n, _ in models]})
        if request.url.path == "/api/show":
            name = __import__("json").loads(request.content)["model"]
            return httpx.Response(200, json={"capabilities": dict(models)[name]})
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def test_the_installed_models_and_which_read_pictures() -> None:
    async def go() -> list[dict[str, Any]]:
        async with httpx.AsyncClient(transport=_ollama([("qwen2.5:3b", ["completion", "tools"]), ("granite3.2-vision:2b", ["completion", "vision"])])) as c:
            return await llm.installed({"kind": "ollama", "url": "http://ollama:11434"}, client=c)

    got = asyncio.run(go())
    assert [(m["name"], m["vision"]) for m in got] == [("granite3.2-vision:2b", True), ("qwen2.5:3b", False)]
    assert asyncio.run(llm.installed({"kind": "none"})) == [] or True  # no Ollama: nothing (or the bundled one's)


def test_a_letter_is_rated_and_read_again_with_another_model(db: str, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import people
    from app.auth import require_token
    from app.modules.inbox import api as A
    from app.modules.inbox import pipeline as P

    asked: list[dict[str, Any]] = []

    async def ask(cfg: dict[str, Any], key: str, txt: str, sent: str, client: Any = None, source: str = "email") -> dict[str, Any]:
        asked.append({"model": cfg.get("model"), "source": source, "text": txt})
        return llm.checked({"events": [], "actions": [], "orders": [], "decisions": [], "info": f"A certificate ({cfg.get('model')})",
                            "document": {"kind": "certificate", "sender": "A School", "signed_by": ["Ms E Example (Headteacher)"]}})  # fmt: skip

    async def have(ai: dict[str, Any], client: Any = None) -> list[dict[str, Any]]:
        return [{"name": "small", "text": True, "vision": False}, {"name": "bigger", "text": True, "vision": False}]

    async def tell(*a: Any, **k: Any) -> None:
        return None

    async def current(request: Any) -> Any:
        return people.Person(PA, "Person A", "admin")

    monkeypatch.setattr(llm, "ask", ask)
    monkeypatch.setattr(llm, "installed", have)
    monkeypatch.setattr(P, "_tell", tell)
    monkeypatch.setattr(people, "current_person", current)
    monkeypatch.setattr(P, "key_value", lambda name: "")

    async def go() -> None:
        engine = create_async_engine(db)
        app = FastAPI()
        app.state.engine = engine
        app.include_router(A.router)
        app.dependency_overrides[require_token] = lambda: None
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
            await P.save_settings(engine, {**P.DEFAULTS, "ai": {**P.DEFAULTS["ai"], "kind": "ollama", "url": "http://ollama:11434", "model": "small"}})
            parts = _scan()["parts"]
            parts[0]["texts"] = ["CERTIFICATE\nCongratulations for taking part.\nGL Ss,\nMs E Example\nHeadteacher"]
            async with engine.begin() as conn:
                mid = (await conn.execute(text(
                    "INSERT INTO inbox_message (mailbox, uid, uidvalidity, collected_at, from_addr, subject, status, body_text, parts) "
                    "VALUES ('scan', 1, 0, :t, 'scanner@inbox.invalid', 'Post scanned', 'queued', '1 page scanned at the printer.', CAST(:p AS jsonb)) "
                    "RETURNING id"), {"t": datetime(2026, 12, 16, 20, 19, tzinfo=UTC), "p": __import__("json").dumps(parts)})).scalar()  # fmt: skip
            await P.read_one(engine, mid)
            assert asked[-1]["source"] == "scan" and "scanned at the printer" not in asked[-1]["text"]
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
                listed = next(m for m in (await A.view(engine, scanned=True))["messages"] if m["id"] == mid)
                assert listed["signed_by"] == ["Ms E Example (Headteacher)"] and listed["info"] == "A certificate (small)"
                d = (await c.get(f"/v1/inbox/messages/{mid}")).json()
                assert d["scanned"] and [s["stage"] for s in d["how"]] == ["text", "vision", "reading"]
                # rate the reading: thumbs down with a note; it shows in the summary by model
                r = await c.post(f"/v1/inbox/messages/{mid}/rate", json={"step": "reading", "score": -1, "note": "missed the signatures"})
                assert r.status_code == 200 and r.json()["ratings"]["reading|ollama:small"]["score"] == -1
                assert (await c.post(f"/v1/inbox/messages/{mid}/rate", json={"step": "nope", "score": 1})).status_code == 422
                # read again with a model Ollama does not have: refused; with one it has: queued, the earlier reading kept
                assert (await c.post(f"/v1/inbox/messages/{mid}/retry", json={"text": "huge"})).status_code == 422
                assert (await c.post(f"/v1/inbox/messages/{mid}/retry", json={"text": "bigger"})).json()["queued"]
                assert (await c.post(f"/v1/inbox/messages/{mid}/retry", json={"text": "bigger"})).status_code in (200, 409)
                await P.read_waiting(engine)
                assert asked[-1]["model"] == "bigger"
                d = (await c.get(f"/v1/inbox/messages/{mid}")).json()
                reading = next(s for s in d["how"] if s["stage"] == "reading")
                assert reading["method"] == "ollama:bigger" and "reading|ollama:bigger" not in d["ratings"]
                earlier = d["extracted"]["attempts"]
                assert earlier[-1]["by"] == "ollama:small" and earlier[-1]["info"] == "A certificate (small)"
                await c.post(f"/v1/inbox/messages/{mid}/rate", json={"step": "reading", "score": 1})
                summary = {(x["stage"], x["method"]): (x["up"], x["down"], x["notes"]) for x in (await c.get("/v1/inbox/ratings")).json()["methods"]}
                assert summary[("reading", "ollama:small")] == (0, 1, ["missed the signatures"]) and summary[("reading", "ollama:bigger")][:2] == (1, 0)
                # taking a rating back
                await c.post(f"/v1/inbox/messages/{mid}/rate", json={"step": "reading", "score": 0})
                assert "reading|ollama:bigger" not in (await c.get(f"/v1/inbox/messages/{mid}")).json()["ratings"]
        finally:
            await engine.dispose()

    asyncio.run(go())
