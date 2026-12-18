"""Tell me about: pick what you mean, then see what is known about it as a small graph."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.auth import require_token
from app.modules.subject import plan as PL
from app.modules.subject import resolve as R
from app.modules.subject.plan_company import open_markets
from app.modules.subject.plan_media import open_media
from app.modules.subject.sources.site.client import Site
from app.modules.subject.sources.wikidata.client import Wikidata, WikidataError
from app.ratelimit import SlidingWindowLimiter

log = logging.getLogger(__name__)
router = APIRouter(prefix="/v1/subject", tags=["subject"], dependencies=[Depends(require_token)])


@asynccontextmanager
async def open_wikidata(redis: Any) -> AsyncIterator[Wikidata]:
    async with Wikidata(
        limiter=SlidingWindowLimiter(redis, "wikidata", 30, 60.0) if redis is not None else None
    ) as wd:
        yield wd


@asynccontextmanager
async def open_parliament(redis: Any) -> AsyncIterator[Any]:
    from app.modules.subject.sources.parliament.client import Parliament

    async with Parliament(limiter=SlidingWindowLimiter(redis, "parliament", 30, 60.0) if redis is not None else None) as p:
        yield p


@asynccontextmanager
async def open_web(redis: Any) -> AsyncIterator[Any]:
    from app.modules.subject.sources.web.client import Web

    async with Web(redis=redis, limiter=SlidingWindowLimiter(redis, "subject_web", 30, 60.0) if redis is not None else None) as w:
        yield w


@asynccontextmanager
async def open_site(redis: Any) -> AsyncIterator[Site]:
    async with Site(redis=redis, limiter=SlidingWindowLimiter(redis, "subject_site", 20, 60.0) if redis is not None else None) as site:
        yield site


async def candidates(request: Request, q: str) -> list[dict[str, str]]:
    """Typed candidates for some words: places, companies, charities and Wikidata items, each asked on its own so one failing loses only itself."""
    from app.geo import search_places
    from app.modules.enrich.enrich import open_clients

    redis = request.app.state.redis

    async def places() -> list[dict[str, str]]:
        return R.from_places(await search_places(q, limit=4))

    async def registers() -> list[dict[str, str]]:
        out: list[dict[str, str]] = []
        async with open_clients(redis) as c:
            if c.ch:
                out += R.from_companies((await c.ch.search(q, 4))[:4])
            if c.cc:
                out += R.from_charities((await c.cc.search(q))[:3])
        return out

    async def items() -> list[dict[str, str]]:
        async with open_wikidata(redis) as wd:
            rows = await wd.search(q, 5)
            if R.plain(q) != q:  # "Antonia Bance MP": Wikidata knows her as Antonia Bance ("Lord Sugar" is kept too)
                seen = {r["id"] for r in rows}
                rows = [r for r in await wd.search(R.plain(q), 5) if r["id"] not in seen] + rows
            return R.from_wikidata(rows)

    if R.from_domain(q):  # a web address is that website, and nothing else is looked up for it
        return R.from_domain(q)
    if R.from_isbn(q):  # so is an ISBN that book
        return R.from_isbn(q)
    if R.from_lei(q):  # and an LEI that legal entity
        return R.from_lei(q)

    async def works() -> list[dict[str, str]]:  # books, films and TV with these words in the title, to choose from
        from app.modules.subject.plan_media import open_media

        async with open_media(redis) as m:
            got = await asyncio.gather(m.ol.search(q, 3), m.tmdb.search(q) if m.tmdb else asyncio.sleep(0, {}), return_exceptions=True)
        return [c for r, fn in zip(got, (R.from_openlibrary, R.from_tmdb), strict=True) if not isinstance(r, BaseException) for c in fn(r)]

    got = await asyncio.gather(places(), registers(), items(), works(), return_exceptions=True)
    out: list[dict[str, str]] = []
    for r in got:
        if isinstance(r, BaseException):
            log.info("subject: a candidate source failed: %s", r)
        else:
            out += r
    titles = [c for c in out if c["source"] in ("Open Library", "TMDB")]
    if len(titles) == len(out) and R.loosen(q) != q:  # "The IVY restaurant" found no place, company or item (a book title
        # with those words does not count): try "The IVY", which the registers and Wikidata know, keeping the titles
        again = await candidates(request, R.loosen(q))
        return again + [c for c in titles if c["id"] not in {a["id"] for a in again}]
    return out


@router.get("/resolve")
async def get_resolve(
    request: Request, q: str = Query(..., min_length=2, max_length=120)
) -> dict[str, Any]:
    c = await candidates(request, q.strip())
    return {
        "q": q,
        "candidates": c,
        "text": f"{len(c)} possible match(es) for {q!r}: choose the one you mean."
        if c
        else f"Nothing matched {q!r}.",
    }


GRAPH_KEEP_S = 900  # a subject's answer is kept this long: its report, or opening it again, does not ask every source again


def _graph_key(sid: str) -> str:
    import hashlib

    return "wa:subject:graph:" + hashlib.sha256(sid.encode()).hexdigest()[:32]


@router.get("/graph")
async def get_graph(
    request: Request, id: str = Query(..., min_length=4, max_length=160), fresh: bool = Query(False)
) -> dict[str, Any]:
    """Everything found about one subject (kept for 15 minutes; fresh=true asks every source again)."""
    return await graph_of(request, id, fresh=fresh)


async def graph_of(request: Request, id: str, fresh: bool = False) -> dict[str, Any]:
    """Everything found about one subject. Kept for 15 minutes (fresh=true asks again): one answer can take a few hundred
    requests to Wikidata and the rest, and World Assistant keeps to their limits."""
    import json

    from app.ratelimit import RateLimitExceeded

    if R.parse(id) is None:
        raise HTTPException(422, "Not a subject id: use one from /v1/subject/resolve.")
    redis = getattr(request.app.state, "redis", None)
    if redis is not None and not fresh:
        try:
            kept = await redis.get(_graph_key(id))
        except Exception:  # noqa: BLE001 - a cache that cannot be read is no cache
            kept = None
        if kept:
            return json.loads(kept)
    try:
        out = await _build_graph(request, id)
    except RateLimitExceeded as exc:
        raise HTTPException(503, "The sources are busy: World Assistant keeps to how often it may ask them. Try again in a minute.") from exc
    if redis is not None:
        with contextlib.suppress(Exception):  # not kept is fine
            await redis.set(_graph_key(id), json.dumps(out, default=str), ex=GRAPH_KEEP_S)
    return out


async def _build_graph(request: Request, id: str) -> dict[str, Any]:
    from app.modules.enrich.enrich import open_clients

    try:
        async with (
            open_clients(request.app.state.redis) as clients,
            open_wikidata(request.app.state.redis) as wd,
            open_site(request.app.state.redis) as site,
            open_parliament(request.app.state.redis) as parl,
            open_web(request.app.state.redis) as web,
            open_media(request.app.state.redis) as media,
            open_markets(request.app.state.redis) as markets,
        ):
            return await PL.build(request, id, clients=clients, wd=wd, site=site, parl=parl, web=web, media=media, markets=markets)
    except WikidataError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.get("/report")
async def get_report(request: Request, id: str = Query(..., min_length=4, max_length=160)) -> dict[str, Any]:
    """A summary report of one subject: what was found, grouped by source, with confidence and links, and as Markdown."""
    from app.modules.subject import report

    return report.build(await graph_of(request, id))


class EmailIn(BaseModel):
    message: str = Field(..., min_length=10, max_length=1_000_000)


@router.post("/email-check")
async def post_email_check(body: EmailIn) -> dict[str, Any]:
    """Did a pasted email really come from who it says? Its DKIM signatures checked here, and the reader's mail provider's own
    results (DKIM, SPF, DMARC). The message is read, not kept."""
    from app.modules.subject.email_check import check

    try:
        d = await check(body.message)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {**d, "text": d["words"] + "."}
