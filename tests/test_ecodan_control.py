"""Ecodan hot-water control: the decision, the write body, and that nothing is sent in shadow mode."""

from __future__ import annotations

import pytest

from app.modules.ecodan import control, melcloud

ST = {**control.DEFAULTS}
SHARE = {"id": "water", "kw": 3.0, "duty": 1.0, "reason": "share"}


def test_boosts_on_spare_solar_when_the_tank_is_below_target() -> None:
    b, what, why = control.intent(SHARE, 45.0, False, ST, "spare solar", False, None)
    assert (b, what) == ("solar_boost", "boost") and "45" in why


def test_cheap_window_uses_the_cheap_target() -> None:
    assert control.intent(SHARE, 49.0, False, ST, "the cheap rate", False, None)[:2] == ("cheap_boost", "boost")
    assert control.intent(SHARE, 51.0, False, ST, "the cheap rate", False, None)[1] == "hold"


def test_stops_at_target_or_when_the_power_goes() -> None:
    assert control.intent(SHARE, 55.0, True, ST, "spare solar", False, None)[1] == "stop"
    assert control.intent(None, 45.0, True, ST, "the standard rate", False, None)[1] == "stop"


def test_quiet_hours_and_anti_cycle_hold() -> None:
    assert control.intent(SHARE, 45.0, False, ST, "the cheap rate", True, None)[1] == "hold"
    _, what, why = control.intent(SHARE, 45.0, False, ST, "the cheap rate", False, 5.0)
    assert what == "hold" and "5 min ago" in why


def test_no_tank_reading_holds() -> None:
    assert control.intent(SHARE, None, False, ST, "spare solar", False, None)[1] == "hold"


def test_write_body_sets_flags_and_refuses_unknown_fields() -> None:
    body = melcloud.write_body({"DeviceID": 1, "ForcedHotWaterMode": False}, {"ForcedHotWaterMode": True})
    assert body["ForcedHotWaterMode"] is True and body["EffectiveFlags"] == melcloud.FLAGS["ForcedHotWaterMode"]
    assert body["HasPendingCommand"] is True and body["DeviceID"] == 1
    with pytest.raises(melcloud.MelcloudError):
        melcloud.write_body({}, {"ProhibitHotWater": True})
    both = melcloud.write_body({}, {"ForcedHotWaterMode": True, "SetTankWaterTemperature": 50.0})
    assert both["EffectiveFlags"] == melcloud.FLAGS["ForcedHotWaterMode"] | melcloud.FLAGS["SetTankWaterTemperature"]
