"""What the charger's status means for the person: one plain word and, when it helps, why.

The charger reports OCPP statuses (Available, Preparing, Charging, SuspendedEV...). People think in four:
Disconnected (no car plugged in), Ready to charge, Charging, Charging complete. Pure: no database, no page.
"""

from __future__ import annotations

from typing import Any

MIN_CHARGING_W = 100.0  # below this the car is not really taking power, whatever the charger says

# the words, so the page and the tests share them
DISCONNECTED, READY, CHARGING, COMPLETE = (
    "Disconnected",
    "Ready to charge",
    "Charging",
    "Charging complete",
)
OFFLINE, FAULT, STARTING, SWITCHED_OFF = "Charger offline", "Fault", "Starting", "Switched off"

_WHY_READY = {
    "auto": "waiting for World Assistant's charging plan (cheap hours, free sessions)",
    "on": "set to On: it charges as soon as the car allows",
    "off": "charging is switched Off",
}


def car_state(
    c: dict[str, Any], mode: str, kwh_added: float | None, car_charging: bool | None = None
) -> dict[str, str]:
    """{"word", "why", "tone"} for a charger row (status, error_code, connected, meter), the master switch, the energy
    added this session and what the car itself reports (True, False, or None when it says nothing recent). tone is good,
    bad or neutral, for the colour."""
    status = c.get("status")
    power = (c.get("meter") or {}).get("power_w")
    if not c.get("connected"):
        return {"word": OFFLINE, "why": "World Assistant cannot reach the charger", "tone": "bad"}
    if (c.get("error_code") and c["error_code"] != "NoError") or status == "Faulted":
        return {"word": FAULT, "why": str(c.get("error_code") or ""), "tone": "bad"}
    if status == "Unavailable":
        return {"word": SWITCHED_OFF, "why": "the charger is set to unavailable", "tone": "neutral"}
    if status == "Charging":
        if power is not None and power >= MIN_CHARGING_W:
            added = f" · {kwh_added:.2f} kWh added" if kwh_added is not None else ""
            return {"word": CHARGING, "why": f"{power / 1000:.1f} kW{added}", "tone": "good"}
        if car_charging:  # 28 Nov, 22:20: the car's lights were on and it went from 62% to 63% while the charger sent no power
            added = f" · {kwh_added:.2f} kWh added" if kwh_added else ""
            return {"word": CHARGING, "why": f"the car reports it is charging (the charger's power reading is missing){added}",
                    "tone": "good"}  # fmt: skip
        if car_charging is False:
            return {
                "word": STARTING,
                "why": "the charger says charging but the car says it is not",
                "tone": "neutral",
            }
        return {
            "word": STARTING,
            "why": "the charger says charging; nothing yet confirms the car is taking power",
            "tone": "neutral",
        }
    if status == "Finishing" or (status == "SuspendedEV" and (kwh_added or 0) > 0):
        added = f": {kwh_added:.2f} kWh added" if kwh_added else ""
        return {
            "word": COMPLETE,
            "why": f"the car has stopped taking charge{added}",
            "tone": "neutral",
        }
    if status == "SuspendedEV":
        return {"word": READY, "why": "the car is not taking charge", "tone": "neutral"}
    if status in ("Preparing", "SuspendedEVSE", "Reserved"):
        return {"word": READY, "why": _WHY_READY.get(mode, ""), "tone": "neutral"}
    if status == "Available":
        return {"word": DISCONNECTED, "why": "no car plugged in", "tone": "neutral"}
    return {"word": str(status or "–"), "why": "", "tone": "neutral"}
