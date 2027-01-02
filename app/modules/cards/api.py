"""Cards (module "cards"; docs/cards.md): greetings cards made from a picture and some words, offered when a birthday or
another day for one is coming, and printed on A4 with lines to cut and fold on: as a PDF, or straight to the printer.

    GET    /v1/cards                    what is coming, the cards made, and the settings
    POST   /v1/cards                    a new card {occasion} (or an empty one)
    GET    /v1/cards/{id}               one card
    PUT    /v1/cards/{id}               change it {title, design}
    DELETE /v1/cards/{id}               remove it
    POST   /v1/cards/{id}/picture       its picture (the JPEG, PNG, WebP or HEIC itself as the body); DELETE takes it off
    GET    /v1/cards/{id}/preview       what the finished card looks like: ?face=front, inside, back or envelope (a JPEG)
    GET    /v1/cards/{id}/pdf           to print: ?part=all, outside, inside, insert or envelope
    POST   /v1/cards/{id}/print         one side to the printer {part, paper, source}
    GET    /v1/cards/photos             photos in your PhotoPrism: ?person=, ?words=, ?card= (whose day it is), ?offset=
    GET    /v1/cards/photos/{hash}      a small one, to choose from
    GET    /v1/cards/photoprism         whether it answers
    POST   /v1/cards/{id}/photo         take one for the card {hash, person}
    GET    /v1/cards/printer            the printer: its name, state, papers and trays
    GET    /v1/cards/printing/{job}     how a print is going
    GET    /v1/cards/test               the two-sided test sheet as a PDF; POST prints one side of it {side}
    POST   /v1/cards/occasion           no card for this one, or offer it again {key, offer}
    PUT    /v1/cards/settings           {days, size, printer, paper, insert_paper, source, cut, turn, dx, dy}
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import date, timedelta
from typing import Any, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import text

from app import clock
from app.auth import require_token
from app.modules.cards import draw, ink, ipp, occasions, photos
from app.modules.cards.page import PAGE
from app.pagestyle import themed

log = logging.getLogger("wa.cards")
router = APIRouter(prefix="/v1/cards", tags=["cards"], dependencies=[Depends(require_token)])
page_router = APIRouter()
SETTINGS_KEY = "cards.settings"
DEFAULTS: dict[str, Any] = {"days": 14, "size": "c6", "printer": "", "paper": "", "insert_paper": "", "source": "", "cut": "hand", "names": {}, "turn": False, "dx": 0.0, "dy": 0.0}
MOST_BYTES = 30_000_000
_printing = asyncio.Lock()  # one page at a time: a page is 8 MB or so, and a home printer takes one job
Colour = Field(ink.WORDS, pattern=r"^#[0-9a-fA-F]{6}$")


class Picture(BaseModel):
    fill: Literal["full", "frame"] = Field("full", description="full: fills the front; frame: a white border, with the words beneath")
    zoom: float = Field(1, ge=1, le=5)
    x: float = Field(0, ge=-1, le=1, description="which part shows, from left (-1) to right (1)")
    y: float = Field(0, ge=-1, le=1, description="which part shows, from top (-1) to bottom (1)")


class Front(BaseModel):
    text: str = Field("", max_length=300)
    font: Literal["serif", "plain", "hand", "script", "fun"] = "script"
    size: Literal["small", "medium", "large"] = "large"
    colour: str = Field(ink.FRONT, pattern=r"^#[0-9a-fA-F]{6}$")
    where: Literal["top", "middle", "bottom"] = "top"
    look: Literal["plain", "outline", "panel"] = Field("outline", description="how words stand out from a picture")


class Inside(BaseModel):
    how: Literal["blank", "print", "insert"] = Field("blank", description="blank: to write in; print: on the back of the card; insert: on plain paper, to glue in")
    left: str = Field("", max_length=1500)
    right: str = Field("", max_length=1500)
    font: Literal["serif", "plain", "hand", "script", "fun"] = "hand"
    size: Literal["small", "medium", "large"] = "medium"
    colour: str = Colour


class Envelope(BaseModel):
    want: bool = Field(False, description="print an envelope too")
    to: str = Field("", max_length=300, description="the name and address on its front; empty: to write by hand")
    sender: str = Field("", max_length=200, description="small, on its back")
    font: Literal["serif", "plain", "hand", "script", "fun"] = "plain"
    colour: str = Field(ink.WORDS, pattern=r"^#[0-9a-fA-F]{6}$")


class Design(BaseModel):
    size: Literal["c6", "5x7"] = "c6"
    background: str = Field(ink.GROUND, pattern=r"^#[0-9a-fA-F]{6}$", description="the front's colour when it has no picture")
    picture: Picture = Picture()
    front: Front = Front()
    back: str = Field("", max_length=200, description="a few small words on the back")
    inside: Inside = Inside()
    envelope: Envelope = Envelope()


@page_router.get("/cards", response_class=HTMLResponse, include_in_schema=False)
async def cards_page(request: Request) -> str:
    """The Cards page (Tasks). It calls /v1/cards."""
    return themed(PAGE, "cards", request)


async def settings(engine: Any) -> dict[str, Any]:
    async with engine.connect() as conn:
        v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": SETTINGS_KEY})).scalar()
    v = v if isinstance(v, dict) else {}
    return {**DEFAULTS, **{k: v[k] for k in DEFAULTS if k in v}}


def _scanner() -> str:
    """The printer the Scans page uses, which is the one to print to unless another is set here."""
    from app.modules.scans import letters

    st = letters.status()
    return str(st.get("chosen") or st.get("printer") or "")


async def _who(request: Request) -> str | None:
    from app.people import current_person

    p = await current_person(request)
    return p.id if p else None


async def _card(engine: Any, cid: int, picture: bool = False) -> dict[str, Any]:
    async with engine.connect() as conn:
        r = (await conn.execute(text(
            "SELECT id, title, occasion, on_date, design, printed_at, updated_at, picture IS NOT NULL AS has_picture, CASE WHEN :p THEN picture END AS picture "
            "FROM card WHERE id = :i"), {"i": cid, "p": picture})).mappings().first()  # fmt: skip
    if r is None:
        raise HTTPException(404, "no such card")
    return {**r, "design": Design.model_validate(r["design"]).model_dump()}


def _left_out(d: dict[str, Any]) -> list[str]:
    """What the chosen fonts cannot print (emoji, say): left out of the card, and said."""
    f, i = d["front"], d["inside"]
    out: set[str] = set()
    for words, font in ((f["text"], f["font"]), (i["left"], i["font"]), (i["right"], i["font"]), (d["back"], "plain"), (d["envelope"]["to"], d["envelope"]["font"]), (d["envelope"]["sender"], d["envelope"]["font"])):
        out |= set(draw.printable(words, font)[1])
    return sorted(out)


def _shown(c: dict[str, Any]) -> dict[str, Any]:
    return {**{k: c[k] for k in ("id", "title", "occasion", "on_date", "design", "printed_at", "has_picture")}, "left_out": _left_out(c["design"])}


@router.get("")
async def overview(request: Request) -> dict[str, Any]:
    engine, st = request.app.state.engine, await settings(request.app.state.engine)
    async with engine.connect() as conn:
        made = [dict(r) for r in (await conn.execute(text(
            "SELECT id, title, on_date, printed_at, picture IS NOT NULL AS has_picture FROM card ORDER BY updated_at DESC LIMIT 60"))).mappings()]  # fmt: skip
    return {"coming": await occasions.coming(engine, clock.today(), st["days"], await _who(request)), "cards": made, "settings": st, "printer": st["printer"] or await asyncio.to_thread(_scanner),
            "photos": photos.configured(), "sizes": {k: v[2] for k, v in draw.SIZES.items()}, "fonts": draw.FONTS}  # fmt: skip


class NewIn(BaseModel):
    occasion: str | None = Field(None, max_length=200, description="an occasion's key: its name and words start the card")


@router.post("")
async def new(request: Request, body: NewIn) -> dict[str, Any]:
    """A new card. For an occasion that has one already, it is that one again."""
    engine = request.app.state.engine
    d, title, on = Design(size=(await settings(engine))["size"]), "A card", None
    if body.occasion:
        async with engine.connect() as conn:
            o = (await conn.execute(text("SELECT kind, what, name, on_date FROM card_occasion WHERE key = :k"), {"k": body.occasion})).mappings().first()
            had = (await conn.execute(text("SELECT max(id) FROM card WHERE occasion = :k"), {"k": body.occasion})).scalar()
        if had:
            return _shown(await _card(engine, had))
        if o is None:
            raise HTTPException(404, "that day is no longer coming up")
        title, on = o["what"], o["on_date"]
        words = occasions.KINDS[o["kind"]][1]
        d.front.text = f"{words}\n{o['name']}" if o["name"] else words
    async with engine.begin() as conn:
        cid = (await conn.execute(text("INSERT INTO card (title, occasion, on_date, design) VALUES (:t, :o, :d, CAST(:j AS jsonb)) RETURNING id"),
                                  {"t": title[:120], "o": body.occasion, "d": on, "j": d.model_dump_json()})).scalar()  # fmt: skip
    return _shown(await _card(engine, cid))


class OccasionIn(BaseModel):
    key: str = Field(max_length=200)
    offer: bool = Field(False, description="false: no card for this one")


@router.post("/occasion")
async def occasion(request: Request, body: OccasionIn) -> dict[str, Any]:
    async with request.app.state.engine.begin() as conn:
        r = await conn.execute(text("UPDATE card_occasion SET state = :s WHERE key = :k"), {"s": "open" if body.offer else "no", "k": body.key})
    if not r.rowcount:
        raise HTTPException(404, "that day is no longer coming up")
    return {"offer": body.offer}


class SettingsIn(BaseModel):
    days: int | None = Field(None, ge=1, le=60, description="how many days before to offer a card")
    size: Literal["c6", "5x7"] | None = None
    printer: str | None = Field(None, max_length=63, description="the printer's address on your network; empty: the Scans page's printer")
    paper: str | None = Field(None, max_length=80, description="the card's paper, as the printer names it")
    insert_paper: str | None = Field(None, max_length=80)
    source: str | None = Field(None, max_length=80, description="the card's tray, as the printer names it")
    cut: Literal["hand", "machine"] | None = Field(None, description="machine: a solid border for one that scans the sheet and cuts round it, in place of marks")
    turn: bool | None = Field(None, description="print the inside the other way up")
    dx: float | None = Field(None, ge=-10, le=10, description="move the inside right by this many mm")
    dy: float | None = Field(None, ge=-10, le=10, description="move the inside down by this many mm")


@router.put("/settings")
async def put_settings(request: Request, body: SettingsIn) -> dict[str, Any]:
    """Change any of the settings; the ones left out stay as they are."""
    from app.modules.scans.api import local_address

    new_ = {k: v for k, v in body.model_dump().items() if v is not None}
    if new_.get("printer"):
        try:
            new_["printer"] = local_address(new_["printer"])
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    engine = request.app.state.engine
    v = {**await settings(engine), **new_}
    await _save(engine, v)
    return {"settings": v}


async def _save(engine: Any, v: dict[str, Any]) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("INSERT INTO app_setting (key, value) VALUES (:k, CAST(:v AS jsonb)) ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value"),
                           {"k": SETTINGS_KEY, "v": json.dumps(v)})  # fmt: skip


# --- printing ---------------------------------------------------------------------------------------------------------


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(120, connect=8), follow_redirects=False, trust_env=False, verify=ipp.secure())


async def _printer(engine: Any, c: httpx.AsyncClient) -> ipp.Printer:
    from app.modules.scans.api import local_address

    a = (await settings(engine))["printer"] or await asyncio.to_thread(_scanner)
    if not a:
        raise HTTPException(409, "World Assistant does not know your printer yet: give its address in the Cards settings, or use the PDF")
    try:
        return ipp.Printer(local_address(a), c)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/printer")
async def printer(request: Request) -> dict[str, Any]:
    async with _client() as c:
        p = await _printer(request.app.state.engine, c)
        try:
            can = await p.about()
        except ipp.PrintError as exc:
            raise HTTPException(502, str(exc)) from exc
    return {"address": p.address, **{k: can[k] for k in ("name", "state", "why", "accepting", "media_types", "sources", "two_sided", "exact", "dpi")}}


async def _send(engine: Any, page: Any, name: str, paper: str | None, source: str | None) -> dict[str, Any]:
    """Draw one side at the printer's own resolution and send it. `page(dpi)` draws."""
    if _printing.locked():
        raise HTTPException(409, "a page is being sent already: wait for it")
    async with _printing, _client() as c:
        p = await _printer(engine, c)
        try:
            can = await p.about()
            if not can["accepting"] or can["state"] == "stopped":
                raise ipp.PrintError("the printer is not taking pages" + (": " + ", ".join(can["why"]) if can["why"] else ""))
            paper = paper if paper in can["media_types"] else None
            source = source if source in can["sources"] else None
            job = await p.send(await asyncio.to_thread(page, can["dpi"]), can, name, paper, source)
        except ipp.PrintError as exc:
            raise HTTPException(502, str(exc)) from exc
    log.info("cards: sent %s to %s (job %s)", "a side", p.address, job)
    return {"job": job, "paper": paper, "exact": can["exact"]}


@router.get("/printing/{job}")
async def printing(request: Request, job: int) -> dict[str, Any]:
    async with _client() as c:
        p = await _printer(request.app.state.engine, c)
        try:
            return await p.job(max(0, min(job, 2**31 - 1)))
        except ipp.PrintError as exc:
            raise HTTPException(502, str(exc)) from exc


# --- PhotoPrism -------------------------------------------------------------------------------------------------------


async def _whose(engine: Any, cid: int) -> str:
    """The name on the day a card is for; "" when it is for none."""
    async with engine.connect() as conn:
        return (await conn.execute(text("SELECT o.name FROM card c JOIN card_occasion o ON o.key = c.occasion WHERE c.id = :i"), {"i": cid})).scalar() or ""


@router.get("/photos")
async def find_photos(request: Request, person: str = Query("", max_length=120), words: str = Query("", max_length=120), card: int | None = None,
                      offset: int = Query(0, ge=0, le=100_000)) -> dict[str, Any]:  # fmt: skip
    """Photos to choose from. With a card and nothing else asked, they are of whoever's day it is: the person chosen for
    that name before, else the one in PhotoPrism it can only be. `maybe` lists who it could be when that is not clear."""
    engine = request.app.state.engine
    async with photos.client() as c:
        try:
            names, maybe, name = [], [], ""
            if offset == 0:
                names = await photos.people(c)
            if card and not person and not words:
                name = await _whose(engine, card)
                known = (await settings(engine))["names"].get(name.casefold(), "")
                fits = [known] if known in names else photos.match(name, names)
                person, maybe = (fits[0], []) if len(fits) == 1 else ("", fits)
            got = await photos.search(c, person, words, offset) if not maybe else {"photos": [], "next": None}
        except photos.PhotosError as exc:
            raise HTTPException(502, str(exc)) from exc
    return {**got, "person": person, "maybe": maybe, "name": name, "people": names}


@router.get("/photoprism")
async def photoprism() -> dict[str, Any]:
    """Does PhotoPrism answer, with the address and app password saved?"""
    ok, said = await photos.test()
    return {"ok": ok, "message": said}


@router.get("/photos/{hash_}")
async def small_photo(hash_: str) -> Response:
    async with photos.client() as c:
        try:
            data, kind = await photos.small(c, hash_)
        except photos.PhotosError as exc:
            raise HTTPException(404, str(exc)) from exc
    return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})


class PhotoIn(BaseModel):
    hash: str = Field(pattern=r"^[0-9a-f]{40}$")
    person: str = Field("", max_length=120, description="who was searched for: remembered for the name on this card")


@router.post("/{cid}/photo")
async def take_photo(request: Request, cid: int, body: PhotoIn) -> dict[str, Any]:
    """Copy one photo from PhotoPrism into the card. Nothing there is changed."""
    engine = request.app.state.engine
    await _card(engine, cid)
    async with photos.client() as c:
        try:
            data = await photos.large(c, body.hash)
        except photos.PhotosError as exc:
            raise HTTPException(502, str(exc)) from exc
    out = await _keep(engine, cid, data)
    name = (await _whose(engine, cid)).casefold()
    if name and body.person and set(name.split()) != set(body.person.casefold().split()):
        st = await settings(engine)
        if st["names"].get(name) != body.person:
            await _save(engine, {**st, "names": {**dict(list(st["names"].items())[-199:]), name: body.person}})
    return out


def _pdf(data: bytes, name: str) -> Response:
    safe = "".join(ch if ch.isascii() and (ch.isalnum() or ch in " -_") else "" for ch in name).strip()[:60] or "card"
    return Response(data, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{safe}.pdf"', "Cache-Control": "no-store"})


@router.get("/test")
async def test_pdf(request: Request) -> Response:
    """The test sheet: two sides to print on one plain sheet, to see which way up the second comes out and how far out it is."""
    st = await settings(request.app.state.engine)
    return _pdf(await asyncio.to_thread(lambda: draw.pdf(draw.tests(st["size"], 300, st["turn"], st["dx"], st["dy"]), 300, "Card test sheet")), "Card test sheet")


class TestIn(BaseModel):
    side: Literal[1, 2]


@router.post("/test")
async def test_print(request: Request, body: TestIn) -> dict[str, Any]:
    st = await settings(request.app.state.engine)
    return await _send(request.app.state.engine, lambda dpi: draw.tests(st["size"], dpi, st["turn"], st["dx"], st["dy"])[body.side - 1],
                       f"Card test sheet, side {body.side}", st["insert_paper"] or "stationery", st["source"])  # fmt: skip


# --- one card ---------------------------------------------------------------------------------------------------------


@router.get("/{cid}")
async def one(request: Request, cid: int) -> dict[str, Any]:
    return _shown(await _card(request.app.state.engine, cid))


class CardIn(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=120)
    design: Design | None = None


@router.put("/{cid}")
async def change(request: Request, cid: int, body: CardIn) -> dict[str, Any]:
    engine = request.app.state.engine
    c = await _card(engine, cid)
    d = body.design.model_dump() if body.design else c["design"]
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE card SET title = :t, design = CAST(:d AS jsonb), updated_at = now() WHERE id = :i"),
                           {"t": body.title or c["title"], "d": json.dumps(d), "i": cid})  # fmt: skip
    return _shown(await _card(engine, cid))


@router.delete("/{cid}")
async def remove(request: Request, cid: int) -> dict[str, Any]:
    async with request.app.state.engine.begin() as conn:
        r = await conn.execute(text("DELETE FROM card WHERE id = :i"), {"i": cid})
    if not r.rowcount:
        raise HTTPException(404, "no such card")
    return {"removed": True}


@router.post("/{cid}/picture")
async def set_picture(request: Request, cid: int) -> dict[str, Any]:
    """The picture for the front: the file itself as the body. It is turned the right way up, made no larger than a card
    needs, and kept without what the camera wrote in it (where it was taken, say)."""
    engine = request.app.state.engine
    await _card(engine, cid)
    data = bytearray()
    async for part in request.stream():
        data += part
        if len(data) > MOST_BYTES:
            raise HTTPException(413, "that picture is too large: 30 MB at most")
    return await _keep(engine, cid, bytes(data))


async def _keep(engine: Any, cid: int, data: bytes) -> dict[str, Any]:
    try:
        kept = await asyncio.to_thread(draw.keep, data)
    except draw.PictureError as exc:
        raise HTTPException(422, str(exc)) from exc
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE card SET picture = :p, updated_at = now() WHERE id = :i"), {"p": kept, "i": cid})
    return _shown(await _card(engine, cid))


@router.delete("/{cid}/picture")
async def no_picture(request: Request, cid: int) -> dict[str, Any]:
    engine = request.app.state.engine
    await _card(engine, cid)
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE card SET picture = NULL, updated_at = now() WHERE id = :i"), {"i": cid})
    return _shown(await _card(engine, cid))


@router.get("/{cid}/preview")
async def preview(request: Request, cid: int, face: Literal["front", "inside", "back", "envelope"] = "front") -> Response:
    c = await _card(request.app.state.engine, cid, picture=True)
    return Response(await asyncio.to_thread(lambda: draw.jpeg(draw.face(c["design"], c["picture"], face))), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


Part = Literal["outside", "inside", "insert", "envelope"]


def _side(c: dict[str, Any], part: str, st: dict[str, Any], dpi: int) -> Any:
    machine = st["cut"] == "machine"
    if part == "outside":
        return draw.outside(c["design"], c["picture"], dpi, machine)
    if part == "envelope":
        return draw.envelope(c["design"], dpi, machine)
    return draw.inside(c["design"], dpi, insert=part == "insert", turn=st["turn"], dx=st["dx"], dy=st["dy"], machine=machine)


async def _printed(engine: Any, c: dict[str, Any]) -> None:
    """Its outside has been printed, or its PDF fetched: the day is no longer offered."""
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE card SET printed_at = now() WHERE id = :i"), {"i": c["id"]})
        await conn.execute(text("UPDATE card_occasion SET state = 'made' WHERE key = :k"), {"k": c["occasion"]})


@router.get("/{cid}/pdf")
async def card_pdf(request: Request, cid: int, part: Literal["all", "outside", "inside", "insert", "envelope"] = "all") -> Response:
    """A4 pages at actual size. all: the outside, then whatever the inside needs, then the envelope if one is wanted."""
    engine = request.app.state.engine
    c, st = await _card(engine, cid, picture=True), await settings(engine)
    how = {"print": ["inside"], "insert": ["insert"]}.get(c["design"]["inside"]["how"], [])
    parts = ["outside", *how, *(["envelope"] if c["design"]["envelope"]["want"] else [])] if part == "all" else [part]
    data = await asyncio.to_thread(lambda: draw.pdf([_side(c, p, st, 300) for p in parts], 300, c["title"]))
    if "outside" in parts:
        await _printed(engine, c)
    return _pdf(data, c["title"] + ("" if part == "all" else " " + part))


class PrintIn(BaseModel):
    part: Part
    paper: str | None = Field(None, max_length=80, description="the paper, as the printer names it; left out, the one set")
    source: str | None = Field(None, max_length=80)


@router.post("/{cid}/print")
async def print_card(request: Request, cid: int, body: PrintIn) -> dict[str, Any]:
    """Print one side, at actual size. Only ever when someone presses it."""
    engine = request.app.state.engine
    c, st = await _card(engine, cid, picture=True), await settings(engine)
    paper = body.paper or (st["insert_paper"] or "stationery" if body.part in ("insert", "envelope") else st["paper"])
    out = await _send(engine, lambda dpi: _side(c, body.part, st, dpi), f"{c['title']}: {body.part}", paper, body.source or ("" if body.part in ("insert", "envelope") else st["source"]))
    if body.part == "outside":
        await _printed(engine, c)
    return out


# --- for Home and the worker ------------------------------------------------------------------------------------------


async def home_today(engine: Any, who: str | None, start: date, days: int) -> list[dict[str, Any]]:
    """For Home: a card to make for a day coming up, until it is printed or turned down."""
    st = await settings(engine)
    out = []
    for o in (await occasions.coming(engine, start, st["days"], who))[:4]:
        on = date.fromisoformat(o["on_date"])
        when = "today" if on == start else "tomorrow" if on == start + timedelta(days=1) else f"{on:%a} {on.day} {on:%b}"
        out.append({"day": None, "what": f"{'Finish the' if o['card'] else 'Make a'} card: {o['what']}", "note": when,
                    "link": f"/cards?id={o['card']}" if o["card"] else "/cards", "page": "cards"})  # fmt: skip
    return out


async def cards_occasions(ctx: dict[str, Any]) -> Any:
    """Twice an hour: the days coming up that are for a card."""
    from app.jobs import QUIET, tracked

    return await tracked(ctx["engine"], "cards_occasions", lambda: occasions.collect(ctx["engine"], clock.today()), record_every=QUIET)
