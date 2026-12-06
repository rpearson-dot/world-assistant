"""The week's menu read from KitchenOwl's planner: each day's recipes, a recipe planned for no day left out, and the
link to plan there."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime
from typing import Any

import httpx
import pytest

from app.modules.shopping import menu as M


def ms(d: date) -> int:
    return int(datetime(d.year, d.month, d.day, tzinfo=UTC).timestamp() * 1000)


ROWS = [{"cooking_date": ms(date(2026, 12, 7)), "recipe": {"id": 1, "name": "Lasagne"}},
        {"cooking_date": ms(date(2026, 12, 7)), "recipe": {"id": 2, "name": "Salad"}},
        {"cooking_date": ms(date(2026, 12, 9)), "recipe": {"id": 3, "name": "Curry"}},
        {"cooking_date": -62135596800000, "recipe": {"id": 4, "name": "Some day soup"}}]  # fmt: skip


def test_kitchenowl_s_planner_by_day() -> None:
    by = M.planned(ROWS)
    assert [r["name"] for r in by[date(2026, 12, 7)]] == ["Lasagne", "Salad"] and len(by) == 2  # "some day" counts for no day


def test_the_menu_and_whether_the_days_are_covered(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.shopping import shopping as S

    async def household(engine: Any) -> int:
        return 5

    seen: list[str] = []

    def answer(req: httpx.Request) -> httpx.Response:
        seen.append(req.url.path)
        return httpx.Response(200, json=ROWS)

    monkeypatch.setattr(M, "_household", household)
    monkeypatch.setattr(S, "_kitchenowl", lambda: ("http://kitchenowl:8080", "tok"))
    monkeypatch.setattr(M, "get_settings", lambda: type("S", (), {"kitchenowl_public_url": "https://kitchenowl.tail1.ts.net"})())
    real = M.kitchenowl_get

    async def get(path: str, transport: Any = None) -> Any:
        return await real(path, httpx.MockTransport(answer))

    monkeypatch.setattr(M, "kitchenowl_get", get)
    d = asyncio.run(M.menu_days(None, date(2026, 12, 7), 3))
    assert [x["date"] for x in d["days"]] == ["2026-12-07", "2026-12-08", "2026-12-09"] and d["empty"] == ["2026-12-08"]
    assert d["planner"] == "https://kitchenowl.tail1.ts.net/household/5/planner" and seen == ["/api/household/5/planner"]
    gap = asyncio.run(M.menu_planned(None, date(2026, 12, 7), date(2026, 12, 9)))
    full = asyncio.run(M.menu_planned(None, date(2026, 12, 7), date(2026, 12, 7)))
    assert not gap["done"] and "1 day(s)" in gap["words"] and full["done"]
