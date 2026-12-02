"""GET /v1/devices: every device the modules have described, with what it can do (module SDK 8, app/devices.py)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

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


class FixIn(BaseModel):
    kind: str = Field(min_length=1, max_length=40, description="what it really is: one of the shared kinds, or a new one with a kind_label")
    kind_label: str = Field("", max_length=60)
    name: str = Field("", max_length=80)


@router.put("/{identifier}/override")
async def correct(request: Request, identifier: str, body: FixIn) -> dict[str, Any]:
    """Correct a guessed device (one Discovery found and no module has described): say what it really is, and optionally name it."""
    engine = request.app.state.engine
    d = next((x for x in await devices.describe_all(engine) if x.identifier == identifier), None)
    if d is None:
        raise HTTPException(404, "no such device")
    if d.sure:
        raise HTTPException(422, "only a guessed device can be corrected: a module describes this one")
    if body.kind not in devices.KINDS and not body.kind_label:
        raise HTTPException(422, "a kind outside the shared ones needs a kind_label")
    await devices.set_override(engine, identifier, {k: v for k, v in body.model_dump().items() if v})
    return {"corrected": identifier}


@router.delete("/{identifier}/override")
async def uncorrect(request: Request, identifier: str) -> dict[str, Any]:
    """Go back to the guess."""
    await devices.set_override(request.app.state.engine, identifier, None)
    return {"cleared": identifier}
