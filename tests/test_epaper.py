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
    assert not A.signed_ok(str(exp), A.sign(exp, "other"), now)  # a link for one screen is not another's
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

    kept: dict[str, Any] = {}

    async def update(engine: Any, dev: str, **f: Any) -> dict[str, Any]:
        kept.update({"dev": dev, **f})
        return f

    monkeypatch.setattr(A, "_allowed", allowed)
    monkeypatch.setattr(A, "settings", st)
    monkeypatch.setattr(A, "_device_update", update)
    d = asyncio.run(A.trmnl_display(_req(), access_token="wac_x", screen_id="AA:BB:CC:DD:EE:FF", battery_voltage="4.01", rssi="-61"))
    assert kept == {"dev": "aabbccddeeff", "battery_v": 4.01, "rssi": -61}
    assert d["status"] == 0 and d["refresh_rate"] == 1200 and d["special_function"] == "sleep" and seen == ["wac_x"]
    url = d["image_url"]
    assert url.startswith("http://wa.test/v1/epaper/screen.png?expires=") and url.endswith("&device=aabbccddeeff")
    exp, rest = url.split("expires=")[1].split("&sig=")
    sig = rest.split("&")[0]
    assert A.signed_ok(exp, sig, dev="aabbccddeeff")


def test_a_failing_or_slow_panel_says_so_and_the_rest_still_draw(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.assistant as AS

    async def run_tool(request: Any, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "weather":
            return {"text": "Dry, 9°C."}
        if name == "bus":
            await asyncio.sleep(1)
        raise ValueError("Not set up.")

    async def st(engine: Any) -> dict[str, Any]:
        return {**A.DEFAULTS, "pages": [{"name": "Today", "panels": ["weather", "bus", "trains_home", "screen_readings"]}]}

    async def devs(engine: Any) -> dict[str, Any]:
        return {"screen": {"temperature": 19.46, "humidity": 48, "outdoor_temperature": 6.1, "outdoor_humidity": 83.2, "outdoor_battery": 12}}

    monkeypatch.setattr(AS, "run_tool", run_tool)
    monkeypatch.setattr(A, "settings", st)
    monkeypatch.setattr(A, "devices", devs)
    monkeypatch.setattr(A, "PANEL_S", 0.2)
    drawn: list[Any] = []
    real = R.draw
    monkeypatch.setattr(R, "draw", lambda panels, now, heading="", page=None: drawn.append(panels) or real(panels, now, heading, page))
    png = asyncio.run(A.picture(_req()))
    assert png.startswith(b"\x89PNG")
    texts = {p["title"]: p["text"] for p in drawn[0]}
    assert texts["Weather"] == "Dry, 9°C." and "No answer in time" in texts["Next buses"] and texts["Check trains home"] == "Not set up."
    assert texts["Here and outside"] == "Indoors 19.5°C, 48%. Outdoors 6.1°C, 83% (sensor battery 12%)."


def test_only_questions_that_need_nothing_more_can_be_panels(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.assistant as AS

    async def available(request: Any) -> set[str]:
        return set(AS.TOOLS)

    monkeypatch.setattr(AS, "_available", available)
    names = {p["name"] for p in asyncio.run(A.panels_available(_req()))}
    assert {"weather", "household_due", "bank_holidays"} <= names
    assert "add_to_list" not in names and "tell_me_about" not in names  # an action; a question that needs a subject
    assert "screen_readings" in names  # the screen's own sensors
    assert all(AS.TOOLS[n].kind == "query" and not (AS.TOOLS[n].schema or {}).get("required") for n in names - {"screen_readings"})


def test_the_setup_call_is_answered_on_the_home_network_only(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.localnet as L

    monkeypatch.setattr(L, "is_local", lambda request, method="GET": False)
    r = asyncio.run(A.trmnl_setup(_req(), screen_id="AA:BB"))
    assert r.status_code == 404

    async def st(engine: Any) -> dict[str, Any]:
        return dict(A.DEFAULTS)

    monkeypatch.setattr(A, "settings", st)
    monkeypatch.setattr(L, "is_local", lambda request, method="GET": True)
    d = asyncio.run(A.trmnl_setup(_req(), screen_id="AA:BB"))
    assert d["status"] == 200 and d["api_key"] == "home-network" and len(d["friendly_id"]) == 6


def test_the_page_builds_no_html_from_data() -> None:
    from app.modules.epaper.page import PAGE

    script = PAGE.split("<script>")[1]
    assert "innerHTML" not in script and "textContent" in script


def test_old_settings_become_the_first_page_and_bad_buttons_are_dropped() -> None:
    st = A.normalise({"panels": ["weather", "bus"], "refresh_min": 30, "buttons": {"1": "next_page", "2": "rm -rf", "3": "ha:scene.evening", "4": "ha:lock.front_door"}})
    assert st["pages"] == [{"name": "Today", "panels": ["weather", "bus"]}] and st["refresh_min"] == 30
    assert st["buttons"] == {"1": "next_page", "3": "ha:scene.evening"}  # a lock is not something a button may open
    assert A.device_id("AA:BB:CC:DD:EE:FF") == "aabbccddeeff" and A.device_id(None) == "screen" and A.device_id("../x") == "x"


def _buttons(monkeypatch: pytest.MonkeyPatch, buttons: dict[str, str], page: int = 0) -> list[dict[str, Any]]:
    kept: list[dict[str, Any]] = []

    async def allowed(request: Any, token: str | None) -> None:
        return None

    async def st(engine: Any) -> dict[str, Any]:
        return {**A.DEFAULTS, "pages": [{"name": "Today", "panels": []}, {"name": "Travel", "panels": []}, {"name": "House", "panels": []}],
                "buttons": buttons}  # fmt: skip

    async def devs(engine: Any) -> dict[str, Any]:
        return {"screen": {"page": page}}

    async def update(engine: Any, dev: str, **f: Any) -> dict[str, Any]:
        kept.append(f)
        return f

    async def forget(request: Any) -> None:
        return None

    monkeypatch.setattr(A, "_allowed", allowed)
    monkeypatch.setattr(A, "settings", st)
    monkeypatch.setattr(A, "devices", devs)
    monkeypatch.setattr(A, "_device_update", update)
    monkeypatch.setattr(A, "_forget_pictures", forget)
    return kept


def test_buttons_change_page_and_answer_with_the_picture_to_show(monkeypatch: pytest.MonkeyPatch) -> None:
    kept = _buttons(monkeypatch, {"1": "previous_page", "2": "next_page", "2:long": "first_page"}, page=2)
    d = asyncio.run(A.post_button(_req(), A.ButtonIn(button="2"), access_token=None, screen_id=None))
    assert d["page"] == "Today" and d["action"] == "next page" and kept[-1]["page"] == 0  # round from the last page to the first
    assert d["image_url"].startswith("http://wa.test/v1/epaper/screen.png?expires=") and d["refresh_rate"] == 900
    d = asyncio.run(A.post_button(_req(), A.ButtonIn(button="1"), access_token=None, screen_id=None))
    assert d["page"] == "Travel" and kept[-1]["page"] == 1
    d = asyncio.run(A.post_button(_req(), A.ButtonIn(button="2", long=True), access_token=None, screen_id=None))
    assert d["page"] == "Today" and d["action"] == "first page"
    d = asyncio.run(A.post_button(_req(), A.ButtonIn(button="9"), access_token=None, screen_id=None))
    assert d["action"].startswith("nothing") and kept[-1]["last_button"] == "9"


def test_a_button_can_run_a_home_assistant_scene(monkeypatch: pytest.MonkeyPatch) -> None:
    import httpx

    import app.ha_discover as HD

    _buttons(monkeypatch, {"3": "ha:scene.evening"})
    asked: list[Any] = []

    async def api(engine: Any) -> tuple[str, str]:
        return "http://ha.test:8123", "tok"

    monkeypatch.setattr(HD, "ha_api", api)

    def handle(req: httpx.Request) -> httpx.Response:
        asked.append((req.url.path, req.headers["authorization"], req.content))
        return httpx.Response(200, json=[])

    assert asyncio.run(A.run_ha(None, "scene.evening", httpx.MockTransport(handle))) == "ran scene.evening"
    assert asked == [("/api/services/scene/turn_on", "Bearer tok", b'{"entity_id":"scene.evening"}')]
    assert asyncio.run(A.run_ha(None, "button.doorbell", httpx.MockTransport(handle))) == "ran button.doorbell"
    assert asked[-1][0] == "/api/services/button/press"
    assert "not something" in asyncio.run(A.run_ha(None, "lock.front_door"))


def test_a_screens_readings_are_kept_and_sent_to_home_assistant(monkeypatch: pytest.MonkeyPatch) -> None:
    import json as J

    import app.mqtt as M
    import app.mqtt_config as MC

    kept: dict[str, Any] = {}
    sent: list[Any] = []

    async def allowed(request: Any, token: str | None) -> None:
        return None

    async def st(engine: Any) -> dict[str, Any]:
        return dict(A.DEFAULTS)

    async def update(engine: Any, dev: str, **f: Any) -> dict[str, Any]:
        kept.update({"dev": dev, **{k: v for k, v in f.items() if v is not None}})
        return {k: v for k, v in f.items() if v is not None}

    async def load(engine: Any) -> Any:
        return SimpleNamespace(active=True), "settings"

    async def publish(messages: list[Any], conf: Any = None) -> bool:
        sent.extend(messages)
        return True

    monkeypatch.setattr(A, "_allowed", allowed)
    monkeypatch.setattr(A, "settings", st)
    monkeypatch.setattr(A, "_device_update", update)
    monkeypatch.setattr(MC, "load", load)
    monkeypatch.setattr(M, "publish", publish)
    body = A.ReportIn(temperature=19.5, humidity=48, outdoor_temperature=6.1, outdoor_humidity=83, battery_pct=87)
    d = asyncio.run(A.post_report(_req(), body, access_token=None, screen_id="AA:BB"))
    assert d == {"device": "aabb", "kept": True, "home_assistant": True}
    assert kept["temperature"] == 19.5 and kept["outdoor_temperature"] == 6.1
    configs = {t: J.loads(p) for t, p, _ in sent if t.endswith("/config")}
    names = sorted(c["name"] for c in configs.values())
    assert names == ["Battery", "Humidity", "Outdoor humidity", "Outdoor temperature", "Temperature"]
    assert all(c["device"]["name"] == "E-paper screen aabb" for c in configs.values())
