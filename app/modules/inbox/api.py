"""/v1/inbox: the shared inbox for Home and life.

    GET    /v1/inbox                              recent emails with their proposals, the set-aside ones, and the setup
    GET    /v1/inbox/messages/{id}                one email: who sent it, the forward's note, its documents' text and links
    GET    /v1/inbox/messages/{id}/attachments/{n} one of its attachments (while the email is kept)
    POST   /v1/inbox/messages/{id}/label          its sender's kind (school, activities, shopping, other), kept as a rule
    POST   /v1/inbox/paste                        an email pasted on the page (or an .eml file), read like a forwarded one
    POST   /v1/inbox/messages/{id}/kind           what it is: post, a recipe or something to archive
    POST   /v1/inbox/messages/{id}/process        read it (again): its undecided proposals are replaced (also /again)
    POST   /v1/inbox/messages/{id}/add            accept everything still suggested from it
    POST   /v1/inbox/messages/{id}/look           its hard-to-read pages to the vision model (again), then read again
    GET    /v1/inbox/messages/{id}/attachments/{n}/pages/{p}   a page as a picture (PNG), to see where it was hard to read
    DELETE /v1/inbox/messages/{id}                forget it and its undecided suggestions (accepted ones stay)
    POST   /v1/inbox/proposals/{id}/accept        accept, with any changes: an event is sent as an invitation, a thing to do
                                                  joins Home and life, an order's items go on the shopping list
    POST   /v1/inbox/proposals/{id}/decide        answer an optional request: taking part (and in what) or not
    POST   /v1/inbox/proposals/{id}/ignore        not wanted
    POST   /v1/inbox/proposals/{id}/cancel        take back something accepted (an event's invitation is cancelled)
    GET    /v1/inbox/calendar                     what was added, and the shared calendar (its private address, if given)
    GET/PUT /v1/inbox/settings                    the mailbox, who gets invitations, the model, names, sites, acting alone
    POST   /v1/inbox/test                         sign in to read and to send (nothing is sent)
    POST   /v1/inbox/model/test                   a made-up letter through the chosen model
    GET/POST /v1/inbox/models                     the bundled Ollama's models: which, and download and check others
                                                  (the updater does it: app/modules/inbox/models.py)
    POST   /v1/inbox/collect                      collect now
    GET    /v1/inbox/rules;  DELETE /v1/inbox/rules/{id}

  Scanned post is on its own tab (app/modules/scans/api.py, /v1/scans), and the archive on its own
  (app/modules/archive/api.py, /v1/records): docs/records.md.
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.auth import require_token
from app.jobs import QUIET, tracked
from app.modules.inbox import docs, howread, invite, llm, mailbox, sort
from app.modules.inbox import pipeline as P
from app.ttlcache import TTLCache

log = logging.getLogger("wa.inbox")
router = APIRouter(prefix="/v1/inbox", tags=["inbox"], dependencies=[Depends(require_token)])
_feed_cache: TTLCache = TTLCache(900, limit=2)
_model_cache: TTLCache = TTLCache(600, limit=2)


async def _model(engine: Any, st: dict[str, Any]) -> dict[str, Any]:
    """The model in use and its fingerprint (refreshed from Ollama every ten minutes at most)."""
    if st["ai"]["kind"] != "ollama":
        return {}
    if _model_cache.get("m") is None:
        await P.model_watch(engine)
        _model_cache.put("m", True)
    seen = await P.model_seen(engine)
    from app.config import get_settings

    bundled = bool(get_settings().ollama_url) and not (st["ai"].get("url") or "").strip()
    return {**seen, "bundled": bundled, "checked_before_start": bundled}


async def _who(request: Request) -> str | None:
    from app.people import current_person

    p = await current_person(request)
    return p.id if p else None


def _keys() -> dict[str, bool]:
    return {"app_password": bool(P.key_value(P.MAILBOX_KEY)), "model_key": bool(P.key_value(llm.KEY)), "calendar_feed": bool(P.key_value(P.FEED))}


@router.get("")
async def overview(request: Request, limit: int = 40) -> dict[str, Any]:
    """Emails (forwarded or pasted) and what was found in them. Scanned post is on the Scans tab (/v1/scans)."""
    return await view(request.app.state.engine, scanned=False, limit=limit)


async def view(engine: Any, scanned: bool, limit: int = 40) -> dict[str, Any]:
    """The Inbox (emails) or the Scans tab (scanned post): the messages, what was found in each, and what the page needs."""
    from app.modules.archive import (  # the archive module's (it is used when it is there)
        paperless,
        records,
    )
    from app.modules.gate import is_enabled

    st = await P.settings(engine)
    limit = max(5, min(limit, 200))
    async with engine.connect() as conn:
        msgs = [dict(r) for r in (await conn.execute(text(
            "SELECT id, collected_at, received_at, from_addr, subject, person_id::text AS person_id, status, why, orig_from, orig_name, "
            "orig_date, orig_subject, note, category, model, error, extracted, read_at, raw IS NOT NULL AS kept, kind, "
            "jsonb_array_length(parts) AS n_parts, mailbox = 'pasted' AS pasted, mailbox = 'scan' AS scanned, "
            "(coalesce(body_text, '') || parts::text) ~* '(comparing tariffs|about your tariff|tariff comparison rate)' AS energy_bill, "
            "(SELECT jsonb_agg(jsonb_build_object('n', t.i - 1, 'name', t.p->>'name', 'kind', t.p->>'kind', 'quality', t.p->'quality')) "
            " FROM jsonb_array_elements(parts) WITH ORDINALITY AS t(p, i) WHERE jsonb_array_length(coalesce(t.p->'quality', '[]'::jsonb)) > 0) AS quality "
            "FROM inbox_message "
            "WHERE status NOT IN ('quarantined', 'removed') AND (mailbox = 'scan') = :scanned AND handed_to IS NULL "
            "ORDER BY collected_at DESC LIMIT :n"),
            {"n": limit, "scanned": scanned})).mappings()]  # fmt: skip
        quarantined = [dict(r) for r in (await conn.execute(text(
            "SELECT id, collected_at, from_addr, subject, why FROM inbox_message WHERE status = 'quarantined' "
            "ORDER BY collected_at DESC LIMIT 30"))).mappings()]  # fmt: skip
        ids = [m["id"] for m in msgs]
        props = [dict(r) for r in (await conn.execute(text(
            "SELECT id, message_id, kind, data, people, state, source, via, created_at, decided_at, replaces FROM inbox_proposal "
            "WHERE message_id = ANY(:ids) ORDER BY id"), {"ids": ids})).mappings()] if ids else []  # fmt: skip
        waiting = (await conn.execute(text("SELECT count(*) FROM inbox_proposal p JOIN inbox_message m ON m.id = p.message_id "
                                           "WHERE p.state = 'proposed' AND (m.mailbox = 'scan') = :s"), {"s": scanned})).scalar()  # fmt: skip
        queued = (await conn.execute(text("SELECT count(*) FROM inbox_message WHERE status = 'queued' AND (mailbox = 'scan') = :s"),
                                     {"s": scanned})).scalar()  # fmt: skip
        filed = {int(m): (st_, aids, err) for m, st_, aids, err in await conn.execute(text(
            "SELECT DISTINCT ON (message_id) message_id, state, archive_ids, error FROM record WHERE message_id = ANY(:ids) "
            "ORDER BY message_id, id DESC"), {"ids": ids})} if ids else {}  # fmt: skip
    for m in msgs:
        m["proposals"] = [p for p in props if p["message_id"] == m["id"]]
        x = m.pop("extracted") or {}
        m["info"] = x.get("info")
        m["signed_by"] = [str(n) for n in ((x.get("document") or {}).get("signed_by") or [])][:6]
        m["hard"] = [{"n": a["n"], "name": a["name"], "kind": a["kind"], **{k: q.get(k) for k in ("page", "why", "mean", "low_share", "words",
                      "pictures", "boxes", "vision", "vision_error")}} for a in m.pop("quality") or [] for q in a["quality"] or [] if q.get("poor")]  # fmt: skip
        if m["id"] in filed:
            state, aids, err = filed[m["id"]]
            m["record"] = {"state": state, "links": [paperless.link(a) for a in aids or [] if paperless.link(a)], "error": err}
    from app.people import everyone, mail_senders

    people = [{"id": p.id, "name": p.name} for p in await everyone(engine)]
    senders = await mail_senders(engine)
    from app.config import get_settings

    return {"settings": st, "keys": _keys(), "messages": msgs, "quarantined": quarantined, "waiting": int(waiting or 0),
            "queued": int(queued or 0), "people": people, "senders": sorted({p.name for p in senders.values()}),
            "categories": sort.CATEGORIES, "models": llm.KINDS, "default_models": llm.DEFAULT_MODEL, "tools": docs.available(),
            "bundled_ollama": bool(get_settings().ollama_url), "model": await _model(engine, st),
            "vision": {**llm.vision_cfg(st["ai"]), "defaults": llm.VISION_DEFAULT, "bundled_model": get_settings().ollama_vision_model},
            "archive": {"configured": paperless.configured() and await is_enabled("archive", engine), "url": paperless.public_url()},
            "types": {k: v[0] for k, v in records.TYPES.items()}, "type_rules": {k: v[1] for k, v in records.TYPES.items()}}  # fmt: skip


@router.get("/messages/{mid}")
async def message(request: Request, mid: int) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        m = (await conn.execute(text(
            "SELECT id, mailbox, collected_at, from_addr, subject, status, why, orig_from, orig_name, orig_date, orig_subject, note, category, "
            "body_text, parts, links, model, error, extracted, raw IS NOT NULL AS kept FROM inbox_message WHERE id = :i AND status NOT IN ('quarantined', 'removed')"),
            {"i": mid})).mappings().first()  # fmt: skip
    if m is None:
        raise HTTPException(404, "no such email")
    out = dict(m)
    out["how"] = howread.steps(out)
    out["ratings"] = await howread.ratings(request.app.state.engine, mid)
    out["scanned"] = out["mailbox"] == "scan"
    out["parts"] = [{**{k: v for k, v in p.items() if k not in ("texts", "events_list")}, "text": "\n\n".join(p.get("texts") or [])[:20000]}
                    for p in (out["parts"] or [])]  # fmt: skip
    return out


class Rating(BaseModel):
    step: str = Field(max_length=80)
    score: int | None = Field(None, ge=-1, le=1)
    note: str | None = Field(None, max_length=500)


@router.post("/messages/{mid}/rate")
async def rate(request: Request, mid: int, body: Rating) -> dict[str, Any]:
    """Thumbs up (1) or down (-1) for one step of how it was read (the "How it was read" panel); 0 or none takes it back."""
    engine = request.app.state.engine
    async with engine.connect() as conn:
        m = (await conn.execute(text("SELECT id, mailbox, body_text, parts, model, extracted FROM inbox_message WHERE id = :i"),
                                {"i": mid})).mappings().first()  # fmt: skip
    if m is None:
        raise HTTPException(404, "no such email")
    try:
        await howread.rate(engine, dict(m), body.step, body.score or None, body.note, await _who(request))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"ratings": await howread.ratings(engine, mid)}


@router.get("/ratings")
async def ratings(request: Request) -> dict[str, Any]:
    """How each way of getting text, each vision model and each reading model has been rated."""
    return {"methods": await howread.summary(request.app.state.engine)}


@router.get("/messages/{mid}/attachments/{n}")
async def attachment(request: Request, mid: int, n: int) -> Response:
    async with request.app.state.engine.connect() as conn:
        raw = (await conn.execute(text("SELECT raw FROM inbox_message WHERE id = :i AND status <> 'quarantined'"), {"i": mid})).scalar()
    if not raw:
        raise HTTPException(404, "not kept any more (emails are kept for the time set on the Inbox page)")
    got = P.attachment(bytes(raw), n)
    if got is None:
        raise HTTPException(404, "no such attachment")
    name, ctype, data = got
    inline = ctype in ("application/pdf", "image/png", "image/jpeg", "text/plain")
    safe = "".join(c for c in name if c.isalnum() or c in "._- ")[:100] or "file"
    return Response(data, media_type=ctype if inline else "application/octet-stream", headers={
        "Content-Disposition": f'{"inline" if inline else "attachment"}; filename="{safe}"', "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "sandbox; default-src 'none'; img-src 'self'; style-src 'unsafe-inline'"})  # fmt: skip


@router.get("/messages/{mid}/attachments/{n}/pages/{page}")
async def page_picture(request: Request, mid: int, n: int, page: int) -> Response:
    """A page of an attachment as a picture, to see where it was hard to read."""
    async with request.app.state.engine.connect() as conn:
        raw = (await conn.execute(text("SELECT raw FROM inbox_message WHERE id = :i AND status <> 'quarantined'"), {"i": mid})).scalar()
    if not raw:
        raise HTTPException(404, "not kept any more")
    import asyncio

    png = await asyncio.to_thread(P.page_image, bytes(raw), n, page, 110, 1400)
    if png is None:
        raise HTTPException(404, "no such page")
    return Response(png, media_type="image/png", headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=300"})


@router.post("/messages/{mid}/look")
async def look(request: Request, mid: int) -> dict[str, Any]:
    """Its hard-to-read pages to the vision model (again); it is read again afterwards."""
    try:
        return await P.look_again(request.app.state.engine, mid)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


class ModelsIn(BaseModel):
    text: str = Field(..., min_length=1, max_length=200, description="the text model, e.g. phi4-mini or hf.co/<owner>/<repo>:<quantisation>")
    vision: str = Field("", max_length=200, description="the vision model for hard-to-read pages, or empty for none")


@router.get("/models")
async def models_state(request: Request) -> dict[str, Any]:
    from app.modules.inbox import models

    return await models.state(request.app.state.engine)


@router.post("/models", status_code=202)
async def models_ask(request: Request, body: ModelsIn) -> dict[str, Any]:
    """Download and check these models for the bundled Ollama (the updater does it within a minute or two)."""
    from app.modules.inbox import models

    try:
        return await models.ask(request.app.state.engine, body.text.strip(), body.vision.strip(), await _who(request))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/models/runner/next")
async def models_next(request: Request) -> dict[str, Any] | None:
    from app.modules.inbox import models

    return await models.next_job(request.app.state.engine)


class ModelsDoneIn(BaseModel):
    ok: bool
    log: str = Field("", max_length=20_000)


@router.post("/models/runner/{job_id}/done")
async def models_done(request: Request, job_id: str, body: ModelsDoneIn) -> dict[str, Any]:
    from app.modules.inbox import models

    try:
        return await models.done(request.app.state.engine, job_id, body.ok, body.log)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


class LabelIn(BaseModel):
    category: str = Field(..., pattern="^(school|activities|shopping|other)$")
    whole_domain: bool = True


@router.post("/messages/{mid}/label")
async def label(request: Request, mid: int, body: LabelIn) -> dict[str, Any]:
    async with request.app.state.engine.begin() as conn:
        frm = (await conn.execute(text("SELECT orig_from FROM inbox_message WHERE id = :i"), {"i": mid})).scalar()
        if not frm:
            raise HTTPException(404, "no sender to label")
        key = sort.rule_key(frm, body.whole_domain)
        await conn.execute(text("INSERT INTO inbox_rule (match, category) VALUES (:m, :c) ON CONFLICT (match) DO UPDATE SET category = EXCLUDED.category"),
                           {"m": key, "c": body.category})  # fmt: skip
        await conn.execute(text("UPDATE inbox_message SET category = :c WHERE orig_from = :f OR orig_from LIKE :d"),
                           {"c": body.category, "f": frm, "d": "%@" + key if body.whole_domain else frm})  # fmt: skip
    return {"rule": key, "category": body.category}


class FileIn(BaseModel):
    name: str = Field(..., max_length=200)
    type: str = Field("application/octet-stream", max_length=100, pattern=r"^[\w.+-]+/[\w.+-]+$|^$")
    data: str = Field(..., max_length=P.MAX_FILES_BYTES * 2, description="base64")


class PasteIn(BaseModel):
    text: str = Field("", max_length=P.MAX_PASTE, description="the email as copied from a mail app, or its whole source")
    eml: str | None = Field(None, max_length=P.MAX_PASTE * 2, description="an .eml file, base64")
    files: list[FileIn] = Field(default_factory=list, max_length=P.MAX_FILES, description="files dropped: a letter's PDF, a photo")
    kind: Literal["post", "recipe", "archive"] | None = Field(None, description="what it is; none: as a word in it says, else post")


@router.post("/paste", status_code=201)
async def paste(request: Request, body: PasteIn) -> dict[str, Any]:
    """An email pasted on the Inbox page (or an .eml file dropped there), read like a forwarded one. The person pasting
    it vouches for it."""
    import base64
    import binascii

    raw = None
    files: list[tuple[str, str, bytes]] = []
    try:
        if body.eml:
            raw = base64.b64decode(body.eml, validate=True)
        files = [(f.name, f.type or "application/octet-stream", base64.b64decode(f.data, validate=True)) for f in body.files]
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(422, "that file could not be read") from exc
    try:
        return await P.paste(request.app.state.engine, await _who(request), body.text, raw, files=files, kind=body.kind)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/messages/{mid}/add")
async def add_all(request: Request, mid: int) -> dict[str, Any]:
    """Accept everything still suggested from one email, as suggested (events invited, jobs added, shopping listed)."""
    engine = request.app.state.engine
    async with engine.connect() as conn:
        orders = [dict(r) for r in (await conn.execute(text(
            "SELECT id, data FROM inbox_proposal WHERE message_id = :m AND state = 'proposed' AND kind = 'order'"), {"m": mid})).mappings()]  # fmt: skip
    out = await P.add_all(engine, mid, await _who(request))
    done = {a["id"] for a in out["added"]}
    out["shopping"] = [await _to_list(request, o["data"]) for o in orders if o["id"] in done]
    return out


@router.post("/messages/{mid}/ignore")
async def ignore_all(request: Request, mid: int) -> dict[str, Any]:
    """Ignore everything still suggested from one email."""
    return {"ignored": await P.ignore_all(request.app.state.engine, mid, await _who(request))}


class PeopleIn(BaseModel):
    people: list[str] | None = Field(None, max_length=20)


@router.post("/proposals/{pid}/calendar")
async def order_calendar(request: Request, pid: int, body: PeopleIn | None = None) -> dict[str, Any]:
    """Put an order's collection or delivery slot in the calendar (an invitation), moving the entry if its slot changed."""
    try:
        return await P.order_calendar(request.app.state.engine, pid, await _who(request), (body or PeopleIn()).people)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/messages/{mid}/approve")
async def approve(request: Request, mid: int) -> dict[str, Any]:
    """Read an email that was set aside: whoever asks vouches for it, as if they had pasted it, and it counts as theirs."""
    try:
        return await P.approve(request.app.state.engine, mid, await _who(request))
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.delete("/messages/{mid}")
async def remove(request: Request, mid: int) -> dict[str, Any]:
    """Forget an email and its undecided suggestions (what was accepted from it stays)."""
    try:
        return await P.remove(request.app.state.engine, mid)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


class KindIn(BaseModel):
    kind: Literal["post", "recipe", "archive"]


@router.post("/messages/{mid}/kind")
async def set_kind(request: Request, mid: int, body: KindIn) -> dict[str, Any]:
    """What is this: post (read for events, things to do and filing), a recipe (to the Recipes page) or something to
    archive (only filed, kept for good). Post and archive are read again for it."""
    try:
        return await P.set_kind(request.app.state.engine, mid, body.kind, await _who(request))
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/messages/{mid}/process")
@router.post("/messages/{mid}/again")
async def again(request: Request, mid: int) -> dict[str, Any]:
    """Read an email (again): its undecided suggestions are replaced; what it found before is kept to compare."""
    return await _retry(request, mid, RetryIn())


class RetryIn(BaseModel):
    text: str = Field("", max_length=200, description="one of Ollama's models to read it with; empty for the one chosen")
    vision: str = Field("", max_length=200, description="one of Ollama's models to read its pages with first; empty for none")
    all_pages: bool = Field(False, description="the vision model reads every page, not only the hard ones")


@router.post("/messages/{mid}/retry")
async def retry(request: Request, mid: int, body: RetryIn) -> dict[str, Any]:
    """Read it again with other models (slow is fine: it waits its turn), to compare with what was found before."""
    return await _retry(request, mid, body)


async def _retry(request: Request, mid: int, body: RetryIn) -> dict[str, Any]:
    engine = request.app.state.engine
    if body.text or body.vision:
        try:
            have = {m["name"] for m in await llm.installed((await P.settings(engine))["ai"])}
        except llm.LLMError as exc:
            raise HTTPException(503, str(exc)) from exc
        for name in (body.text, body.vision):
            if name and name not in have:
                raise HTTPException(422, f"Ollama does not have {name}")
    try:
        out = await P.retry(engine, mid, body.text, body.vision, body.all_pages)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    st = await P.settings(engine)
    if st["ai"]["kind"] == "none" and not body.text and not body.vision:
        return await P.read_one(engine, mid)
    return out


@router.get("/installed")
async def installed(request: Request) -> dict[str, Any]:
    """The models the Ollama in use has, for reading something again with another."""
    try:
        return {"models": await llm.installed((await P.settings(request.app.state.engine))["ai"])}
    except llm.LLMError as exc:
        return {"models": [], "error": str(exc)}


class AcceptIn(BaseModel):
    data: dict[str, Any] | None = None
    people: list[str] | None = Field(None, max_length=20)


@router.post("/proposals/{pid}/accept")
async def accept(request: Request, pid: int, body: AcceptIn | None = None) -> dict[str, Any]:
    engine = request.app.state.engine
    body = body or AcceptIn()
    p = await P.proposal(engine, pid)
    if p is None:
        raise HTTPException(404, "no such proposal")
    data = {k: v for k, v in (body.data or {}).items() if k in ("what", "date", "end_date", "start_time", "end_time", "where", "bring", "cost", "due",
                                                                 "add_to_list", "items", "title", "type", "correspondent", "reference",
                                                                 "review_on", "keep", "hold")}  # fmt: skip
    for k in ("date", "end_date", "due", "review_on"):
        if k in data and data[k] and not P.extract.valid_date(data[k]):
            raise HTTPException(422, f"{k} is not a date (YYYY-MM-DD)")
    for k in ("start_time", "end_time"):
        if k in data and data[k] and not P.extract.valid_time(data[k]):
            raise HTTPException(422, f"{k} is not a time (HH:MM)")
    try:
        out = await P.accept(engine, pid, await _who(request), data=data, people=body.people)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    if p["kind"] == "order":
        out["shopping"] = await _to_list(request, {**p["data"], **data})
    return out


async def _to_list(request: Request, d: dict[str, Any]) -> dict[str, Any]:
    from app.modules import gate

    wanted = [str(x) for x in (d.get("add_to_list") or [])][:20]
    if not wanted:
        return {"added": []}
    if not await gate.is_enabled("shopping", request.app.state.engine):
        return {"added": [], "why": "the Shopping module is off"}
    from app.modules.shopping.shopping import add_item

    added = []
    for name in wanted:
        try:
            r = await add_item(request, name)
            if r.get("added"):
                added.append(r["item"]["name"])
        except HTTPException as exc:
            return {"added": added, "why": str(exc.detail)}
    return {"added": added}


class DecideIn(BaseModel):
    take_part: bool
    chosen: list[int] | None = Field(None, max_length=8, description="which options were agreed to (all, if not given)")
    note: str = Field("", max_length=300)


@router.post("/proposals/{pid}/decide")
async def decide(request: Request, pid: int, body: DecideIn) -> dict[str, Any]:
    """Answer an optional request: taking part (with the options agreed to, each with a date becoming a reminder) or not."""
    try:
        return await P.decide(request.app.state.engine, pid, await _who(request), body.take_part, body.chosen, body.note)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/proposals/{pid}/ignore")
async def ignore(request: Request, pid: int) -> dict[str, Any]:
    try:
        await P.ignore(request.app.state.engine, pid, await _who(request))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"ignored": True}


@router.post("/proposals/{pid}/cancel")
async def cancel(request: Request, pid: int) -> dict[str, Any]:
    try:
        return await P.cancel(request.app.state.engine, pid, await _who(request))
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.get("/calendar")
async def calendar(request: Request, days: int = 60) -> dict[str, Any]:
    engine = request.app.state.engine
    days = max(1, min(days, 180))
    added = await P.coming_up(engine, days)
    shared: list[dict[str, Any]] = []
    why = None
    url = P.key_value(P.FEED)
    if url:
        if not invite.feed_ok(url):
            why = "the calendar's private address must be Google Calendar's https …/ical/… address"
        else:
            try:
                shared = await _feed(url, days)
            except (httpx.HTTPError, ValueError) as exc:
                why = f"the shared calendar could not be read ({type(exc).__name__})"
    return {"added": added, "shared": shared, "shared_note": why, "feed": bool(url)}


async def feed_events(url: str | None = None) -> list[dict[str, Any]]:
    """Every event in the shared calendar, as written there (a repeat is its first day and its rule). [] when none is set."""
    url = url or P.key_value(P.FEED)
    if not url or not invite.feed_ok(url):
        return []
    hit = _feed_cache.get(url)
    if hit is None:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as c:
            r = await c.get(url)
            r.raise_for_status()
            hit = r.content[:5_000_000]
        _feed_cache.put(url, hit)
    return docs.ics("calendar.ics", hit, P.tz()).events


async def _feed(url: str, days: int) -> list[dict[str, Any]]:
    found = await feed_events(url)
    now = datetime.now(UTC)
    end = now + timedelta(days=days)
    out = []
    for e in found:
        s = e["start"]
        when = s if isinstance(s, datetime) else datetime.combine(s, datetime.min.time(), P.tz())
        if now - timedelta(days=1) <= when <= end:
            out.append({"what": e.get("summary") or "(busy)", "when": when.date().isoformat() if isinstance(s, date) and not isinstance(s, datetime) else when.astimezone(P.tz()).isoformat(),
                        "all_day": not isinstance(s, datetime), "where": e.get("location"), "repeats": bool(e.get("rrule"))})  # fmt: skip
    return sorted(out, key=lambda x: x["when"])[:200]


class VisionIn(BaseModel):
    kind: str = Field("none", pattern="^(none|off|ollama|openai|anthropic)$", description="none: the bundled vision model if there is one; off: never")
    url: str = Field("", max_length=300)
    model: str = Field("", max_length=120)
    hosted: bool = Field(False, description="an OpenAI-compatible server outside the house")
    hosted_ok: bool = Field(False, description="I accept that pages are sent to it")
    pages: int = Field(4, ge=1, le=20, description="at most this many hard-to-read pages a message")


class AIIn(BaseModel):
    kind: str = Field("none", pattern="^(none|ollama|openai|anthropic)$")
    url: str = Field("", max_length=300)
    model: str = Field("", max_length=120)
    threads: int = Field(6, ge=1, le=64)
    hosted: bool = Field(False, description="an OpenAI-compatible server outside the house (OpenAI itself, say)")
    hosted_ok: bool = Field(False, description="I accept that email text is sent to it")
    vision: VisionIn = VisionIn()


class SettingsIn(BaseModel):
    enabled: bool = False
    address: str = Field("", max_length=254)
    imap_host: str = Field("imap.gmail.com", max_length=120, pattern=r"^[A-Za-z0-9.-]+$")
    smtp_host: str = Field("smtp.gmail.com", max_length=120, pattern=r"^[A-Za-z0-9.-]+$")
    folder: str = Field("INBOX", max_length=120)
    retention_days: int = Field(30, ge=1, le=365)
    link_sites: list[str] = Field(default_factory=list, max_length=100)
    aliases: dict[str, str] = Field(default_factory=dict, description="a name, class, year group or section -> the person it means")
    invite_self: bool = True
    default_invitees: list[str] = Field(default_factory=list, max_length=20)
    auto: dict[str, bool] = Field(default_factory=dict)
    assistant: bool = False
    digest: bool = True
    ai: AIIn = AIIn()
    self_employed: bool = Field(False, description="someone in the household is self-employed or a landlord: tax records kept five years")
    apple_invites: Literal["note", "offer"] = Field("note", description="Apple Calendar invitations from the household: noted, or offered as events")


@router.get("/settings")
async def get_settings_(request: Request) -> dict[str, Any]:
    return {**await P.settings(request.app.state.engine), "keys": _keys()}


@router.put("/settings")
async def put_settings(request: Request, body: SettingsIn) -> dict[str, Any]:
    from app.people import everyone
    from app.people.mail import clean

    engine = request.app.state.engine
    ids = {p.id for p in await everyone(engine)}
    st = body.model_dump()
    if st["address"]:
        try:
            st["address"] = clean(st["address"])
        except ValueError as exc:
            raise HTTPException(422, "the shared address is not an email address") from exc
    if any('"' in c or "\\" in c for c in [st["folder"]]):
        raise HTTPException(422, "not a folder name")
    st["link_sites"] = sorted({s.strip().lower().removeprefix("https://").removeprefix("http://").strip("/") for s in st["link_sites"] if s.strip()})
    st["aliases"] = {k.strip()[:60]: v for k, v in st["aliases"].items() if k.strip() and v in ids}
    st["default_invitees"] = [p for p in st["default_invitees"] if p in ids]
    st["auto"] = {k: bool(v) for k, v in st["auto"].items() if k in sort.CATEGORIES}
    if st["ai"]["kind"] == "anthropic":
        st["ai"]["hosted"] = True
    if st["ai"]["vision"]["kind"] == "anthropic":
        st["ai"]["vision"]["hosted"] = True
    if st["ai"]["vision"]["url"] and not st["ai"]["vision"]["url"].startswith(("http://", "https://")):
        raise HTTPException(422, "the vision model's address starts with http:// or https://")
    if st["ai"]["url"] and not st["ai"]["url"].startswith(("http://", "https://")):
        raise HTTPException(422, "the model's address starts with http:// or https://")
    await P.save_settings(engine, st)
    return {**st, "keys": _keys()}


@router.post("/test")
async def test(request: Request) -> dict[str, Any]:
    st = await P.settings(request.app.state.engine)
    pw = P.key_value(P.MAILBOX_KEY)
    if not st["address"] or not pw:
        raise HTTPException(409, "set the shared address and save its app password first")
    return await mailbox.check(st, pw)


@router.post("/model/test")
async def model_test(request: Request) -> dict[str, Any]:
    st = await P.settings(request.app.state.engine)
    try:
        return await llm.test(st["ai"], P.key_value(llm.KEY))
    except llm.LLMError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.post("/collect")
async def collect_now(request: Request) -> dict[str, Any]:
    try:
        return await P.collect(request.app.state.engine)
    except mailbox.MailError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.get("/rules")
async def rules(request: Request) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        rows = [dict(r) for r in (await conn.execute(text("SELECT id, match, category, created_at FROM inbox_rule ORDER BY match"))).mappings()]
    return {"rules": rows, "known": len(sort.KNOWN)}


@router.delete("/rules/{rid}")
async def delete_rule(request: Request, rid: int) -> dict[str, Any]:
    async with request.app.state.engine.begin() as conn:
        r = await conn.execute(text("DELETE FROM inbox_rule WHERE id = :i"), {"i": rid})
    return {"removed": bool(r.rowcount)}


# --- worker jobs ------------------------------------------------------------------------------------------------------


async def inbox_collect(ctx: dict[str, Any]) -> Any:
    """Every 15 minutes: new emails from the shared mailbox, admitted or set aside."""
    return await tracked(ctx["engine"], "inbox_collect", lambda: P.collect(ctx["engine"]), record_every=QUIET)


async def inbox_read(ctx: dict[str, Any]) -> Any:
    """Every 5 minutes: emails waiting for the model, one at a time, for up to four minutes."""
    return await tracked(ctx["engine"], "inbox_read", lambda: P.read_waiting(ctx["engine"]), record_every=QUIET)


async def inbox_daily(ctx: dict[str, Any]) -> Any:
    """Each morning: emails past their time forgotten, admins told of any set aside, and on Sundays the week ahead."""
    return await tracked(ctx["engine"], "inbox_daily", lambda: P.daily(ctx["engine"]))



async def inbox_look(ctx: dict[str, Any]) -> Any:
    """Every five minutes: hard-to-read pages through the vision model (one run at a time; a page can take minutes)."""
    return await tracked(ctx["engine"], "inbox_look", lambda: P.look_waiting(ctx["engine"]), record_every=QUIET)


async def to_look_at(engine: Any, scanned: bool) -> int:
    """How many emails (or scanned documents) have suggestions waiting."""
    async with engine.connect() as conn:
        return int((await conn.execute(text(
            "SELECT count(DISTINCT m.id) FROM inbox_proposal p JOIN inbox_message m ON m.id = p.message_id WHERE p.state = 'proposed' "
            "AND m.status NOT IN ('quarantined', 'removed') AND m.handed_to IS NULL AND (m.mailbox = 'scan') = :s"), {"s": scanned})).scalar() or 0)  # fmt: skip


async def home_today(engine: Any, who: str | None, start: date, days: int) -> list[dict[str, Any]]:
    """For Home: how many emails have suggestions waiting, and the events of the days shown (accepted ones, and the shared
    calendar's). Things to do are Home and life's, so they are not repeated here."""
    n = await to_look_at(engine, False)
    out: list[dict[str, Any]] = [{"day": None, "what": f"{n} email{'' if n == 1 else 's'} to look at", "link": "/inbox", "page": "inbox"}] if n else []
    for e in await P.coming_up(engine, days, who):
        if e["kind"] == "event":
            out.append({"day": e["when"], "time": e["time"], "what": e["what"], "note": " · ".join(x for x in (e["where"], e["bring"] and f"bring {e['bring']}") if x)})
    url = P.key_value(P.FEED)
    if url and invite.feed_ok(url):
        for e in await _feed(url, days + 1):
            out.append({"day": e["when"][:10], "time": "" if e["all_day"] else e["when"][11:16], "what": e["what"], "note": e["where"]})
    return out
