"""Fixes from the second MCP tool test: the planner's wording and cache key, and `here`'s part names."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.modules.here import tools as H
from app.modules.planner import api as planner_api
from app.modules.planner import tools as planner_tools


def test_the_demand_cache_key_is_versioned() -> None:
    assert planner_api.DEMAND_KEY.startswith("wa:planner:demand:v")


@pytest.mark.parametrize(
    ("plan", "says"),
    [
        ("unplugged", "would do nothing: the car is not plugged in."),
        ("charge", "would charge the car: because."),
    ],
)
async def test_charging_plan_reads_as_a_sentence(
    monkeypatch: pytest.MonkeyPatch, plan: str, says: str
) -> None:
    async def charging(request: Any, days: int) -> dict[str, Any]:
        why = "the car is not plugged in" if plan == "unplugged" else "because"
        return {"latest": {"plan": plan, "why": why, "ha_plan": "wait"}, "agreed_pct": 100}

    monkeypatch.setattr(planner_api, "charging", charging)
    out = await planner_tools.charging_plan(SimpleNamespace(), {})
    assert "World Assistant " + says in out["text"]


async def test_here_about_stops_means_the_buses_and_the_stations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def gather(request: Any, lat: float, lon: float) -> dict[str, Any]:
        part = lambda p: {"part": p, "title": p.title(), "ok": True, "text": f"{p} text"}
        return {
            "lat": lat,
            "lon": lon,
            "area": {},
            "parts": [part("buses"), part("stations"), part("floods")],
        }

    monkeypatch.setattr("app.modules.here.here.gather", gather)
    out = await H.here_tool(
        SimpleNamespace(), {"lat": 51.36, "lon": -0.23, "about": "stops,floods"}
    )
    assert "buses text" in out["text"]
    assert "stations text" in out["text"]
    assert "floods text" in out["text"]


async def test_evening_demand_says_when_home_assistant_has_hardly_any_history(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def report(engine: Any, redis: Any = None) -> dict[str, Any]:
        return {
            "statistic": "sensor.load",
            "fit": {"enough": False, "why": "0 days."},
            "counts": {"ha_hours": 7, "ha_evenings": 0, "weather_days": 89},
        }

    monkeypatch.setattr(planner_api, "demand_report", report)
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=None, redis=None)))
    out = await planner_tools.evening_demand(req, {})
    assert "hardly any history" in out["text"] and "the planner's settings" in out["text"]
