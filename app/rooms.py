"""Rooms: Home Assistant's floors and areas, copied into World Assistant so rooms can carry settings of their own
(quiet hours today, which apply to noisy devices such as air conditioners; radiators and their valves ignore them by
default: a noisy one needs maintenance). Home Assistant stays the source of truth for what rooms there are and which floor each is on; a
sync refreshes the copy and never changes it there. A room that has gone from Home Assistant is kept (with its settings)
and marked, not deleted.

`merge` is pure; `sync` reads Home Assistant over its websocket (the address and token on the Home Assistant page)."""

from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy import text

log = logging.getLogger("wa.rooms")
WA_PREFIX = "world_assistant_"  # the identifier prefix of every device World Assistant announces


def merge(
    areas: list[dict[str, Any]], floors: list[dict[str, Any]], devices: list[dict[str, Any]]
) -> dict[str, Any]:
    """{rooms: [{area_id, name, floor, level}], devices: {identifier: area_id}} from Home Assistant's registries. Pure."""
    fl = {f.get("floor_id"): f for f in floors or []}
    rooms = []
    for a in areas or []:
        f = fl.get(a.get("floor_id")) or {}
        rooms.append({"area_id": a["area_id"], "name": a.get("name") or a["area_id"], "floor": f.get("name") or "",
                      "level": f.get("level")})  # fmt: skip
    mine: dict[str, str] = {}
    for d in devices or []:
        if not d.get("area_id"):
            continue
        for ident in d.get("identifiers") or []:
            if len(ident) == 2 and str(ident[1]).startswith(WA_PREFIX):
                mine[str(ident[1])] = d["area_id"]
    return {"rooms": rooms, "devices": mine}


async def sync(engine: Any) -> dict[str, Any]:
    """Refresh the rooms from Home Assistant. Quiet hours already set are kept. Raises when Home Assistant can't be read."""
    from app.ha_stats import HassError, _ask, access

    url, token = await access(engine)
    areas, devices = await _ask(
        url, token, [{"type": "config/area_registry/list"}, {"type": "config/device_registry/list"}]
    )
    try:  # floors came with Home Assistant 2024.4; older ones simply have none
        (floors,) = await _ask(url, token, [{"type": "config/floor_registry/list"}])
    except HassError:
        floors = []
    got = merge(areas or [], floors or [], devices or [])
    async with engine.begin() as conn:
        for r in got["rooms"]:
            await conn.execute(text(
                "INSERT INTO room (area_id, name, floor, level, present, updated_at) "
                "VALUES (:area_id, :name, :floor, :level, true, now()) "
                "ON CONFLICT (area_id) DO UPDATE SET name = EXCLUDED.name, floor = EXCLUDED.floor, "
                "level = EXCLUDED.level, present = true, updated_at = now()"), r)  # fmt: skip
        ids = [r["area_id"] for r in got["rooms"]]
        await conn.execute(
            text("UPDATE room SET present = false WHERE area_id <> ALL(:ids)"), {"ids": ids}
        )
        alias = dict((await conn.execute(text("SELECT area_id, merged_into FROM room WHERE merged_into IS NOT NULL"))).all())
        await conn.execute(text("DELETE FROM room_device"))
        for ident, area in got["devices"].items():
            area = alias.get(area, area)
            await conn.execute(
                text("INSERT INTO room_device (identifier, area_id) VALUES (:i, :a)"),
                {"i": ident, "a": area},
            )
    return {"rooms": len(got["rooms"]), "devices": len(got["devices"])}


async def listing(engine: Any) -> list[dict[str, Any]]:
    """Every room with its floor, quiet hours and the identifiers of World Assistant's devices in it."""
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT area_id, name, floor, level, quiet, target_c, present, automation, valves_automation, comfort_low_c, comfort_high_c, comfort_by, merged_into FROM room "
            "ORDER BY level NULLS LAST, floor, name"))).mappings().all()  # fmt: skip
        devs = (await conn.execute(text("SELECT identifier, area_id FROM room_device"))).all()
    out = []
    for r in rows:
        q = r["quiet"]
        out.append({**dict(r), "quiet": json.loads(q) if isinstance(q, str) else (q or []),
                    "devices": [i for i, a in devs if a == r["area_id"]]})  # fmt: skip
    return out


async def merge_into(engine: Any, area_id: str, into: str | None) -> None:
    """Treat `area_id` as part of the room `into` (its devices move there at once), or undo it with None. Raises
    ValueError for a room that does not exist, for itself, or for a target that is itself merged away."""
    async with engine.begin() as conn:
        have = {a: m for a, m in (await conn.execute(text("SELECT area_id, merged_into FROM room"))).all()}
        if area_id not in have:
            raise ValueError("No such room")
        if into is None:
            await conn.execute(text("UPDATE room SET merged_into = NULL, updated_at = now() WHERE area_id = :a"), {"a": area_id})
            return  # its devices come back to it at the next sync
        if into not in have:
            raise ValueError("No such room to merge into")
        if into == area_id:
            raise ValueError("A room cannot be merged into itself.")
        if have[into]:
            raise ValueError("That room is itself merged into another; merge into that one.")
        await conn.execute(text("UPDATE room SET merged_into = :i, updated_at = now() WHERE area_id = :a"), {"a": area_id, "i": into})
        # rooms already merged into this one now belong to the new target
        await conn.execute(text("UPDATE room SET merged_into = :i WHERE merged_into = :a"), {"a": area_id, "i": into})
        await conn.execute(text("UPDATE room_device SET area_id = :i WHERE area_id = :a"), {"a": area_id, "i": into})


async def quiet_by_device(engine: Any) -> dict[str, list[dict[str, Any]]]:
    """Each World Assistant device's room quiet hours, by its Home Assistant identifier (devices in rooms with none left out)."""
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT d.identifier, r.quiet FROM room_device d JOIN room r ON r.area_id = d.area_id "
            "WHERE r.quiet <> '[]'::jsonb"))).all()  # fmt: skip
    return {i: (json.loads(q) if isinstance(q, str) else q) for i, q in rows}


async def comfort_by_device(engine: Any) -> dict[str, tuple[float | None, float | None]]:
    """Each World Assistant device's room comfortable range (low, high), by its Home Assistant identifier; rooms with none left out."""
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT d.identifier, r.comfort_low_c, r.comfort_high_c FROM room_device d JOIN room r ON r.area_id = d.area_id "
            "WHERE r.comfort_low_c IS NOT NULL OR r.comfort_high_c IS NOT NULL"))).all()  # fmt: skip
    return {i: (lo, hi) for i, lo, hi in rows}


async def automation_off_by_device(engine: Any) -> set[str]:
    """The identifiers of World Assistant's devices in a room whose Automation is switched off."""
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT d.identifier FROM room_device d JOIN room r ON r.area_id = d.area_id WHERE NOT r.automation"))).all()  # fmt: skip
    return {i for (i,) in rows}


def parse_quiet(start: str | None, end: str | None) -> list[dict[str, Any]]:
    """The quiet windows for a start and an end time ("22:30", "07:00"): both or neither. Raises ValueError otherwise."""
    if not start and not end:
        return []
    if not start or not end:
        raise ValueError("Give both a quiet-from and a quiet-to time, or leave both empty.")
    for t in (start, end):
        h, _, m = t.partition(":")
        if not (h.isdigit() and m.isdigit() and 0 <= int(h) < 24 and 0 <= int(m) < 60):
            raise ValueError("Times must look like 22:30.")
    return [{"days": [], "start": start, "end": end}]
