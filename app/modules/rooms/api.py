"""Rooms (/v1/rooms): Home Assistant's floors and areas as World Assistant keeps them, with each room's quiet hours and the
devices in it. Home Assistant is the source of truth for the rooms; here they are only refreshed (never written back)."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from app import actions, rooms
from app import radiators as R
from app.auth import require_token
from app.jobs import QUIET, tracked
from app.modules.rooms import warmup as preheat

log = logging.getLogger("wa.rooms")
CONTROL_KEY = "rooms.control"
AC_PREFIX = "world_assistant_aircon_"

router = APIRouter(prefix="/v1/rooms", tags=["rooms"], dependencies=[Depends(require_token)])


async def _names(engine: Any) -> dict[str, str]:
    from app.modules import registry

    out: dict[str, str] = {}
    for _mid, fn in registry.provided("ha.devices"):
        try:
            for d in await fn(engine):
                out[d["identifier"]] = d["name"]
        except Exception:
            log.info("module %s: ha.devices failed", _mid, exc_info=True)  # it just shows fewer device names
    return out


@router.get("")
async def list_rooms(request: Request) -> dict[str, Any]:
    """Every room, floor by floor, with its quiet hours and which air conditioners and thermostats are in it."""
    engine = request.app.state.engine
    names = await _names(engine)
    rs = await rooms.listing(engine)
    for r in rs:
        # the air conditioners in the room, by unit id (the Rooms page gives each its own Automation switch)
        r["aircons"] = [{"id": i.removeprefix(AC_PREFIX), "name": names.get(i, i.removeprefix(AC_PREFIX))}
                        for i in r["devices"] if i.startswith(AC_PREFIX)]
        r["devices"] = [names.get(i, i.removeprefix(rooms.WA_PREFIX)) for i in r["devices"]]
    return {"rooms": rs}


@router.post("/sync")
async def sync(request: Request) -> dict[str, Any]:
    """Refresh the rooms from Home Assistant (needs its address and token on the Home Assistant page)."""
    try:
        return await rooms.sync(request.app.state.engine)
    except Exception as exc:
        raise HTTPException(409, f"Could not read Home Assistant: {exc}"[:200]) from exc


class MergeIn(BaseModel):
    into: str = Field(..., max_length=200, description="the area_id of the room this one is part of")


@router.post("/{area_id}/merge")
async def merge_room(area_id: str, body: MergeIn, request: Request) -> dict[str, Any]:
    """Treat this room as part of another (Home Assistant has two areas for one room). Its devices and sensors count
    for the other room; Home Assistant is not changed. Undo with DELETE."""
    try:
        await rooms.merge_into(request.app.state.engine, area_id, body.into)
    except ValueError as exc:
        raise HTTPException(404 if "No such" in str(exc) else 422, str(exc)) from None
    return {"area_id": area_id, "merged_into": body.into}


@router.delete("/{area_id}/merge")
async def unmerge_room(area_id: str, request: Request) -> dict[str, Any]:
    """Undo a merge: the room is its own again (its devices return at the next sync)."""
    try:
        await rooms.merge_into(request.app.state.engine, area_id, None)
        await rooms.sync(request.app.state.engine)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from None
    except Exception:
        log.info("rooms: unmerged; devices return at the next sync", exc_info=True)
    return {"area_id": area_id, "merged_into": None}


class RoomIn(BaseModel):
    quiet_from: str | None = Field(None, max_length=5)
    quiet_to: str | None = Field(None, max_length=5)
    target_c: float | None = Field(
        None, ge=10, le=26, description="the temperature to hold the room at; empty for none"
    )
    comfort_low_c: float | None = Field(None, ge=10, le=30, description="the lowest comfortable temperature; empty for none")
    comfort_high_c: float | None = Field(None, ge=10, le=35, description="the highest comfortable temperature; empty for none")
    comfort_by: str | None = Field(None, max_length=5, description="optional: the time the room should be in range by, such as 07:00")
    automation: bool | None = Field(None, description="may World Assistant act here on its own; left as it is when not sent")
    valves_automation: bool | None = Field(None, description="may it nudge this room's radiator valves; left as it is when not sent")


@router.put("/control")
async def set_control(body: ControlIn, request: Request) -> dict[str, Any]:
    """Switch radiator valve control on or off. Off by default; on, World Assistant sets each valve in a room that has a
    target (slowly, in half-degree steps)."""
    cur = await control_settings(request.app.state.engine)
    cur["on"] = body.on
    async with request.app.state.engine.begin() as conn:
        await conn.execute(text("UPDATE room SET valves_automation = :on"), {"on": body.on})  # per room now: this sets them all
        await conn.execute(text(
            "INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
            {"k": CONTROL_KEY, "v": json.dumps(cur)})  # fmt: skip
    return cur


@router.put("/{area_id}")
async def set_room(area_id: str, body: RoomIn, request: Request) -> dict[str, Any]:
    """A room's settings: quiet hours (the plan never starts or changes its air conditioners in them; a unit's own quiet
    hours win), its target temperature (for the radiator valves) and its Automation switches. Only what is sent changes:
    quiet hours are replaced when either time is sent, the target when it is sent."""
    sent = body.model_fields_set
    q: list[dict[str, Any]] | None = None
    if sent & {"quiet_from", "quiet_to"}:
        try:
            q = rooms.parse_quiet(body.quiet_from, body.quiet_to)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
    hp = bool(sent & {"comfort_low_c", "comfort_high_c", "comfort_by"})
    if hp and body.comfort_low_c is not None and body.comfort_high_c is not None and body.comfort_low_c >= body.comfort_high_c:
        raise HTTPException(422, "The lowest comfortable temperature must be below the highest.")
    if hp and body.comfort_by and not preheat.valid_time(body.comfort_by):
        raise HTTPException(422, "The time must look like 07:00.")
    if hp and body.comfort_by and body.comfort_low_c is None and body.comfort_high_c is None:
        raise HTTPException(422, "A time needs a comfortable range to be in by then.")
    params = {"hp": hp, "lo": body.comfort_low_c, "hi": body.comfort_high_c, "pb": body.comfort_by or None, "a": area_id, "hq": q is not None, "q": json.dumps(q or []), "ht": "target_c" in sent, "t": body.target_c,
              "au": body.automation, "va": body.valves_automation}  # fmt: skip
    async with request.app.state.engine.begin() as conn:
        n = (await conn.execute(text(
            "UPDATE room SET quiet = CASE WHEN :hq THEN CAST(:q AS jsonb) ELSE quiet END, "
            "target_c = CASE WHEN :ht THEN CAST(:t AS double precision) ELSE target_c END, "
            "comfort_low_c = CASE WHEN :hp THEN CAST(:lo AS double precision) ELSE comfort_low_c END, "
            "comfort_high_c = CASE WHEN :hp THEN CAST(:hi AS double precision) ELSE comfort_high_c END, "
            "comfort_by = CASE WHEN :hp THEN CAST(:pb AS text) ELSE comfort_by END, "
            "automation = COALESCE(CAST(:au AS boolean), automation), "
            "valves_automation = COALESCE(CAST(:va AS boolean), valves_automation), updated_at = now() "
            "WHERE area_id = :a"), params)).rowcount  # fmt: skip
    if not n:
        raise HTTPException(404, "No such room")
    return {"area_id": area_id, **{k: v for k, v in {"quiet": q, "target_c": body.target_c if "target_c" in sent else None,
            "automation": body.automation, "valves_automation": body.valves_automation}.items() if v is not None}}


class ControlIn(BaseModel):
    on: bool


async def control_settings(engine: Any) -> dict[str, Any]:
    async with engine.connect() as conn:
        v = (
            await conn.execute(
                text("SELECT value FROM app_setting WHERE key = :k"), {"k": CONTROL_KEY}
            )
        ).scalar()
    return {**R.DEFAULTS, **((json.loads(v) if isinstance(v, str) else v) or {})}


async def preview(engine: Any, cfg: dict[str, Any]) -> list[dict[str, Any]]:
    """Each room that has radiator valves: its temperature and target, and what each valve would be set to and why."""
    from app import ha_stats

    data = await ha_stats.radiators(engine)
    every = await rooms.listing(engine)
    rs = {r["area_id"]: r for r in every if r["present"] and not r["merged_into"]}
    alias = {r["area_id"]: r["merged_into"] for r in every if r["merged_into"]}
    from_names: dict[str, set[str]] = {}
    for r in every:
        if r["merged_into"]:
            from_names.setdefault(r["merged_into"], set()).add(r["name"])
    async with engine.connect() as conn:
        last = dict(
            (
                await conn.execute(
                    text("SELECT entity, max(at) FROM valve_change WHERE ok GROUP BY entity")
                )
            ).all()
        )
    now = datetime.now(UTC)
    out = []
    for area_id, vs in _by_area(data["valves"], alias).items():
        room = rs.get(area_id)
        if room is None:
            continue
        names = {room["name"]} | from_names.get(area_id, set())
        here = [s for s in data["sensors"] if s["area"] in names]
        real = [s for s in here if not s.get("valve")]
        # the room's own sensors; only when it has none, the valves' own (they read warm, but it is something)
        used = real or [s for s in here if s.get("valve")]
        room_c = R.room_temp(used, float(cfg["stale_min"]))
        sources = [{"name": s["name"], "c": s["c"], "valve": bool(s.get("valve"))} for s in used if s.get("c") is not None]
        own = {s["device_id"]: s for s in here if s.get("valve") and s.get("c") is not None}
        valves = []
        for v in vs:
            if v["current_c"] is None and v.get("device_id") in own:  # the valve's climate has no reading: its sensor has
                v = {**v, "current_c": own[v["device_id"]]["c"]}
            at = last.get(v["entity"])
            since = (now - at).total_seconds() / 60 if at else None
            want, why = R.desired(room_c, room["target_c"], v, since, cfg)
            valves.append({**v, "want_c": want, "why": why})
        out.append({"area_id": area_id, "name": room["name"], "floor": room["floor"], "room_c": room_c, "sources": sources,
                    "target_c": room["target_c"], "valves": valves,
                    "automation": room["automation"], "valves_automation": room["valves_automation"]})  # fmt: skip
    return out


async def room_temps(engine: Any, cfg: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Each room's temperature now, for the Rooms page's sliders. Unlike `preview` this covers every room, not only the
    ones with radiator valves: a sensor in the room first, then the radiator valve's own sensor (it reads warm), then an
    air conditioner's indoor reading when the room has no sensor. Rooms with nothing fresh are left out."""
    from app import ha_stats

    every = await rooms.listing(engine)
    rs = {r["area_id"]: r for r in every if r["present"] and not r["merged_into"]}
    from_names: dict[str, set[str]] = {}
    for r in every:
        if r["merged_into"]:
            from_names.setdefault(r["merged_into"], set()).add(r["name"])
    sensors: list[dict[str, Any]] = []
    try:
        sensors = (await ha_stats.radiators(engine))["sensors"]
    except Exception:  # Home Assistant unreachable: rooms with an air conditioner still have its own reading
        log.info("room temperatures: Home Assistant sensors unavailable", exc_info=True)
    stale = float(cfg["stale_min"])
    async with engine.connect() as conn:
        ac = {
            u: {"c": c, "age_min": age}
            for u, c, age in (
                await conn.execute(
                    text(
                        "SELECT DISTINCT ON (unit) unit, indoor_c, extract(epoch FROM now() - at) / 60 AS age "
                        "FROM airstage_reading WHERE ok AND indoor_c IS NOT NULL AND at > now() - interval '3 hours' "
                        "ORDER BY unit, at DESC"
                    )
                )
            ).all()
        }
    out: dict[str, dict[str, Any]] = {}
    for area_id, room in rs.items():
        names = {room["name"]} | from_names.get(area_id, set())
        here = [s for s in sensors if s["area"] in names]
        real = [s for s in here if not s.get("valve")]
        c = R.room_temp(real, stale)
        source = "sensor"
        if c is None:
            c = R.room_temp([s for s in here if s.get("valve")], stale)
            source = "radiator valve"
        if c is None:
            units = [i.removeprefix(AC_PREFIX) for i in room["devices"] if i.startswith(AC_PREFIX)]
            c = R.room_temp([ac[u] for u in units if u in ac], stale)
            source = "air conditioner"
        if c is not None:
            out[area_id] = {"room_c": c, "from": source}
    return out


def _by_area(valves: list[dict[str, Any]], alias: dict[str, str] | None = None) -> dict[str, list[dict[str, Any]]]:
    """Valves by room; a valve in a room merged into another counts for that other room."""
    out: dict[str, list[dict[str, Any]]] = {}
    for v in valves:
        if v["area_id"]:
            out.setdefault((alias or {}).get(v["area_id"], v["area_id"]), []).append(v)
    return out


class ActIn(BaseModel):
    on: bool


@router.put("/preheat/acting")
async def set_preheat_acting(body: ActIn, request: Request) -> dict[str, Any]:
    """Let the look-ahead start the units (off by default). On: when a note says it would have started a unit, it does,
    once, unless the room's or unit's Automation is off or it is inside quiet hours."""
    async with request.app.state.engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO app_setting (key, value, updated_at) VALUES ('rooms.preheat_act', CAST(:v AS jsonb), now()) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"), {"v": json.dumps(body.on)})  # fmt: skip
    return {"acting": body.on}


@router.get("/preheat")
async def preheat_log(request: Request) -> dict[str, Any]:
    """What the look-ahead for a room's comfortable range would have done (it only notes so unless it is switched to act): the latest notes, newest first, and each air
    conditioner's learned rates in °C per hour, warming and cooling (empty until it has three runs of its own)."""
    from app.modules.rooms import preheat as pre

    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT l.at, r.name AS room, l.note FROM room_preheat_log l JOIN room r ON r.area_id = l.area_id "
            "ORDER BY l.at DESC LIMIT 30"))).mappings().all()
        units = (await conn.execute(text("SELECT identifier, area_id FROM room_device WHERE identifier LIKE :p"), {"p": pre.AC + "%"})).all()
        rates = {i.removeprefix(pre.AC): {"warm": await pre._unit_rate(conn, i.removeprefix(pre.AC)),
                                          "cool": await pre._unit_rate(conn, i.removeprefix(pre.AC), True)} for i, _a in units}
    return {"log": [{"at": r["at"].isoformat(), "room": r["room"], "note": r["note"]} for r in rows], "rates": rates, "acting": await pre.acting(request.app.state.engine)}


@router.get("/temperatures")
async def temperatures(request: Request) -> dict[str, Any]:
    """Every room's temperature now (a room sensor, else the radiator valve's, else an air conditioner's indoor reading),
    and where it came from. Read-only; the Rooms page marks it on each slider."""
    engine = request.app.state.engine
    return {"rooms": await room_temps(engine, await control_settings(engine))}


@router.get("/valves")
async def valves(request: Request) -> dict[str, Any]:
    """The radiator valves by room, with what each would be set to. Read-only; control is switched on separately."""
    cfg = await control_settings(request.app.state.engine)
    try:
        rs = await preview(request.app.state.engine, cfg)
        return {"control": {**cfg, "on": any(r["automation"] and r["valves_automation"] for r in rs)}, "rooms": rs}
    except Exception as exc:
        raise HTTPException(409, f"Could not read Home Assistant: {exc}"[:200]) from exc


async def step(engine: Any) -> dict[str, Any]:
    """Every ten minutes: warn about valve batteries (weekly), and, when control is on, set each valve that should move."""
    from app import ha_stats, notify

    cfg = await control_settings(engine)
    rs = await preview(engine, cfg)
    year, week, _ = datetime.now(UTC).isocalendar()
    changed = 0
    async with (
        engine.begin() as conn
    ):  # each room's temperature, its target and what its valves were doing, kept to learn from
        for room in rs:
            vs = room["valves"]
            sets = [v["target_c"] for v in vs if v["target_c"] is not None]
            await conn.execute(text(
                "INSERT INTO room_reading (area_id, at, room_c, target_c, valve_c, heating) "
                "VALUES (:a, now(), :r, :t, :v, :h) ON CONFLICT DO NOTHING"),
                {"a": room["area_id"], "r": room["room_c"], "t": room["target_c"],
                 "v": round(sum(sets) / len(sets), 1) if sets else None,
                 "h": any(v["action"] == "heating" for v in vs)})  # fmt: skip
        await conn.execute(text("DELETE FROM room_reading WHERE at < now() - interval '400 days'"))
    for room in rs:
        for v in room["valves"]:
            if v["battery_low"]:
                pct = f" ({v['battery_pct']:.0f}%)" if v["battery_pct"] is not None else ""
                await notify.send(engine, "home", f"valve-battery:{v['entity']}:{year}-{week}",
                                  f"Radiator valve battery low: {v['name']}",
                                  f"The valve in {room['name']} needs new batteries{pct}.", tags=["battery"])  # fmt: skip
            if not (room["automation"] and room["valves_automation"]) or v["want_c"] is None:
                continue  # automation off for the room (or its valves): never moved unprompted
            ok, detail = True, ""
            try:
                await ha_stats.set_target(engine, v["entity"], v["want_c"])
                changed += 1
            except Exception as exc:  # noqa: BLE001 - logged below; the next run tries again
                log.warning("rooms: could not set a target through Home Assistant: %s", exc)
                ok, detail = False, str(exc)[:200]
            async with engine.begin() as conn:
                await conn.execute(text(
                    "INSERT INTO valve_change (entity, from_c, to_c, why, ok, detail) VALUES (:e, :f, :t, :w, :ok, :d)"),
                    {"e": v["entity"], "f": v["target_c"], "t": v["want_c"], "w": v["why"], "ok": ok, "d": detail})  # fmt: skip
            was = f" from {v['target_c']:g}°" if v["target_c"] is not None else ""
            await actions.did(engine, "rooms", f"Set {room['name']}'s radiator{was} to {v['want_c']:g}°", str(v["why"] or ""),
                              who=actions.ITSELF, ok=ok, detail=detail)  # fmt: skip
        async with engine.begin() as conn:
            await conn.execute(
                text("DELETE FROM valve_change WHERE at < now() - interval '90 days'")
            )
    return {"rooms": len(rs), "changed": changed, "control": any(r["automation"] and r["valves_automation"] for r in rs)}


async def rooms_step(ctx: dict[str, Any]) -> Any:
    return await tracked(ctx["engine"], "rooms_step", lambda: step(ctx["engine"]), record_every=QUIET)
