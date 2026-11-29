"""The health of the Home Assistant sensors the whole-house temperature is built from: every 15 minutes read each ticked
sensor, keep its reading (so an offline sensor can be stood in for by what it usually reads), judge its battery and whether
it is still reporting, and send a phone notification (ntfy) when a battery is low or a sensor has been silent too long,
a low battery once a week and an offline sensor once a day. The result is kept for the page."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app import sensorhealth as SH
from app.config import get_settings
from app.jobs import tracked

log = logging.getLogger("wa.ecodan.health")
STATE_KEY = "ecodan.sensor_health"
OPT_KEYS = tuple(SH.DEFAULTS)
DAILY, WEEKLY = timedelta(hours=24), timedelta(days=7)


def opts(st: dict[str, Any]) -> dict[str, Any]:
    return {k: st[k] for k in OPT_KEYS if k in st}


async def readings(engine: Any, entity: str, days: int = 14) -> list[tuple[datetime, float]]:
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT at, c FROM house_sensor_reading WHERE entity = :e AND at > now() - make_interval(days => :d) ORDER BY at"),
            {"e": entity, "d": days})).all()  # fmt: skip
    return [(r[0], float(r[1])) for r in rows]


async def saved(engine: Any) -> dict[str, Any]:
    async with engine.connect() as conn:
        v = (
            await conn.execute(
                text("SELECT value FROM app_setting WHERE key = :k"), {"k": STATE_KEY}
            )
        ).scalar()
    return (json.loads(v) if isinstance(v, str) else v) or {}


async def _put(engine: Any, value: dict[str, Any]) -> None:
    async with engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"), {"k": STATE_KEY, "v": json.dumps(value)})  # fmt: skip


async def step(engine: Any, now: datetime | None = None) -> dict[str, Any]:
    from app import notify
    from app.ha_stats import HassError, sensor_status
    from app.modules.ecodan import control

    now = now or datetime.now(UTC)
    async with engine.connect() as conn:
        st = await control.settings(conn)
    tagged = [x for x in st["house_sensors"] if x.get("entity")]
    if not tagged:
        return {"sensors": 0}
    try:
        got = await sensor_status(engine, [x["entity"] for x in tagged])
    except HassError as exc:
        return {"error": str(exc)[:120]}
    prev = await saved(engine)
    said: dict[str, str] = dict(prev.get("said") or {})
    out: dict[str, Any] = {}
    sent = 0
    rows = []
    for x in tagged:
        ent = x["entity"]
        g = got.get(ent)
        name = x.get("name") or ent
        if g is None:
            out[ent] = {
                "name": name,
                "status": "offline",
                "say": "not known to Home Assistant",
                "battery": None,
            }
        else:
            b = g["battery"] and SH.Battery(
                g["battery"]["entity"], g["battery"]["level"], g["battery"]["low"]
            )
            out[ent] = {"name": name, **SH.assess(g["state"], g["age_min"], b, opts(st))}
            try:
                c = float(g["state"])
                if g["age_min"] is not None and g["age_min"] <= 30 and 5.0 <= c <= 35.0:
                    rows.append({"e": ent, "a": now, "c": c})
            except (TypeError, ValueError):
                pass
        s = out[ent]["status"]
        if s != "ok" and SH.due(said, f"{ent}:{s}", now, WEEKLY if s == "battery_low" else DAILY):
            title = {"offline": f"{name} is offline", "battery_low": f"{name}: battery low"}[s]
            when = now.isocalendar()[:2] if s == "battery_low" else now.date()
            r = await notify.send(engine, "home", f"sensor:{ent}:{s}:{when}", title,
                                  f"{out[ent]['say']}. The whole-house temperature " + ("is using its usual reading meanwhile." if s == "offline" else "depends on it."),
                                  priority=3, tags=["battery" if s == "battery_low" else "warning"])  # fmt: skip
            sent += 1 if r.get("sent") else 0
    if rows:
        async with engine.begin() as conn:
            await conn.execute(
                text(
                    "INSERT INTO house_sensor_reading (entity, at, c) VALUES (:e, :a, :c) ON CONFLICT DO NOTHING"
                ),
                rows,
            )
    async with engine.begin() as conn:
        await conn.execute(
            text("DELETE FROM house_sensor_reading WHERE at < now() - interval '15 days'")
        )
    await _put(
        engine,
        {
            "at": now.isoformat(),
            "sensors": out,
            "said": {
                k: v for k, v in said.items() if now - datetime.fromisoformat(v) < timedelta(days=8)
            },
        },
    )
    return {
        "sensors": len(out),
        "stored": len(rows),
        "notified": sent,
        "problems": sum(1 for v in out.values() if v["status"] != "ok"),
    }


async def estimate(
    engine: Any, entity: str, silent_h: float, st: dict[str, Any], now: datetime | None = None
) -> dict[str, Any] | None:
    """A stand-in reading for an offline sensor, from what it usually reads at this hour; None when there is none to give."""
    return SH.stand_in(
        await readings(engine, entity),
        silent_h,
        now or datetime.now(UTC),
        ZoneInfo(get_settings().local_tz),
        opts(st),
    )


async def ecodan_sensor_health(ctx: dict[str, Any]) -> Any:
    return await tracked(ctx["engine"], "ecodan_sensor_health", lambda: step(ctx["engine"]))
