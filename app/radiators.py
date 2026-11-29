"""Radiator valves (thermostatic radiator valves in Home Assistant, as climate entities): what each reports, and how far
to open or ease it so a room holds its target. Pure.

A valve sleeps between wake-ups (Z-Wave ones can take minutes to hear a new target) and measures beside the radiator, so
it reads warm. And a heat pump system is slow and steady, so fine control would only add noise. So: judge the room by
the room's own sensors, move a valve rarely and coarsely (whole degrees), and never faster than `min_gap_min`. Radiators ignore quiet hours: a noisy valve needs maintenance."""

from __future__ import annotations

from datetime import UTC, datetime
from statistics import median
from typing import Any

from app import sensorhealth as SH

# A heat pump runs a low, steady flow and answers slowly, so valves are moved coarsely: three states, an hour apart.
DEFAULTS: dict[str, Any] = {"on": False, "swing_c": 2.0, "dead_c": 0.5, "min_gap_min": 60.0, "max_c": 26.0,
                            "min_c": 8.0, "stale_min": 60.0}  # fmt: skip


def valves_from(
    states: list[dict[str, Any]],
    entities: list[dict[str, Any]],
    devices: list[dict[str, Any]],
    areas: list[dict[str, Any]],
    floors: list[dict[str, Any]],
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Every Home Assistant climate entity that is not one of World Assistant's own (unique id wa_...), with its room,
    floor, current and target temperature, what it is doing, and its battery. Pure."""
    now = now or datetime.now(UTC)
    ent = {e["entity_id"]: e for e in entities}
    dev = {d["id"]: d for d in devices}
    area = {a["area_id"]: a for a in areas}
    floor = {f["floor_id"]: f for f in floors}
    by = {s.get("entity_id", ""): s for s in states}
    out = []
    for st in states:
        eid = st.get("entity_id", "")
        if not eid.startswith("climate."):
            continue
        reg = ent.get(eid) or {}
        if reg.get("disabled_by") or str(reg.get("unique_id") or "").startswith("wa_"):
            continue
        a = st.get("attributes") or {}
        area_id = reg.get("area_id") or (dev.get(reg.get("device_id")) or {}).get("area_id")
        ar = area.get(area_id) or {}
        fl = floor.get(ar.get("floor_id")) or {}
        b = SH.battery_of(eid, by, entities)
        age = None
        if st.get("last_updated"):
            age = round(
                (now - datetime.fromisoformat(str(st["last_updated"]))).total_seconds() / 60, 1
            )

        def num(v: Any) -> float | None:
            try:
                return round(float(v), 1)
            except (TypeError, ValueError):
                return None

        out.append({"entity": eid, "name": a.get("friendly_name") or eid, "state": st.get("state"),
                    "device_id": reg.get("device_id") or "", "area_id": area_id or "", "area": ar.get("name") or "", "floor": fl.get("name") or "",
                    "current_c": num(a.get("current_temperature")), "target_c": num(a.get("temperature")),
                    "action": a.get("hvac_action"), "min_c": num(a.get("min_temp")), "max_c": num(a.get("max_temp")),
                    "battery_pct": b.level if b else None, "battery_low": bool(b and (b.low or (b.level is not None and b.level <= 10))),
                    "age_min": age})  # fmt: skip
    return sorted(out, key=lambda v: (v["floor"], v["area"], v["name"]))


def thermostat_readings(
    states: list[dict[str, Any]],
    entities: list[dict[str, Any]],
    devices: list[dict[str, Any]],
    areas: list[dict[str, Any]],
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """The room temperatures World Assistant's own climate entities report (the Nest, the air conditioners): each
    {entity, name, c, age_min, area}. They are left out of the valves, so they are read here as room sensors. Pure."""
    now = now or datetime.now(UTC)
    ent = {e["entity_id"]: e for e in entities}
    dev = {d["id"]: d for d in devices}
    area = {a["area_id"]: a for a in areas}
    out = []
    for st in states:
        eid = st.get("entity_id", "")
        reg = ent.get(eid) or {}
        if not eid.startswith("climate.") or reg.get("disabled_by"):
            continue
        if not str(reg.get("unique_id") or "").startswith("wa_"):
            continue
        a = st.get("attributes") or {}
        try:
            c = round(float(a.get("current_temperature")), 1)
        except (TypeError, ValueError):
            continue
        area_id = reg.get("area_id") or (dev.get(reg.get("device_id")) or {}).get("area_id")
        seen = st.get("last_reported") or st.get("last_updated")
        age = round((now - datetime.fromisoformat(str(seen))).total_seconds() / 60, 1) if seen else None
        out.append({"entity": eid, "name": a.get("friendly_name") or eid, "c": c, "age_min": age,
                    "area": (area.get(area_id) or {}).get("name") or ""})  # fmt: skip
    return out


def room_temp(readings: list[dict[str, Any]], stale_min: float = 60.0) -> float | None:
    """A room's temperature from its sensors' readings ({c, age_min}): the median of the fresh ones. None when none is."""
    cs = [
        r["c"]
        for r in readings
        if r.get("c") is not None and (r.get("age_min") is None or r["age_min"] <= stale_min)
    ]
    return round(median(cs), 1) if cs else None


def desired(
    room_c: float | None,
    target_c: float | None,
    valve: dict[str, Any],
    since_change_min: float | None,
    cfg: dict[str, Any] | None = None,
) -> tuple[float | None, str]:
    """(new valve setpoint or None for leave it, why). Three states, not a fine control: a room more than `dead_c` below
    its target opens the valve to the target plus `swing_c`; more than `dead_c` above eases it to the target less
    `swing_c`; within that the valve sits at the target. Whole-degree changes only, within the valve's own limits and
    `max_c`, and never sooner than `min_gap_min` after the last."""
    c = {**DEFAULTS, **(cfg or {})}
    cur = valve.get("target_c")
    if target_c is None:
        return None, "the room has no target"
    if room_c is None:
        return None, "no fresh room temperature"
    if cur is None or valve.get("state") in (None, "unavailable", "unknown"):
        return None, "the valve is not reporting"
    if since_change_min is not None and since_change_min < float(c["min_gap_min"]):
        return None, f"changed {since_change_min:.0f} min ago (valves are slow to answer)"
    err = target_c - room_c
    if err > float(c["dead_c"]):
        want, side = target_c + float(c["swing_c"]), f"{err:.1f} °C below"
    elif err < -float(c["dead_c"]):
        want, side = target_c - float(c["swing_c"]), f"{-err:.1f} °C above"
    else:
        want, side = target_c, "close to"
    lo = max(float(c["min_c"]), float(valve.get("min_c") or c["min_c"]))
    hi = min(float(c["max_c"]), float(valve.get("max_c") or c["max_c"]))
    want = float(round(max(lo, min(hi, want))))
    if abs(want - float(cur)) < 1.0:
        return None, f"already near {cur:g} °C"
    return want, f"room {room_c:.1f} °C is {side} its {target_c:g} °C target"


def lagging(rooms: list[dict[str, Any]], margin_c: float = 0.5) -> list[str]:
    """Names of the rooms more than `margin_c` below their target. Each room: {name, room_c, target_c}. Pure."""
    return [r["name"] for r in rooms if r.get("room_c") is not None and r.get("target_c") is not None
            and r["room_c"] < r["target_c"] - margin_c]  # fmt: skip
