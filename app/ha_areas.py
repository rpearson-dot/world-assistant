"""Put World Assistant's own Home Assistant devices (the air conditioners, the Nest) in the right rooms.

Each device's name is matched to the closest of Home Assistant's own areas, so a misspelling ("Master Bedrom") or a
different form ("Sams Bedroom" for "Sam's Bedroom") still lands in the right room. Nothing is guessed when the match is
weak or two areas fit equally well: that device is left for the person. A device that already has a room is never moved."""

from __future__ import annotations

import difflib
import logging
import re
from typing import Any

log = logging.getLogger("wa.ha.areas")
CUTOFF = 0.78  # how alike the names must be
MARGIN = 0.04  # the best match must beat the next by this, or it is ambiguous


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower().replace("'", "").replace("’", "")).strip()


def closest_area(
    name: str, areas: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, float, str]:
    """(area, score, why). The area is None when nothing is close enough or two are equally close. Pure."""
    n = _norm(name)
    scored = sorted(((difflib.SequenceMatcher(None, n, _norm(str(a.get("name") or ""))).ratio(), a) for a in areas),
                    key=lambda x: -x[0])  # fmt: skip
    if not scored or not n:
        return None, 0.0, "no areas"
    best, area = scored[0]
    if best < CUTOFF:
        return None, round(best, 2), "no area is close enough"
    if len(scored) > 1 and best - scored[1][0] < MARGIN and best < 1.0:
        return None, round(best, 2), f"{area['name']} and {scored[1][1]['name']} fit equally well"
    return area, round(best, 2), ""


def plan(
    wanted: list[dict[str, str]], areas: list[dict[str, Any]], devices: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """For each wanted device {identifier, name}: what to do. status is "set" (with device_id, area_id), "has area",
    "not in Home Assistant yet" or "left" (with why). Pure."""
    by_ident = {}
    for d in devices:
        for ident in d.get("identifiers") or []:
            if len(ident) == 2:
                by_ident[str(ident[1])] = d
    out = []
    for w in wanted:
        d = by_ident.get(w["identifier"])
        if d is None:
            out.append({"name": w["name"], "status": "not in Home Assistant yet"})
        elif d.get("area_id"):
            out.append({"name": w["name"], "status": "has area"})
        else:
            area, score, why = closest_area(w["name"], areas)
            if area is None:
                out.append({"name": w["name"], "status": "left", "why": why})
            else:
                out.append({"name": w["name"], "status": "set", "device_id": d["id"], "area_id": area["area_id"],
                            "area": area["name"], "score": score})  # fmt: skip
    return out


async def place(engine: Any) -> list[dict[str, Any]]:
    """Ask each module for its devices, match them to Home Assistant's areas and set the room on those with none."""
    from app.ha_stats import _ask, access
    from app.modules import registry

    wanted: list[dict[str, str]] = []
    for mid, fn in registry.provided("ha.devices"):
        try:
            wanted += list(await fn(engine))
        except Exception:
            log.warning("module %s: ha.devices failed", mid, exc_info=True)
    if not wanted:
        return []
    url, token = await access(engine)
    areas, devices = await _ask(
        url, token, [{"type": "config/area_registry/list"}, {"type": "config/device_registry/list"}]
    )
    steps = plan(wanted, areas or [], devices or [])
    todo = [s for s in steps if s["status"] == "set"]
    if todo:
        await _ask(
            url,
            token,
            [
                {
                    "type": "config/device_registry/update",
                    "device_id": s["device_id"],
                    "area_id": s["area_id"],
                }
                for s in todo
            ],
        )
    try:  # the rooms copy follows the placement
        from app import rooms

        await rooms.sync(engine)
    except Exception:  # noqa: BLE001 - the placement is done; the Rooms page has its own update button
        log.info("rooms: could not refresh after placing devices", exc_info=True)
    return [{k: v for k, v in s.items() if k not in ("device_id", "area_id")} for s in steps]
