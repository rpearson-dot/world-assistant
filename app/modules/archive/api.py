"""The archive (the Archive tab of Home and life; module "archive"): what was filed in Paperless-ngx, records due for
review, and the setting their review dates follow (docs/records.md).

    GET    /v1/records                     records due for review, and the latest filed
    POST   /v1/records/{id}/review         keep for good, keep longer, hold, release, or destroy
    POST   /v1/records/from-message/{id}   a "File" suggestion for an email that did not get one by itself
    PUT    /v1/records/settings            {"self_employed": true}: tax records kept five years, not 22 months
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.auth import require_token
from app.config import get_settings
from app.jobs import QUIET, tracked
from app.modules.archive import paperless, records
from app.modules.inbox import pipeline as P
from app.modules.inbox.page import page
from app.pagestyle import themed

router = APIRouter(prefix="/v1/records", tags=["records"], dependencies=[Depends(require_token)])
page_router = APIRouter()


@page_router.get("/archive", response_class=HTMLResponse, include_in_schema=False)
async def archive_page(request: Request) -> str:
    """The Archive tab: records due for review and the latest filed. It calls /v1/records."""
    return themed(page("archive"), "archive", request)


def _fail(exc: Exception) -> HTTPException:
    return HTTPException(404 if isinstance(exc, LookupError) else 409, str(exc))


def _record(r: dict[str, Any]) -> dict[str, Any]:
    return {**{k: (v.isoformat() if isinstance(v, date | datetime) else v) for k, v in r.items() if k != "tasks"},
            "type_label": records.label(r["doc_type"]), "links": [paperless.link(a) for a in r.get("archive_ids") or [] if paperless.link(a)]}  # fmt: skip


@router.get("")
async def listing(request: Request, limit: int = 60) -> dict[str, Any]:
    engine = request.app.state.engine
    out = await records.listing(engine, datetime.now(P.tz()).date(), max(5, min(limit, 300)))
    st = await P.settings(engine)
    return {"due": [_record(r) for r in out["due"]], "recent": [_record(r) for r in out["recent"]], "counts": out["counts"],
            "archive": {"configured": paperless.configured(), "url": paperless.public_url()},
            "types": {k: v[0] for k, v in records.TYPES.items()}, "self_employed": bool(st.get("self_employed"))}  # fmt: skip


class ReviewIn(BaseModel):
    action: str = Field(..., pattern="^(keep|extend|hold|release|destroy)$")
    until: str | None = Field(None, description="for extend: the new review date (YYYY-MM-DD); a year on if not given")


@router.post("/{rid}/review")
async def review(request: Request, rid: int, body: ReviewIn) -> dict[str, Any]:
    if body.until and not P.extract.valid_date(body.until):
        raise HTTPException(422, "until is not a date (YYYY-MM-DD)")
    from app.modules.inbox.api import _who

    try:
        return await records.review(request.app.state.engine, rid, body.action, await _who(request), body.until)
    except (LookupError, ValueError) as exc:
        raise _fail(exc) from exc
    except paperless.ArchiveError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.post("/from-message/{mid}", status_code=201)
async def file_it(request: Request, mid: int) -> dict[str, Any]:
    """A "File" suggestion for an email that was not thought worth keeping by itself."""
    try:
        return await P.file_suggestion(request.app.state.engine, mid)
    except (LookupError, ValueError) as exc:
        raise _fail(exc) from exc


class RecordSettingsIn(BaseModel):
    self_employed: bool = Field(..., description="someone in the household is self-employed or a landlord: tax records kept five years")


@router.put("/settings")
async def save(request: Request, body: RecordSettingsIn) -> dict[str, Any]:
    engine = request.app.state.engine
    st = await P.settings(engine)
    await P.save_settings(engine, {**st, "self_employed": body.self_employed})
    return {"self_employed": body.self_employed}


async def archive_file(ctx: dict[str, Any]) -> Any:
    """Every two minutes: records accepted for filing, put in the archive with their details."""
    return await tracked(ctx["engine"], "inbox_file", lambda: records.file_waiting(ctx["engine"]), record_every=QUIET)


async def apps(engine: Any) -> list[dict[str, Any]]:
    """The apps point: Paperless, where the documents are."""
    url = get_settings().paperless_public_url
    return [{"id": "paperless", "name": "Paperless", "about": "The document archive", "url": url, "inner": get_settings().paperless_url,
             "who": "admins"}] if url else []  # fmt: skip
