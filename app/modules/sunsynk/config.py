"""The inverter's configuration and its charge/discharge windows. Pure: parse the cloud's settings, check a change, and build
the write. Nothing here talks to the network.

The inverter's "system mode timer" has six slots in time order. Slot n runs from its start time to slot n+1's start (slot 6
runs on past midnight to slot 1's). Each slot has a battery charge target (cap), a power (sellTimeNPac), whether the
battery may charge from the grid (timeNon), whether it may discharge/sell (sellTimeNon on Sunsynk, sellTimeNEn on Deye)
and whether the generator may charge it (genTimeNon). The slots must be in time order: the firmware does not reliably act
on an out-of-order one.

A change is written the way the cloud's own web page does it: a fresh read, the change made, and the whole timer group
sent back together (some Deye models silently drop a slot change sent alone).
"""

from __future__ import annotations

import itertools
import re
from typing import Any

SLOTS = range(1, 7)
TIME = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
GLOBAL = ("sysWorkMode", "energyMode", "battMode", "solarSell", "zeroExportPower", "solarMaxSellPower", "pvMaxLimit",
          "peakAndVallery", "batteryMaxCurrentCharge", "batteryMaxCurrentDischarge", "batteryLowCap", "batteryShutdownCap",
          "batteryRestartCap", "allowRemoteControl", "mondayOn", "tuesdayOn", "wednesdayOn", "thursdayOn", "fridayOn",
          "saturdayOn", "sundayOn")  # fmt: skip
DAYS = ("mondayOn", "tuesdayOn", "wednesdayOn", "thursdayOn", "fridayOn", "saturdayOn", "sundayOn")
SLOT_FIELDS = (
    "time{n}on",
    "genTime{n}on",
    "cap{n}",
    "sellTime{n}Pac",
    "sellTime{n}",
    "sellTime{n}on",
    "sellTime{n}En",
    "sellTime{n}Volt",
)
TIMER_GROUP = frozenset({"sn", "safetyType", "battMode", "solarSell", "pvMaxLimit", "energyMode", "peakAndVallery", "sysWorkMode",
                         "zeroExportPower", "solarMaxSellPower", *DAYS, *(f"genTime{n}on" for n in SLOTS),
                         *(f.format(n=n) for n in SLOTS for f in SLOT_FIELDS)})  # fmt: skip
MODES = {
    0: "Selling first",
    1: "Zero export to load",
    2: "Zero export to CT",
    3: "Limit to load only",
    4: "Limit to home",
}


def _int(v: Any) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def _bool(v: Any) -> bool | None:
    if isinstance(v, bool):
        return v
    i = _int(v)
    return None if i is None else bool(i)


def _sell_key(settings: dict[str, Any], n: int) -> str:
    """Which key holds slot n's discharge flag: the one this inverter reports (Sunsynk sellTimeNon, Deye sellTimeNEn)."""
    return (
        f"sellTime{n}En"
        if f"sellTime{n}En" in settings and f"sellTime{n}on" not in settings
        else f"sellTime{n}on"
    )


def view(settings: dict[str, Any]) -> dict[str, Any]:
    """The configuration as the page shows it: the six slots with their end times, and the main settings."""
    starts = [str(settings.get(f"sellTime{n}") or "00:00") for n in SLOTS]
    slots = []
    for n in SLOTS:
        slots.append({"n": n, "start": starts[n - 1], "end": starts[n % 6], "target_soc": _int(settings.get(f"cap{n}")),
                      "power_w": _int(settings.get(f"sellTime{n}Pac")), "grid_charge": _bool(settings.get(f"time{n}on")),
                      "discharge": _bool(settings.get(_sell_key(settings, n))), "generator": _bool(settings.get(f"genTime{n}on"))})  # fmt: skip
    mode = _int(settings.get("sysWorkMode"))
    main = {k: settings.get(k) for k in GLOBAL if k in settings}
    return {"slots": slots, "mode": MODES.get(mode) if mode is not None else None, "settings": main,
            "days": [d[:3] for d in DAYS if _bool(settings.get(d))], "remote_control": _bool(settings.get("allowRemoteControl")),
            "writable": {"slots": len([k for k in settings if k.startswith("cap")]) >= 6}}  # fmt: skip


def _mins(t: str) -> int:
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def check(
    settings: dict[str, Any], changes: list[dict[str, Any]], max_power_w: int = 5000
) -> dict[str, Any]:
    """Apply slot changes [{n, start?, target_soc?, power_w?, grid_charge?, discharge?}] to the settings and return {updates
    (the setting keys changed), payload (the whole timer group to send)}. Raises ValueError for anything unsafe: a slot
    outside 1-6, a time that is not HH:MM, a target outside 0-100, power outside 0 to the limit, or slots out of time order."""
    if not changes:
        raise ValueError("nothing to change")
    if not view(settings)["writable"]["slots"]:
        raise ValueError("the inverter did not report its six timer slots, so they are not changed")
    updates: dict[str, Any] = {}
    for ch in changes:
        n = _int(ch.get("n"))
        if n not in SLOTS:
            raise ValueError("a slot is 1 to 6")
        for field, key in (
            ("start", f"sellTime{n}"),
            ("target_soc", f"cap{n}"),
            ("power_w", f"sellTime{n}Pac"),
            ("grid_charge", f"time{n}on"),
            ("discharge", _sell_key(settings, n)),
            ("generator", f"genTime{n}on"),
        ):
            if field not in ch or ch[field] is None:
                continue
            v = ch[field]
            if field == "start":
                if not isinstance(v, str) or not TIME.match(v):
                    raise ValueError(f"slot {n}: the start is a time such as 07:30")
            elif field == "target_soc":
                if _int(v) is None or not 0 <= int(float(v)) <= 100:
                    raise ValueError(f"slot {n}: the charge target is 0 to 100%")
                v = int(float(v))
            elif field == "power_w":
                if _int(v) is None or not 0 <= int(float(v)) <= max_power_w:
                    raise ValueError(f"slot {n}: the power is 0 to {max_power_w} W")
                v = int(float(v))
            else:
                if not isinstance(v, bool):
                    raise ValueError(f"slot {n}: {field} is true or false")
                v = int(v)
            if str(settings.get(key)) != str(v):
                updates[key] = v
    if not updates:
        raise ValueError("that is what the inverter already has")
    merged = {**settings, **updates}
    starts = [_mins(str(merged.get(f"sellTime{n}") or "00:00")) for n in SLOTS]
    if any(a > b for a, b in itertools.pairwise(starts)):
        raise ValueError(
            "the slots must be in time order: each starts at or after the one before (only slot 6 runs past midnight)"
        )
    payload = {k: merged[k] for k in TIMER_GROUP if k in merged}
    payload["sn"] = settings.get("sn") or merged.get("sn")
    return {"updates": updates, "payload": payload}


def confirmed(settings: dict[str, Any], updates: dict[str, Any]) -> bool:
    """Whether a fresh read shows the inverter now has what was written (a cloud 'success' alone does not mean it applied)."""
    return all(str(settings.get(k)) == str(v) for k, v in updates.items())
