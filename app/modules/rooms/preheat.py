"""Look-ahead for a room's comfortable range, in shadow: "be within 19 to 23° by 07:00". Warms the room in winter and cools
it in summer, from its own learned rate for each. Every ten minutes, for each room with a range, a time, Automation on and an
air conditioner in it that is outside the range, work out how long it needs and note when the plan would have started the
units. (Staying in range during the day is the plan's own job: see airstage/loads.py.) Nothing is sent to a unit yet; the
notes are read on the Rooms page until they look right. Only when "Let it start the units" is switched on (Rooms page,
off by default; app_setting rooms.preheat_act) does it also start them, once for each note, through the Air conditioning
module; a unit's own Automation switch and quiet hours still hold."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app import actions
from app import loads as L
from app.config import get_settings
from app.jobs import QUIET, tracked
from app.modules.rooms import warmup as P

log = logging.getLogger("wa.rooms.preheat")
AC = "world_assistant_aircon_"


def _setting(conf: dict[str, Any], unit: str, key: str, default: Any) -> Any:
    """A unit's own setting, else its group's, else the default: as the Air conditioning page's plan reads them."""
    own = (conf.get("units") or {}).get(unit) or {}
    grp = (conf.get("groups") or {}).get(own.get("group") or "") or {}
    for layer in (own, grp):
        if layer.get(key) is not None:
            return layer[key]
    return default


async def _unit_rate(conn: Any, unit: str, cooling: bool = False) -> float | None:
    rows = (await conn.execute(text(
        "SELECT at, power, mode, indoor_c FROM airstage_reading WHERE unit = :u AND ok AND at > now() - interval '30 days' ORDER BY at"),
        {"u": unit})).mappings().all()  # fmt: skip
    return P.warmup_rate([dict(r) for r in rows], cooling)


async def acting(engine: Any) -> bool:
    async with engine.connect() as conn:
        v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = 'rooms.preheat_act'"))).scalar()
    return v is True or str(v).lower() in ("true", "1", "yes")


async def start_units(engine: Any, units: list[str], mode: str, target: float) -> str:
    """Start each unit through the device layer (`app.devices.control`, which keeps to a unit's Automation switch and quiet
    hours); what happened, in words, for the note."""
    from app import devices

    done, failed = [], []
    for u in units:
        ident = "world_assistant_aircon_" + u
        try:
            await devices.control(engine, ident, "set_mode", "heat" if mode == "heat" else "cool", who="rooms pre-heat", automatic=True)
            await devices.control(engine, ident, "set_target", float(target), who="rooms pre-heat", automatic=True)
            await devices.control(engine, ident, "switch", True, who="rooms pre-heat", automatic=True)
            done.append(u)
        except Exception as exc:  # noqa: BLE001 - one unit failing must not stop the others
            log.warning("rooms: a pre-heat command to a unit failed: %s", exc)
            failed.append(f"{u}: {str(exc)[:60]}")
    return "; started " + ", ".join(done) if done and not failed else ("; started " + ", ".join(done) if done else "") + ("; could not start " + ", ".join(failed) if failed else "")


async def step(engine: Any, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    tz = get_settings().local_tz
    logged = 0
    act = await acting(engine)
    async with engine.connect() as conn:
        rooms = (await conn.execute(text(
            "SELECT area_id, name, quiet, comfort_low_c, comfort_high_c, comfort_by FROM room "
            "WHERE present AND merged_into IS NULL AND automation AND comfort_by IS NOT NULL AND (comfort_low_c IS NOT NULL OR comfort_high_c IS NOT NULL)"))).mappings().all()
        devs = (await conn.execute(text("SELECT identifier, area_id FROM room_device WHERE identifier LIKE :p"), {"p": AC + "%"})).all()
        last = {r["unit"]: r["indoor_c"] for r in (await conn.execute(text(
            "SELECT DISTINCT ON (unit) unit, indoor_c FROM airstage_reading WHERE ok AND at > now() - interval '30 minutes' "
            "ORDER BY unit, at DESC"))).mappings().all()}  # fmt: skip
        v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = 'airstage.loads'"))).scalar()
        conf = (json.loads(v) if isinstance(v, str) else v) or {}
    for room in rooms:
        units = [i.removeprefix(AC) for i, a in devs if a == room["area_id"]]
        units = [u for u in units if _setting(conf, u, "automation", True)]  # a unit with Automation off is left alone
        temps = [float(last[u]) for u in units if last.get(u) is not None]
        if not units or not temps:
            continue
        room_c = min(temps)
        by = P.next_by(now, room["comfort_by"], tz)
        lo, hi = room["comfort_low_c"], room["comfort_high_c"]
        target = lo if lo is not None and room_c < float(lo) else hi if hi is not None and room_c > float(hi) else None
        if target is None:
            continue  # already in range
        async with engine.connect() as conn:
            warm = [r for u in units if (r := await _unit_rate(conn, u)) is not None]
            cool = [r for u in units if (r := await _unit_rate(conn, u, True)) is not None]
        warm_r = round(sum(warm) / len(warm), 2) if warm else None
        cool_r = round(sum(cool) / len(cool), 2) if cool else None
        lead, assumed, mode = P.lead_minutes(room_c, float(target), warm_r, cool_r)
        rate = warm_r if mode == "heat" else cool_r
        start = by - timedelta(minutes=lead)
        if not lead or now < start:
            continue  # already warm enough, or not time yet
        q = room["quiet"]
        quiet = json.loads(q) if isinstance(q, str) else (q or [])
        held = L.quiet_now(quiet, start.astimezone(ZoneInfo(tz))) and not any(
            _setting(conf, u, "quiet_override", False) for u in units)
        note = (f"would start {', '.join(units)} at {start.astimezone(ZoneInfo(tz)):%H:%M} to {'warm' if mode == 'heat' else 'cool'} "
                f"to {target:g}° (the {'low' if mode == 'heat' else 'high'} end of its comfortable range) by {room['comfort_by']} ({room_c:.1f}° now, "
                f"{'about' if assumed else 'learned'} {rate or P.ASSUMED_RATE:g}° per hour)"
                + ("; held, that is in quiet hours" if held else ""))
        async with engine.begin() as conn:
            n = (await conn.execute(text(
                "INSERT INTO room_preheat_log (area_id, by_at, target_c, room_c, rate_c_per_h, rate_assumed, start_at, units, note) "
                "VALUES (:a, :by, :t, :r, :rate, :as, :s, :u, :n) ON CONFLICT (area_id, by_at) DO NOTHING"),
                {"a": room["area_id"], "by": by, "t": target, "r": room_c, "rate": rate, "as": assumed, "s": start,
                 "u": ",".join(units), "n": note})).rowcount  # fmt: skip
            await conn.execute(text("DELETE FROM room_preheat_log WHERE at < now() - interval '90 days'"))
        if n and act and not held:  # only the first time this note is made, and never inside quiet hours
            outcome = await start_units(engine, units, mode, float(target))
            await actions.did(engine, "rooms", f"{'Warming' if mode == 'heat' else 'Cooling'} {room['name']} early",
                              f"it is {room_c:.1f}° and should be {target:g}° by {room['comfort_by']}; it changes {'about' if assumed else 'by'} {rate or P.ASSUMED_RATE:g}° an hour",
                              who=actions.ITSELF, ok="could not start" not in outcome, detail=outcome.strip("; "))  # fmt: skip
            async with engine.begin() as conn:
                await conn.execute(text("UPDATE room_preheat_log SET note = note || :o WHERE area_id = :a AND by_at = :by"),
                                   {"o": outcome, "a": room["area_id"], "by": by})
        logged += n or 0
    return {"rooms": len(rooms), "logged": logged}


async def rooms_preheat(ctx: dict[str, Any]) -> Any:
    return await tracked(ctx["engine"], "rooms_preheat", lambda: step(ctx["engine"]), record_every=QUIET)
