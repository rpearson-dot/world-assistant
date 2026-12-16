"""Backup API: make a backup, list them, download one, delete one. Restoring is asked for through /v1/auto-deploy
(the updater container stops the worker and puts the data back); it cannot be done from here."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from app import backup, offsite
from app.auth import require_token

router = APIRouter(prefix="/v1/backups", tags=["backups"], dependencies=[Depends(require_token)])


@router.get("")
async def list_all() -> dict[str, Any]:
    items = await asyncio.to_thread(backup.list_backups)
    head = await asyncio.to_thread(backup.current_head)
    items = await asyncio.to_thread(backup.annotate, items, head)
    where = offsite.held()
    for b in items:
        b["held"] = ["nas", *where.pop(b["name"], [])]
    # copies kept off-site of backups no longer on this server
    items += [{"name": n, "held": ts, "offsite_only": True} for n, ts in where.items() if backup.NAME_RE.match(n)]
    items.sort(key=lambda b: b["name"], reverse=True)
    return {
        "folder": str(backup.backup_dir()),
        "keep": backup.keep_count(),
        "head": head,
        "backups": items,
        "offsite": offsite.status(),
    }


@router.post("", status_code=201)
async def create_one() -> dict[str, Any]:
    try:
        return await asyncio.to_thread(backup.create)
    except backup.BackupError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.get("/{name}")
async def download(name: str) -> FileResponse:
    try:
        path = backup.path_for(name)
    except FileNotFoundError:
        raise HTTPException(404, "no such backup") from None
    return FileResponse(path, media_type="application/gzip", filename=path.name)


@router.delete("/{name}")
async def delete_one(name: str) -> dict[str, Any]:
    try:
        await asyncio.to_thread(backup.delete, name)
    except FileNotFoundError:
        raise HTTPException(404, "no such backup") from None
    except OSError as exc:
        raise HTTPException(503, f"could not delete it ({exc.strerror})") from exc
    return {"deleted": name}
