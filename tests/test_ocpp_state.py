"""The charger's state in the words people use: Disconnected, Ready to charge, Charging, Charging complete."""

from __future__ import annotations

from typing import Any

import pytest

from app.modules.ocpp import state as S


def _c(
    status: str | None, power: float | None = None, connected: bool = True, error: str = "NoError"
) -> dict[str, Any]:
    return {
        "status": status,
        "connected": connected,
        "error_code": error,
        "meter": {"power_w": power},
    }


@pytest.mark.parametrize(
    ("c", "mode", "kwh", "word"),
    [
        (_c("Available"), "auto", None, S.DISCONNECTED),
        (_c("Preparing"), "auto", None, S.READY),
        (_c("SuspendedEVSE"), "auto", None, S.READY),
        (_c("Charging", 4600), "auto", 1.2, S.CHARGING),
        (_c("SuspendedEV"), "auto", 14.0, S.COMPLETE),
        (_c("SuspendedEV"), "auto", None, S.READY),
        (_c("Finishing"), "on", 9.5, S.COMPLETE),
        (_c("Available", connected=False), "auto", None, S.OFFLINE),
        (_c("Charging", 4600, error="GroundFailure"), "auto", None, S.FAULT),
        (_c("Faulted"), "auto", None, S.FAULT),
        (_c("Unavailable"), "off", None, S.SWITCHED_OFF),
    ],
)
def test_each_status_reads_as_one_of_the_plain_words(
    c: dict[str, Any], mode: str, kwh: float | None, word: str
) -> None:
    assert S.car_state(c, mode, kwh)["word"] == word


def test_charging_with_no_power_and_no_word_from_the_car_is_starting() -> None:
    """The 28 November screen: the charger said Charging, 0.0 kW, 0.00 kWh, and the car was not charging."""
    for power in (0, 0.0, None, 40):
        out = S.car_state(_c("Charging", power), "auto", 0.0)
        assert out["word"] == S.STARTING and out["tone"] == "neutral"
        assert "nothing yet confirms" in out["why"]


def test_the_car_saying_it_is_charging_beats_a_missing_power_reading() -> None:
    """28 Nov, 22:20: the car's lights were on and it rose from 62% to 63%, but the charger sent no power."""
    for power in (None, 0.0):
        out = S.car_state(_c("Charging", power), "auto", None, car_charging=True)
        assert (
            out["word"] == S.CHARGING
            and out["tone"] == "good"
            and "the car reports it is charging" in out["why"]
        )
    assert S.car_state(_c("Charging", 0.0), "auto", 0.0, car_charging=False)["word"] == S.STARTING
    assert (
        S.car_state(_c("Charging", 4600), "auto", 1.0, car_charging=False)["word"] == S.CHARGING
    )  # real power wins


def test_ready_to_charge_says_why_it_is_waiting() -> None:
    assert "charging plan" in S.car_state(_c("Preparing"), "auto", None)["why"]
    assert "switched Off" in S.car_state(_c("Preparing"), "off", None)["why"]


def test_charging_shows_power_and_energy_added() -> None:
    out = S.car_state(_c("Charging", 4620), "auto", 1.234)
    assert out == {"word": "Charging", "why": "4.6 kW · 1.23 kWh added", "tone": "good"}


async def test_the_charger_tool_uses_the_same_words(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from app.modules.ocpp import api, tools

    async def overview(request: Any) -> dict[str, Any]:
        return {
            "chargers": [
                {
                    "id": "U1HKP",
                    "status": "Preparing",
                    "connected": True,
                    "error_code": "NoError",
                    "meter": {},
                    "session": None,
                    "week": {"boots": 1, "drops": 2, "faults": 0},
                    "state": S.car_state(_c("Preparing"), "auto", None),
                }
            ]
        }

    monkeypatch.setattr(api, "overview", overview)
    out = await tools.charger(SimpleNamespace(), {})
    assert out["text"].startswith(
        "The charger U1HKP: Ready to charge (waiting for World Assistant's charging plan"
    )
    assert "1 restarts, 2 drops, 0 faults" in out["text"]
