"""Floor plans: a floor's picture is checked by its own bytes, kept and given back as an image only; the room shapes on it
must be rooms World Assistant knows and lie inside the picture."""

from __future__ import annotations

import asyncio
import base64
import importlib
import os
from types import SimpleNamespace
from typing import Any

import pytest
import sqlalchemy as sa
from fastapi import HTTPException
from sqlalchemy import text

from app.modules.rooms import plan as P

URL = os.environ.get("WA_TEST_DATABASE_URL")
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
SVG = b'<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><script>alert(1)</script></svg>'


def _data(raw: bytes, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(raw).decode()


def test_a_picture_is_what_its_bytes_say_not_what_it_claims() -> None:
    assert P.picture(_data(PNG, "image/png")) == (PNG, "image/png")
    assert P.picture(_data(SVG, "image/svg+xml"))[1] == "image/svg+xml"
    for bad in (_data(PNG, "image/svg+xml"), _data(b"<html><body>hi</body></html>", "image/svg+xml"),
                "data:text/html;base64,PGh0bWw+", "https://example.test/plan.png", "data:image/png;base64,!!!"):  # fmt: skip
        with pytest.raises(HTTPException) as e:
            P.picture(bad)
        assert e.value.status_code == 422


@pytest.mark.skipif(not URL, reason="needs WA_TEST_DATABASE_URL")
def test_a_floor_gets_a_picture_and_its_rooms_as_shapes(monkeypatch: pytest.MonkeyPatch) -> None:
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import rooms

    mig = importlib.import_module("migrations.versions.0095_room_plan")
    sync = sa.create_engine(URL)  # type: ignore[arg-type]
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS room_shape, room_plan CASCADE"))
        mig.op = Operations(MigrationContext.configure(conn))  # type: ignore[attr-defined]
        mig.upgrade()

    async def listing(engine: Any) -> list[dict[str, Any]]:
        return [{"area_id": "kitchen", "name": "Kitchen", "floor": "Ground", "level": 0, "merged_into": None},
                {"area_id": "loo", "name": "Loo", "floor": "Ground", "level": 0, "merged_into": None},
                {"area_id": "bed", "name": "Bedroom", "floor": "First", "level": 1, "merged_into": None}]  # fmt: skip

    monkeypatch.setattr(rooms, "listing", listing)

    async def go() -> dict[str, Any]:
        engine = create_async_engine(URL)  # type: ignore[arg-type]
        req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine)))
        out: dict[str, Any] = {}
        try:
            try:
                await P.put_shapes("Ground", P.ShapesIn(shapes=[]), req)
            except HTTPException as exc:
                out["no_picture"] = exc.status_code
            out["put"] = await P.put_image("Ground", P.ImageIn(data=_data(SVG, "image/svg+xml"), width=400, height=300), req)
            img = await P.get_image("Ground", req)
            out["img"] = (img.body, img.media_type, img.headers.get("content-security-policy"), img.headers.get("x-content-type-options"))
            sq = [(0, 0), (100, 0), (100, 80), (0, 80)]
            out["shapes"] = await P.put_shapes("Ground", P.ShapesIn(shapes=[P.ShapeIn(area_id="kitchen", points=sq),
                                                                            P.ShapeIn(area_id="kitchen", points=[(100, 0), (140, 0), (140, 40)])]), req)  # fmt: skip
            for bad in (P.ShapesIn(shapes=[P.ShapeIn(area_id="nowhere", points=sq)]),
                        P.ShapesIn(shapes=[P.ShapeIn(area_id="loo", points=[(0, 0), (900, 0), (0, 50)])])):  # fmt: skip
                try:
                    await P.put_shapes("Ground", bad, req)
                except HTTPException as exc:
                    out.setdefault("bad", []).append(exc.status_code)
            out["plans"] = await P.plans(req)
            await P.delete_plan("Ground", req)
            out["after"] = await P.plans(req)
        finally:
            await engine.dispose()
        return out

    try:
        out = asyncio.run(go())
    finally:
        with sync.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS room_shape, room_plan CASCADE"))
        sync.dispose()
    assert out["no_picture"] == 404
    assert out["put"]["mime"] == "image/svg+xml" and out["put"]["width"] == 400
    body, mime, csp, nosniff = out["img"]
    assert body == SVG and mime == "image/svg+xml" and "sandbox" in csp and "default-src 'none'" in csp and nosniff == "nosniff"
    assert out["shapes"] == {"floor": "Ground", "shapes": 2} and out["bad"] == [422, 422]
    floors = {f["floor"]: f for f in out["plans"]["floors"]}
    assert [f["floor"] for f in out["plans"]["floors"]] == ["Ground", "First"]  # by level
    g = floors["Ground"]
    assert g["image"] and (g["width"], g["height"]) == (400, 300) and [s["area_id"] for s in g["shapes"]] == ["kitchen", "kitchen"]
    assert {r["area_id"] for r in g["rooms"]} == {"kitchen", "loo"} and not floors["First"]["image"]
    after = {f["floor"]: f for f in out["after"]["floors"]}
    assert not after["Ground"]["image"] and after["Ground"]["shapes"] == []  # the shapes go with the picture


def test_the_plan_page_is_a_tab_of_rooms() -> None:
    from app.pagestyle import SECTIONS

    assert any(pid == "roomplan" and path == "/rooms/plan" for pid, path, _ in SECTIONS.get("rooms", ()))
