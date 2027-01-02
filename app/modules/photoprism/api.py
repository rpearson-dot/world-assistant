"""PhotoPrism (module "photoprism"; docs/photoprism.md): your own photo library, looked through for the parts of World
Assistant that want a picture (a card, to start with). It only reads, and is never shown to someone who may only look.

    GET /v1/photoprism                 does it answer, with the address and app password saved?
    GET /v1/photoprism/photos          photos, newest first: ?person=, ?words=, ?offset=; with the people it knows by name
    GET /v1/photoprism/photos/{hash}   a small one, to choose from
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from app.auth import require_token
from app.modules.photoprism import library

router = APIRouter(prefix="/v1/photoprism", tags=["photoprism"], dependencies=[Depends(require_token)])


@router.get("")
async def answers() -> dict[str, Any]:
    ok, said = await library.test()
    return {"configured": library.configured(), "ok": ok, "message": said}


@router.get("/photos")
async def photos(person: str = Query("", max_length=120), words: str = Query("", max_length=120), offset: int = Query(0, ge=0, le=100_000)) -> dict[str, Any]:
    """Of a person, by the exact name given to their face there, or matching some words."""
    async with library.client() as c:
        try:
            return {**await library.search(c, person, words, offset), "people": await library.people(c) if offset == 0 else []}
        except library.PhotosError as exc:
            raise HTTPException(502, str(exc)) from exc


@router.get("/photos/{hash_}")
async def small_photo(hash_: str) -> Response:
    async with library.client() as c:
        try:
            data, kind = await library.small(c, hash_)
        except library.PhotosError as exc:
            raise HTTPException(404, str(exc)) from exc
    return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})
