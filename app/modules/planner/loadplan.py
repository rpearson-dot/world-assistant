"""The planner's view of every flexible load, in shadow: the car and the house battery (which the planner knows
itself) and whatever other modules offer at `planner.loads` (hot water, air conditioning, ...), shared by floors then
weights within what the window and the mains limit allow. Nothing here acts; it is logged with each decision."""

from __future__ import annotations

import inspect
import logging
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from app import loads as L
from app.config import get_settings
from app.modules import registry
from app.modules.planner import charge

log = logging.getLogger("wa.planner.loads")


async def outdoor_c(engine: Any) -> float | None:
    """The temperature now, from the weather module when it is on."""
    try:
        from app.modules.weather.api import home, rows_between

        now = datetime.now(UTC)
        async with engine.connect() as conn:
            h = await home(conn)
            rows = (
                await rows_between(
                    conn,
                    h[0],
                    now.replace(minute=0, second=0, microsecond=0),
                    now.replace(minute=59),
                )
                if h
                else []
            )
        return float(rows[0]["temp_c"]) if rows and rows[0].get("temp_c") is not None else None
    except Exception:  # noqa: BLE001 - no weather module or data: unknown counts as cold
        return None


def car_load(n: charge.Now, st: dict[str, Any], temp_c: float | None) -> L.Load:
    plugged = n.status not in charge.UNPLUGGED and n.status is not None
    need = plugged and n.mode != "off" and (n.soc is None or n.soc < n.target)
    floor = (
        float(st["car_kw"]) if need and n.low_on and n.soc is not None and n.soc < n.low else 0.0
    )
    w = L.car_weight(
        float(st["weight_car"]),
        temp_c,
        n.soc,
        float(st["cold_below_c"]),
        float(st["taper_from_soc"]),
        n.target,
        float(st["warm_factor_pct"]) / 100,
    )
    why = (
        (f"{n.soc:.0f}% of {n.target:.0f}%" if n.soc is not None else "level not known")
        if need
        else ("not plugged in" if not plugged else "at target or off")
    )
    return L.Load(
        "car",
        "Car",
        wants_kw=float(st["car_kw"]) if need else 0.0,
        floor_kw=floor,
        weight=w,
        min_kw=float(st["car_kw"]),
        running_kw=n.car_w / 1000,
        why=why,
        extra={"temp_c": temp_c},
    )  # the charger starts or stops: no part power


def battery_load(n: charge.Now, st: dict[str, Any]) -> L.Load:
    soc = n.battery_soc
    need = soc is not None and soc < 98
    return L.Load(
        "battery",
        "House battery",
        wants_kw=float(st["inverter_kw"]) if need else 0.0,
        weight=float(st["weight_battery"]),
        why=f"{soc:.0f}%" if soc is not None else "level not known",
    )


async def gather_loads(engine: Any, ctx: dict[str, Any]) -> list[L.Load]:
    out: list[L.Load] = []
    for mid, fn in registry.provided("planner.loads"):
        try:
            got = fn(engine, ctx)
            got = await got if inspect.isawaitable(got) else got
            out += list(got or [])
        except Exception:
            log.warning("module %s: planner.loads failed", mid, exc_info=True)
    return out


async def build(engine: Any, n: charge.Now, info: dict[str, Any]) -> dict[str, Any]:
    st = n.settings
    tz = ZoneInfo(get_settings().local_tz)
    local = datetime.now(UTC).astimezone(tz)
    temp = await outdoor_c(engine)
    loads = [car_load(n, st, temp), battery_load(n, st)]
    solar_kw = max(0.0, (n.export_w or 0.0) / 1000) if (n.battery_soc or 0) >= 98 else 0.0
    ctx = {
        "now": local,
        "temp_c": temp,
        "settings": st,
        "cheap": n.cheap,
        "free": n.free,
        "solar_spare": solar_kw > 0,
    }
    for ld in await gather_loads(engine, ctx):
        ld.quiet = (
            ld.quiet
            or bool(ld.extra.get("quiet_spec"))
            and L.quiet_now(ld.extra["quiet_spec"], local)
        )
        loads.append(ld)
    cap = L.mains_cap_kw(
        float(st["mains_fuse_a"]), float(st["mains_margin_pct"]), phases=int(st["phases"])
    )
    house_w = 0.0  # fixed use is not measured here yet; the cap is the planning margin
    extra, why = L.window_kw(bool(n.cheap), bool(n.free), solar_kw, cap - house_w)
    shares = L.allocate(loads, extra, cap)
    total = sum(s.kw for s in shares.values())
    return {"window": why, "extra_kw": round(extra, 2), "cap_kw": cap, "total_kw": round(total, 2),
            "from_grid_kw": round(max(0.0, total - float(st["inverter_kw"]) if not (n.free or n.cheap) else total), 2),
            "temp_c": temp, "loads": L.summary(loads, shares)}  # fmt: skip
