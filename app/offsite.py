"""Off-site backups as World Assistant sees them (docker-compose.offsite.yml, docs/backup.md "Off-site"): the last run
to each target, read from the status files the backup container writes, and a daily check that tells you when they
have stopped.

World Assistant does not run them (the updater does, scripts/offsite-run.sh) and holds none of their keys.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

TARGETS = {"onedrive": "OneDrive", "pc": "The PC"}
STALE = {"onedrive": timedelta(days=2), "pc": timedelta(days=14)}


def folder() -> Path | None:
    d = os.environ.get("WA_OFFSITE_STATUS", "")
    return Path(d) if d else None


def status(now: datetime | None = None) -> dict[str, Any]:
    """{"set_up": bool, "targets": {target: {...the last run..., "label", "stale", "running", "never"}}, "at": "02:30"}.
    OneDrive is always listed once set up; the PC when one is set up (or it has ever had a copy)."""
    d = folder()
    if d is None:
        return {"set_up": False, "targets": {}}
    now = now or datetime.now(UTC)
    pc = bool(os.environ.get("WA_OFFSITE_PC", "").strip())
    out: dict[str, Any] = {}
    for t, label in TARGETS.items():
        try:
            s = json.loads((d / f"{t}.json").read_text())
        except (OSError, ValueError):
            s = None
        try:
            running = json.loads((d / f"{t}.running").read_text()).get("started")
        except (OSError, ValueError, AttributeError):
            running = None
        if s is None and not running and (t == "pc" and not pc):
            continue
        s = s or {"never": True}
        last_ok = s.get("finished") if s.get("ok") else None
        try:
            ok_at = datetime.fromisoformat(str(last_ok)) if last_ok else None
        except ValueError:
            ok_at = None
        out[t] = {**s, "label": label, "stale": not s.get("never") and (ok_at is None or now - ok_at > STALE[t]), "running": running}
    return {"set_up": True, "targets": out, "at": os.environ.get("WA_OFFSITE_AT", "02:30")}


def held() -> dict[str, list[str]]:
    """{backup file name: [targets holding it]}, from what each copy listed after its last run."""
    d = folder()
    out: dict[str, list[str]] = {}
    if d is None:
        return out
    for t in TARGETS:
        try:
            names = json.loads((d / f"{t}.files.json").read_text())
        except (OSError, ValueError):
            continue
        for n in names if isinstance(names, list) else []:
            out.setdefault(str(n), []).append(t)
    return out


async def watch(ctx: dict[str, Any]) -> dict[str, Any]:
    """Daily: tell admins when the off-site copy failed or has not run (OneDrive two days; the PC two weeks: switch it on)."""
    from app import notify
    from app.jobs import QUIET, tracked

    async def go() -> dict[str, Any]:
        st = status()
        if not st["set_up"]:
            return {"skipped": "no off-site backup (docker-compose.offsite.yml)"}
        day = datetime.now(UTC).date().isoformat()
        told = []
        for t, s in st["targets"].items():
            if s.get("never") or s.get("running"):
                continue
            if not s.get("ok"):
                body = f"The off-site backup to {s['label']} failed: {s.get('error') or 'see offsite.log'}. Settings, Backups."
            elif s["stale"]:
                body = ("The PC has not had a backup copy for over two weeks: switch it on for an hour or so." if t == "pc"
                        else f"The backup to {s['label']} has not run for two days. Settings, Backups.")  # fmt: skip
            else:
                continue
            await notify.send(ctx["engine"], "health", f"offsite:{t}:{day}", "Off-site backup", body)
            told.append(t)
        if folder() is not None and (st["targets"].get("onedrive") or {}).get("never") and not st["targets"]["onedrive"].get("running"):
            await notify.send(ctx["engine"], "health", f"offsite:none:{day}", "Off-site backup", "The off-site backup has not run yet.")
            told.append("none")
        return {"told": told}

    return await tracked(ctx["engine"], "offsite_watch", go, record_every=QUIET)
