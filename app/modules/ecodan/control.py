"""Ecodan control: hot water on spare solar and in cheap windows, shared with the other loads by the planner. Shadow by
default: every decision is logged with its reason and nothing is sent to MELCloud until the person turns a behaviour on.

The pure part (`intent`) says what to do; `provider` offers the hot water to the planner as a flexible load; `step`
(every ten minutes, after the poll) puts the two together, logs, and acts only when allowed. Space heating is never
touched here (the Nest drives it); the comfort floor is the unit's own schedule, which WA never disables.
"""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text

from app import actions
from app import loads as L

log = logging.getLogger("wa.ecodan.control")
CONTROL_KEY = "ecodan.control"
DEFAULTS: dict[str, Any] = {
    "mode": "shadow",  # shadow: log only; act: allowed to write, for each behaviour switched on below
    "behaviours": {"solar_boost": False, "cheap_boost": False, "preheat": False},
    "pv_tank_c": 54.0, "cheap_tank_c": 50.0, "min_tank_c": 40.0,  # solar target, cheap-window target, comfort floor
    "draw_kw": 3.0,  # the compressor's draw, until it is learned
    "min_on_min": 20, "min_off_min": 20,  # anti-cycle: never switch the boost faster than this
    "quiet": [],  # quiet hours: no start or stop of the boost (an audible compressor); [{days, start, end}]
    "house_target_c": 20.0, "preheat_tolerance_c": 1.0,  # pre-heat: how warm, and how far above it the house may be taken (halves)
    "house_sensors": [],  # Home Assistant temperature sensors for the whole-house temperature: [{entity, name, weight, offset_c, area, floor}]
    "tank_litres": 200, "hot_water_cop": 3.0,  # to turn degrees of tank into kWh of electricity for the planner's outlook
    "floor_offsets": {},  # a correction per floor, °C added to every sensor on it (upstairs reads warm: -1.0)
    "unit_rooms": {},  # where an air conditioner's sensor is, by sample id: {id: {area, floor}}, so it counts with that room's sensors
    "running_weight": 0.4, "stale_min": 45, "outlier_c": 4.0, "min_sensors": 2,  # how the sensors are combined (app/housetemp.py)
    "sensor_battery_low_pct": 10.0, "sensor_offline_alert_h": 6.0, "estimate_max_h": 48.0, "estimate_weight": 0.5,  # sensor health (app/sensorhealth.py)
}  # fmt: skip


def intent(
    share: dict[str, Any] | None,
    tank_c: float | None,
    forced: bool,
    st: dict[str, Any],
    window: str,
    quiet: bool,
    since_change_min: float | None,
) -> tuple[str, str, str]:
    """(behaviour, what, why). what is "boost", "stop" or "hold". `share` is the planner's share for hot water:
    {kw, duty, reason}. Pure."""
    if tank_c is None:
        return "none", "hold", "no tank reading"
    behaviour = (
        "solar_boost"
        if window == "spare solar"
        else "cheap_boost"
        if window in ("the cheap rate", "a free hour")
        else "none"
    )
    target = float(st["pv_tank_c"] if behaviour == "solar_boost" else st["cheap_tank_c"])
    wants = (
        bool(share and (share.get("kw") or 0) > 0 and (share.get("duty") or 0) >= 0.5)
        and tank_c < target
    )
    if quiet:
        return behaviour, "hold", "quiet hours: the boost is not started or stopped"
    min_gap = float(st["min_off_min"] if not forced else st["min_on_min"])
    if since_change_min is not None and since_change_min < min_gap:
        return (
            behaviour,
            "hold",
            f"changed {since_change_min:.0f} min ago; not again for {min_gap:.0f}",
        )
    if wants and not forced:
        return behaviour, "boost", f"{window}: tank {tank_c:.0f}°C, target {target:.0f}°C"
    if forced and not wants:
        why = (
            f"tank reached {target:.0f}°C" if tank_c >= target else f"no spare power now ({window})"
        )
        return behaviour, "stop", why
    return (
        behaviour,
        "hold",
        ("boosting: " if forced else "") + f"tank {tank_c:.0f}°C, target {target:.0f}°C ({window})",
    )


def preheat_intent(
    house_c: float | None, st: dict[str, Any], window: str, quiet: bool
) -> tuple[str, str, str]:
    """Whether to bank heat in the house now. In a cheap or free hour or on spare solar, heating may run while the house is
    below its target plus the tolerance (half-degree steps), so the heat is made at the low price. Needs a whole-house
    temperature; with none it holds. Pure."""
    if house_c is None:
        return "preheat", "hold", "no whole-house temperature yet"
    if window not in ("spare solar", "the cheap rate", "a free hour"):
        return "preheat", "hold", f"{window}: nothing to bank heat with"
    if quiet:
        return "preheat", "hold", "quiet hours"
    ceiling = float(st["house_target_c"]) + float(st["preheat_tolerance_c"])
    if house_c < ceiling:
        return (
            "preheat",
            "preheat",
            f"{window}: house {house_c:.1f}°C, may go to {ceiling:.1f}°C (target {st['house_target_c']:.1f} + {st['preheat_tolerance_c']:.1f})",
        )
    return "preheat", "hold", f"{window}: house already {house_c:.1f}°C, above {ceiling:.1f}°C"


async def house_temp(engine: Any, st: dict[str, Any]) -> dict[str, Any]:
    """The whole-house temperature now: every module's room sensors (the air conditioners) and the Home Assistant sensors
    tagged in the settings, combined by app/housetemp.py."""
    import inspect
    from datetime import UTC

    from app import housetemp as H
    from app.modules import registry

    samples: list[H.Sample] = []
    for mid, fn in registry.provided("house.temps"):
        try:
            got = fn(engine)
            samples += list(await got if inspect.isawaitable(got) else got or [])
        except Exception:
            log.warning("module %s: house.temps failed", mid, exc_info=True)
    for s in samples:  # an air conditioner's room, when the user has said which it is
        where = (st.get("unit_rooms") or {}).get(s.id) or {}
        s.area, s.floor = str(where.get("area") or s.area), str(where.get("floor") or s.floor)
    tagged = [x for x in st.get("house_sensors") or [] if x.get("entity")]
    if tagged:
        from app.ha_stats import HassError, states

        try:
            got = await states(engine, [x["entity"] for x in tagged])
        except HassError as exc:
            got = {}
            log.info("house temperature: Home Assistant not read: %s", exc)
        for x in tagged:
            e = got.get(x["entity"]) or {}
            try:
                c = float(e.get("state"))
            except (TypeError, ValueError):
                c = None
            age = 9999.0
            if e.get("last_updated"):
                age = (
                    datetime.now(UTC) - datetime.fromisoformat(str(e["last_updated"]))
                ).total_seconds() / 60
            weight = float(x.get("weight") or 1.0)
            note = ""
            if c is None or age > float(
                st["stale_min"]
            ):  # offline: stand in with what it usually reads at this hour
                from app.modules.ecodan import health

                est = await health.estimate(
                    engine, x["entity"], (age if age < 9000 else 9999.0) / 60, st
                )
                if est:
                    c, age, weight, note = est["c"], 0.0, weight * est["weight"], est["note"]
            samples.append(H.Sample(x["entity"], x.get("name") or x["entity"], c, age, False, weight,
                                    "Home Assistant", str(x.get("area") or ""), str(x.get("floor") or ""), float(x.get("offset_c") or 0.0), note))  # fmt: skip
    for s in samples:  # then each floor's own correction
        s.offset_c += float((st.get("floor_offsets") or {}).get(s.floor) or 0.0) if s.floor else 0.0
    return H.combine(
        samples,
        {k: st[k] for k in ("running_weight", "stale_min", "outlier_c", "min_sensors") if k in st},
    )


async def settings(conn: Any) -> dict[str, Any]:
    v = (
        await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": CONTROL_KEY})
    ).scalar()
    v = json.loads(v) if isinstance(v, str) else v
    v = v or {}
    return {
        **DEFAULTS,
        **v,
        "behaviours": {**DEFAULTS["behaviours"], **(v.get("behaviours") or {})},
    }


def hot_water_kwh(tank_c: float, target_c: float, st: dict[str, Any]) -> float:
    """Electricity to heat the tank from tank_c to target_c: 1.163 Wh per litre per degree, divided by the heat pump's COP."""
    return max(
        0.0,
        (target_c - tank_c) * float(st["tank_litres"]) * 1.163 / 1000 / float(st["hot_water_cop"]),
    )


async def provider(engine: Any, ctx: dict[str, Any]) -> list[L.Load]:
    """Hot water as a flexible load for the planner (shadow)."""
    from app.modules.ecodan.api import latest

    async with engine.connect() as conn:
        units, st = await latest(conn), await settings(conn)
    if not units or units[0].get("tank_c") is None:
        return []
    u = units[0]
    tank, target = float(u["tank_c"]), float(st["cheap_tank_c"])
    need = tank < target and not u.get("offline")
    floor = float(st["draw_kw"]) if tank < float(st["min_tank_c"]) else 0.0
    weight = float((ctx.get("settings") or {}).get("weight_water", 20))
    return [
        L.Load(
            "water",
            "Hot water (heat pump)",
            wants_kw=float(st["draw_kw"]) if need else 0.0,
            floor_kw=floor,
            weight=weight,
            min_kw=float(st["draw_kw"]),
            running_kw=float(st["draw_kw"]) if u.get("forced_hot_water") else 0.0,
            quiet=L.quiet_now(st.get("quiet"), ctx["now"]) if ctx.get("now") else False,
            why=f"tank {tank:.0f}°C of {target:.0f}°C",
            shape=L.BLOCK,
            extra={
                "device": u["device"],
                "quiet_spec": st.get("quiet"),
                "need_kwh": hot_water_kwh(tank, target, st) if need else 0.0,
                "idle_why": f"is already at temperature ({tank:.0f}°C of {target:.0f}°C)"
                if not need and not u.get("offline")
                else "is not reporting",
            },
        )
    ]


async def _planner_share(conn: Any) -> tuple[dict[str, Any] | None, str]:
    row = (
        await conn.execute(text("SELECT inputs, at FROM planner_decision ORDER BY at DESC LIMIT 1"))
    ).first()
    if not row or datetime.now(UTC) - row[1] > timedelta(minutes=20):
        return None, "the planner has no recent plan"
    inputs = json.loads(row[0]) if isinstance(row[0], str) else row[0]
    plan = (inputs or {}).get("loads") or {}
    share = next((x for x in plan.get("loads") or [] if x["id"] == "water"), None)
    return share, str(plan.get("window") or "the standard rate")


async def step(engine: Any, client: Any = None) -> dict[str, Any]:
    """Decide for each heat pump; log; and write to MELCloud only when the behaviour is switched on and mode is act."""
    from zoneinfo import ZoneInfo

    from app.config import get_settings
    from app.modules.ecodan import melcloud
    from app.modules.ecodan.api import _creds, latest

    async with engine.connect() as conn:
        st, units = await settings(conn), await latest(conn)
        share, window = await _planner_share(conn)
        last = {r[0]: (r[1], r[2]) for r in (await conn.execute(text(
            "SELECT DISTINCT ON (device) device, at, intent FROM ecodan_decision WHERE acted LIKE 'sent%' "
            "ORDER BY device, at DESC"))).all()}  # fmt: skip
    local = datetime.now(UTC).astimezone(ZoneInfo(get_settings().local_tz))
    out: dict[str, Any] = {"units": 0}
    house = await house_temp(engine, st)
    out["house_c"] = house["c"]
    for u in units:
        age = (datetime.now(UTC) - u["at"]).total_seconds() / 60
        quiet = L.quiet_now(st.get("quiet"), local)
        since = (
            (datetime.now(UTC) - last[u["device"]][0]).total_seconds() / 60
            if u["device"] in last
            else None
        )
        if age > 30 or u.get("offline"):
            behaviour, what, why = (
                "none",
                "hold",
                "the heat pump has not been read recently"
                if age > 30
                else "the heat pump is offline",
            )
        else:
            behaviour, what, why = intent(
                share, u.get("tank_c"), bool(u.get("forced_hot_water")), st, window, quiet, since
            )
        enabled = st["mode"] == "act" and bool(st["behaviours"].get(behaviour))
        acted = None
        async with engine.begin() as conn:
            pb, pwhat, pwhy = preheat_intent(house["c"], st, window, quiet)
            await conn.execute(text(
                "INSERT INTO ecodan_decision (device, behaviour, intent, reason, tank_c, target_c, mode, acted) "
                "VALUES (:d, :b, :i, :r, :t, :g, :m, :a)"),
                {"d": u["device"], "b": pb, "i": pwhat, "r": pwhy, "t": house["c"], "g": st["house_target_c"], "m": st["mode"],
                 "a": "shadow: pre-heat is recorded only; it does not write to the heat pump yet" if pwhat == "preheat" else None})  # fmt: skip
        if what in ("boost", "stop") and enabled:
            creds = _creds()
            try:
                changes: dict[str, Any] = {"ForcedHotWaterMode": what == "boost"}
                if what == "boost":
                    changes["SetTankWaterTemperature"] = float(
                        st["pv_tank_c"] if behaviour == "solar_boost" else st["cheap_tank_c"]
                    )
                import httpx

                async with httpx.AsyncClient(headers={"User-Agent": "WorldAssistant"}) as c:
                    res = await melcloud.write(
                        client or c,
                        creds["melcloud_email"],
                        creds["melcloud_password"],
                        u["device"],
                        (await _building(engine, u["device"])),
                        changes,
                    )
                acted = f"sent {what}: {res}"[:200]
            except Exception as exc:  # noqa: BLE001 - fail safe: nothing changed, recorded
                log.warning("ecodan: could not send a hot-water command: %s", exc)
                acted = f"could not send: {exc}"[:200]
            await actions.did(engine, "ecodan", "Started heating the hot water" if what == "boost" else "Stopped heating the hot water early", why,
                              who=actions.ITSELF, ok=acted.startswith("sent"), detail="" if acted.startswith("sent") else acted)  # fmt: skip
        elif what in ("boost", "stop"):
            acted = (
                "shadow: not sent"
                if st["mode"] != "act"
                else "not enabled for this behaviour: not sent"
            )
        async with engine.begin() as conn:
            await conn.execute(text(
                "INSERT INTO ecodan_decision (device, behaviour, intent, reason, tank_c, target_c, mode, acted) "
                "VALUES (:d, :b, :i, :r, :t, :g, :m, :a)"),
                {"d": u["device"], "b": behaviour, "i": what, "r": why, "t": u.get("tank_c"), "g": u.get("tank_target_c"),
                 "m": st["mode"], "a": acted})  # fmt: skip
            await conn.execute(
                text("DELETE FROM ecodan_decision WHERE at < now() - interval '120 days'")
            )
        out["units"] += 1
        out[u["device"]] = {"intent": what, "why": why, "acted": acted}
    return out


async def _building(engine: Any, device: str) -> Any:
    async with engine.connect() as conn:
        raw = (
            await conn.execute(
                text("SELECT payload FROM ecodan_device WHERE device = :d"), {"d": device}
            )
        ).scalar()
    raw = json.loads(raw) if isinstance(raw, str) else raw
    return (raw or {}).get("BuildingID")
