"""Books, films, TV, music and games in Tell me about.

A person's or company's works: only those a record ties to them (a Wikidata statement naming them as author, director,
developer, publisher, performer…, or as what the work is about; or the work listed under the identifier Wikidata gives for
them on Open Library, TMDB or MusicBrainz). Never a work found by searching their name. A work's makers are followed on
only when the credit carries their Wikidata id. Every source fails soft, as in plan.py."""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from typing import Any

from app.confidence import rate
from app.modules.subject import graph as G
from app.modules.subject.sources.media import normalise as M

log = logging.getLogger(__name__)
STATED = rate([(3, "a statement on Wikidata naming them"), (1, "tied by identity, not by name")])
BY_ID = rate([(3, "listed under their own id on the service, as Wikidata records it")])
SERVICE = rate([(3, "the service's own record")])
CREDIT_LINK = rate([(3, "the credit carries their Wikidata id")])
MAX_WORKS = 24


@dataclass
class Media:
    ol: Any = None
    tmdb: Any = None
    mb: Any = None


@asynccontextmanager
async def open_media(redis: Any, settings: Any = None) -> AsyncIterator[Media]:
    from app.config import get_settings
    from app.modules.subject.sources.media.client import MusicBrainz, OpenLibrary, Tmdb
    from app.ratelimit import SlidingWindowLimiter

    s = settings or get_settings()

    def lim(name: str, n: int, window: float) -> Any:
        return SlidingWindowLimiter(redis, name, n, window) if redis is not None else None

    async with AsyncExitStack() as stack:
        m = Media(ol=await stack.enter_async_context(OpenLibrary(redis=redis, limiter=lim("openlibrary", 60, 60.0))),
                  mb=await stack.enter_async_context(MusicBrainz(redis=redis, limiter=lim("musicbrainz", 1, 1.1))))  # fmt: skip
        key = getattr(s, "tmdb_api_key", "") or ""
        if key:
            m.tmdb = await stack.enter_async_context(Tmdb(key, redis=redis, limiter=lim("tmdb", 30, 10.0)))
        yield m


def _claim(ent: dict[str, Any], pid: str) -> str | None:
    v = next((c.get("value") for c in ent["claims"].get(pid, []) if c.get("value")), None)
    return str(v) if v else None


async def works_of(wd: Any, media: Media | None, ent: dict[str, Any], kind: str) -> tuple[list[dict[str, Any]], list[str]]:
    """(findings, problems): the works a record ties to a person or organisation."""
    found: list[dict[str, Any]] = []
    problems: list[str] = []
    qid = ent["id"]
    roles = M.PERSON_ROLES if kind == "person" else M.ORG_ROLES
    head = "Works" if kind == "person" else "Works it made, published or released"
    try:
        works = M.linked_works(await wd.statements_naming(qid, list(roles) + list(M.ABOUT)), qid, roles)
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        log.info("subject: works not read: %s", exc)
        works = []
    mine = [w for w in works if w["did"] != ["is about them"]]
    about = [w for w in works if "is about them" in w["did"]]
    if mine:
        found.append(G.finding("wikidata", head, f"{len(mine)} found on Wikidata, each naming them.", conf=STATED))
        for w in mine[:MAX_WORKS]:
            did = ", ".join(d for d in w["did"] if d != "is about them")
            found.append(G.finding("wikidata", w["label"] + (f" ({w['year']})" if w["year"] else ""), f"{did.capitalize()}. {w['description']}".strip(),
                                   conf=STATED, under=head, subject="wd:" + w["qid"]))  # fmt: skip
    if about:
        found.append(G.finding("wikidata", "Works about them", f"{len(about)} with them as the main subject.", conf=STATED))
        for w in about[:12]:
            found.append(G.finding("wikidata", w["label"] + (f" ({w['year']})" if w["year"] else ""), w["description"], conf=STATED,
                                   under="Works about them", subject="wd:" + w["qid"]))  # fmt: skip
    if media is None:
        return found, problems
    if imdb := _claim(ent, M.IMDB):
        found.append(G.finding("imdb", "IMDb page", "Linked by the IMDb id Wikidata records (IMDb itself is not read).", conf=STATED,
                               url=f"https://www.imdb.com/{'name' if imdb.startswith('nm') else 'title' if imdb.startswith('tt') else 'company'}/{imdb}/"))  # fmt: skip
    if (olid := _claim(ent, M.OL_AUTHOR)) and re.fullmatch(r"OL\d+A", olid) and media.ol is not None:
        try:
            books = M.ol_works(await media.ol.author_works(olid))
            if books:
                h = "Books (Open Library)"
                found.append(G.finding("openlibrary", h, f"Listed under their Open Library author id {olid}.", conf=BY_ID,
                                       url=f"https://openlibrary.org/authors/{olid}"))  # fmt: skip
                for b in books[:MAX_WORKS]:
                    found.append(G.finding("openlibrary", b["title"] + (f" ({b['year']})" if b["year"] else ""), "", conf=BY_ID, under=h,
                                           subject="ol:" + b["olid"], url=f"https://openlibrary.org/works/{b['olid']}"))  # fmt: skip
        except Exception as exc:  # noqa: BLE001
            problems.append(f"Open Library could not be read ({exc}).")
    if (pid := _claim(ent, M.TMDB_PERSON)) and pid.isdigit():
        if media.tmdb is None:
            problems.append("Films and TV need a TMDB key (Settings).")
        else:
            try:
                cr = M.tmdb_credits(await media.tmdb.person_credits(pid))
                if cr:
                    h = "Films and TV (TMDB)"
                    found.append(G.finding("tmdb", h, "Listed under their TMDB person id, best known first.", conf=BY_ID,
                                           url=f"https://www.themoviedb.org/person/{pid}"))  # fmt: skip
                    for c in cr:
                        found.append(G.finding("tmdb", c["title"] + (f" ({c['year']})" if c["year"] else ""), c["did"].capitalize() + ".",
                                               conf=BY_ID, under=h, subject=f"tmdb:{c['kind']}:{c['id']}"))  # fmt: skip
            except Exception as exc:  # noqa: BLE001
                problems.append(f"TMDB could not be read ({exc}).")
    if (mbid := _claim(ent, M.MB_ARTIST)) and re.fullmatch(r"[0-9a-f-]{36}", mbid) and media.mb is not None:
        try:
            rel = M.mb_releases(await media.mb.release_groups(mbid))
            if rel:
                h = "Albums and EPs (MusicBrainz)"
                found.append(G.finding("musicbrainz", h, "Listed under their MusicBrainz artist id.", conf=BY_ID,
                                       url=f"https://musicbrainz.org/artist/{mbid}"))  # fmt: skip
                for r in rel:
                    found.append(G.finding("musicbrainz", r["title"] + (f" ({r['year']})" if r["year"] else ""), r["type"].capitalize() + ".",
                                           conf=BY_ID, under=h, url=f"https://musicbrainz.org/release-group/{r['id']}"))  # fmt: skip
        except Exception as exc:  # noqa: BLE001
            problems.append(f"MusicBrainz could not be read ({exc}).")
    return found, problems


async def work_extras(media: Media | None, ent: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """A Wikidata work's own pages elsewhere: IMDb, and its TMDB entry's summary when it has one."""
    found: list[dict[str, Any]] = []
    problems: list[str] = []
    if imdb := _claim(ent, M.IMDB):
        found.append(G.finding("imdb", "IMDb page", "Linked by the IMDb id Wikidata records.", conf=STATED, url=f"https://www.imdb.com/title/{imdb}/"))
    for pid, kind in ((M.TMDB_MOVIE, "movie"), (M.TMDB_TV, "tv")):
        if (tid := _claim(ent, pid)) and tid.isdigit():
            found.append(G.finding("tmdb", "On TMDB", "Its cast and crew, from TMDB.", conf=STATED, subject=f"tmdb:{kind}:{tid}",
                                   url=f"https://www.themoviedb.org/{kind}/{tid}"))  # fmt: skip
    return found, problems


async def about_book(media: Media, typ: str, val: str) -> tuple[str, dict[str, Any], list[dict[str, Any]], list[str]]:
    """A book by its ISBN (an edition) or its Open Library work id: title, authors (followed on when Open Library gives
    their Wikidata id), first published, publishers, subjects."""
    found: list[dict[str, Any]] = []
    problems: list[str] = []
    edition: dict[str, Any] = {}
    if typ == "isbn":
        edition = await media.ol.isbn(val)
        if not edition:
            return val, {}, [], [f"Open Library has no book with ISBN {val}."]
        wk = M.ol_id(((edition.get("works") or [{}])[0]).get("key"))
    else:
        wk = val
    work = await media.ol.work(wk) if re.fullmatch(r"OL\d+W", wk or "") else {}
    title = str(work.get("title") or edition.get("title") or val)
    props: dict[str, Any] = {"url": f"https://openlibrary.org/works/{wk}" if work else None}
    if edition:
        bits = [", ".join(edition.get("publishers") or [])[:120], str(edition.get("publish_date") or ""),
                f"{edition['number_of_pages']} pages" if edition.get("number_of_pages") else ""]  # fmt: skip
        found.append(G.finding("openlibrary", f"This edition (ISBN {val})", "; ".join(b for b in bits if b), conf=SERVICE,
                               url=f"https://openlibrary.org{edition.get('key', '')}"))  # fmt: skip
    if work.get("first_publish_date"):
        found.append(G.finding("openlibrary", "First published " + str(work["first_publish_date"]), "", conf=SERVICE))
    if d := M.ol_text(work.get("description")):
        found.append(G.finding("openlibrary", "About the book", d, conf=SERVICE))
    keys = [M.ol_id(a.get("author", {}).get("key") if isinstance(a.get("author"), dict) else a.get("key")) for a in (work.get("authors") or edition.get("authors") or [])]
    for ak in [k for k in keys if re.fullmatch(r"OL\d+A", k)][:4]:
        try:
            a = await media.ol.author(ak)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"An author could not be read ({exc}).")
            continue
        q = M.ol_author_wikidata(a)
        found.append(G.finding("openlibrary", "Author: " + str(a.get("name") or ak), "" if q else "Open Library gives no Wikidata id, so not followed further.",
                               conf=CREDIT_LINK if q else SERVICE, subject=("wd:" + q) if q else None, url=f"https://openlibrary.org/authors/{ak}"))  # fmt: skip
    subs = [str(s) for s in work.get("subjects") or []][:8]
    if subs:
        found.append(G.finding("openlibrary", "Subjects: " + ", ".join(subs)[:85], "", conf=SERVICE))
    return title, {k: v for k, v in props.items() if v}, found, problems


async def about_title(media: Media, kind: str, tid: str) -> tuple[str, dict[str, Any], list[dict[str, Any]], list[str]]:
    """A film or TV series from TMDB: year, summary, genres, companies, makers and cast (followed on to a person only when
    TMDB gives their Wikidata id). Credited to TMDB."""
    if media.tmdb is None:
        return f"TMDB {kind} {tid}", {}, [], ["Films and TV need a TMDB key (Settings)."]
    t = M.tmdb_title(await media.tmdb.title(kind, tid), kind)
    if not t["title"]:
        return f"TMDB {kind} {tid}", {}, [], ["TMDB has nothing under that id."]
    found: list[dict[str, Any]] = []
    problems: list[str] = []
    what = "Film" if kind == "movie" else "TV series"
    found.append(G.finding("tmdb", what + (f", {t['year']}" if t["year"] else ""), t["overview"], conf=SERVICE, url=f"https://www.themoviedb.org/{kind}/{tid}"))
    if t["genres"]:
        found.append(G.finding("tmdb", "Genre: " + ", ".join(g for g in t["genres"] if g), "", conf=SERVICE))
    if t["companies"]:
        found.append(G.finding("tmdb", "Made by: " + ", ".join(c for c in t["companies"] if c)[:80], "Production companies, as TMDB lists them.", conf=SERVICE))
    if t["wikidata"] and re.fullmatch(r"Q\d+", str(t["wikidata"])):
        found.append(G.finding("tmdb", "On Wikidata", "Its writers, makers and what it is based on.", conf=CREDIT_LINK, subject="wd:" + t["wikidata"]))
    if t["imdb"]:
        found.append(G.finding("imdb", "IMDb page", "Linked by the IMDb id TMDB records.", conf=SERVICE, url=f"https://www.imdb.com/title/{t['imdb']}/"))
    people = [(p, p["job"]) for p in t["makers"]] + [(p, "plays " + p["character"] if p.get("character") else "cast") for p in t["cast"]]
    for p, role in people[:10]:
        q = None
        try:
            if p.get("id"):
                q = (await media.tmdb.person_ids(str(p["id"]))).get("wikidata_id")
        except Exception as exc:  # noqa: BLE001
            log.info("subject: a credit's ids not read: %s", exc)
        q = q if q and re.fullmatch(r"Q\d+", str(q)) else None
        found.append(G.finding("tmdb", f"{p['name']}: {role}"[:90], "" if q else "No Wikidata id on TMDB, so not followed further.",
                               conf=CREDIT_LINK if q else SERVICE, subject=("wd:" + q) if q else None))  # fmt: skip
    return t["title"], {"url": f"https://www.themoviedb.org/{kind}/{tid}"}, found, problems
