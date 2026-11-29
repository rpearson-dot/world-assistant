"""Whether the Home Assistant sensors World Assistant acts on can be trusted: how full each one's battery is, whether it is
still reporting, and what it usually reads at this hour, to stand in while it is offline. Pure.

A sensor's battery is found beside it: a sensor of its own with the battery device class on the same device (how Zigbee
and Z-Wave sensors are set up in Home Assistant), or a battery_level attribute on the sensor itself. A sensor with
neither is mains powered or does not say.

A sensor is **offline** when Home Assistant calls it unavailable or unknown, or it has said nothing for longer than the
limit. Offline for a while, it is replaced by what it usually reads at this hour (the middle of its readings at that hour
over the last two weeks), counted at half weight and marked as estimated, for up to a limit; after that it is left out.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median
from typing import Any
from zoneinfo import ZoneInfo

DEFAULTS: dict[str, float] = {
    "sensor_battery_low_pct": 20.0,  # warn at or below this
    "sensor_offline_alert_h": 6.0,  # warn when silent for this long
    "estimate_max_h": 48.0,  # stand in with the usual reading for up to this long
    "estimate_weight": 0.5,  # an estimated reading counts this much of a real one
}
MIN_READINGS = 5  # fewer than this at an hour and there is no "usual"


@dataclass
class Battery:
    entity: str  # the battery sensor, or the sensor itself when it carries battery_level
    level: float | None  # percent, None when it is unavailable
    low: bool | None = None  # a binary battery_low flag, when that is all there is


def battery_of(
    entity_id: str,
    states: dict[str, dict[str, Any]],
    entities: list[dict[str, Any]],
) -> Battery | None:
    """The battery that belongs to a sensor. `states` is entity_id -> Home Assistant state; `entities` is its entity
    registry (entity_id, device_id). None when the sensor has no battery to report."""
    own = (states.get(entity_id) or {}).get("attributes") or {}
    if own.get("battery_level") is not None:
        return Battery(entity_id, _pct(own["battery_level"]))
    dev = next((e.get("device_id") for e in entities if e.get("entity_id") == entity_id), None)
    if not dev:
        return None
    for e in entities:
        if e.get("device_id") != dev or e.get("entity_id") == entity_id or e.get("disabled_by"):
            continue
        eid = e["entity_id"]
        st = states.get(eid) or {}
        cls = (st.get("attributes") or {}).get("device_class")
        if eid.startswith("sensor.") and cls == "battery":
            return Battery(eid, _pct(st.get("state")))
        if eid.startswith("binary_sensor.") and cls == "battery":
            return Battery(eid, None, str(st.get("state")).lower() == "on")
    return None


def _pct(v: Any) -> float | None:
    try:
        return max(0.0, min(100.0, float(v)))
    except (TypeError, ValueError):
        return None


def assess(
    state: str | None,
    age_min: float | None,
    battery: Battery | None,
    opts: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """One sensor's health: status is "ok", "battery_low", "battery_critical" or "offline"; `say` is a sentence for
    the page and the notification. Offline wins over a low battery (a flat battery is why it is offline)."""
    o = {**DEFAULTS, **(opts or {})}
    silent = age_min is None or age_min > float(o["sensor_offline_alert_h"]) * 60
    gone = state in (None, "unavailable", "unknown", "")
    lvl = battery.level if battery else None
    low_pct = float(o["sensor_battery_low_pct"])
    batt = (
        None
        if battery is None
        else f"battery {lvl:.0f}%"
        if lvl is not None
        else ("battery low" if battery.low else "battery ok")
    )
    if gone or silent:
        when = "unavailable" if gone else f"silent for {age_min / 60:.0f} h"  # type: ignore[operator]
        return {
            "status": "offline",
            "say": f"{when}" + (f", {batt}" if batt else ""),
            "battery": lvl,
        }
    if lvl is not None and lvl <= low_pct / 2:
        return {"status": "battery_critical", "say": f"{batt}: about to stop", "battery": lvl}
    if (lvl is not None and lvl <= low_pct) or (battery is not None and battery.low):
        return {"status": "battery_low", "say": f"{batt}: replace it soon", "battery": lvl}
    return {"status": "ok", "say": batt or "reporting", "battery": lvl}


def typical_c(
    readings: list[tuple[datetime, float]], at: datetime, tz: ZoneInfo, window_h: int = 1
) -> float | None:
    """What a sensor usually reads at this time of day: the middle of its readings within `window_h` hours of the same
    local clock time on earlier days. None with too few to say."""
    local = at.astimezone(tz)
    here = local.hour * 60 + local.minute
    near = []
    for t, c in readings:
        lt = t.astimezone(tz)
        if lt.date() == local.date():
            continue
        d = abs(lt.hour * 60 + lt.minute - here)
        if min(d, 1440 - d) <= window_h * 60:
            near.append(c)
    return round(median(near), 1) if len(near) >= MIN_READINGS else None


def stand_in(
    readings: list[tuple[datetime, float]],
    silent_h: float,
    at: datetime,
    tz: ZoneInfo,
    opts: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """A reading to use in place of an offline sensor: {c, weight, note}, or None when it has been gone too long or has
    no history to go on."""
    o = {**DEFAULTS, **(opts or {})}
    if silent_h > float(o["estimate_max_h"]):
        return None
    c = typical_c(readings, at, tz)
    if c is None:
        return None
    return {
        "c": c,
        "weight": float(o["estimate_weight"]),
        "note": f"estimated: its usual {c:.1f}°C at this hour (offline {silent_h:.0f} h)",
    }


def due(
    state: dict[str, str], key: str, now: datetime, every: timedelta = timedelta(hours=24)
) -> bool:
    """Whether to say it again: not within `every` of the last time. `state` is kept between runs and updated."""
    last = state.get(key)
    if last and now - datetime.fromisoformat(last) < every:
        return False
    state[key] = now.isoformat()
    return True
