"""Charge now: On, no current limit, a charge started, whatever else is set; back to the mode and limit from before
when the car is unplugged (or after a day), when ended, or when a mode is chosen."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.modules.ocpp import chargenow as C
from app.modules.ocpp import store


class Conn:
    async def __aenter__(self) -> Any:
        return self

    async def __aexit__(self, *a: object) -> None:
        return None


class Engine:
    def begin(self) -> Conn:
        return Conn()

    def connect(self) -> Conn:
        return Conn()


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    w: dict[str, Any] = {"st": {"mode": "auto", "backend": "ocpp2mqtt", "max_current_a": 16}, "sent": [], "applied": [], "events": [],
                         "chargers": [{"id": "CP1", "status": "Preparing"}]}  # fmt: skip

    async def settings(conn: Any) -> dict[str, Any]:
        return dict(w["st"])

    async def save(conn: Any, st: dict[str, Any]) -> None:
        w["st"] = dict(st)

    async def chargers(conn: Any) -> list[dict[str, Any]]:
        return w["chargers"]

    async def event(conn: Any, cid: str, kind: str, text: str, data: Any = None) -> None:
        w["events"].append(text)

    async def send(engine: Any, redis: Any, backend: str, cid: str, action: str, args: dict[str, Any]) -> dict[str, Any]:
        w["sent"].append((cid, action, args))
        return {"ok": True}

    async def apply(engine: Any, redis: Any, backend: str, cid: str, mode: str, reason: str) -> dict[str, Any]:
        w["applied"].append((cid, mode))
        return {"ok": True}

    monkeypatch.setattr(store, "settings", settings)
    monkeypatch.setattr(store, "save_settings", save)
    monkeypatch.setattr(store, "chargers", chargers)
    monkeypatch.setattr(store, "event", event)
    monkeypatch.setattr(C, "_send", send)
    monkeypatch.setattr(C, "_apply", apply)
    return w


def test_charge_now_turns_on_lifts_the_limit_and_remembers_what_to_go_back_to(world: dict[str, Any]) -> None:
    d = asyncio.run(C.start(Engine(), None))
    assert world["st"]["mode"] == "on" and world["st"]["charge_now"]["mode"] == "auto" and world["st"]["charge_now"]["max_current_a"] == 16
    assert ("CP1", "ClearChargingProfile", {}) in world["sent"] and world["applied"] == [("CP1", "on")]
    assert d["goes_back_to"] == "auto" and "unplugged" in d["note"] and C.shown_mode(world["st"]) == "charge now"
    asyncio.run(C.start(Engine(), None))  # pressed twice: still goes back to Auto, not to On
    assert world["st"]["charge_now"]["mode"] == "auto"


def test_ending_goes_back_to_the_mode_and_limit_from_before(world: dict[str, Any]) -> None:
    asyncio.run(C.start(Engine(), None))
    world["applied"].clear()
    world["sent"].clear()
    d = asyncio.run(C.end(Engine(), None))
    assert d["mode"] == "auto" and world["st"]["mode"] == "auto" and "charge_now" not in world["st"]
    assert world["applied"] == [("CP1", "auto")] and world["sent"] == [("CP1", "SetChargingProfile", {"amps": 16})]
    assert asyncio.run(C.end(Engine(), None)) == {"charging_now": False}


def test_a_mode_chosen_keeps_that_mode_and_only_ends_charge_now(world: dict[str, Any]) -> None:
    asyncio.run(C.start(Engine(), None))
    world["st"]["mode"] = "off"  # chosen meanwhile (the caller saves it next)
    world["applied"].clear()
    asyncio.run(C.end(Engine(), None, apply_mode=False))
    assert world["st"]["mode"] == "off" and world["applied"] == [] and "charge_now" not in world["st"]


def test_charge_now_ends_when_the_car_is_unplugged_or_after_a_day(world: dict[str, Any]) -> None:
    asyncio.run(C.start(Engine(), None))
    since = datetime.fromisoformat(world["st"]["charge_now"]["since"])
    world["chargers"] = [{"id": "CP1", "status": "Charging"}]
    assert asyncio.run(C.watch(Engine(), None, since + timedelta(hours=2))) is None
    world["chargers"] = [{"id": "CP1", "status": "Available"}]
    assert asyncio.run(C.watch(Engine(), None, since + timedelta(minutes=1))) is None  # a moment of "Available" while starting
    assert asyncio.run(C.watch(Engine(), None, since + timedelta(minutes=10))) == "charge now ended: unplugged"
    assert world["st"]["mode"] == "auto"
    asyncio.run(C.start(Engine(), None))
    world["chargers"] = [{"id": "CP1", "status": "SuspendedEV"}]  # full, still plugged in
    since = datetime.fromisoformat(world["st"]["charge_now"]["since"])
    assert asyncio.run(C.watch(Engine(), None, since + timedelta(hours=25))) == "charge now ended: a day has passed"
    assert asyncio.run(C.watch(Engine(), None, datetime.now(UTC))) is None  # nothing on


def test_the_built_in_server_is_also_asked_to_start(world: dict[str, Any]) -> None:
    world["st"]["backend"] = "builtin"
    world["st"]["max_current_a"] = None
    asyncio.run(C.start(Engine(), None))
    assert [a for _, a, _ in world["sent"]] == ["RemoteStartTransaction"]  # no limit to lift


def test_the_charger_page_and_home_assistant_offer_it() -> None:
    from app.modules.ocpp.page import PAGE

    assert 'id="chargenow"' in PAGE and "/v1/ocpp/charge-now" in PAGE
    import inspect

    from app.modules.ocpp import ha

    assert '"Charge now"' in inspect.getsource(ha.discovery) if hasattr(ha, "discovery") else '"Charge now"' in inspect.getsource(ha)
