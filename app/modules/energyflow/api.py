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
# World Assistant's own records, in place of a Home Assistant statistic: where each is read (a registry point), which
# parts of the flow it can give, and what to call it. A blank choice means the part's own record where there is one.
OWN: dict[str, tuple[str, set[str], str]] = {
    "inverter": ("inverter.energy_hours", {"solar", "load", "grid_import", "grid_export", "battery_charge", "battery_discharge"},
                 "the inverter (Sunsynk)"),
    "ocpp": ("ocpp.energy_hours", {"car"}, "the charger (OCPP)"),
    "melcloud": ("ecodan.energy_hours", {"heat_pump"}, "the heat pump (Ecodan, MELCloud)"),
}  # fmt: skip
DEFAULT_SOURCE = {k: src for src, (_p, keys, _n) in OWN.items() for k in keys}
# What each part reads from its own source, so the choice says what it is, not only where it is.
OWN_WHAT = {
    "solar": "its solar generation", "load": "its house consumption", "grid_import": "its grid import",
    "grid_export": "its grid export", "battery_charge": "its battery charging",
    "battery_discharge": "its battery discharging", "car": "the car's charging sessions",
    "heat_pump": "its electricity use",
}  # fmt: skip


def default_labels() -> dict[str, str]:
    return {k: f"{OWN[v][2]}, {OWN_WHAT[k]}" for k, v in DEFAULT_SOURCE.items()}
NOT_USED = "none"  # a part left out on purpose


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
    """The choice for each part ("" is World Assistant's own record where it has one, "none" leaves it out), and what the
    blank choice means for each part."""
    async with request.app.state.engine.connect() as conn:
        st = await settings(conn)
    return {**st, "defaults": default_labels()}


@router.put("/settings")
async def put_settings(request: Request, body: SettingsIn) -> dict[str, Any]:
    """Which data source is each part of the flow: a Home Assistant energy statistic, "ocpp" for the car or "melcloud"
    for the heat pump (blank to leave one out)."""
    bad = [k for k in body.statistics if k not in flow.KEYS]
    if bad:
        raise HTTPException(422, f"not a part of the flow: {', '.join(bad)}")
    st = {"statistics": {k: (body.statistics.get(k) or "").strip() for k in flow.KEYS}}
    for k, v in st["statistics"].items():
        if v in OWN and k not in OWN[v][1]:
            raise HTTPException(422, f"{v} cannot be used for {k.replace('_', ' ')}")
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
    chosen = effective(st["statistics"])
    s = flow.summary(flow.totals(hrs))
    s |= {
        "days": days,
        "hours": len(hrs),
        "statistics": st["statistics"],
        "defaults": default_labels(),
        "set_up": bool(chosen),
        "text": flow.say(s, days),
    }
    if not chosen:
        s["not_set_up"] = (
            "Choose the data sources for solar, grid, battery and the house on this page"
        )
    return s


@router.get("/parts")
async def parts(request: Request, days: int = Query(7, ge=1, le=90)) -> dict[str, Any]:
    """For each part of the flow: where it is read from, the hours recorded in the last `days`, the latest hour, and, when
    there are none, why (the underlying records are checked), so a missing car or heat pump says what to fix."""
    async with request.app.state.engine.connect() as conn:
        st = await settings(conn)
        rows = (await conn.execute(text(
            "SELECT key, count(*), max(hour), sum(kwh) FROM energy_hour WHERE hour >= now() - make_interval(days => :n) "
            "GROUP BY key"), {"n": days})).all()  # fmt: skip
        got = {k: {"hours": int(n), "latest": last.isoformat() if last else None, "kwh": round(float(s or 0), 1)} for k, n, last, s in rows}
        chosen = effective(st["statistics"])
        why: dict[str, str] = {}
        try:
            if "car" in chosen and "car" not in got and chosen["car"] == "ocpp":
                n, e = (await conn.execute(text(
                    "SELECT count(*), count(*) FILTER (WHERE coalesce(meter_stop_wh, last_meter_wh) > meter_start_wh) "
                    "FROM ocpp_session WHERE started_at >= now() - make_interval(days => :n)"), {"n": days})).one()
                mv = (await conn.execute(text(
                    "SELECT count(*) FROM ocpp_message WHERE action = 'MeterValues' AND at >= now() - make_interval(days => :n)"),
                    {"n": days})).scalar_one()
                why["car"] = (f"{n} charging sessions ({e} with energy) and {mv} meter messages in this time: "
                              + ("the charger has sent neither, so there is nothing to read" if not n and not mv else
                                 "no energy was drawn, so the car was not charging" if not e and not mv else
                                 "press Refresh"))
            if "heat_pump" in chosen and "heat_pump" not in got and chosen["heat_pump"] == "melcloud":
                n, m, top, gap = (await conn.execute(text(
                    "SELECT count(*), count(*) FILTER (WHERE heating_in_kwh IS NOT NULL OR water_in_kwh IS NOT NULL), "
                    "max(coalesce(heating_in_kwh, 0) + coalesce(water_in_kwh, 0)), max(extract(epoch FROM at - lag_at)) / 3600 "
                    "FROM (SELECT at, lag(at) OVER (ORDER BY at) AS lag_at, heating_in_kwh, water_in_kwh FROM ecodan_reading "
                    "WHERE at >= now() - make_interval(days => :n)) r"), {"n": days})).one()
                why["heat_pump"] = (
                    "MELCloud has sent no readings in this time" if not n else
                    f"{n} readings, none with an electricity-used counter: the heat pump may have no energy meter" if not m else
                    f"{m} readings, but the counters stay at 0 kWh: MELCloud reports no electricity used (no energy meter fitted?)" if not top else
                    f"{m} readings, counter up to {float(top):g} kWh, but the longest gap between readings is {float(gap or 0):.1f} hours, over the 3 a step may span"
                    if gap and float(gap) > 3 else
                    f"{m} readings, counter up to {float(top):g} kWh, but it never changes between readings")
        except Exception:
            log.debug("parts why", exc_info=True)
    return {"days": days, "parts": {k: {"source": chosen.get(k), **got.get(k, {"hours": 0}), **({"why": why[k]} if k in why else {})} for k in flow.KEYS}}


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


def effective(statistics: dict[str, str]) -> dict[str, str]:
    """Where each part of the flow is read from: the choice, or World Assistant's own record for a blank one, and
    nothing for a part left out on purpose. Pure."""
    out: dict[str, str] = {}
    for key in flow.KEYS:
        v = (statistics.get(key) or "").strip()
        if v == NOT_USED:
            continue
        v = v or DEFAULT_SOURCE.get(key, "")
        if v:
            out[key] = v
    return out


async def sync(engine: Any, days: int | None = None) -> dict[str, Any]:
    from app.ha_stats import HassError, hourly_kwh
    from app.modules import registry

    async with engine.connect() as conn:
        st = await settings(conn)
        have = {r[0] for r in (await conn.execute(text("SELECT DISTINCT key FROM energy_hour"))).all()}
    chosen = effective(st["statistics"])
    if not chosen:
        return {"not_set_up": "No data sources chosen yet (Energy → Energy flow)"}
    end = datetime.now(UTC)
    rows: list[dict[str, Any]] = []
    failed: dict[str, str] = {}
    own: dict[str, Any] = {}  # each own source asked once for all the parts it gives
    ha_down = False
    for key, src in chosen.items():
        # a part with no hours yet is filled from further back than one that is only being topped up
        start = end - timedelta(days=days or (REFRESH_DAYS if key in have else FIRST_DAYS))
        try:
            if src in OWN:
                pull = registry.provider(OWN[src][0])
                if pull is None:
                    if (st["statistics"].get(key) or "").strip():  # asked for by name: say so; a default just is not there
                        failed[key] = f"{OWN[src][2]} is not switched on"
                    continue
                if (src, start) not in own:
                    got = await pull(engine, start, end)
                    own[(src, start)] = got if isinstance(got, dict) else {key_: got for key_ in OWN[src][1]}
                series = own[(src, start)].get(key) or []
            elif ha_down:
                continue
            else:
                series = await hourly_kwh(engine, src, start, end)
            for at, kwh in series:
                rows.append({"h": at, "k": key, "v": kwh})
        except HassError as exc:
            failed[key] = str(exc)[:100]
            ha_down = True  # Home Assistant is not answering: the parts that are not from it carry on
        except Exception as exc:  # noqa: BLE001 - one bad source must not stop the others
            log.warning("energyflow: a data source failed: %s", exc)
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
