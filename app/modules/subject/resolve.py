"""Turning words into a typed subject: the candidates to choose from.

A subject id says what it is, so the same words never silently become the wrong thing:
  place:LAT,LON:Label   a place (a saved place or a Nominatim result)
  ch:NUMBER             a company (Companies House)
  cc:NUMBER             a charity (Charity Commission)
  wd:Qn                 a Wikidata item (an organisation, a place or a public figure with an English Wikipedia article)
  biz:LAT,LON:Name|PC   a business at a point (a food hygiene entry near a place): who is behind it, from its name and postcode
  web:DOMAIN            a website (its registrable domain): who runs it, its email and hosting, what it shares with others
  isbn:NUMBER           a book edition by its ISBN (Open Library)
  ol:OLnW               a book (an Open Library work)
  tmdb:movie:N          a film, tmdb:tv:N a TV series (TMDB)
  lei:CODE              a legal entity by its Legal Entity Identifier (GLEIF): a parent or subsidiary abroad, say
  officer:ID            a company officer by the Companies House register's own id: the companies they serve. Reached
                        only from a company's list of officers, never by searching a name"""

from __future__ import annotations

import re
from typing import Any

PLACE = re.compile(r"^place:(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?):(.{1,120})$")
CH = re.compile(r"^ch:([0-9A-Z]{8})$")
CC = re.compile(r"^cc:(\d{1,9})$")
WD = re.compile(r"^wd:(Q\d{1,12})$")
ISBN_ID = re.compile(r"^isbn:(\d{9}[\dX]|\d{13})$")
OLW = re.compile(r"^ol:(OL\d{1,12}W)$")
TMDB_ID = re.compile(r"^tmdb:(movie|tv):(\d{1,10})$")
OFFICER = re.compile(r"^officer:([A-Za-z0-9_-]{10,60})$")
LEI_ID = re.compile(r"^lei:([A-Z0-9]{18}\d{2})$")
WEB = re.compile(r"^web:([a-z0-9.-]{3,253})$")
BIZ = re.compile(r"^biz:(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?):([^|]{2,100})\|([A-Z0-9 ]{0,8})$")


# words that say what kind of thing it is, not what it is called: "the ivy restaurant" is "the ivy"
KIND_WORDS = {"restaurant", "restaurants", "pub", "cafe", "café", "bar", "hotel", "shop", "store", "company", "ltd", "limited", "plc", "inc", "group", "chain"}


def loosen(q: str) -> str:
    """The words without a trailing kind-of-thing word ("The IVY restaurant" -> "The IVY"); the same words when there is none."""
    words = q.split()
    while len(words) > 1 and words[-1].lower().strip(".,") in KIND_WORDS:
        words.pop()
    return " ".join(words)


# a title or the letters after a name ("Antonia Bance MP", "Sir Keir Starmer"): not what Wikidata calls the person
TITLES = {"mr", "mrs", "ms", "miss", "mx", "dr", "sir", "dame", "lord", "lady", "baroness", "baron", "rt", "hon", "rt.", "hon.",
          "right", "honourable", "cllr", "councillor", "prof", "professor"}  # fmt: skip
POSTNOMINALS = {"mp", "msp", "ms", "mla", "mep", "mbe", "obe", "cbe", "kc", "qc", "pc", "frs", "kbe", "dbe"}


def plain(q: str) -> str:
    """The words without a title in front or letters after ("The Rt Hon Antonia Bance MP" -> "Antonia Bance")."""
    words = q.replace(",", " ").split()
    lead = 1 if len(words) > 2 and words[0].lower() == "the" and words[1].lower().strip(".") in TITLES else 0
    while len(words) > lead + 1 and words[lead].lower().strip(".") in TITLES:
        words.pop(lead)
    if lead and len(words) > 1:
        words.pop(0)
    while len(words) > 1 and words[-1].lower().strip(".") in POSTNOMINALS:
        words.pop()
    return " ".join(words)


def place_id(lat: float, lon: float, label: str) -> str:
    return f"place:{lat:.5f},{lon:.5f}:{label[:120]}"


def parse(sid: str) -> tuple[str, Any] | None:
    """('place', (lat, lon, label)) | ('ch', number) | ('cc', number) | ('wd', qid), or None for anything else."""
    if m := PLACE.match(sid):
        lat, lon = float(m[1]), float(m[2])
        return ("place", (lat, lon, m[3])) if -90 <= lat <= 90 and -180 <= lon <= 180 else None
    if m := CH.match(sid):
        return "ch", m[1]
    if m := CC.match(sid):
        return "cc", m[1]
    if m := WD.match(sid):
        return "wd", m[1]
    if m := ISBN_ID.match(sid):
        return "isbn", m[1]
    if m := OLW.match(sid):
        return "ol", m[1]
    if m := TMDB_ID.match(sid):
        return "tmdb", (m[1], m[2])
    if m := OFFICER.match(sid):
        return "officer", m[1]
    if m := LEI_ID.match(sid):
        return "lei", m[1]
    if m := WEB.match(sid):
        from app.modules.subject.sources.web.normalise import domain_of

        return ("web", m[1]) if domain_of(m[1]) == m[1] else None
    if m := BIZ.match(sid):
        lat, lon = float(m[1]), float(m[2])
        return ("biz", (lat, lon, m[3].strip(), m[4].strip())) if -90 <= lat <= 90 and -180 <= lon <= 180 else None
    return None


def biz_id(name: str, postcode: str | None, lat: float, lon: float) -> str | None:
    """A business near a place as a subject of its own, or None when its name will not do."""
    name = " ".join(str(name or "").replace("|", " ").split())[:100]
    pc = "".join(c for c in str(postcode or "").upper() if c.isalnum() or c == " ")[:8]
    return f"biz:{lat:.5f},{lon:.5f}:{name}|{pc}" if len(name) >= 2 else None


def candidate(
    sid: str, kind: str, label: str, detail: str = "", source: str = ""
) -> dict[str, str]:
    return {"id": sid, "kind": kind, "label": label, "detail": detail, "source": source}


def from_places(hits: list[Any]) -> list[dict[str, str]]:
    return [
        candidate(
            place_id(h.lat, h.lon, h.label), "place", h.label, h.kind or "place", "OpenStreetMap"
        )
        for h in hits
    ]


def from_companies(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [candidate("ch:" + r["number"], "organisation", r["name"], " · ".join(x for x in (r.get("status"), r.get("postcode")) if x) or "company", "Companies House")
            for r in rows if r.get("number") and CH.match("ch:" + str(r["number"]))]  # fmt: skip


def from_charities(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [
        candidate("cc:" + r["number"], "organisation", r["name"], "charity", "Charity Commission")
        for r in rows
        if r.get("number") and r.get("name")
    ]


def from_domain(q: str) -> list[dict[str, str]]:
    """A web address or bare domain typed in is that website, first in the list."""
    from app.modules.subject.sources.web.normalise import domain_of

    d = domain_of(q)
    return [candidate("web:" + d, "website", d, "website", "the internet")] if d else []


def from_lei(q: str) -> list[dict[str, str]]:
    """A Legal Entity Identifier typed in is that entity."""
    v = q.strip().upper().replace(" ", "")
    return [candidate("lei:" + v, "organisation", f"LEI {v}", "legal entity", "GLEIF")] if LEI_ID.match("lei:" + v) else []


def from_isbn(q: str) -> list[dict[str, str]]:
    from app.modules.subject.sources.media.normalise import isbn_of

    n = isbn_of(q)
    return [candidate("isbn:" + n, "work", f"ISBN {n}", "book", "Open Library")] if n else []


def from_openlibrary(d: dict[str, Any]) -> list[dict[str, str]]:
    out = []
    for r in (d or {}).get("docs") or []:
        k = str(r.get("key") or "").rsplit("/", 1)[-1]
        if OLW.match("ol:" + k) and r.get("title"):
            by = ", ".join((r.get("author_name") or [])[:2])
            out.append(candidate("ol:" + k, "work", str(r["title"])[:120], "book" + (f" by {by}" if by else "") +
                                 (f", {r['first_publish_year']}" if r.get("first_publish_year") else ""), "Open Library"))  # fmt: skip
    return out


def from_tmdb(d: dict[str, Any], limit: int = 3) -> list[dict[str, str]]:
    out = []
    for r in (d or {}).get("results") or []:
        if r.get("media_type") in ("movie", "tv") and r.get("id"):
            yr = str(r.get("release_date") or r.get("first_air_date") or "")[:4]
            out.append(candidate(f"tmdb:{r['media_type']}:{int(r['id'])}", "work", str(r.get("title") or r.get("name") or "")[:120],
                                 ("film" if r["media_type"] == "movie" else "TV series") + (f", {yr}" if yr else ""), "TMDB"))  # fmt: skip
        if len(out) >= limit:
            break
    return out


def from_wikidata(rows: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Wikidata hits as untyped candidates: whether one is a person, and so whether it may be shown, is decided when it is opened."""
    return [
        candidate("wd:" + r["id"], "item", r["label"], r["description"], "Wikidata")
        for r in rows
        if WD.match("wd:" + r["id"])
    ]
