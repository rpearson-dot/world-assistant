"""GET /v1/devices: every device the modules have described, with what it can do (module SDK 8, app/devices.py)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from app import devices
from app.auth import require_token

router = APIRouter(prefix="/v1/devices", tags=["devices"], dependencies=[Depends(require_token)])


@router.get("")
async def list_devices(request: Request, kind: str | None = None, capability: str | None = None) -> dict[str, Any]:
    """The devices, from the modules that are switched on, each with its kind, capabilities (and the range of each level or
    target), warnings and what it serves. Narrow with `kind` or `capability` (for example the devices that can `set_target`)."""
    got = await devices.describe_all(request.app.state.engine)
    if kind:
        got = [d for d in got if d.kind == kind]
    if capability:
        got = [d for d in got if capability in d.capabilities]
    return {"devices": [devices.view(d) for d in got], "vocabulary": {"capabilities": list(devices.CAPABILITIES), "warnings": list(devices.WARNINGS), "kinds": list(devices.KINDS)}}
