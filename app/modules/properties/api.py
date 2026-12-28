"""Properties (module "properties"; docs/properties.md): the houses whose post and energy World Assistant looks after,
this one and any other. Documents in the inbox (emailed, pasted or scanned) are tied to a property by its postcode or
its meter numbers in their words, never by anyone's name, or by hand; a property's bills are compared in Tariff Compare
as that house's, apart from this house's own comparison.

    GET    /v1/properties                    the properties, with how many documents each has
    POST   /v1/properties                    add one {name, address, postcode, mpan, mprn, home, notes}
    POST   /v1/properties/from-message/{id}  add one from a bill: its supply address, postcode and meter numbers
    GET    /v1/properties/{id}               one: its documents and its bills compared
    PUT    /v1/properties/{id}               change it (its documents are matched again)
    DELETE /v1/properties/{id}               forget it (its documents stay in the inbox)
    GET    /v1/properties/of?ids=1,2         the property each of these documents is tied to
    PUT    /v1/properties/docs/{id}          tie a document to a property by hand {property_id}, or untie it (null)
"""

from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.auth import require_token
from app.modules.properties import match as M
from app.modules.properties.page import PAGE
from app.pagestyle import themed

router = APIRouter(prefix="/v1/properties", tags=["properties"], dependencies=[Depends(require_token)])
page_router = APIRouter()
BATCH = 400  # documents looked at a turn


@page_router.get("/properties", response_class=HTMLResponse, include_in_schema=False)
async def properties_page(request: Request) -> str:
    """The Properties page (Home and life). It calls /v1/properties."""
    return themed(PAGE, "properties", request)


class PropertyIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    address: str = Field("", max_length=400)
    postcode: str = Field("", max_length=10)
    mpan: str = Field("", max_length=40, description="the electricity meter's MPAN (its 13-digit core is kept)")
    mprn: str = Field("", max_length=20, description="the gas meter's number")
    home: bool = Field(False, description="this house")
    notes: str = Field("", max_length=2000)


def _clean(b: PropertyIn) -> dict[str, Any]:
    pc = M.postcode(b.postcode) if b.postcode.strip() else ""
    if b.postcode.strip() and not pc:
        raise HTTPException(422, "that is not a UK postcode")
    mpan = re.sub(r"\D", "", b.mpan)[-13:]
    if mpan and len(mpan) != 13:
        raise HTTPException(422, "an MPAN has 13 digits in its core (the bottom line of the S box)")
    mprn = re.sub(r"\D", "", b.mprn)
    if mprn and not 6 <= len(mprn) <= 10:
        raise HTTPException(422, "a gas meter point reference has 6 to 10 digits")
    return {"n": b.name.strip(), "a": b.address.strip() or None, "pc": pc or None, "mpan": mpan or None, "mprn": mprn or None,
            "r": M.region_of(mpan) or None, "h": b.home, "no": b.notes.strip() or None}  # fmt: skip


async def _all(conn: Any) -> list[dict[str, Any]]:
    return [dict(r) for r in (await conn.execute(text("SELECT * FROM property ORDER BY home DESC, lower(name)"))).mappings()]


async def rematch(engine: Any) -> None:
    """Documents tied by their words looked at again (after a property is added or changed); those tied by hand stay."""
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM property_doc WHERE how <> 'you'"))
    await match_waiting(engine)


async def match_waiting(engine: Any, most: int = BATCH) -> dict[str, int]:
    """Documents not yet looked at, newest first: each tied to the property its words name, or noted as none."""
    async with engine.connect() as conn:
        props = await _all(conn)
        rows = (await conn.execute(text(
            "SELECT m.id, coalesce(m.subject, '') || E'\\n' || coalesce(m.body_text, '') || E'\\n' || "
            "coalesce((SELECT string_agg(t, E'\\n') FROM jsonb_array_elements(m.parts) p, jsonb_array_elements_text(coalesce(p->'texts', '[]'::jsonb)) t), '') AS words "
            "FROM inbox_message m WHERE m.status NOT IN ('quarantined', 'removed') "
            "AND NOT EXISTS (SELECT 1 FROM property_doc d WHERE d.message_id = m.id) ORDER BY m.id DESC LIMIT :n"), {"n": most})).mappings().all()  # fmt: skip
    tied = 0
    async with engine.begin() as conn:
        for r in rows:
            got = M.which(r["words"], props) if props else None
            await conn.execute(text("INSERT INTO property_doc (message_id, property_id, how) VALUES (:m, :p, :h) ON CONFLICT DO NOTHING"),
                               {"m": r["id"], "p": got[0] if got else None, "h": got[1] if got else "none"})  # fmt: skip
            tied += bool(got)
    return {"looked": len(rows), "tied": tied}


@router.get("")
async def properties(request: Request) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        props = await _all(conn)
        counts = dict((await conn.execute(text("SELECT property_id, count(*) FROM property_doc WHERE property_id IS NOT NULL GROUP BY 1"))).all())
    return {"properties": [{**{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in p.items()}, "documents": int(counts.get(p["id"], 0))}
                           for p in props]}  # fmt: skip


async def _insert(engine: Any, v: dict[str, Any]) -> int:
    async with engine.begin() as conn:
        if v["h"]:
            await conn.execute(text("UPDATE property SET home = false"))
        return int((await conn.execute(text(
            "INSERT INTO property (name, address, postcode, mpan, mprn, region, home, notes) VALUES (:n, :a, :pc, :mpan, :mprn, :r, :h, :no) "
            "RETURNING id"), v)).scalar())  # fmt: skip


@router.post("", status_code=201)
async def add(request: Request, body: PropertyIn) -> dict[str, Any]:
    engine = request.app.state.engine
    pid = await _insert(engine, _clean(body))
    await rematch(engine)
    return {"id": pid}


@router.post("/from-message/{mid}", status_code=201)
async def from_message(request: Request, mid: int) -> dict[str, Any]:
    """A property from one of its bills: the supply address, postcode and meter numbers read off it. It is named after the
    address's first part (rename it); the bill, and the rest of its post, are tied to it."""
    engine = request.app.state.engine
    async with engine.connect() as conn:
        words = (await conn.execute(text(
            "SELECT coalesce(m.body_text, '') || E'\\n' || coalesce((SELECT string_agg(t, E'\\n') FROM jsonb_array_elements(m.parts) p, "
            "jsonb_array_elements_text(coalesce(p->'texts', '[]'::jsonb)) t), '') FROM inbox_message m WHERE m.id = :i"), {"i": mid})).scalar()  # fmt: skip
        props = await _all(conn)
    if words is None:
        raise HTTPException(404, "no such email or document")
    got = M.from_bill(words)
    if not (got.get("postcode") or got.get("mpan") or got.get("mprn")):
        raise HTTPException(422, "no supply address or meter number could be read from it: add the property by hand")
    same = M.which("\n".join(got.get(k, "") for k in ("postcode", "mpan", "mprn")), props)
    if same:
        raise HTTPException(409, f"that is {next(p['name'] for p in props if p['id'] == same[0])}, already a property")
    name = (got.get("address") or got.get("postcode") or "Another property").split(",")[0].strip()[:120]
    pid = await _insert(engine, {"n": name, "a": got.get("address"), "pc": got.get("postcode"), "mpan": got.get("mpan"), "mprn": got.get("mprn"),
                                 "r": got.get("region"), "h": False, "no": None})  # fmt: skip
    await rematch(engine)
    return {"id": pid, "read": {k: v for k, v in got.items()}}


@router.get("/of")
async def of(request: Request, ids: str = Query("", max_length=4000)) -> dict[str, Any]:
    """The property each document is tied to, for the Inbox and Scans pages."""
    want = [int(x) for x in ids.split(",") if x.strip().isdigit()][:400]
    if not want:
        return {"of": {}}
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text("SELECT d.message_id, d.how, p.id, p.name, p.home FROM property_doc d JOIN property p ON p.id = d.property_id "
                                        "WHERE d.message_id = ANY(:ids)"), {"ids": want})).mappings().all()  # fmt: skip
    return {"of": {str(r["message_id"]): {"id": r["id"], "name": r["name"], "home": r["home"], "how": r["how"]} for r in rows}}


@router.get("/{pid:int}")
async def one(request: Request, pid: int) -> dict[str, Any]:
    engine = request.app.state.engine
    async with engine.connect() as conn:
        p = (await conn.execute(text("SELECT * FROM property WHERE id = :i"), {"i": pid})).mappings().first()
        if p is None:
            raise HTTPException(404, "no such property")
        docs = [dict(r) for r in (await conn.execute(text(
            "SELECT m.id, coalesce(m.orig_subject, m.subject) AS subject, m.collected_at, m.mailbox = 'scan' AS scanned, m.kind, d.how "
            "FROM property_doc d JOIN inbox_message m ON m.id = d.message_id WHERE d.property_id = :p AND m.status NOT IN ('quarantined', 'removed') "
            "ORDER BY m.collected_at DESC LIMIT 200"), {"p": pid})).mappings()]  # fmt: skip
    bills: list[dict[str, Any]] = []
    from app.modules.gate import is_enabled

    if await is_enabled("tariffs", engine):
        from app.modules.tariffs import bill

        mine = {d["id"] for d in docs}
        bills = [b for b in await bill.latest(engine) if b.get("message_id") in mine]
    return {**{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(p).items()},
            "documents": [{**d, "collected_at": d["collected_at"].isoformat()} for d in docs], "bills": bills}  # fmt: skip


@router.put("/{pid:int}")
async def change(request: Request, pid: int, body: PropertyIn) -> dict[str, Any]:
    engine = request.app.state.engine
    v = _clean(body)
    async with engine.begin() as conn:
        if v["h"]:
            await conn.execute(text("UPDATE property SET home = false WHERE id <> :i"), {"i": pid})
        n = (await conn.execute(text("UPDATE property SET name = :n, address = :a, postcode = :pc, mpan = :mpan, mprn = :mprn, region = :r, "
                                     "home = :h, notes = :no WHERE id = :i"), {**v, "i": pid})).rowcount  # fmt: skip
    if not n:
        raise HTTPException(404, "no such property")
    await rematch(engine)
    return await one(request, pid)


@router.delete("/{pid:int}")
async def forget(request: Request, pid: int) -> dict[str, Any]:
    async with request.app.state.engine.begin() as conn:
        if not (await conn.execute(text("DELETE FROM property WHERE id = :i"), {"i": pid})).rowcount:
            raise HTTPException(404, "no such property")
    return {"deleted": pid}


class TieIn(BaseModel):
    property_id: int | None = Field(None, description="the property; null: not any property's")


@router.put("/docs/{mid:int}")
async def tie(request: Request, mid: int, body: TieIn) -> dict[str, Any]:
    """A document tied to a property by hand (it stays, whatever its words say), or to none."""
    async with request.app.state.engine.begin() as conn:
        if not (await conn.execute(text("SELECT 1 FROM inbox_message WHERE id = :i"), {"i": mid})).scalar():
            raise HTTPException(404, "no such email or document")
        if body.property_id is not None and not (await conn.execute(text("SELECT 1 FROM property WHERE id = :i"), {"i": body.property_id})).scalar():
            raise HTTPException(422, "no such property")
        await conn.execute(text("INSERT INTO property_doc (message_id, property_id, how, at) VALUES (:m, :p, 'you', now()) "
                                "ON CONFLICT (message_id) DO UPDATE SET property_id = EXCLUDED.property_id, how = 'you', at = now()"),
                           {"m": mid, "p": body.property_id})  # fmt: skip
    return {"message_id": mid, "property_id": body.property_id}


async def properties_match(ctx: dict[str, Any]) -> Any:
    """The worker's turn: new documents tied to their property."""
    from app.jobs import QUIET, tracked

    return await tracked(ctx["engine"], "properties_match", lambda: match_waiting(ctx["engine"]), record_every=QUIET)
