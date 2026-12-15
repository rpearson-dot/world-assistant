"""The automatic-update switch (on the status page), the "Update now", "Check for updates" and "Restore" buttons, and
the record of the last attempt, the newest release found and the steps of the job in progress.

The api cannot restart containers, and should not be able to. The switch is only a stored flag.
The updater container (scripts/updater.sh runs scripts/auto-deploy.sh nightly) reads it, does the update, and posts the
outcome back here so the status page can show it.

"Update now" is a stored request in the same way. The updater container (scripts/updater.sh: auto-deploy.sh
--if-requested, every minute) sees it, claims it, and runs the same update as --now: signature check, backup, page and endpoint check,
and rollback. Its report clears the request. A claim more than STALE_S old with no report counts as not picked up, so
a job that died part-way does not leave the button stuck.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from app import backup
from app.auth import require_token
from app.version import COMMIT, VERSION

router = APIRouter(
    prefix="/v1/auto-deploy", tags=["auto-deploy"], dependencies=[Depends(require_token)]
)

SWITCH = "auto_deploy"
LAST = "auto_deploy_last"
ASK = "auto_deploy_request"
AVAILABLE = "auto_deploy_available"
PROGRESS = "auto_deploy_progress"
TIMES = "auto_deploy_times"  # how long the last updates took, for the page's estimate
TIMES_KEPT = 10
TIMES_AVERAGED = 5
GUESS_MIN = 15  # before any update has been timed
STALE_S = 45 * 60  # an update that has not reported in this long has died
Kind = Literal["update", "check", "restore", "apply"]

# The steps the page shows as a checklist, in order. The updater posts each as it starts and finishes it, by id.
STEPS: dict[str, list[tuple[str, str]]] = {
    "update": [
        ("pull", "Look for the newest release"),
        ("verify", "Check its signature"),
        ("backup", "Take a backup"),
        ("files", "Move the project files to the new release"),
        ("deploy", "Start the new version beside the old, check it and take over"),
    ],
    "check": [("pull", "Look for the newest release"), ("notes", "Read what changed")],
    # settings saved in the app that need the server's files (Logs > Sending: the other containers' logs)
    "apply": [
        ("files", "Switch the chosen parts on or off"),
        ("restart", "Restart the containers they change"),
        ("check", "Check the pages answer"),
    ],
    "restore": [
        ("safety", "Take a backup of the data as it is now"),
        ("stop", "Stop the worker"),
        ("restore", "Put the backup's data back"),
        ("start", "Start everything again"),
        ("check", "Check the pages answer"),
    ],
}


class SwitchIn(BaseModel):
    enabled: bool
    # when the nightly update runs (HH:MM, local time); empty: WA_UPDATE_AT on the server, else 04:00
    at: str | None = Field(default=None, pattern=r"^([01]?\d|2[0-3]):[0-5]\d$|^$")
    # hold the nightly update while the car is charging (tried again every 10 minutes for three hours)
    wait_while_charging: bool = True


CHARGER = "sensor.wa_charger_status"  # the charger's state in Home Assistant (World Assistant's car package)


async def hold(request: Request, wait: bool) -> dict[str, Any]:
    """Should the nightly update wait? While the car is charging, a restart can make Home Assistant's charging plan
    stop and restart the charge, so it waits. Not knowing (no Home Assistant, or it does not answer) does not hold."""
    if not wait:
        return {"held": False, "why": None}
    import httpx

    from app.ha_discover import ha_api

    api = await ha_api(request.app.state.engine)
    if not api:
        return {"held": False, "why": None}
    try:
        async with httpx.AsyncClient(
            base_url=api[0].rstrip("/"), timeout=5, headers={"Authorization": f"Bearer {api[1]}"}
        ) as c:
            r = await c.get(f"/api/states/{CHARGER}")
        status = r.json().get("state") if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        status = None
    if status == "Charging":
        return {"held": True, "why": "the car is charging"}
    return {"held": False, "why": None, "charger": status}


class RequestIn(BaseModel):
    kind: Kind = "update"
    backup: str | None = Field(default=None, max_length=120)  # restore: which one


class StepIn(BaseModel):
    kind: Kind | None = None  # with state "start": begin a new checklist of this kind
    step: str | None = Field(default=None, max_length=40)
    state: Literal["start", "finish", "running", "done", "failed", "skipped"]
    note: str = Field(default="", max_length=300)


class Note(BaseModel):
    version: str = Field(max_length=40)
    text: str = Field(max_length=20000)


class AvailableIn(BaseModel):
    version: str = Field(max_length=80)  # the newest release found
    newer: bool  # newer than the one running
    notes: list[Note] = Field(default_factory=list, max_length=40)  # what changed, newest first
    notes_missing: str = Field(
        default="", max_length=300
    )  # why there are none, when there are none


class ReportIn(BaseModel):
    # updated: now running the new version. unchanged: nothing newer. refused: not applied, and why.
    # rolled_back: the update failed its checks and the previous version is running again.
    # failed: could not update and could not confirm the old version either: needs a look.
    result: Literal["updated", "unchanged", "refused", "rolled_back", "failed", "held", "restored"]
    message: str = Field(default="", max_length=1000)
    from_version: str | None = Field(default=None, max_length=80)
    to_version: str | None = Field(default=None, max_length=80)


async def _get(request: Request, key: str) -> dict[str, Any] | None:
    async with request.app.state.engine.connect() as conn:
        row = (
            await conn.execute(
                text("SELECT value, updated_at FROM app_setting WHERE key = :k"), {"k": key}
            )
        ).first()
    if row is None:
        return None
    value = row[0] if isinstance(row[0], dict) else json.loads(row[0])
    return {**value, "at": row[1].isoformat()}


async def _put(request: Request, key: str, value: dict[str, Any]) -> None:
    async with request.app.state.engine.begin() as conn:
        await conn.execute(
            text(
                """
                INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now())
                ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()
                """
            ),
            {"k": key, "v": json.dumps(value)},
        )


def _ask_view(ask: dict[str, Any] | None, now: datetime) -> dict[str, Any] | None:
    """The open "Update now" request, if any: asked when, picked up when. None once reported or given up on."""
    if not ask or not ask.get("asked"):
        return None
    claimed = ask.get("claimed")
    if claimed and now - datetime.fromisoformat(claimed) > timedelta(seconds=STALE_S):
        return None
    return {
        "asked": ask["asked"],
        "claimed": claimed,
        "kind": ask.get("kind", "update"),
        "backup": ask.get("backup"),
    }


def estimate(times: list[dict[str, Any]] | None) -> dict[str, Any]:
    """How long an update takes: the average of the last few, rounded to the nearest 5 minutes (at least 5)."""
    secs = [float(t["seconds"]) for t in (times or [])[-TIMES_AVERAGED:] if t.get("seconds") is not None]
    if not secs:
        return {"minutes": GUESS_MIN, "from": 0}
    avg = sum(secs) / len(secs) / 60
    return {"minutes": max(5, int(avg / 5 + 0.5) * 5), "from": len(secs)}


async def _timed(request: Request, cur: dict[str, Any], finished: str) -> None:
    """Remember how long a successful update took (from the checklist's start to its report)."""
    try:
        took = (datetime.fromisoformat(finished) - datetime.fromisoformat(cur["started"])).total_seconds()
    except (KeyError, TypeError, ValueError):
        return
    if not 0 < took < STALE_S:
        return
    times = list(((await _get(request, TIMES)) or {}).get("times") or [])
    times.append({"finished": finished, "seconds": round(took, 1)})
    await _put(request, TIMES, {"times": times[-TIMES_KEPT:]})


async def state(request: Request) -> dict[str, Any]:
    switch = await _get(request, SWITCH)
    last = await _get(request, LAST)
    ask = _ask_view(await _get(request, ASK), datetime.now(UTC))
    wait = bool(switch.get("wait_while_charging", True)) if switch else True
    return {
        "enabled": bool(switch and switch.get("enabled")),
        "nightly_at": (switch or {}).get("nightly_at") or None,
        "wait_while_charging": wait,
        "hold": await hold(request, wait),
        "changed_at": switch["at"] if switch else None,
        "running": {"version": VERSION, "commit": COMMIT},
        "last_run": last,
        "available": await _get(request, AVAILABLE),
        "progress": await _get(request, PROGRESS),
        "update_takes": estimate(((await _get(request, TIMES)) or {}).get("times")),
        "request": ask,
        "pending": bool(
            ask and not ask["claimed"]
        ),  # for the server's job: an update is asked for and not yet taken
    }


@router.get("")
async def get_state(request: Request) -> dict[str, Any]:
    return await state(request)


@router.put("")
async def set_switch(body: SwitchIn, request: Request) -> dict[str, Any]:
    await _put(
        request,
        SWITCH,
        {
            "enabled": body.enabled,
            "nightly_at": body.at or None,
            "wait_while_charging": body.wait_while_charging,
        },
    )
    return await state(request)


@router.post("/request", status_code=202)
async def ask_now(
    request: Request, body: Annotated[RequestIn | None, Body()] = None
) -> dict[str, Any]:
    """Update now, Check for updates or Restore: the server's every-minute job picks it up. Asking again for the
    same thing while one is open changes nothing; asking for something else while one is open is refused."""
    body = body or RequestIn()
    open_ask = (await state(request))["request"]
    if open_ask:
        if open_ask["kind"] != body.kind:
            raise HTTPException(409, f"a {open_ask['kind']} is already waiting or running")
        return await state(request)
    chosen: str | None = None
    if body.kind == "restore":
        chosen = await _check_restorable(body.backup)
    await _put(
        request, ASK,
        {"asked": datetime.now(UTC).isoformat(), "claimed": None, "kind": body.kind, "backup": chosen},
    )  # fmt: skip
    return await state(request)


async def _check_restorable(name: str | None) -> str:
    """A backup that exists, reads, and has this database's schema version (the data and the code must agree)."""
    if not name:
        raise HTTPException(422, "say which backup to restore")
    try:
        path = backup.path_for(name)
    except FileNotFoundError:
        raise HTTPException(404, "no such backup") from None
    manifest = await asyncio.to_thread(backup.read_manifest, path)
    if manifest is None:
        raise HTTPException(409, "that file is not a readable backup")
    head = await asyncio.to_thread(backup.current_head)
    if head is None or manifest.get("alembic_head") != head:
        raise HTTPException(
            409,
            f"that backup is from version {manifest.get('app_version') or 'unknown'}, whose database layout differs from "
            "this one's, so it cannot be put back here. Restore it on that release (docs/backup.md).",
        )
    return name


@router.delete("/request")
async def cancel(request: Request) -> dict[str, Any]:
    """Take back an "Update now" the server has not picked up yet."""
    s = await state(request)
    if s["request"] and s["request"]["claimed"]:
        raise HTTPException(409, "the server has already started this update")
    await _put(request, ASK, {})
    return await state(request)


@router.get("/server")
async def server_parts(request: Request) -> dict[str, Any]:
    """For the updater's "apply" job: which optional compose files the app's settings want switched on. Only names
    the updater knows to handle; it touches nothing else."""
    from app import logship

    st = await logship.load(request.app.state.engine)
    return {"compose": {"docker-compose.logging.yml": bool(st["containers"] and st["mode"] != "off")}}


@router.post("/request/claim")
async def claim(request: Request) -> dict[str, Any]:
    """The server's job takes the open request (409 when there is none to take, or another job has it)."""
    s = await state(request)
    if not s["pending"]:
        raise HTTPException(409, "no update is waiting")
    await _put(request, ASK, {**s["request"], "claimed": datetime.now(UTC).isoformat()})
    return await state(request)


@router.post("/available", status_code=201)
async def set_available(body: AvailableIn, request: Request) -> dict[str, Any]:
    """The updater's finding from a check: the newest release, and what changed since the one running."""
    await _put(request, AVAILABLE, body.model_dump())
    return await state(request)


@router.post("/progress", status_code=201)
async def set_progress(body: StepIn, request: Request) -> dict[str, Any]:
    """The updater ticks the checklist: "start" with a kind begins a fresh one; then each step goes running, then
    done, failed or skipped, by id; "finish" closes it (and the open ask) for a job that reports no outcome."""
    now = datetime.now(UTC).isoformat()
    if body.state == "start":
        if not body.kind:
            raise HTTPException(422, "say which kind of job is starting")
        steps = [
            {"id": i, "label": label, "state": "pending", "note": ""}
            for i, label in STEPS[body.kind]
        ]
        await _put(
            request, PROGRESS, {"kind": body.kind, "started": now, "finished": None, "steps": steps}
        )
        return await state(request)
    cur = await _get(request, PROGRESS)
    if (
        body.state == "finish"
    ):  # a job that has no outcome of its own to report (a check): done, and the ask with it
        if cur:
            await _put(request, PROGRESS, {**{k: v for k, v in cur.items() if k != "at"},
                                           "finished": now, "result": body.note or "done"})  # fmt: skip
        await _put(request, ASK, {})
        return await state(request)
    if not cur or not body.step:
        raise HTTPException(409, "no checklist is open")
    steps = cur["steps"]
    hit = next((x for x in steps if x["id"] == body.step), None)
    if hit is None:
        raise HTTPException(422, f"no such step: {body.step}")
    hit["state"], hit["note"] = body.state, body.note
    await _put(request, PROGRESS, {k: v for k, v in {**cur, "steps": steps}.items() if k != "at"})
    return await state(request)


@router.post("/report", status_code=201)
async def report(body: ReportIn, request: Request) -> dict[str, Any]:
    await _put(request, LAST, {**body.model_dump(), "reported": datetime.now(UTC).isoformat()})
    cur = await _get(request, PROGRESS)
    if cur and body.result != "held" and not cur.get("finished"):  # the checklist ends with the job
        bad = body.result in ("failed", "rolled_back", "refused")
        for x in cur["steps"]:
            if x["state"] == "running" and bad:
                x["state"] = "failed"
        finished = datetime.now(UTC).isoformat()
        await _put(request, PROGRESS, {
            **{k: v for k, v in cur.items() if k != "at"},
            "finished": finished, "result": body.result,
        })  # fmt: skip
        if cur.get("kind") == "update" and body.result == "updated":
            await _timed(request, cur, finished)
    if body.result != "held":  # a held nightly update is not an asked-for one
        await _put(request, ASK, {})  # whatever happened, the asked-for update is over
    return await state(request)
