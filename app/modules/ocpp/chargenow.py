"""Charge now: start charging the car straight away, whatever else is set.

It sets the charger to On (which the charging plan, Home Assistant's switch, World Assistant's planner and the car's
target guard all leave alone), lifts any maximum current set on the charger, and starts a charge. It is a one-off: when
the car is unplugged (or after a day, whichever comes first), the charger goes back to the mode it was in and its
current limit comes back. Choosing a mode yourself (here or in Home Assistant) ends it too.

The car itself can still stop at its own charge limit, set in the car or its app: nothing here can override that."""

from __future__ import annotations

import contextlib
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from app import actions
from app.modules.ocpp import protocol, store

log = logging.getLogger(__name__)
KEY = "charge_now"
MAX_AGE = timedelta(hours=24)
GRACE = timedelta(minutes=3)  # the car may show "Available" for a moment while a charge starts
UNPLUGGED = {"Available", "Unavailable"}


def active(st: dict[str, Any]) -> dict[str, Any] | None:
    v = st.get(KEY)
    return v if isinstance(v, dict) and v.get("since") else None


def shown_mode(st: dict[str, Any]) -> str:
    """The mode as Home Assistant and the pages show it: "charge now" while it lasts."""
    return "charge now" if active(st) else str(st.get("mode") or "auto")


async def _send(engine: Any, redis: Any, backend: str, cid: str, action: str, args: dict[str, Any]) -> dict[str, Any]:
    payload = protocol.command_payload(action, args, transaction_id=None)
    try:
        if backend == "ocpp2mqtt":
            from app.modules.ocpp import bridge

            return await bridge.command(engine, cid, action, payload)
        from app.modules.ocpp import server

        return await server.ask(redis, cid, action, payload)
    except Exception as exc:  # noqa: BLE001 - reported, and the rest still tried
        return {"ok": False, "error": str(exc)[:200]}


async def _apply(engine: Any, redis: Any, backend: str, cid: str, mode: str, reason: str) -> dict[str, Any]:
    try:
        if backend == "ocpp2mqtt":
            from app.modules.ocpp import bridge

            return await bridge.apply_mode(engine, cid, mode, reason)
        from app.modules.ocpp import server

        return await server.ask(redis, cid, "WA.Mode", {"mode": mode})
    except Exception as exc:  # noqa: BLE001 - reported, and the rest still tried
        return {"ok": False, "error": str(exc)[:200]}


async def start(engine: Any, redis: Any, reason: str = "asked here") -> dict[str, Any]:
    """Charge now: On, no current limit, a charge started on every charger. Remembers what to go back to."""
    async with engine.begin() as conn:
        st = await store.settings(conn)
        was = active(st)
        back = {"mode": was["mode"], "max_current_a": was.get("max_current_a")} if was else {
            "mode": str(st.get("mode") or "auto"), "max_current_a": st.get("max_current_a")}  # fmt: skip
        await store.save_settings(conn, {**st, "mode": "on", KEY: {"since": datetime.now(UTC).isoformat(), **back}})
        ids = [r["id"] for r in await store.chargers(conn)]
    backend = str(st.get("backend") or "builtin")
    done: dict[str, Any] = {}
    for cid in ids:
        d: dict[str, Any] = {}
        if back.get("max_current_a"):
            d["limit_lifted"] = await _send(engine, redis, backend, cid, "ClearChargingProfile", {})
        d["on"] = await _apply(engine, redis, backend, cid, "on", "charge now")
        if backend != "ocpp2mqtt":  # the built-in server starts a charge only from some states: ask anyway
            d["start"] = await _send(engine, redis, backend, cid, "RemoteStartTransaction", {})
        done[cid] = d
        with contextlib.suppress(Exception):
            async with engine.begin() as conn:
                await store.event(conn, cid, "mode", f"Charge now ({reason}): charging whatever else is set, until unplugged", {"done": d})
    ha = "Home Assistant" if reason == "from Home Assistant" else None
    await actions.did(engine, "ocpp", "Started Charge now", "charges whatever else is set, until the car is unplugged", who=ha)
    return {"charging_now": True, "goes_back_to": back["mode"], "chargers": done,
            "note": "Back to " + back["mode"].capitalize() + " when the car is unplugged. The car's own charge limit still applies."}  # fmt: skip


async def end(engine: Any, redis: Any, reason: str = "asked here", apply_mode: bool = True) -> dict[str, Any]:
    """Back to the mode and current limit from before. With apply_mode False, only the limit and the flag (the mode
    was just chosen by someone, and is theirs)."""
    async with engine.begin() as conn:
        st = await store.settings(conn)
        was = active(st)
        if not was:
            return {"charging_now": False}
        mode = str(was.get("mode") or "auto") if apply_mode else str(st.get("mode") or "auto")
        new = {k: v for k, v in st.items() if k != KEY}
        new["mode"] = mode
        await store.save_settings(conn, new)
        ids = [r["id"] for r in await store.chargers(conn)]
    backend = str(st.get("backend") or "builtin")
    done: dict[str, Any] = {}
    for cid in ids:
        d: dict[str, Any] = {}
        if apply_mode:
            d["mode"] = await _apply(engine, redis, backend, cid, mode, "charge now over")
        if amps := was.get("max_current_a"):
            d["limit"] = await _send(engine, redis, backend, cid, "SetChargingProfile", {"amps": int(amps)})
        done[cid] = d
        with contextlib.suppress(Exception):
            async with engine.begin() as conn:
                await store.event(conn, cid, "mode", f"Charge now over ({reason}): back to {mode.capitalize()}", {"done": d})
    if apply_mode:  # otherwise a mode was just chosen, and that is what is noted
        asked = reason in ("asked here", "asked the assistant")
        await actions.did(engine, "ocpp", f"Ended Charge now: back to {mode.capitalize()}", "" if asked else reason, who=None if asked else actions.ITSELF)
    return {"charging_now": False, "mode": mode, "chargers": done}


async def watch(engine: Any, redis: Any, now: datetime | None = None) -> str | None:
    """Every few minutes: end Charge now once the car is unplugged, or after a day."""
    async with engine.connect() as conn:
        st = await store.settings(conn)
        was = active(st)
        if not was:
            return None
        rows = await store.chargers(conn)
    now = now or datetime.now(UTC)
    since = datetime.fromisoformat(str(was["since"]))
    if now - since > MAX_AGE:
        await end(engine, redis, "a day has passed")
        return "charge now ended: a day has passed"
    if now - since > GRACE and rows and all(str(r.get("status") or "") in UNPLUGGED for r in rows):
        await end(engine, redis, "the car was unplugged")
        return "charge now ended: unplugged"
    return None

