"""Books, films, TV and music as plain dicts. Pure: no network.

What ties a work to a person or company is always a recorded relationship, never a shared name: a Wikidata statement
(they wrote, directed, produced, performed, composed, published or released it, or it is about them), or the work listed
under the identifier Wikidata gives for them on Open Library, TMDB or MusicBrainz. A credit (an author, a director, a
cast member) is linked on to a person only when it carries that person's Wikidata id."""

from __future__ import annotations

import re
from typing import Any

# Wikidata properties on a work that point at a person or company, as the words for what they did
PERSON_ROLES = {"P50": "wrote", "P57": "directed", "P162": "produced", "P58": "wrote the screenplay for", "P86": "composed the music for",
                "P175": "performed", "P170": "created", "P676": "wrote the lyrics for", "P161": "appeared in", "P725": "voiced a role in",
                "P344": "was director of photography for", "P1040": "edited", "P287": "designed", "P943": "programmed"}  # fmt: skip
ORG_ROLES = {"P272": "produced", "P123": "published", "P264": "released (record label)", "P750": "distributed", "P449": "first broadcast",
             "P178": "developed",
             "P175": "performed", "P170": "created"}  # fmt: skip
ABOUT = {"P921": "is about them"}
# a person's or company's identifiers on the media services, as Wikidata records them
OL_AUTHOR, TMDB_PERSON, MB_ARTIST, IMDB = "P648", "P4985", "P434", "P345"
TMDB_MOVIE, TMDB_TV = "P4947", "P4983"
MEDIA_IDS = {OL_AUTHOR: "Open Library id", TMDB_PERSON: "TMDB person id", MB_ARTIST: "MusicBrainz artist id", IMDB: "IMDb id",
             TMDB_MOVIE: "TMDB film id", TMDB_TV: "TMDB TV id"}  # fmt: skip

ISBN = re.compile(r"^(?:isbn[: ]*)?((?:97[89])?[0-9][0-9 -]{7,15}[0-9Xx])$", re.IGNORECASE)


def isbn_of(text: str) -> str | None:
    """A valid ISBN-10 or ISBN-13 in some words (spaces and dashes allowed), digits only; None otherwise."""
    m = ISBN.match(text.strip())
    if not m:
        return None
    s = re.sub(r"[ -]", "", m[1]).upper()
    if len(s) == 10 and re.fullmatch(r"\d{9}[\dX]", s):
        total = sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(s))
        return s if total % 11 == 0 else None
    if len(s) == 13 and s.isdigit() and s.startswith(("978", "979")):
        total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(s))
        return s if total % 10 == 0 else None
    return None


def year(s: Any) -> str:
    m = re.search(r"\b(1[5-9]\d\d|20\d\d)\b", str(s or ""))
    return m[1] if m else ""


# --- Wikidata: works that name a person or company in one of their statements ---------------------------------


def linked_works(ents: dict[str, Any], qid: str, roles: dict[str, str]) -> list[dict[str, Any]]:
    """[{qid, label, description, did, year}] from wbgetentities answers: the works whose statements name `qid` in one of
    `roles` (or as their main subject), with what the person or company did. Only what the statement says counts."""
    out = []
    for wq, e in (ents or {}).items():
        claims = e.get("claims") or {}

        def names(p: str, claims: dict[str, Any] = claims) -> bool:
            for c in claims.get(p, []):
                v = ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value")
                if isinstance(v, dict) and v.get("id") == qid:
                    return True
            return False

        did = [w for p, w in {**roles, **ABOUT}.items() if names(p)]
        if not did:
            continue  # the search matched something else: only a statement naming them counts
        label = ((e.get("labels") or {}).get("en") or {}).get("value") or wq
        desc = ((e.get("descriptions") or {}).get("en") or {}).get("value") or ""
        when = ""
        for c in claims.get("P577", []):
            when = year(((c.get("mainsnak") or {}).get("datavalue") or {}).get("value", {}).get("time"))
            if when:
                break
        out.append({"qid": wq, "label": label, "description": desc[:90], "did": did, "year": when})
    out.sort(key=lambda w: (w["year"] or "0000"), reverse=True)
    return out


# --- Open Library ---------------------------------------------------------------------------------------------------


def ol_id(key: Any) -> str:
    return str(key or "").rsplit("/", 1)[-1]


def ol_works(d: dict[str, Any]) -> list[dict[str, str]]:
    out = []
    for e in d.get("entries") or []:
        if isinstance(e, dict) and e.get("title") and re.fullmatch(r"OL\d+W", ol_id(e.get("key"))):
            out.append({"olid": ol_id(e["key"]), "title": str(e["title"])[:120], "year": year(e.get("first_publish_date"))})
    return out


def ol_text(v: Any) -> str:
    if isinstance(v, dict):
        v = v.get("value")
    return " ".join(str(v or "").split())[:400]


def ol_author_wikidata(a: dict[str, Any]) -> str | None:
    q = str(((a.get("remote_ids") or {}).get("wikidata")) or "")
    return q if re.fullmatch(r"Q\d+", q) else None


# --- TMDB -------------------------------------------------------------------------------------------------------------


def tmdb_credits(d: dict[str, Any], limit: int = 14) -> list[dict[str, Any]]:
    """A person's films and TV, best known first: [{kind, id, title, year, did}]."""
    seen: dict[tuple[str, int], dict[str, Any]] = {}
    for c in (d.get("cast") or []) + (d.get("crew") or []):
        kind = c.get("media_type")
        if kind not in ("movie", "tv") or not c.get("id"):
            continue
        did = ("appeared in" + (f" as {c['character']}" if c.get("character") else "")) if "character" in c else str(c.get("job") or "worked on").lower()
        k = (kind, int(c["id"]))
        if k in seen:
            seen[k]["did"] = seen[k]["did"] if did in seen[k]["did"] else seen[k]["did"] + "; " + did
            continue
        seen[k] = {"kind": kind, "id": int(c["id"]), "title": str(c.get("title") or c.get("name") or "")[:120],
                   "year": year(c.get("release_date") or c.get("first_air_date")), "did": did[:80], "pop": float(c.get("popularity") or 0)}  # fmt: skip
    return sorted(seen.values(), key=lambda x: -x["pop"])[:limit]


def tmdb_title(d: dict[str, Any], kind: str) -> dict[str, Any]:
    cr = d.get("credits") or {}
    crew = [c for c in cr.get("crew") or [] if c.get("job") in ("Director", "Screenplay", "Writer", "Producer", "Original Music Composer", "Novel")]
    makers = [c for c in (d.get("created_by") or [])] + crew
    return {"title": d.get("title") or d.get("name") or "", "year": year(d.get("release_date") or d.get("first_air_date")),
            "overview": " ".join(str(d.get("overview") or "").split())[:400], "genres": [g.get("name") for g in d.get("genres") or []][:5],
            "companies": [c.get("name") for c in d.get("production_companies") or []][:5],
            "makers": [{"id": c.get("id"), "name": c.get("name"), "job": c.get("job") or "Creator"} for c in makers][:6],
            "cast": [{"id": c.get("id"), "name": c.get("name"), "character": c.get("character")} for c in (cr.get("cast") or [])[:6]],
            "imdb": (d.get("external_ids") or {}).get("imdb_id"), "wikidata": (d.get("external_ids") or {}).get("wikidata_id"),
            "kind": kind}  # fmt: skip


# --- MusicBrainz -----------------------------------------------------------------------------------------------------


def mb_releases(d: dict[str, Any], limit: int = 15) -> list[dict[str, str]]:
    out = []
    for r in d.get("release-groups") or []:
        if r.get("id") and r.get("title"):
            out.append({"id": str(r["id"]), "title": str(r["title"])[:120], "year": year(r.get("first-release-date")),
                        "type": str(r.get("primary-type") or "release").lower()})  # fmt: skip
    out.sort(key=lambda r: r["year"] or "0000", reverse=True)
    return out[:limit]
