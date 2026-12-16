"""The assistant's tools for the inbox, the scanner and the archive: only what was recorded, only when the inbox is
shared with the assistant."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import text

from app.assistant_base import ToolError
from app.modules.archive import tools as AT
from app.modules.inbox import tools as IT
from app.modules.scans import tools as ST
from tests.test_inbox import PA, _people, db  # noqa: F401 - db is a fixture


def _req(engine: Any) -> Any:
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine)))


def test_the_scanner_s_state_in_words(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.scans import letters

    monkeypatch.setattr(letters, "status", lambda: {"installed": True, "subscribed": True, "name": "World Assistant", "waiting_pages": 2,
                                                    "last_scan": "2026-12-16T10:42:00+00:00"})  # fmt: skip
    got = asyncio.run(ST.scanner_status_tool(_req(None), {}))
    assert "on the printer's panel" in got["text"] and "2 pages waiting" in got["text"]
    monkeypatch.setattr(letters, "status", lambda: {"installed": False})
    assert "not set up" in asyncio.run(ST.scanner_status_tool(_req(None), {}))["text"]


def test_review_and_records_tools(db: str) -> None:  # noqa: F811
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.inbox import pipeline as P

    async def go() -> None:
        engine = create_async_engine(db)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
            await P.save_settings(engine, {**P.DEFAULTS, "assistant": False})
            with pytest.raises(ToolError, match="not shared"):
                await IT.inbox_to_review_tool(_req(engine), {})
            with pytest.raises(ToolError, match="not shared"):
                await AT.records_due_tool(_req(engine), {})
            await P.save_settings(engine, {**P.DEFAULTS, "assistant": True})
            assert "Nothing is waiting" in (await IT.inbox_to_review_tool(_req(engine), {}))["text"]
            async with engine.begin() as conn:
                mid = (await conn.execute(text(
                    "INSERT INTO inbox_message (mailbox, uidvalidity, uid, status, subject, parts) VALUES ('scan', 0, 1, 'read', 'Post scanned', "
                    "CAST(:p AS jsonb)) RETURNING id"), {"p": '[{"name": "page-1.jpg", "quality": [{"page": 1, "poor": true}]}]'})).scalar()  # fmt: skip
                await conn.execute(text("INSERT INTO inbox_proposal (message_id, kind, data) VALUES (:m, 'file', '{\"title\": \"Council tax bill\"}'), "
                                        "(:m, 'action', '{\"what\": \"Pay council tax\", \"due\": \"2027-04-01\"}')"), {"m": mid})  # fmt: skip
                await conn.execute(text(
                    "INSERT INTO record (source, title, doc_type, correspondent, doc_date, review_on, state, archive_ids) VALUES "
                    "('post', 'Boiler warranty', 'policy', 'Heatco', '2024-03-01', '2026-12-01', 'filed', '[7]'), "
                    "('email', 'Council tax 2027/28', 'bill', 'Anytown Council', '2026-12-10', '2027-06-01', 'filed', '[8]')"))  # fmt: skip
            got = await IT.inbox_to_review_tool(_req(engine), {})
            assert got["data"]["counts"] == {"file": 1, "action": 1} and "hard to read" in got["text"] and "Pay council tax (2027-04-01)" in got["text"]
            got = await AT.records_due_tool(_req(engine), {})
            assert [r["title"] for r in got["data"]["records"]] == ["Boiler warranty"] and "1 record is due" in got["text"]
            assert len((await AT.records_due_tool(_req(engine), {"days": 365}))["data"]["records"]) == 2
            got = await AT.records_search_tool(_req(engine), {"words": "boiler"})
            assert [r["title"] for r in got["data"]["records"]] == ["Boiler warranty"] and got["data"]["records"][0]["from"] == "Heatco"
            assert "Nothing filed" in (await AT.records_search_tool(_req(engine), {"words": "passport"}))["text"]
        finally:
            await engine.dispose()

    asyncio.run(go())
