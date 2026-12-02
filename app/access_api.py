"""GET /v1/access: who may view and who may change each thing, as modules declare it (app/access.py). Declared only: nothing is
refused because of it yet."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from app import access
from app.auth import require_token
from app.modules import registry

router = APIRouter(prefix="/v1/access", tags=["access"], dependencies=[Depends(require_token)])


@router.get("")
async def list_access(module: str | None = None, declared: bool | None = None) -> dict[str, Any]:
    """Every tool, page, key, house setting and thing a module does on its own, with its view and change level and whether the
    module declared it (false: the default). Narrow with `module` or `declared`."""
    rows = [r for m in registry.modules() if module in (None, m.id) for r in access.items(m)]
    if declared is not None:
        rows = [r for r in rows if r["declared"] is declared]
    return {"items": rows, "view": list(access.VIEW), "change": list(access.CHANGE), "default": list(access.DEFAULT)}
