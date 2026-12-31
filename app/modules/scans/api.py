"""Scanned post (the Scans page; module "scans"): the scan listener's state, the documents scanned at the
printer and what was found in each, and changing a document's pages (docs/records.md).

    GET    /v1/scans                       the scanner, and the scanned documents with their suggestions
    PUT    /v1/scans/printer               the printer's address (the listener moves to it within seconds)
    PUT    /v1/scans/settings              the extra names on the panel: (archive) at a resolution, (recipe)
    POST   /v1/scans/finish                put the pages scanned so far together now, without waiting
    POST   /v1/scans/{id}/pages            a document's pages in another order, turned, or taken out
    POST   /v1/scans/{id}/split            a document as two, from a page on
    POST   /v1/scans/{id}/join             another document's pages added after this one's

A scanned document is otherwise a message of the shared inbox: its text, pages (attachments), suggestions and Remove are under
/v1/inbox (messages and proposals).
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.auth import require_token
from app.jobs import QUIET, tracked
from app.modules.inbox.api import view
from app.modules.inbox.page import page
from app.modules.scans import letters as scans
from app.pagestyle import themed

log = logging.getLogger(__name__)
router = APIRouter(prefix="/v1/scans", tags=["scans"], dependencies=[Depends(require_token)])
page_router = APIRouter()


@page_router.get("/scans", response_class=HTMLResponse, include_in_schema=False)
async def scans_page(request: Request) -> str:
    """The Scans tab: the shared inbox's page, showing scanned post and the scanner. It calls /v1/scans."""
    return themed(page("scans"), "scans", request)


def _fail(exc: Exception) -> HTTPException:
    return HTTPException(404 if isinstance(exc, LookupError) else 409, str(exc))


@router.get("")
async def overview(request: Request, limit: int = 40) -> dict[str, Any]:
    return {**await view(request.app.state.engine, scanned=True, limit=limit), "scanner": scans.status()}


class PrinterIn(BaseModel):
    address: str = Field(..., min_length=1, max_length=63, description="the printer's address on your network, e.g. 192.168.1.40 or epson.lan")


def local_address(a: str) -> str:
    """An address on your own network: a private IPv4 address, or a name with no dot or ending .local, .lan, .home,
    .internal or .home.arpa. Anything else is refused: the listener only ever talks to your printer."""
    import ipaddress
    import re

    a = a.strip().lower()
    try:
        ip = ipaddress.ip_address(a)
    except ValueError:
        if re.fullmatch(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*", a) and (
                "." not in a or a.endswith((".local", ".lan", ".home", ".internal", ".home.arpa"))):  # fmt: skip
            return a
        raise ValueError("give the printer's address on your network, such as 192.168.1.40 or epson.lan") from None
    if ip.version != 4 or not ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_unspecified:
        raise ValueError("give the printer's IPv4 address on your own network, such as 192.168.1.40")
    return str(ip)


@router.put("/printer")
async def set_printer(request: Request, body: PrinterIn) -> dict[str, Any]:
    """The printer to scan from: the scan listener leaves the old printer's panel and joins this one's within seconds."""
    try:
        a = local_address(body.address)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    try:
        scans.choose_printer(a)
    except OSError as exc:
        raise HTTPException(503, "the scanner's folder could not be written: is the scanner overlay installed?") from exc
    return {"scanner": scans.status()}


class SettingsIn(BaseModel):
    high_dpi: int | None = Field(None, ge=0, le=1200, description='"World Assistant (archive)" on the panel, scanning at this resolution (0: not offered)')
    recipe: bool | None = Field(None, description='"World Assistant (recipe)" on the panel: its scans go straight to the Recipes page')


@router.put("/settings")
async def settings(request: Request, body: SettingsIn) -> dict[str, Any]:
    """"World Assistant (archive)" on the printer's panel, scanning at one of the resolutions the printer offers: what is
    scanned to it is only filed (no events or things to do) and kept for good, at that resolution (read from a 300 dpi
    greyscale copy, as any scan is). And "World Assistant (recipe)": what is scanned to it is not read as post, but goes
    straight to the Recipes page. Leave either out to keep it as it is."""
    st = scans.status()
    offered = sorted({d for ds in (st.get("resolutions") or {}).values() for d in ds})
    if body.high_dpi and offered and body.high_dpi not in offered:
        raise HTTPException(422, f"the printer offers {', '.join(map(str, offered))} dpi")
    if body.high_dpi and body.high_dpi < 300:
        raise HTTPException(422, "choose 300 dpi or more")
    try:
        scans.choose(high_dpi=body.high_dpi, recipe=body.recipe)
    except OSError as exc:
        raise HTTPException(503, "the scanner's folder could not be written: is the scanner overlay installed?") from exc
    return {"scanner": scans.status()}


@router.post("/look")
async def look() -> dict[str, Any]:
    """Ask the printer again which resolutions its scanner offers (the listener does it within seconds)."""
    try:
        scans.choose(look=True)
    except OSError as exc:
        raise HTTPException(503, "the scanner's folder could not be written: is the scanner overlay installed?") from exc
    return {"asked": True}


@router.post("/finish")
async def finish(request: Request) -> dict[str, Any]:
    """Put the pages scanned so far together as a document now (rather than three minutes after the last one)."""
    return await scans.take(request.app.state.engine, force=True)


class PagesIn(BaseModel):
    order: list[int] = Field(..., min_length=1, max_length=scans.MAX_PAGES, description="the pages to keep, in order (counted from 0)")
    turn: dict[int, int] = Field(default_factory=dict, description="page (counted from 0) -> degrees clockwise: 90, 180 or 270")
    crop: dict[int, list[float]] = Field(default_factory=dict, description="page (counted from 0) -> [left, top, right, bottom] "
                                         "as fractions (0 to 1) of the page after turning")


@router.post("/{mid}/pages")
async def pages(request: Request, mid: int, body: PagesIn) -> dict[str, Any]:
    if any(v % 90 for v in body.turn.values()):
        raise HTTPException(422, "pages turn by 90, 180 or 270 degrees")
    for c in body.crop.values():
        if len(c) != 4 or not (0 <= c[0] < c[2] <= 1 and 0 <= c[1] < c[3] <= 1) or c[2] - c[0] < 0.05 or c[3] - c[1] < 0.05:
            raise HTTPException(422, "a crop is left, top, right and bottom, between 0 and 1, and at least a twentieth of the page")
    try:
        return await scans.edit(request.app.state.engine, mid, body.order, body.turn, body.crop)
    except (LookupError, ValueError) as exc:
        raise _fail(exc) from exc


class SplitIn(BaseModel):
    at: int = Field(..., ge=1, description="the first page of the second document (counted from 0)")


@router.post("/{mid}/split")
async def split(request: Request, mid: int, body: SplitIn) -> dict[str, Any]:
    try:
        return await scans.split(request.app.state.engine, mid, body.at)
    except (LookupError, ValueError) as exc:
        raise _fail(exc) from exc


class JoinIn(BaseModel):
    other: int


@router.post("/{mid}/join")
async def join(request: Request, mid: int, body: JoinIn) -> dict[str, Any]:
    try:
        return await scans.join(request.app.state.engine, mid, body.other)
    except (LookupError, ValueError) as exc:
        raise _fail(exc) from exc


async def scans_take(ctx: dict[str, Any]) -> Any:
    """Every minute: pages from the scan listener put together into documents once no page has come for three minutes."""
    if scans.folder() is None:
        return {"skipped": "no scan listener (docker-compose.scanner.yml)"}
    if "recipe" not in scans.scan_settings():  # never chosen: offered on the panel when there is a Recipes page to go to
        from app.modules.gate import is_enabled

        if await is_enabled("recipes", ctx["engine"]):
            try:
                scans.choose(recipe=True)
            except OSError as exc:
                log.warning("the recipe name could not be offered on the printer: %s", exc)
    return await tracked(ctx["engine"], "inbox_scans", lambda: scans.take(ctx["engine"]), record_every=QUIET)


async def home_today(engine: Any, who: str | None, start: date, days: int) -> list[dict[str, Any]]:
    """For Home: how many scanned documents have suggestions waiting."""
    from app.modules.inbox.api import to_look_at

    n = await to_look_at(engine, True)
    return [{"day": None, "what": f"{n} scanned document{'' if n == 1 else 's'} to look at", "link": "/scans", "page": "scans"}] if n else []
