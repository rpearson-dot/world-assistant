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
             "P488": "chair", "P452": "industry", "P856": "website", "P17": "country"}  # fmt: skip
PLACE_PROPS = {"P131": "in", "P17": "country", "P1082": "population", "P856": "website"}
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
    allowed = {**PERSON_PROPS, **ORG_PROPS, **PLACE_PROPS}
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
            vals.append({"value": v, "start": start, "end": end})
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
    if ent.get("coords") and not ORG_WORDS.search(ent["description"]):
        return "place"
    if any(
        p in ent["claims"] for p in ("P159", "P112", "P749", "P169", "P488", "P452")
    ) or ORG_WORDS.search(ent["description"]):
        return "organisation"
    return "place" if ent.get("coords") else "topic"


def props_for(kind: str) -> dict[str, str]:
    return (
        PERSON_PROPS if kind == "person" else ORG_PROPS if kind == "organisation" else PLACE_PROPS
    )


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
        for c in ent["claims"].get(pid, [])[:6]:
            v = c["value"]
            shown = labels.get(v, v) if re.fullmatch(r"Q\d+", str(v)) else str(v)
            when = " ".join(
                x
                for x in (
                    (c["start"] or "") + ("–" + (c["end"] or "") if c["start"] or c["end"] else ""),
                )
                if x
            )
            out.append({"what": name, "value": shown, "when": when.strip("–")})
    return out


def qids_in(ent: dict[str, Any], kind: str) -> list[str]:
    ids = {
        c["value"]
        for pid in props_for(kind)
        for c in ent["claims"].get(pid, [])[:6]
        if re.fullmatch(r"Q\d+", str(c["value"]))
    }
    return sorted(ids)
