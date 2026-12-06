"""Floor plans (/v1/rooms/plans): a picture of each floor, as drawn in a floor plan app, and the shapes on it that are each
room, so the Plan page can colour the rooms (their temperature, their household jobs).

    GET    /v1/rooms/plans                    the floors, whether each has a picture, its size and its room shapes
    PUT    /v1/rooms/plans/{floor}/image      the floor's picture (PNG, JPEG, WebP or SVG, as a data: address)
    GET    /v1/rooms/plans/{floor}/image      the picture itself
    DELETE /v1/rooms/plans/{floor}            the picture and its shapes gone
    PUT    /v1/rooms/plans/{floor}/shapes     the room shapes on it (replacing those there were)

Floors are Home Assistant's, as the Rooms page has them; a room is one of its areas (`area_id`). A shape is a list of
points in the picture's own pixels; a room can have several (an L-shaped kitchen is two rectangles). The picture is only
ever shown as an image (never as a page), so an SVG's scripts cannot run."""

from __future__ import annotations

import base64
import binascii
import json
import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import text

from app import rooms
from app.auth import require_token

router = APIRouter(prefix="/v1/rooms/plans", tags=["rooms"], dependencies=[Depends(require_token)])
MAX_BYTES = 4 * 1024 * 1024
MAX_SIDE = 10000
NO_FLOOR = "(no floor)"
_DATA = re.compile(r"^data:(image/(?:png|jpeg|webp|svg\+xml));base64,([A-Za-z0-9+/=\s]+)$")


def _kind(raw: bytes) -> str | None:
    """What the picture is, from its first bytes (not from what it says it is)."""
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp"
    head = raw[:2048].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if head.startswith((b"<svg", b"<?xml")) and b"<svg" in head:
        return "image/svg+xml"
    return None


def picture(data_url: str) -> tuple[bytes, str]:
    """(bytes, mime) of a data: address, or a 422 for anything that is not a picture of a kind kept here."""
    m = _DATA.match(data_url.strip())
    if not m:
        raise HTTPException(422, "a floor plan picture: PNG, JPEG, WebP or SVG")
    try:
        raw = base64.b64decode(re.sub(r"\s", "", m[2]), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(422, "the picture could not be read") from exc
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, f"the picture is too big (at most {MAX_BYTES // (1024 * 1024)} MB)")
    kind = _kind(raw)
    if kind is None or kind != m[1]:
        raise HTTPException(422, "that is not a PNG, JPEG, WebP or SVG picture")
    return raw, kind


async def _floors(engine: Any) -> dict[str, dict[str, Any]]:
    """Home Assistant's floors (with their level, for the order) and the rooms on each, merged rooms as the Rooms page has them."""
    out: dict[str, dict[str, Any]] = {}
    for r in await rooms.listing(engine):
        f = r.get("floor") or NO_FLOOR
        fl = out.setdefault(f, {"floor": f, "level": r.get("level"), "rooms": []})
        fl["rooms"].append({"area_id": r["area_id"], "name": r["name"], "merged_into": r.get("merged_into")})
    return out


@router.get("")
async def plans(request: Request) -> dict[str, Any]:
    engine = request.app.state.engine
    floors = await _floors(engine)
    async with engine.connect() as conn:
        pics = {f: (w, h) for f, w, h in await conn.execute(text("SELECT floor, width, height FROM room_plan"))}
        shapes: dict[str, list[dict[str, Any]]] = {}
        for i, f, a, p in await conn.execute(text("SELECT id, floor, area_id, points FROM room_shape ORDER BY id")):
            shapes.setdefault(f, []).append({"id": i, "area_id": a, "points": json.loads(p) if isinstance(p, str) else p})
    for f in pics:  # a plan kept for a floor Home Assistant no longer has still shows, to be moved or removed
        floors.setdefault(f, {"floor": f, "level": None, "rooms": []})
    out = []
    for f, fl in floors.items():
        w, h = pics.get(f, (None, None))
        out.append({**fl, "image": f in pics, "width": w, "height": h, "shapes": shapes.get(f, [])})
    out.sort(key=lambda x: (x["level"] is None, x["level"] if x["level"] is not None else 0, x["floor"]))
    return {"floors": out}


class ImageIn(BaseModel):
    data: str = Field(..., max_length=6 * 1024 * 1024, description="data:image/...;base64,...")
    width: int = Field(..., ge=10, le=MAX_SIDE, description="the picture's width in its own pixels")
    height: int = Field(..., ge=10, le=MAX_SIDE)


@router.put("/{floor}/image")
async def put_image(floor: str, body: ImageIn, request: Request) -> dict[str, Any]:
    raw, kind = picture(body.data)
    if not floor.strip() or len(floor) > 200:
        raise HTTPException(422, "which floor")
    async with request.app.state.engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO room_plan (floor, image, mime, width, height, updated_at) VALUES (:f, :i, :m, :w, :h, now()) "
            "ON CONFLICT (floor) DO UPDATE SET image = EXCLUDED.image, mime = EXCLUDED.mime, width = EXCLUDED.width, "
            "height = EXCLUDED.height, updated_at = now()"),
            {"f": floor, "i": raw, "m": kind, "w": body.width, "h": body.height})  # fmt: skip
    return {"floor": floor, "mime": kind, "bytes": len(raw), "width": body.width, "height": body.height}


@router.get("/{floor}/image")
async def get_image(floor: str, request: Request) -> Response:
    async with request.app.state.engine.connect() as conn:
        row = (await conn.execute(text("SELECT image, mime FROM room_plan WHERE floor = :f"), {"f": floor})).first()
    if row is None:
        raise HTTPException(404, "no plan for that floor")
    # shown only as an image; opened on its own it is sandboxed (no scripts) and never sniffed as anything else
    return Response(bytes(row[0]), media_type=row[1], headers={
        "Content-Security-Policy": "default-src 'none'; img-src data:; style-src 'unsafe-inline'; sandbox",
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=300"})  # fmt: skip


@router.delete("/{floor}", status_code=204)
async def delete_plan(floor: str, request: Request) -> None:
    async with request.app.state.engine.begin() as conn:
        await conn.execute(text("DELETE FROM room_plan WHERE floor = :f"), {"f": floor})


class ShapeIn(BaseModel):
    area_id: str = Field(..., max_length=200)
    points: list[tuple[float, float]] = Field(..., min_length=3, max_length=60)


class ShapesIn(BaseModel):
    shapes: list[ShapeIn] = Field(default_factory=list, max_length=200)


@router.put("/{floor}/shapes")
async def put_shapes(floor: str, body: ShapesIn, request: Request) -> dict[str, Any]:
    engine = request.app.state.engine
    async with engine.connect() as conn:
        size = (await conn.execute(text("SELECT width, height FROM room_plan WHERE floor = :f"), {"f": floor})).first()
    if size is None:
        raise HTTPException(404, "add the floor's picture first")
    known = {r["area_id"] for r in await rooms.listing(engine)}
    w, h = size
    for s in body.shapes:
        if s.area_id not in known:
            raise HTTPException(422, "each shape is one of the rooms on the Rooms page")
        if any(not (-1 <= x <= w + 1 and -1 <= y <= h + 1) for x, y in s.points):
            raise HTTPException(422, "a shape is outside the picture")
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM room_shape WHERE floor = :f"), {"f": floor})
        for s in body.shapes:
            pts = [[round(x, 1), round(y, 1)] for x, y in s.points]
            await conn.execute(text("INSERT INTO room_shape (floor, area_id, points) VALUES (:f, :a, CAST(:p AS jsonb))"),
                               {"f": floor, "a": s.area_id, "p": json.dumps(pts)})  # fmt: skip
    return {"floor": floor, "shapes": len(body.shapes)}
