"""Air conditioners as flexible loads for the planner (shadow). Each unit has its own settings, or inherits them from a
named group (several units can share one): a temperature below which it always warms the room and one above which it always cools it, quiet hours, whether it may pre-heat or pre-cool, and its
draw. A unit's own value beats its group's, which beats the default.

Quiet hours are the point: the plan finishes before them and holds through them, so a unit never starts by itself while
someone sleeps. The one exception: when its room is below the warm-below or above the cool-above temperature it may run at its quietest, if `quiet_override` is on (the page notifies).
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text

from app import loads as L

KEY = "airstage.loads"
HYSTERESIS_C = 0.5
DEFAULTS: dict[str, Any] = {"floor_c": 16.0, "ceiling_c": 27.0, "pre_heat": False, "pre_cool": False, "draw_kw": 1.0, "quiet": [],
                            "quiet_override": False, "weight": None, "group": "", "automation": True,
                            "comfort_low_c": None, "comfort_high_c": None}  # fmt: skip


def effective(conf: dict[str, Any], uid: str) -> dict[str, Any]:
    """The settings that apply to one unit: default, then its group, then its own. Pure."""
    own = (conf.get("units") or {}).get(uid) or {}
    grp = (conf.get("groups") or {}).get(own.get("group") or "") or {}
    out = dict(DEFAULTS)
    for layer in (grp, own):
        out.update({k: v for k, v in layer.items() if v is not None and k in DEFAULTS})
    out["group"] = own.get("group") or ""
    return out


async def settings(conn: Any) -> dict[str, Any]:
    v = (
        await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": KEY})
    ).scalar()
    v = json.loads(v) if isinstance(v, str) else v
    return {"units": {}, "groups": {}, **(v or {})}


def unit_load(
    uid: str,
    name: str,
    st: dict[str, Any] | None,
    eff: dict[str, Any],
    weight: float,
    now: Any,
    cheap: bool,
    free: bool,
    solar: bool,
) -> L.Load | None:
    """One unit as a load, or None when there is nothing to plan (no reading, or off with no pre-heat/cool in play). Pure."""
    if not eff.get("automation", True):
        return None  # automation is off for this unit (or its room): the plan never counts on it or starts it
    if not st or st.get("indoor_c") is None:
        return None
    indoor, mode = float(st["indoor_c"]), (st.get("mode") or "").lower()
    quiet = L.quiet_now(eff["quiet"], now)
    cold = indoor < float(eff["floor_c"])
    hot = indoor > float(eff["ceiling_c"])
    cheap_now = cheap or free or solar
    lo, hi = eff.get("comfort_low_c"), eff.get("comfort_high_c")
    if lo is not None or hi is not None:
        # The room's comfortable range decides: just outside it the unit runs only as part of energy shifting (cheap or
        # spare power); past the unit's own floor or ceiling (`cold`, `hot` below) it runs whatever the cost.
        # A unit already running keeps going until the room is half a degree inside the range: a dead band, so it does not
        # stop and start at the edge (short-cycling wears a compressor and is noisy).
        back = HYSTERESIS_C if st.get("power") else 0.0
        pre = cheap_now and (
            (lo is not None and indoor < float(lo) + back and mode in ("heat", "auto", ""))
            or (hi is not None and indoor > float(hi) - back and mode in ("cool", "auto", ""))
        )
    else:
        pre = cheap_now and (
            (eff["pre_heat"] and mode in ("heat", "auto", ""))
            or (eff["pre_cool"] and mode in ("cool", "auto"))
        )
    wants = float(eff["draw_kw"]) if (st.get("power") or cold or hot or pre) else 0.0
    # Below the floor a unit has a floor share; quiet hours hold it unless the override allows it to run quietly.
    need = cold or hot
    floor = float(eff["draw_kw"]) if need and (not quiet or eff["quiet_override"]) else 0.0
    why = (
        f"{indoor:.1f}°C, above {eff['ceiling_c']:.0f}°C so it cools"
        if hot
        else f"{indoor:.1f}°C, below {eff['floor_c']:.0f}°C so it warms"
        if cold
        else f"{indoor:.1f}°C, outside the room's comfortable {lo or '–'} to {hi or '–'}°C: only on cheap or spare power"
        if (lo is not None and indoor < float(lo)) or (hi is not None and indoor > float(hi))
        else f"{indoor:.1f}°C, between {eff['floor_c']:.0f}° and {eff['ceiling_c']:.0f}°C"
    ) + (" (quiet hours)" if quiet else "")
    return L.Load(f"ac_{uid}", name, wants_kw=wants, floor_kw=floor, weight=float(eff["weight"] or weight), min_kw=float(eff["draw_kw"]),
                  running_kw=float(eff["draw_kw"]) if st.get("power") else 0.0, quiet=quiet and not (need and eff["quiet_override"]),
                  why=why, extra={"unit": uid})  # fmt: skip


async def provider(engine: Any, ctx: dict[str, Any]) -> list[L.Load]:
    from app.modules.airstage import api

    async with engine.connect() as conn:
        us, last, conf = await api.units(conn), await api.latest(conn), await settings(conn)
    from app import rooms

    try:
        room_quiet = await rooms.quiet_by_device(engine)
    except Exception:  # noqa: BLE001 - no rooms table yet or none synced: units just use their own quiet hours
        room_quiet = {}
    try:
        hands_off = await rooms.automation_off_by_device(engine)
    except Exception:  # noqa: BLE001 - as above: no rooms yet, so every unit follows its own setting
        hands_off = set()
    try:
        comfort = await rooms.comfort_by_device(engine)
    except Exception:  # noqa: BLE001 - as above: no range for any unit
        comfort = {}
    weight = float((ctx.get("settings") or {}).get("weight_aircon", 20))
    solar = bool(ctx.get("solar_spare"))
    out = []
    for u in us:
        eff = effective(conf, u["id"])
        if not eff.get("quiet"):  # a unit's own quiet hours win; otherwise its room's
            eff = {**eff, "quiet": room_quiet.get(f"world_assistant_aircon_{u['id']}", [])}
        lo_hi = comfort.get(f"world_assistant_aircon_{u['id']}")
        if lo_hi:  # the room's comfortable range, unless the unit has one of its own
            eff = {**eff, "comfort_low_c": eff.get("comfort_low_c") if eff.get("comfort_low_c") is not None else lo_hi[0],
                   "comfort_high_c": eff.get("comfort_high_c") if eff.get("comfort_high_c") is not None else lo_hi[1]}
        if f"world_assistant_aircon_{u['id']}" in hands_off:
            eff = {**eff, "automation": False}
        ld = unit_load(u["id"], u["name"], (last.get(u["id"]) or {}).get("state"), eff, weight, ctx["now"],
                       bool(ctx.get("cheap")), bool(ctx.get("free")), solar)  # fmt: skip
        if ld:
            out.append(ld)
    return out


async def house_temps(engine: Any) -> list[Any]:
    """Each unit's room temperature as a sample toward the whole-house temperature (`house.temps`). A unit that is running
    is marked so its reading counts for less: it senses the air it is making."""
    from datetime import UTC, datetime

    from app.housetemp import Sample
    from app.modules.airstage import api

    async with engine.connect() as conn:
        us, last = await api.units(conn), await api.latest(conn)
    out = []
    for u in us:
        info = last.get(u["id"]) or {}
        st, at = info.get("state"), info.get("good_at")
        out.append(Sample(f"ac_{u['id']}", u["name"], st.get("indoor_c") if st else None,
                          (datetime.now(UTC) - at).total_seconds() / 60 if at else 9999.0,
                          bool(st and st.get("power") and (st.get("mode") or "") in ("heat", "cool", "auto", "dry")), 1.0, "air conditioner"))  # fmt: skip
    return out
