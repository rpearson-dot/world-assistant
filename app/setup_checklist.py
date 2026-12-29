"""What is set up and working, for the status page: each data source, Home Assistant, routing and home.

Reads only what this application knows: which keys are present (never their values), the last run of each
job, and what the worker last managed to publish to Home Assistant.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any

import httpx
from fastapi import APIRouter, Depends, Request
from sqlalchemy import text

from app.auth import require_token
from app.config import Settings, get_settings
from app.ha_publish import HA_LAST_KEY
from app.localnet import is_local
from app.modules import registry
from app.modules.model import Module
from app.mqtt_config import MqttConf, from_env, load

log = logging.getLogger(__name__)
router = APIRouter(prefix="/v1/setup", tags=["status"], dependencies=[Depends(require_token)])

from app.setup_states import (
    FAILING,
    LIMITED,
    MISSING,
    OFF,
    READY,
    WAITING,
)

# A data source on this list is a module (app/modules). The row for each comes from its declaration.
Source = Module


def sources() -> tuple[Module, ...]:
    return tuple(m for m in registry.modules() if m.listed)


SOURCES = sources()  # the built-ins; 3rd party modules appear in sources()


def _has(s: Settings, name: str) -> bool:
    try:
        return bool(str(getattr(s, name, "") or "").strip())
    except Exception:  # noqa: BLE001 - a vault that cannot be reached: report it as not there
        return False


def _key_state(src: Source, s: Settings) -> tuple[bool, list[str]]:
    """(usable, missing key names)."""
    present = {k: _has(s, k) for k in src.keys}
    missing = [k for k, ok in present.items() if not ok]
    if not src.keys:
        return True, []
    if src.key_optional or any(_has(s, x) for x in src.extra_ready):
        return True, missing
    ok = any(present.values()) if src.any_key else not missing
    return ok, missing


def judge(src: Source, s: Settings, runs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """One checklist row. `runs`: the latest job_run per job name."""
    usable, missing = _key_state(src, s)
    out: dict[str, Any] = {"id": src.id, "name": src.name, "unlocks": src.unlocks, "needs_key": bool(src.keys),
                           "link": src.link, "note": src.note, "missing_keys": missing,
                           "keys": list(src.keys) + list(src.more_keys), "any_key": src.any_key, "key_optional": src.key_optional}  # fmt: skip
    mine = [runs[j] for j in src.jobs if j in runs]
    last_ok = max(
        (r["finished_at"] for r in mine if r["status"] == "ok" and r["finished_at"]), default=None
    )
    out["last_ok"] = last_ok.isoformat() if isinstance(last_ok, datetime) else last_ok
    if src.switch and not getattr(s, src.switch, True):
        out["state"] = OFF
        return out
    if not usable:
        out["state"] = MISSING
        return out
    latest = max(mine, key=lambda r: r["started_at"], default=None)
    waiting_for = (
        (latest.get("result") or {}).get("not_set_up")
        if latest and isinstance(latest.get("result"), dict)
        else None
    )
    if latest and latest["status"] == "error":
        out["state"], out["error"] = FAILING, (latest.get("error") or "")[:300]
    elif waiting_for:  # it runs, but there is nothing to do until something is set up
        out["state"], out["note"] = MISSING, str(waiting_for)
    elif src.jobs and not mine:
        out["state"] = WAITING
    elif src.key_optional and missing:
        out["state"] = LIMITED
    else:
        out["state"] = READY
    return out


async def broker_needed(engine: Any, on: set[str]) -> list[str]:
    """What needs the MQTT broker here: Home Assistant when you say it is used, and any switched-on module that says so."""
    from app import house

    out = []
    try:
        if await house.get(engine, "home_assistant"):
            out.append("Home Assistant")
    except Exception:
        log.warning("setup: could not read the house settings", exc_info=True)
    for mid, ask in registry.provided("mqtt.needed"):
        if mid not in on:
            continue
        try:
            why = await ask(engine)
        except Exception:
            log.warning("setup: %s could not say whether it needs the broker", mid, exc_info=True)
            continue
        if why:
            out.append(str(why))
    return out


def home_assistant(
    s: Settings,
    last: dict[str, Any] | None,
    conf: MqttConf | None = None,
    needed: list[str] | None = None,
) -> dict[str, Any]:
    conf = conf or from_env(s)
    out: dict[str, Any] = {"id": "ha", "name": "MQTT and Home Assistant", "link": "/settings#modules",
                           "unlocks": "Sensors and ready-made dashboards in Home Assistant; the car (OVMS) and an ocpp2mqtt charger work over it",
                           "needed_for": needed or [],
                           "broker": f"{conf.host}:{conf.port}" if conf.host else "", "tls": conf.tls}  # fmt: skip
    if not conf.active or not s.ha_publish:
        out["state"] = MISSING if needed and not conf.active else OFF
        out["note"] = (
            f"No broker set. Needed for {' and '.join(needed)}: add it on the Modules tab, under Core, MQTT."
            if needed
            else "No broker set. Only needed for Home Assistant, a car's OVMS module or an ocpp2mqtt charger."
        )
    elif not last:
        out["state"] = WAITING
        out["note"] = f"Publishing to {conf.host}:{conf.port}" + (
            " (encrypted)." if conf.tls else "."
        )
    elif last.get("ok"):
        out["state"], out["last_ok"] = READY, last.get("at")
        out["note"] = f"{last.get('sensors', 0)} sensors on {conf.host}:{conf.port}" + (
            ", encrypted." if conf.tls else "."
        )
    else:
        out["state"], out["error"] = FAILING, last.get("error") or "could not reach the broker"
    return out


async def notifications(engine: Any, s: Settings) -> dict[str, Any]:
    """The Notifications core module as a Setup row: working once the ntfy server is there and notifications are on."""
    from app import notify

    out: dict[str, Any] = {"id": "notifications", "name": "Notifications", "link": "/notifications",
                           "unlocks": "Alerts on your phone: low batteries, flood warnings, a sync failing"}  # fmt: skip
    try:
        st = await notify.settings(engine)
    except Exception:  # noqa: BLE001 - the page must still show the rest
        st = {}
    if not s.ntfy_url:
        out["state"], out["note"] = OFF, "No ntfy server: add docker-compose.tailscale.yml (see docs/notifications.md)."
    elif not st.get("enabled"):
        out["state"], out["note"] = WAITING, "The ntfy server is there; switch notifications on and subscribe on your phone."
    else:
        out["state"] = READY
    return out


async def routing(s: Settings) -> dict[str, Any]:
    out: dict[str, Any] = {"id": "routing", "name": "Routing (Valhalla)",
                           "unlocks": "Real road routes for trips, so road events, fuel and conditions follow them",
                           "note": "Optional container: docker-compose.routing.yml (downloads about 2 GB)."}  # fmt: skip
    try:
        async with httpx.AsyncClient(timeout=1.5) as c:
            r = await c.get(s.valhalla_url.rstrip("/") + "/status")
        out["state"] = READY if r.status_code == 200 else WAITING
    except httpx.HTTPError:
        out["state"] = OFF
    return out


async def checklist(request: Request) -> dict[str, Any]:
    s = get_settings()
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT DISTINCT ON (job) job, started_at, finished_at, status, error, result FROM job_run "
            "ORDER BY job, started_at DESC"))).mappings().all()  # fmt: skip
        home = (
            await conn.execute(
                text("SELECT count(*) FROM place WHERE kind = 'home' OR id = 'home'")
            )
        ).scalar_one()
    runs = {r["job"]: dict(r) for r in rows}
    try:
        raw = await request.app.state.redis.get(HA_LAST_KEY)
        last = json.loads(raw) if raw else None
    except Exception:  # noqa: BLE001 - the page must still show the rest
        last = None
    from app.modules import selection
    from app.modules.flows import flow

    mods = list(registry.modules())
    on = selection.enabled_ids(mods, await selection.load(request.app.state.engine, fresh=True))
    needed = await broker_needed(request.app.state.engine, on)

    def row(x: Source) -> dict[str, Any]:
        r = judge(x, s, runs)
        r["module"], r["enabled"], r["category"], r["required"] = True, x.id in on, x.category, x.required
        r["page"] = (
            x.link
            if x.link.startswith("/")
            else next((p for p in x.prefixes if not p.startswith("/v1")), None)
        )
        r["needed_by"] = [m.name for m in mods if m.id in on and x.id in m.needs]
        r["flow"] = flow(x)
        if not r["enabled"]:
            r["state"] = OFF
        return r

    here = [x for x in sources() if registry.in_this_install(x.id)]
    keyed = [row(x) for x in here if x.keys]
    free = [row(x) for x in here if not x.keys]
    you = [
        {"id": "home", "name": "Your home", "unlocks": "The default place for fuel, events, pollen and the map",
         "state": READY if home else MISSING, "link": "/places",
         "note": "" if home else "Add a place called home on the Places page."},
        home_assistant(s, last, (await load(request.app.state.engine))[0], needed),
        await notifications(request.app.state.engine, s),
        await routing(s),
        *[await check(s) for _, check in registry.provided("setup.check")],
    ]  # fmt: skip
    from app.modules.model import CATEGORIES

    # What a working install needs: your home, the MQTT broker when something here uses it, and any module that says it
    # is required. The rest is optional, so Setup and the command-line walk can stop once these are ready.
    for x in you:
        x["required"] = x["id"] == "home" or (x["id"] == "ha" and bool(needed))
    must = [x for x in [*you, *keyed, *free] if x.get("required") and x.get("enabled", True)]
    return {
        "required_ready": all(x["state"] in (READY, LIMITED) for x in must),
        "required_missing": [x["name"] for x in must if x["state"] not in (READY, LIMITED)],
        "local": is_local(request, request.method),
        "you": you,
        "keys": keyed,
        "free": free,
        "categories": CATEGORIES,
    }


@router.get("")
async def setup(request: Request) -> dict[str, Any]:
    """The setup checklist: what each source unlocks, whether it is set up and working, and where to get a key."""
    return await checklist(request)
