"""Wikidata and Wikipedia answers, reduced to what the "Tell me about" tab shows.

Only an allowlist of properties is ever read. For a person those are public-life facts (occupation, offices held, party,
employer, notable work, awards, website). Birth and death dates, family, home, religion, health, sexuality, ethnicity and
citizenship are not in the list and so can never appear, whatever Wikidata holds. A person is only shown at all when they have
an English Wikipedia article: someone with no article is not treated as a public figure.
"""

from __future__ import annotations

import re
from typing import Any

HUMAN = "Q5"
PERSON_PROPS = {"P106": "occupation", "P39": "position held", "P102": "political party", "P108": "employer", "P800": "notable work",
                "P166": "award", "P856": "website"}  # fmt: skip
ORG_PROPS = {"P571": "founded", "P159": "headquarters", "P112": "founded by", "P749": "parent organisation", "P127": "owned by", "P169": "chief executive",
             "P488": "chair", "P1037": "director or manager", "P3320": "board member", "P452": "industry", "P856": "website", "P17": "country"}  # fmt: skip
PLACE_PROPS = {"P131": "in", "P17": "country", "P6": "head of government", "P35": "head of state", "P1082": "population", "P856": "website"}
# an office or position ("Prime Minister of the United Kingdom"): who holds it now matters most (6 Dec: not even the name)
TOPIC_PROPS = {"P1308": "held by", "P1001": "applies to", "P2389": "run by", "P571": "established", "P856": "website"}
# a book, film, TV series, album, song or computer game: who made it (each followable: Wikidata links them by identity)
WORK_PROPS = {"P50": "author", "P57": "director", "P58": "screenwriter", "P162": "producer", "P86": "composer", "P175": "performer",
              "P170": "creator", "P178": "developer", "P287": "designer", "P123": "publisher", "P272": "production company",
              "P264": "record label", "P161": "cast member", "P577": "released", "P136": "genre", "P400": "platform", "P179": "part of the series",
              "P921": "about", "P144": "based on", "P495": "country of origin", "P856": "website"}  # fmt: skip
WORK_WORDS = re.compile(r"\b(film|movie|novel|book|television series|tv series|sitcom|album|single|song|video game|computer game|game|"
                        r"play|opera|musical|documentary|short story|comic|manga|anime|podcast|episode|soundtrack)\b", re.IGNORECASE)  # fmt: skip
WORK_CLAIMS = ("P50", "P57", "P178", "P175", "P86", "P161", "P272", "P264", "P287")
HOLDER = "P1308"
# Who does a job: the holder of an office, a company's chief executive, chair, director and board, a place's head of
# government and head of state, a person's positions. Wikidata keeps every one there has been, usually oldest first, so
# these are shown current first (no end date; Wikidata's preferred statement wins), then the one before. Value: how many
# current ones to show (a board has several, a chief executive one).
ROLES = {"P1308": 1, "P169": 1, "P488": 1, "P1037": 2, "P3320": 8, "P6": 1, "P35": 1, "P39": 6}
MANY = {"P161": 8, "P400": 8, "P136": 4, "P175": 4}  # a work's cast, platforms, genres and performers: the first few
CH_NUMBER = "P2622"  # Companies House company number
PARLIAMENT_ID = "P10428"  # parliament.uk member ID: a Member of either House, read from Parliament itself
DISTRICT = "P768"  # a position's electoral district (an MP's constituency), a qualifier
# a company's shares: where they trade (the ticker is a qualifier), their ISIN, and the company's LEI (read by plan_company,
# not shown as plain facts)
EXCHANGE, TICKER, ISIN, LEI = "P414", "P249", "P946", "P1278"
LISTING_PROPS = {EXCHANGE: "stock exchange", ISIN: "ISIN", LEI: "LEI"}
ORG_WORDS = re.compile(
    r"company|corporation|charity|organi[sz]ation|club|party|university|college|newspaper|broadcaster|bank|retailer|trust|council|society|band|brand|chain|restaurant|pub\b|school|hospital|firm|institution|agency",
    re.IGNORECASE,
)
_YEAR = re.compile(r"^[+-]?(\d{4})")


def parse_search(d: Any) -> list[dict[str, Any]]:
    """[{id, label, description}] from wbsearchentities."""
    return [{"id": r["id"], "label": str(r.get("label") or r["id"]), "description": str(r.get("description") or "")}
            for r in (d or {}).get("search") or [] if str(r.get("id") or "").startswith("Q")]  # fmt: skip


def _value(snak: dict[str, Any]) -> Any:
    v = (snak.get("datavalue") or {}).get("value")
    if isinstance(v, dict):
        if "id" in v:
            return v["id"]
        if "time" in v:
            m = _YEAR.match(str(v["time"]))
            return m.group(1) if m else None
        if "amount" in v:
            return str(v["amount"]).lstrip("+")
        if "latitude" in v:
            return None
        return None
    return v if isinstance(v, str) else None


def parse_entity(d: Any, qid: str) -> dict[str, Any]:
    """{id, label, description, instance_of, article, coords, claims}: claims are only the allowlisted properties' values."""
    e = ((d or {}).get("entities") or {}).get(qid) or {}
    claims = e.get("claims") or {}
    inst = [x for x in (_value(c.get("mainsnak") or {}) for c in claims.get("P31", [])) if x]
    coords = None
    for c in claims.get("P625", []):
        v = ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value") or {}
        if "latitude" in v and "longitude" in v:
            coords = (float(v["latitude"]), float(v["longitude"]))
            break
    from app.modules.subject.sources.media.normalise import MEDIA_IDS

    allowed = {**PERSON_PROPS, **ORG_PROPS, **PLACE_PROPS, **TOPIC_PROPS, **WORK_PROPS, CH_NUMBER: "Companies House number",
               PARLIAMENT_ID: "parliament.uk member ID", **MEDIA_IDS, **LISTING_PROPS}  # fmt: skip
    out: dict[str, list[Any]] = {}
    for pid in allowed:
        vals = []
        for c in claims.get(pid, []):
            v = _value(c.get("mainsnak") or {})
            if v is None:
                continue
            q = c.get("qualifiers") or {}
            start = next((_value(x) for x in q.get("P580", [])), None)
            end = next((_value(x) for x in q.get("P582", [])), None)
            district = next((_value(x) for x in q.get(DISTRICT, [])), None)
            ticker = next((_value(x) for x in q.get(TICKER, [])), None)
            vals.append({"value": v, "start": start, "end": end, "rank": str(c.get("rank") or "normal"),
                         **({"district": district} if district else {}), **({"ticker": ticker} if ticker else {})})  # fmt: skip
        if vals:
            out[pid] = vals
    en = ((e.get("sitelinks") or {}).get("enwiki") or {}).get("title")
    return {"id": qid, "label": str(((e.get("labels") or {}).get("en") or {}).get("value") or qid),
            "description": str(((e.get("descriptions") or {}).get("en") or {}).get("value") or ""), "instance_of": inst, "article": en, "coords": coords, "claims": out}  # fmt: skip


_LOC_KEYS = ("num_locations", "number_of_locations", "locations", "num_stores", "stores", "num_outlets", "outlets", "num_restaurants", "restaurants", "num_branches", "branches")
_LOC_NUM = re.compile(r"(\d[\d,]*)\s*(\+)?\s*(?:\(\s*(?:as of\s*)?(?:\w+\s+)?(\d{4})\s*\))?", re.IGNORECASE)
_WIKI_NOISE = re.compile(r"<ref[^>]*/>|<ref[^>]*>.*?</ref>|<!--.*?-->|\{\{\s*(?:increase|decrease|steady|nowrap|small)[^}]*\}\}|\[\[|\]\]|'{2,3}", re.IGNORECASE | re.DOTALL)


def parse_locations(wikitext: str) -> dict[str, Any] | None:
    """The number of locations in an article's infobox ("num_locations = 46 (2023)"): {count, plus, year, key} or None.
    Only a value that starts with a number counts; what an editor wrote in words is not read."""
    for line in _WIKI_NOISE.sub("", str(wikitext or "")).splitlines():  # comments and references can span lines: removed before the lines are read
        m = re.match(r"\s*\|\s*([A-Za-z_ ]+?)\s*=\s*(.*)$", line)
        if not m or m.group(1).strip().lower().replace(" ", "_") not in _LOC_KEYS:
            continue
        n = _LOC_NUM.match(m.group(2).strip())
        if n and n.group(1).replace(",", "").isdigit():
            return {"count": int(n.group(1).replace(",", "")), "plus": bool(n.group(2)), "year": n.group(3), "key": m.group(1).strip()}
    return None


def kind_of(ent: dict[str, Any]) -> str:
    """'person' (a human with an English Wikipedia article), 'private' (a human without one: not shown), 'place', 'organisation' or 'topic'."""
    if HUMAN in ent["instance_of"]:
        return "person" if ent.get("article") else "private"
    if any(p in ent["claims"] for p in WORK_CLAIMS) or (WORK_WORDS.search(ent["description"]) and not ent.get("coords")):
        return "work"
    if ent.get("coords") and not ORG_WORDS.search(ent["description"]):
        return "place"
    if any(
        p in ent["claims"] for p in ("P159", "P112", "P749", "P169", "P488", "P452", "P1037", "P3320", CH_NUMBER)
    ) or ORG_WORDS.search(ent["description"]):
        return "organisation"
    return "place" if ent.get("coords") else "topic"


def props_for(kind: str) -> dict[str, str]:
    return {"person": PERSON_PROPS, "organisation": ORG_PROPS, "topic": TOPIC_PROPS, "work": WORK_PROPS}.get(kind, PLACE_PROPS)


def ch_number(ent: dict[str, Any]) -> str | None:
    """The organisation's Companies House number, as Wikidata records it, in the register's own eight characters."""
    for c in ent["claims"].get(CH_NUMBER, []):
        v = str(c.get("value") or "").strip().upper().replace(" ", "")
        if re.fullmatch(r"[A-Z0-9]{1,8}", v):
            return v.zfill(8) if v.isdigit() else v
    return None


def holders(claims: list[dict[str, Any]], many: int = 1) -> list[dict[str, Any]]:
    """Who does a job, the current first: up to `many` with no end date (Wikidata's preferred statements, then the latest
    to start), then the most recent one who has left. The list on Wikidata runs oldest first, so its first few
    statements are the wrong ones to show."""
    if not claims:
        return []
    now = [c for c in claims if not c.get("end") and c.get("rank") != "deprecated"]
    now.sort(key=lambda c: (c.get("rank") == "preferred", c.get("start") or ""), reverse=True)
    past = sorted((c for c in claims if c.get("end")), key=lambda c: c.get("end") or "", reverse=True)
    return [{**c, "current": True} for c in now[:many]] + [{**c, "current": False} for c in past[:1]]


def _chosen(pid: str, claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return holders(claims, ROLES[pid]) if pid in ROLES else claims[: MANY.get(pid, 6)]


def parse_labels(d: Any) -> dict[str, str]:
    return {
        k: str(((v.get("labels") or {}).get("en") or {}).get("value") or k)
        for k, v in ((d or {}).get("entities") or {}).items()
    }


def parse_summary(d: Any) -> dict[str, str]:
    """The first two sentences of a Wikipedia summary, with its link, so it can be shown with credit and no more."""
    text = str((d or {}).get("extract") or "").strip()
    sents = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text)
    return {
        "text": " ".join(sents[:2])[:420],
        "url": str((((d or {}).get("content_urls") or {}).get("desktop") or {}).get("page") or ""),
    }


def facts(ent: dict[str, Any], kind: str, labels: dict[str, str]) -> list[dict[str, str]]:
    """[{what, value, when}] for the allowlisted properties, with linked items named."""
    out = []
    for pid, name in props_for(kind).items():
        for c in _chosen(pid, ent["claims"].get(pid, [])):
            v = c["value"]
            shown = labels.get(v, v) if re.fullmatch(r"Q\d+", str(v)) else str(v)
            if c.get("district"):  # "Member of the 59th Parliament of the United Kingdom, for Erewash"
                shown += ", for " + labels.get(c["district"], c["district"])
            if pid in ROLES:
                what = (("held by" if c["current"] else "before that") if pid == HOLDER
                        else name if c["current"] else f"{name}, before")  # fmt: skip
                when = (f"since {c['start']}" if c["start"] else "") if c["current"] else "–".join(x for x in (c["start"], c["end"]) if x)
                out.append({"what": what, "value": shown, "when": when, **({"qid": str(v)} if re.fullmatch(r"Q\d+", str(v)) else {})})
                continue
            when = " ".join(
                x
                for x in (
                    (c["start"] or "") + ("–" + (c["end"] or "") if c["start"] or c["end"] else ""),
                )
                if x
            )
            out.append({"what": name, "value": shown, "when": when.strip("–"),
                        **({"qid": str(v)} if re.fullmatch(r"Q\d+", str(v)) else {})})  # fmt: skip
    return out


def qids_in(ent: dict[str, Any], kind: str) -> list[str]:
    ids = {
        x
        for pid in props_for(kind)
        for c in _chosen(pid, ent["claims"].get(pid, []))
        for x in (c["value"], c.get("district"))
        if x and re.fullmatch(r"Q\d+", str(x))
    }
    return sorted(ids)


def parliament_id(ent: dict[str, Any]) -> str | None:
    """A person's parliament.uk member ID, as Wikidata records it."""
    v = next((str(c.get("value") or "") for c in ent["claims"].get(PARLIAMENT_ID, [])), "")
    return v if v.isdigit() else None


def listings(ent: dict[str, Any]) -> list[dict[str, Any]]:
    """Where its shares trade, as Wikidata records it: [{exchange (QID), ticker, current, since, until}], current first.
    A deprecated statement (recorded as wrong) is left out."""
    out = []
    for c in ent["claims"].get(EXCHANGE, []):
        if c.get("rank") == "deprecated" or not re.fullmatch(r"Q\d+", str(c.get("value") or "")):
            continue
        out.append({"exchange": c["value"], "ticker": str(c.get("ticker") or "").strip() or None, "current": not c.get("end"),
                    "since": c.get("start"), "until": c.get("end")})  # fmt: skip
    return sorted(out, key=lambda x: not x["current"])


def lei_of(ent: dict[str, Any]) -> str | None:
    """Its Legal Entity Identifier (20 letters and digits), as Wikidata records it."""
    for c in ent["claims"].get(LEI, []):
        v = str(c.get("value") or "").strip().upper()
        if re.fullmatch(r"[A-Z0-9]{18}\d{2}", v):
            return v
    return None


def isins(ent: dict[str, Any]) -> list[str]:
    return [v for c in ent["claims"].get(ISIN, []) if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{9}\d", v := str(c.get("value") or "").strip().upper())][:4]
