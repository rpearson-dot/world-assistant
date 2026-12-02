"""/climate moved: heating and cooling are on the Rooms page now (Inside → Rooms), so this sends old links there."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import RedirectResponse

page_router = APIRouter()


@page_router.get("/climate", include_in_schema=False)
async def climate_page() -> RedirectResponse:
    return RedirectResponse("/rooms", status_code=308)
