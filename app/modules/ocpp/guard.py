"""The target guard: in Auto, the charger does not take the car past the charge target set on it.

Whichever plan started a charge (Home Assistant's or World Assistant's), and whatever happened in between (the
charger restarting, a command lost, a plan that thinks the car is unplugged), a charge in Auto ends once the car
reaches its target, and none is started or resumed above it. Boost to 100% (on the car, Vehicles page) overrides it.
On, the manual setting, is left alone: it means charge.

It acts only on a fresh reading from the car (OVMS, under FRESH_S old). Without one it does nothing, rather than guess:
an old figure could stop a charge the car needs.

Each stop is logged on the Charger page; the stop is sent again at most every RESEND_S while a charge carries on.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app import actions

log = logging.getLogger("wa.ocpp.guard")

FRESH_S = 1800.0  # the car's reading must be younger than this to act on
DEFAULT_TARGET = 80.0  # a car with no target saved
RESEND_S = 900.0  # a stop that did not end the charge is sent again after this long


@dataclass(frozen=True)
class Car:
    soc: float | None  # the car's charge, %
    age_s: float | None  # how old that reading is
    target: float
    boost: bool

    @property
    def fresh(self) -> bool:
        return self.soc is not None and self.age_s is not None and self.age_s <= FRESH_S

    @property
    def at_target(self) -> bool:
        """At or past the target on a fresh reading, with no boost. False when not known."""
        return not self.boost and self.fresh and float(self.soc) >= self.target  # type: ignore[arg-type]

    def words(self) -> str:
        return f"the car is at {self.soc:.0f}%, its target is {self.target:.0f}%"


async def car(conn: Any, now: datetime | None = None) -> Car | None:
    """The electric car's charge, its age, target and boost. None when there is no electric car or no reading at all."""
    now = now or datetime.now(UTC)
    try:
        from app.modules.vehicles import vehicles as vehstore

        ev = await vehstore.ev_charge(conn)
    except Exception:  # noqa: BLE001 - no vehicles module or table: nothing to guard against
        return None
    if not ev:
        return None
    soc = age = None
    try:
        from app.modules.ovms import parse
        from app.modules.ovms import store as ovstore

        for v in await ovstore.vehicles(conn):
            got = parse.alert_soc(await ovstore.metrics(conn, v), now, max_age_s=10**9)
            if got is not None:
                m = await ovstore.metrics(conn, v)
                key = "xnl.v.b.soc.instrument" if got[1] == "dashboard" else "v.b.soc"
                soc, age = got[0], (now - m[key][1]).total_seconds()
                break
    except Exception:
        log.debug("guard: no reading from the car", exc_info=True)
    target = float(ev.get("target_soc") or DEFAULT_TARGET)
    return Car(soc=soc, age_s=age, target=target, boost=bool(ev.get("charge_boost")))


async def refuse_start(engine: Any) -> str | None:
    """Why a charge must not start now (in Auto), or None to let it. Used before every start or resume."""
    async with engine.connect() as conn:
        c = await car(conn)
    if c is not None and c.at_target:
        return f"not started: {c.words()}"
    return None


SENT_KEY = "wa:ocpp:guard:{cid}"  # a stop was sent for this charger lately (Redis, RESEND_S)


async def enforce(engine: Any, redis: Any) -> list[str]:
    """Stop each charge in Auto whose car is at its target. Returns what was done, for the job's result."""
    from app.modules.ocpp import store

    done: list[str] = []
    async with engine.connect() as conn:
        st = await store.settings(conn)
        if str(st.get("mode") or "auto") != "auto":
            return done  # On and Off are the switch's own
        c = await car(conn)
        if c is None or not c.at_target:
            return done
        open_ = [(r["id"], await store.open_transaction(conn, r["id"])) for r in await store.chargers(conn)]
    backend = str(st.get("backend") or "builtin")
    for cid, tid in open_:
        if tid is None:
            continue
        key = SENT_KEY.format(cid=cid)
        try:
            if await redis.get(key):
                continue  # sent lately; give the charger time to answer
            await redis.set(key, "1", ex=int(RESEND_S))
            from app.modules.ocpp import server

            await redis.set(server.wanted_key(cid), "0", ex=86400)  # no restart may pick it up again
        except Exception:
            log.debug("guard: redis unavailable", exc_info=True)
        payload = {"transactionId": int(tid)}
        try:
            if backend == "ocpp2mqtt":
                from app.modules.ocpp import bridge

                answer = await bridge.command(engine, cid, "RemoteStopTransaction", payload)
            else:
                from app.modules.ocpp import server

                answer = await server.ask(redis, cid, "RemoteStopTransaction", payload)
        except Exception as exc:  # noqa: BLE001 - logged on the Charger page; tried again after RESEND_S
            answer = {"ok": False, "error": str(exc)[:200]}
        async with engine.begin() as conn:
            await store.event(conn, cid, "command", f"Stopped at the car's target: {c.words()}", {"answer": answer})
        await actions.did(engine, "ocpp", "Stopped charging the car", c.words(), who=actions.ITSELF, ok=bool(answer.get("ok")),
                          detail=str(answer.get("error") or ""))  # fmt: skip
        done.append(f"{cid}: stopped ({c.words()})")
    return done
