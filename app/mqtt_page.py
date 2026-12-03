"""/mqtt: the broker's settings moved into the MQTT row of the Core list on the Modules tab of Settings (app/modules/page.py).
The address stays, so old links and bookmarks arrive at the right place."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import RedirectResponse

page_router = APIRouter(include_in_schema=False)


@page_router.get("/mqtt")
async def mqtt_page() -> RedirectResponse:
    return RedirectResponse("/settings#modules", status_code=308)
