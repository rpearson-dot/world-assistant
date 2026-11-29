"""Energy flow (/v1/energyflow, the Energy → Energy flow tab): where the house's energy came from and went, from Home
Assistant's long-term statistics kept by the hour: solar, the grid in and out, the battery in and out, the house, the car
and the heat pump. Each part is a data source you pick: a Home Assistant energy statistic or, for the car and the heat pump, World Assistant's own record of the charger or the Ecodan. Any left blank is worked out or left out.
The hourly figures are kept so the tariff comparison can use them. Reading only."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import text

from app.auth import require_token
from app.jobs import tracked
from app.modules.energyflow import flow

log = logging.getLogger("wa.energyflow")
router = APIRouter(
    prefix="/v1/energyflow", tags=["energyflow"], dependencies=[Depends(require_token)]
)
KEY = "energyflow.settings"
DEFAULTS: dict[str, Any] = {"statistics": {k: "" for k in flow.KEYS}}
FIRST_DAYS, REFRESH_DAYS = 60, 3
# in place of a Home Assistant statistic: the device's own record in World Assistant (the part it is for, and where it is read)
OWN = {"melcloud": ("heat_pump", "ecodan.energy_hours", "the Heat pump (Ecodan) module"),
       "ocpp": ("car", "ocpp.energy_hours", "the Charger (OCPP) module")}


def _json(v: Any) -> Any:
    return json.loads(v) if isinstance(v, str) else v


async def settings(conn: Any) -> dict[str, Any]:
    v = (
        _json(
            (
                await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": KEY})
            ).scalar()
        )
        or {}
    )
    return {"statistics": {**DEFAULTS["statistics"], **(v.get("statistics") or {})}}


class SettingsIn(BaseModel):
    statistics: dict[str, str] = {}


@router.get("/settings")
async def get_settings_(request: Request) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        return await settings(conn)


@router.put("/settings")
async def put_settings(request: Request, body: SettingsIn) -> dict[str, Any]:
    """Which data source is each part of the flow: a Home Assistant energy statistic, "ocpp" for the car or "melcloud"
    for the heat pump (blank to leave one out)."""
    bad = [k for k in body.statistics if k not in flow.KEYS]
    if bad:
        raise HTTPException(422, f"not a part of the flow: {', '.join(bad)}")
    st = {"statistics": {k: (body.statistics.get(k) or "").strip() for k in flow.KEYS}}
    for k, v in st["statistics"].items():
        if v in OWN and OWN[v][0] != k:
            raise HTTPException(422, f"{v} can only be used for the {OWN[v][0].replace('_', ' ')}")
    async with request.app.state.engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"), {"k": KEY, "v": json.dumps(st)})  # fmt: skip
        await conn.execute(
            text("DELETE FROM energy_hour")
        )  # a changed choice would leave old hours under a new meaning
    return st


@router.get("/statistics")
async def statistics(request: Request) -> dict[str, Any]:
    """Home Assistant's energy statistics (running kWh totals) to choose from."""
    from app.ha_stats import HassError, energy_statistics

    try:
        return {"statistics": await energy_statistics(request.app.state.engine)}
    except HassError as exc:
        raise HTTPException(503, str(exc)) from exc


async def hours(conn: Any, days: int) -> dict[datetime, dict[str, float]]:
    rows = (await conn.execute(text(
        "SELECT hour, key, kwh FROM energy_hour WHERE hour >= now() - make_interval(days => :n) ORDER BY hour"), {"n": days})).all()  # fmt: skip
    out: dict[datetime, dict[str, float]] = {}
    for hour, key, kwh in rows:
        out.setdefault(hour, {})[key] = float(kwh)
    return out


@router.get("")
async def energy_flow(request: Request, days: int = Query(7, ge=1, le=90)) -> dict[str, Any]:
    """Source-to-target links for the last `days` days, and which parts are set up."""
    async with request.app.state.engine.connect() as conn:
        st, hrs = await settings(conn), await hours(conn, days)
    chosen = {k: v for k, v in st["statistics"].items() if v}
    s = flow.summary(flow.totals(hrs))
    s |= {
        "days": days,
        "hours": len(hrs),
        "statistics": st["statistics"],
        "set_up": bool(chosen),
        "text": flow.say(s, days),
    }
    if not chosen:
        s["not_set_up"] = (
            "Choose the data sources for solar, grid, battery and the house on this page"
        )
    return s


@router.get("/history")
async def history(request: Request, days: int = Query(14, ge=2, le=90)) -> dict[str, Any]:
    """Today hour by hour (solar, battery, grid, kWh) and each earlier day's share of the house's power by source."""
    from zoneinfo import ZoneInfo

    from app.config import get_settings

    tz = ZoneInfo(get_settings().local_tz)
    async with request.app.state.engine.connect() as conn:
        hrs = await hours(conn, days)
    today = datetime.now(UTC).astimezone(tz).date()
    by_hour: dict[int, dict[str, float]] = {}
    per_day: dict[str, dict[str, float]] = {}
    for at, h in sorted(hrs.items()):
        local = at.astimezone(tz)
        k = flow.hour_links(h)
        src = {
            s: sum(v for (a, _t), v in k.items() if a == s and _t != "export") for s in flow.SOURCES
        }
        if local.date() == today:
            by_hour[local.hour] = {s: round(v, 3) for s, v in src.items()}
        d = per_day.setdefault(local.date().isoformat(), {s: 0.0 for s in flow.SOURCES})
        for s, v in src.items():
            d[s] += v
    series = []
    for day, d in sorted(per_day.items()):
        tot = sum(d.values())
        series.append({"day": day, **{s: round(v, 2) for s, v in d.items()}, "total": round(tot, 2),
                       "share": {s: (round(100 * v / tot) if tot else 0) for s, v in d.items()}})  # fmt: skip
    return {
        "today": [{"hour": h, **by_hour.get(h, {})} for h in range(24) if h in by_hour],
        "days": series,
    }


@router.post("/refresh")
async def refresh(request: Request) -> dict[str, Any]:
    return await tracked(
        request.app.state.engine, "energyflow_sync", lambda: sync(request.app.state.engine)
    )


async def sync(engine: Any, days: int | None = None) -> dict[str, Any]:
    from app.ha_stats import HassError, hourly_kwh

    async with engine.connect() as conn:
        st = await settings(conn)
        have = (await conn.execute(text("SELECT count(*) FROM energy_hour"))).scalar() or 0
    chosen = {k: v for k, v in st["statistics"].items() if v}
    if not chosen:
        return {"not_set_up": "No data sources chosen yet (Energy → Energy flow)"}
    end = datetime.now(UTC)
    start = end - timedelta(days=days or (REFRESH_DAYS if have else FIRST_DAYS))
    rows: list[dict[str, Any]] = []
    failed: dict[str, str] = {}
    for key, stat in chosen.items():
        try:
            if stat in OWN:  # World Assistant's own record of that device, not a Home Assistant statistic
                from app.modules import registry

                pull = registry.provider(OWN[stat][1])
                if pull is None:
                    failed[key] = f"{OWN[stat][2]} is off"
                    continue
                series = await pull(engine, start, end)
            else:
                series = await hourly_kwh(engine, stat, start, end)
            for at, kwh in series:
                rows.append({"h": at, "k": key, "v": kwh})
        except HassError as exc:
            failed[key] = str(exc)[:100]
            break
        except Exception as exc:  # noqa: BLE001 - one bad statistic must not stop the others
            failed[key] = str(exc)[:100]
    if rows:
        async with engine.begin() as conn:
            await conn.execute(text(
                "INSERT INTO energy_hour (hour, key, kwh) VALUES (:h, :k, :v) "
                "ON CONFLICT (hour, key) DO UPDATE SET kwh = EXCLUDED.kwh"), rows)  # fmt: skip
            await conn.execute(
                text("DELETE FROM energy_hour WHERE hour < now() - interval '800 days'")
            )
    out: dict[str, Any] = {"rows": len(rows), "parts": len(chosen)}
    if failed:
        out["failed"] = failed
    return out


async def energyflow_sync(ctx: dict[str, Any]) -> Any:
    """Each hour: the last few days of the chosen sources (the first time, sixty days)."""
    return await tracked(ctx["engine"], "energyflow_sync", lambda: sync(ctx["engine"]))


async def hours_by_target(engine: Any, days: int) -> list[dict[str, Any]]:
    """Each hour's demand not met by solar, by target, for the tariff re-shift simulation: what the car, the heat pump and
    the rest of the house took from the grid or the battery, how much solar went into the battery, and the grid totals."""
    from app.modules.energyflow import flow

    async with engine.connect() as conn:
        hrs = await hours(conn, days)
    out = []
    for hour, h in sorted(hrs.items()):
        k = flow.hour_links(h)
        non = lambda tgt, k=k: k[("grid", tgt)] + k[("battery", tgt)]
        out.append({"hour": hour, "car": non("car"), "heat_pump": non("heat_pump"), "house": non("house"),
                    "solar_to_battery": k[("solar", "battery")], "grid_import": float(h.get("grid_import") or 0.0),
                    "grid_export": float(h.get("grid_export") or 0.0)})  # fmt: skip
    return out
