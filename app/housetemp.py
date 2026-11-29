"""The whole-house temperature: many room sensors combined into one reading, with how far each is trusted. Pure.

A sensor says: its id, name, °C, how old the reading is (minutes), and whether it sits in a running air conditioner. How
each counts:

- A sensor in a **running** unit reads the air that unit is making, not the room, so it counts for `running_weight`
  (default 0.4) of an idle one. A unit that is off reads the room as it is, and counts in full.
- Sensors you add (Home Assistant) count by the weight you tag them with (default 1; 0.5 to 2).
- A reading older than `stale_min` (default 45 minutes), or outside 5 to 35 °C, is left out.
- A sensor more than `outlier_c` (default 4 °C) from the median of the others counts for a quarter: one odd reading cannot
  move the house.
- A sensor that is offline may be replaced by what it usually reads at this hour (app/sensorhealth.py), at half weight and
  marked estimated, so one dead battery does not stop the house temperature.
- Fewer than `min_sensors` (default 2) usable readings gives no whole-house temperature: one room is not the house.

- A sensor can say where it is (`floor`, `area`), and carry an `offset_c` (this sensor reads 1 °C warm: -1). Sensors in the
  same room count as one room, at the weight of the heaviest of them, so a room with three sensors does not outvote one
  with a single sensor. A sensor with no room counts as a room of its own.

The answer is the weighted mean of the rooms (each room is the weighted mean of its sensors), with the readings used and
left out and why, so the page can say how it got there. It also reports each room and each floor.
"""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Any

DEFAULTS: dict[str, float] = {
    "running_weight": 0.4,
    "stale_min": 45,
    "outlier_c": 4.0,
    "min_sensors": 2,
}


@dataclass
class Sample:
    id: str
    name: str
    c: float | None
    age_min: float = 0.0
    running: bool = False
    weight: float = 1.0
    source: str = ""
    area: str = ""  # the room, as Home Assistant has it
    floor: str = ""
    offset_c: float = 0.0  # added to the reading
    estimate: str = (
        ""  # set when the reading is a stand-in for an offline sensor: what it is based on
    )


def combine(samples: list[Sample], opts: dict[str, Any] | None = None) -> dict[str, Any]:
    o = {**DEFAULTS, **(opts or {})}
    used: list[dict[str, Any]] = []
    left: list[dict[str, str]] = []
    ok: list[Sample] = []
    for s in samples:
        if s.c is None:
            left.append({"name": s.name, "why": "no reading"})
        elif s.age_min > float(o["stale_min"]):
            left.append({"name": s.name, "why": f"last heard {s.age_min:.0f} min ago"})
        elif not 5.0 <= s.c <= 35.0:
            left.append({"name": s.name, "why": f"{s.c:.1f}°C is not a room temperature"})
        elif s.weight <= 0:
            left.append({"name": s.name, "why": "weight is 0"})
        else:
            ok.append(s)
    mid = median([s.c for s in ok]) if ok else None  # type: ignore[type-var]
    rooms: dict[str, dict[str, Any]] = {}
    for s in ok:
        w, notes = s.weight, []
        if s.running:
            w *= float(o["running_weight"])
            notes.append("running: counts less")
        if len(ok) >= 3 and abs(s.c - mid) > float(o["outlier_c"]):  # type: ignore[operator]
            w *= 0.25
            notes.append(f"{abs(s.c - mid):.1f}°C from the others")  # type: ignore[operator]
        if s.offset_c:
            notes.append(f"{s.offset_c:+.1f}°C correction")
        if s.estimate:
            notes.append(s.estimate)
        key = f"{s.floor}/{s.area}" if s.area else f"sensor/{s.id}"
        r = rooms.setdefault(
            key,
            {"area": s.area or s.name, "floor": s.floor, "wc": 0.0, "w": 0.0, "n": 0, "top": 0.0},
        )
        r["wc"] += (s.c + s.offset_c) * w  # type: ignore[operator]
        r["w"] += w
        r["n"] += 1
        r["top"] = max(r["top"], w)
        used.append({"name": s.name, "c": round(s.c + s.offset_c, 1), "weight": round(w, 2), "note": "; ".join(notes),  # type: ignore[operator]
                     "area": s.area, "floor": s.floor})  # fmt: skip
    room_rows = [{"area": r["area"], "floor": r["floor"], "c": round(r["wc"] / r["w"], 1), "weight": round(r["top"], 2),
                  "sensors": r["n"]} for r in rooms.values() if r["w"] > 0]  # fmt: skip
    floors: dict[str, list[dict[str, Any]]] = {}
    for r in room_rows:
        if r["floor"]:
            floors.setdefault(r["floor"], []).append(r)
    floor_rows = [{"floor": f, "c": round(sum(x["c"] * x["weight"] for x in rs) / sum(x["weight"] for x in rs), 1),
                   "rooms": len(rs)} for f, rs in floors.items()]  # fmt: skip
    extra = {
        "rooms": room_rows,
        "floors": floor_rows,
        "estimated": [u["name"] for u in used if "estimated" in u["note"]],
    }
    wsum = sum(r["weight"] for r in room_rows)
    if len(ok) < int(o["min_sensors"]) or wsum <= 0:
        return {
            "c": None,
            "used": used,
            "left_out": left,
            **extra,
            "why": f"{len(ok)} usable sensor{'s' if len(ok) != 1 else ''}; at least {int(o['min_sensors'])} are needed",
        }
    return {
        "c": round(sum(r["c"] * r["weight"] for r in room_rows) / wsum, 1),
        "used": used,
        "left_out": left,
        **extra,
        "why": f"{len(room_rows)} rooms from {len(ok)} sensors, weighted by whether each room's unit is running and how far each is from the rest",
    }
