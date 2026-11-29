"""The planner's outlook (/v1/planner/outlook): where things stand now, what is expected today and tomorrow, what is worth
moving and when (or one plain reason why nothing is), and the saving that is expected, kept per day so it can be added up
by week, month and year (/v1/planner/savings). The saving is anticipated, never measured. Shadow: nothing here acts."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import text

from app import loads as L
from app.auth import require_token
from app.config import get_settings
from app.jobs import tracked
from app.modules.planner import charge, loadplan
from app.modules.planner import outlook as O

log = logging.getLogger("wa.planner.outlook")
router = APIRouter(prefix="/v1/planner", tags=["planner"], dependencies=[Depends(require_token)])


async def rate_slots(
    engine: Any, now: datetime, tz: ZoneInfo
) -> tuple[list[O.Slot], dict[str, Any] | None]:
    """The half-hour slots from now to the end of tomorrow with their price (a free session you joined is 0), and the
    rate summary for now."""
    from app.modules.octopus import rates as R
    from app.modules.octopus import sessions as sess
    from app.modules.octopus import store as estore
    from app.modules.octopus import summary as esum

    tariff, periods = await estore.load(engine, now)
    if not periods:
        return [], None
    free = [
        (r["start_at"], r["end_at"])
        for r in sess.free_rows(await estore.load_sessions(engine))
        if r.get("joined")
    ]
    end = datetime.combine(now.astimezone(tz).date() + timedelta(days=2), datetime.min.time(), tz)
    out: list[O.Slot] = []
    for p in R.slice_half_hours(periods):
        if p.end <= now or p.start >= end:
            continue
        start = max(p.start, now)
        pence = 0.0 if any(a <= p.start and p.end <= b for a, b in free) else float(p.pence)
        out.append(O.Slot(start, p.end, pence))
    return out, esum.summarise(tariff, periods, now)


async def needs(
    engine: Any, n: charge.Now, info: dict[str, Any], tz: ZoneInfo, now: datetime
) -> tuple[list[O.Need], list[dict[str, str]]]:
    st = n.settings
    out: list[O.Need] = []
    idle: list[dict[str, str]] = []
    plugged = n.status not in charge.UNPLUGGED and n.status is not None
    kwh = 0.0
    if (
        info.get("vehicle")
        and n.soc is not None
        and n.soc < n.target
        and plugged
        and n.mode != "off"
    ):
        async with engine.connect() as conn:
            row = (
                await conn.execute(
                    text("SELECT battery_kwh, soh_percent FROM vehicle WHERE id = :i"),
                    {"i": info["vehicle"]},
                )
            ).first()
        if row and row[0]:
            kwh = (n.target - n.soc) / 100 * float(row[0]) * float(row[1] or 100) / 100
    if kwh > 0:
        out.append(
            O.Need("car", "Car", kwh, float(st["car_kw"]), f"{n.soc:.0f}% of {n.target:.0f}%")
        )
    else:
        idle.append(
            {
                "id": "car",
                "name": "Car",
                "why": "is not plugged in"
                if not plugged
                else (
                    f"is already charged ({n.soc:.0f}% of its {n.target:.0f}% target)"
                    if n.soc is not None and n.soc >= n.target
                    else "is off"
                    if n.mode == "off"
                    else "level is not known"
                ),
            }
        )
    ctx = {
        "now": now.astimezone(tz),
        "settings": st,
        "cheap": n.cheap,
        "free": n.free,
        "solar_spare": False,
    }
    for ld in await loadplan.gather_loads(engine, ctx):
        need = float(ld.extra.get("need_kwh") or 0.0)
        if need > 0 and ld.enabled:
            spec = ld.extra.get("quiet_spec")
            out.append(
                O.Need(
                    ld.id,
                    ld.name,
                    need,
                    float(ld.min_kw or ld.wants_kw or 1.0),
                    ld.why,
                    (lambda t, spec=spec: L.quiet_now(spec, t.astimezone(tz))) if spec else None,
                )
            )
        else:
            idle.append(
                {
                    "id": ld.id,
                    "name": ld.name,
                    "why": str(ld.extra.get("idle_why") or ld.why or "needs nothing"),
                }
            )
    return out, idle


async def now_block(
    engine: Any, redis: Any, n: charge.Now, rate: dict[str, Any] | None
) -> dict[str, Any]:
    """Where things stand: charge levels, the rate, and what is expected (solar, the evening's demand)."""
    out: dict[str, Any] = {"battery_soc": n.battery_soc, "car_soc": n.soc, "car_target": n.target, "car_status": n.status,
                           "rate": ({"pence": rate["now"]["pence"], "band": rate["now"]["band"], "next": rate.get("next")} if rate and rate.get("now") else None)}  # fmt: skip
    try:
        from app.modules.solar.api import summary as solar

        s = await solar(engine)
        out["solar_today_kwh"], out["solar_tomorrow_kwh"] = (
            s.get("today_kwh"),
            s.get("tomorrow_kwh"),
        )
        out["solar_today_hours"], out["solar_tomorrow_hours"] = (
            s.get("today_hours"),
            s.get("tomorrow_hours"),
        )
        out["solar_power_now_w"] = s.get("power_now_w")
    except Exception:  # noqa: BLE001 - optional
        out["solar_today_kwh"] = out["solar_tomorrow_kwh"] = None
    try:  # the evening's expected use, from the cached demand report (never recomputed here)
        from app.modules.planner.api import DEMAND_KEY

        raw = await redis.get(DEMAND_KEY) if redis is not None else None
        d = json.loads(raw) if raw else {}
        out["evening_demand_kwh"] = (
            (d.get("tomorrow") or {}).get("kwh")
            if isinstance(d.get("tomorrow"), dict)
            else d.get("tomorrow")
        )
    except Exception:  # noqa: BLE001
        out["evening_demand_kwh"] = None
    return out


async def house_block(engine: Any) -> dict[str, Any]:
    """The hot water tank, the house and the outside, for the gauges and the flow picture. Each is None when unknown."""
    out: dict[str, Any] = {
        "tank_c": None, "tank_target_c": None, "house_c": None, "house_target_c": None,
        "outdoor_c": None, "hot_water_cop": None,
    }  # fmt: skip
    try:
        from app.modules.ecodan import control
        from app.modules.ecodan.api import latest

        async with engine.connect() as conn:
            units, st = await latest(conn), await control.settings(conn)
        if units and units[0].get("tank_c") is not None:
            out["tank_c"] = float(units[0]["tank_c"])
        out["tank_target_c"] = float(st["cheap_tank_c"])
        out["hot_water_cop"] = float(st["hot_water_cop"])
        out["house_target_c"] = float(st["house_target_c"])
        h = await control.house_temp(engine, st)
        out["house_c"] = h.get("c")
    except Exception:
        log.debug("house block", exc_info=True)
    out["outdoor_c"] = await loadplan.outdoor_c(engine)
    return out


async def compute(engine: Any, redis: Any) -> dict[str, Any]:
    from app.modules.planner import api

    tz = ZoneInfo(get_settings().local_tz)
    now = datetime.now(UTC)
    n, info = await api.gather(engine, redis)
    slots, rate = await rate_slots(engine, now, tz)
    nd, idle = await needs(engine, n, info, tz, now)
    min_p = float(n.settings.get("min_saving_p", 30))
    out = O.build(now, slots, nd, idle, min_p, tz)
    out["now"] = await now_block(engine, redis, n, rate)
    out["now"].update(await house_block(engine))
    out["slots"] = [
        {"start": x.start.isoformat(), "end": x.end.isoformat(), "pence": x.pence} for x in slots
    ]
    out["acting"] = bool(n.settings.get("act"))
    out["computed_at"] = now.isoformat()
    return out


@router.get("/outlook")
async def outlook(request: Request) -> dict[str, Any]:
    """Now, expected, and for today and tomorrow either what is worth moving (what, when, how much, the saving) or the
    plain reason nothing is."""
    return await compute(request.app.state.engine, request.app.state.redis)


async def record(engine: Any, out: dict[str, Any]) -> int:
    """Keep each day's anticipated saving per load. Tomorrow's estimate is replaced each time; today's only grows, since
    the hours already gone no longer count in the outlook."""
    rows = 0
    async with engine.begin() as conn:
        for label, d in out["days"].items():
            per: dict[str, list[float]] = {}
            for s in d["shifts"]:
                x = per.setdefault(s["load"], [0.0, 0.0])
                x[0] += s["kwh"]
                x[1] += s.get("saving_p", 0.0)
            if not per:
                per = {"all": [0.0, 0.0]} if label == "tomorrow" else {}
            if label == "tomorrow":  # a changed outlook may drop loads: clear the day first
                await conn.execute(
                    text("DELETE FROM planner_saving WHERE day = :d"), {"d": d["date"]}
                )
            for load, (kwh, p) in per.items():
                await conn.execute(text(
                    "INSERT INTO planner_saving (day, load, kwh, anticipated_p, updated_at) VALUES (CAST(:d AS date), :l, :k, :p, now()) "
                    "ON CONFLICT (day, load) DO UPDATE SET kwh = GREATEST(planner_saving.kwh, EXCLUDED.kwh) , "
                    "anticipated_p = GREATEST(planner_saving.anticipated_p, EXCLUDED.anticipated_p), updated_at = now()"),
                    {"d": d["date"], "l": load, "k": kwh, "p": p})  # fmt: skip
                rows += 1
    return rows


async def outlook_job(ctx: dict[str, Any]) -> Any:
    """Every 30 minutes: work out the outlook and keep the day's anticipated saving."""

    async def run() -> dict[str, Any]:
        out = await compute(ctx["engine"], ctx["redis"])
        return {
            "rows": await record(ctx["engine"], out),
            "today_p": out["days"]["today"]["saving_p"],
            "tomorrow_p": out["days"]["tomorrow"]["saving_p"],
        }

    return await tracked(ctx["engine"], "planner_outlook", run)


@router.get("/live")
async def live(request: Request) -> dict[str, Any]:
    """What is happening now, for the flow picture: the inverter's power flows, the stores and the efficiencies (the
    battery's and the car's are assumptions, shown as such; the heat pump's is the one set on the Air conditioning page)."""
    from app.modules import registry

    engine = request.app.state.engine
    inv = None
    prov = registry.provider("inverter.now")
    if prov:
        try:
            inv = await prov(engine)
        except Exception:
            log.debug("inverter.now", exc_info=True)
    out = await compute(engine, request.app.state.redis)
    return {
        "inverter": inv
        and {k: inv.get(k) for k in ("pv_w", "grid_w", "battery_w", "load_w", "soc", "age_min")},
        "now": out["now"],
        "days": out["days"],
        "idle": out["idle"],
        "efficiency": {"battery": 0.92, "car": 0.89, "assumed": ["battery", "car"]},
        "computed_at": out["computed_at"],
    }


PERIODS = {"day": "day", "week": "week", "month": "month", "year": "year"}


@router.get("/savings")
async def savings(
    request: Request,
    period: str = Query("month", pattern="^(day|week|month|year)$"),
    count: int = Query(12, ge=1, le=60),
) -> dict[str, Any]:
    """What the planner expected to save (pence) in each day, week, month or year, newest first, and by load. Anticipated
    from the prices and what each load needed; the bill is the measure of what really happened."""
    unit = PERIODS[period]
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT date_trunc(:u, day::timestamp)::date AS start, load, sum(anticipated_p) AS p, sum(kwh) AS kwh FROM planner_saving "
            "GROUP BY 1, 2 ORDER BY 1 DESC"), {"u": unit})).all()  # fmt: skip
    by: dict[str, dict[str, Any]] = {}
    for start, load, p, kwh in rows:
        d = by.setdefault(
            start.isoformat(),
            {"start": start.isoformat(), "anticipated_p": 0.0, "kwh": 0.0, "by_load": {}},
        )
        d["anticipated_p"] += float(p)
        d["kwh"] += float(kwh)
        d["by_load"][load] = round(float(p), 1)
    series = [
        {**v, "anticipated_p": round(v["anticipated_p"], 1), "kwh": round(v["kwh"], 1)}
        for v in list(by.values())[:count]
    ]
    return {"period": period, "series": series, "anticipated": True}
