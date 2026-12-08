"""The e-paper screen: an 800 by 480 black-and-white picture of up to six panels (assistant answers), TRMNL's own-server
calls, signed picture addresses, and panels that fail without blanking the screen."""

from __future__ import annotations

import asyncio
import io
import time
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image

from app.modules.epaper import api as A
from app.modules.epaper import render as R


def test_the_picture_is_800_by_480_in_one_bit() -> None:
    img = R.draw([{"title": "Weather", "text": "Tonight 4°C, clear 🌙."}] * 5, datetime(2026, 12, 8, 19, 5, tzinfo=UTC))
    assert img.size == (800, 480) and img.mode == "1"
    png = R.encode(img)
    assert len(png) < 90_000  # TRMNL firmware refuses bigger pictures
    back = Image.open(io.BytesIO(png))
    assert back.size == (800, 480) and back.mode == "1"
    assert Image.open(io.BytesIO(R.encode(img, "bmp"))).format == "BMP"


def test_text_is_made_plain_wrapped_and_cut_to_fit() -> None:
    assert R.plain("Tonight 4°C, clear 🌙. Charging ⚡ now") == "Tonight 4°C, clear. Charging now"
    f = R.font(17)
    lines = R.wrap("word " * 80, f, 300)
    assert len(lines) > 3 and all(f.getlength(x) <= 300 for x in lines)
    cut = R.fit(lines, f, 300, 3)
    assert len(cut) == 3 and cut[-1].endswith("…")
    assert R.wrap("https://example.test/" + "x" * 200, f, 200)  # a long link is cut, never overflowing
    assert R.fit(["a", "b"], f, 300, 3) == ["a", "b"]


def test_panels_are_laid_out_in_two_columns_an_odd_last_one_full_width() -> None:
    assert R.layout(0) == [] and R.layout(1)[0][2] == 800 - 2 * R.GAP
    five = R.layout(5)
    assert len(five) == 5 and five[0][2] == five[1][2] and five[4][2] == 800 - 2 * R.GAP
    assert all(x + w <= 800 and y + h <= 480 for x, y, w, h in R.layout(6))


def test_a_signed_picture_address_works_until_it_expires() -> None:
    now = time.time()
    exp = int(now) + 60
    assert A.signed_ok(str(exp), A.sign(exp), now)
    assert not A.signed_ok(str(exp), "0" * 32, now)
    assert not A.signed_ok(str(int(now) - 1), A.sign(int(now) - 1), now)
    assert not A.signed_ok(None, None) and not A.signed_ok("abc", "x")


class Req(SimpleNamespace):
    pass


def _req(**headers: str) -> Any:
    return Req(app=SimpleNamespace(state=SimpleNamespace(engine=None, redis=None)), headers=headers, query_params={},
               state=SimpleNamespace(), url_for=lambda name, **kw: _Url(f"http://wa.test/v1/epaper/screen.{kw['kind']}"))  # fmt: skip


class _Url:
    def __init__(self, u: str) -> None:
        self.u = u

    def include_query_params(self, **kw: Any) -> str:
        return self.u + "?" + "&".join(f"{k}={v}" for k, v in kw.items())


def test_trmnl_is_told_where_the_picture_is_and_how_long_to_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Any] = []

    async def allowed(request: Any, token: str | None) -> None:
        seen.append(token)

    async def st(engine: Any) -> dict[str, Any]:
        return {**A.DEFAULTS, "refresh_min": 20}

    monkeypatch.setattr(A, "_allowed", allowed)
    monkeypatch.setattr(A, "settings", st)
    d = asyncio.run(A.trmnl_display(_req(), access_token="wac_x"))
    assert d["status"] == 0 and d["refresh_rate"] == 1200 and d["special_function"] == "sleep" and seen == ["wac_x"]
    url = d["image_url"]
    assert url.startswith("http://wa.test/v1/epaper/screen.png?expires=")
    exp, sig = url.split("expires=")[1].split("&sig=")
    assert A.signed_ok(exp, sig)


def test_a_failing_or_slow_panel_says_so_and_the_rest_still_draw(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.assistant as AS

    async def run_tool(request: Any, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "weather":
            return {"text": "Dry, 9°C."}
        if name == "bus":
            await asyncio.sleep(1)
        raise ValueError("Not set up.")

    async def st(engine: Any) -> dict[str, Any]:
        return {**A.DEFAULTS, "panels": ["weather", "bus", "trains_home"]}

    monkeypatch.setattr(AS, "run_tool", run_tool)
    monkeypatch.setattr(A, "settings", st)
    monkeypatch.setattr(A, "PANEL_S", 0.2)
    drawn: list[Any] = []
    real = R.draw
    monkeypatch.setattr(R, "draw", lambda panels, now, heading="": drawn.append(panels) or real(panels, now, heading))
    png = asyncio.run(A.picture(_req()))
    assert png.startswith(b"\x89PNG")
    texts = {p["title"]: p["text"] for p in drawn[0]}
    assert texts["Weather"] == "Dry, 9°C." and "No answer in time" in texts["Next buses"] and texts["Check trains home"] == "Not set up."


def test_only_questions_that_need_nothing_more_can_be_panels(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.assistant as AS

    async def available(request: Any) -> set[str]:
        return set(AS.TOOLS)

    monkeypatch.setattr(AS, "_available", available)
    names = {p["name"] for p in asyncio.run(A.panels_available(_req()))}
    assert {"weather", "household_due", "bank_holidays"} <= names
    assert "add_to_list" not in names and "tell_me_about" not in names  # an action; a question that needs a subject
    assert all(AS.TOOLS[n].kind == "query" and not (AS.TOOLS[n].schema or {}).get("required") for n in names)


def test_the_setup_call_is_answered_on_the_home_network_only(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.localnet as L

    monkeypatch.setattr(L, "is_local", lambda request, method="GET": False)
    r = asyncio.run(A.trmnl_setup(_req(), device_id="AA:BB"))
    assert r.status_code == 404
    monkeypatch.setattr(L, "is_local", lambda request, method="GET": True)
    d = asyncio.run(A.trmnl_setup(_req(), device_id="AA:BB"))
    assert d["status"] == 200 and d["api_key"] == "home-network" and len(d["friendly_id"]) == 6


def test_the_page_builds_no_html_from_data() -> None:
    from app.modules.epaper.page import PAGE

    script = PAGE.split("<script>")[1]
    assert "innerHTML" not in script and "textContent" in script
