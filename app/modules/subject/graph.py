"""Findings about a subject as a small graph, in the shape the graph page draws.

A subject becomes one node, each finding a node linked to it, and the link carries how sure we are (`level`) and where
it came from. A finding listed under another (an address under "Registered leases here") hangs off that one instead
(LISTS), one node each (every lease under "Registered leases here", so each can be selected); only the very same item
said twice (the same name and the same words, in any case) is one node. Nothing here reads a source: `plan.py` gathers findings and this only shapes them."""

from __future__ import annotations

import re
from typing import Any

SUBJECT_LABELS = {
    "place": "Place",
    "organisation": "Organisation",
    "person": "Person",
    "topic": "Topic",
    "website": "Website",
    "work": "Work",
}
MAX_FINDINGS = 80  # headings and the items listed under them


def finding(
    source: str,
    title: str,
    text: str = "",
    *,
    conf: dict[str, Any] | None = None,
    url: str | None = None,
    under: str | None = None,
    subject: str | None = None,
    rel: str | None = None,
) -> dict[str, Any]:
    """One thing found: where from, a short title, a sentence or two, how sure (a `confidence.rate` dict or None), a link,
    the title of the finding it is listed under, if any, the subject id it is (a company, a business), if it can be
    told about in turn, and how it relates to the subject when that is not plain "about" ("near its registered office":
    the words on the line joining them)."""
    return {"source": source, "title": title[:90], "text": text[:400], "conf": conf, "url": url, "under": under,
            "subject": subject, **({"rel": rel} if rel else {})}  # fmt: skip


def _same(name: str) -> str:
    """One spelling: case, spaces and stray punctuation do not make a second node of the same item."""
    return " ".join("".join(c for c in name.casefold() if c.isalnum() or c.isspace()).split())


_LINK = re.compile(r"https?://[^\s)]+", re.IGNORECASE)


def link_key(url: str | None) -> str:
    """One spelling of a web address: http or https, www. or not, a trailing slash, a #part and tracking tags (utm_...)
    do not make it a different page."""
    from urllib.parse import parse_qsl, urlencode, urlsplit

    if not url:
        return ""
    if url.startswith("/"):
        return url
    p = urlsplit(url.strip())
    host = (p.hostname or "").lower().removeprefix("www.")
    q = urlencode(sorted((k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith(("utm_", "fbclid", "gclid"))))
    return host + (p.path.rstrip("/") or "") + ("?" + q if q else "")


LEVELS = ("unrated", "low", "medium", "high")
NEAR_M = 150.0  # two sources' "Location" of a branch within this are the same branch


def _core(title: str) -> str:
    """What a finding says, without the wording its source puts in front ("Menu or services: Menus" is "menus")."""
    return _same(title.split(": ", 1)[1] if ": " in title else title)


def _point(f: dict[str, Any]) -> tuple[float, float] | None:
    import re

    m = re.match(r"^/here\?lat=(-?[\d.]+)&lon=(-?[\d.]+)", str(f.get("url") or ""))
    return (float(m[1]), float(m[2])) if m else None


def _metres(a: tuple[float, float], b: tuple[float, float]) -> float:
    import math

    dy = (a[0] - b[0]) * 111_320.0
    dx = (a[1] - b[1]) * 111_320.0 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(dx, dy)


def merge_same(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Findings that say the same thing become one, listed once: the same link (however spelled) with the same words, two
    sources linking the same outside page, the same words with no link, or two sources' "Location" of a branch within NEAR_M of each other with a word of the name in common.
    One confirmed by more than one source says which ("confirmed by 2 sources: website, openstreetmap") and is trusted a
    level more. Items listed under a heading are left as they are (each lease is its own)."""
    out: list[dict[str, Any]] = []
    keys: dict[str, int] = {}
    for f in findings:
        if f.get("under"):
            out.append(f)
            continue
        core, url, at = _core(_LINK.sub(lambda m: link_key(m.group(0)), f["title"])), link_key(f.get("url")), _point(f)
        key = ("u:" + url + "|" + core) if url and not at else ("t:" + core + "|" + _same(f["text"])) if not at else ""
        key = key and key + "|" + str(f.get("rel") or "")  # near its office is not the same as here
        page = ("p:" + f["source"] + "|" + url) if url and not at else ""  # one source pointing at one page twice (a menu linked from every page)
        # two sources pointing at the same outside page say the same thing (Wikidata's website and the site's own home link)
        same_page = ("w:" + url) if url and not at and str(f.get("url") or "").startswith(("http://", "https://")) else ""
        hit = keys.get(key) if key else None
        if hit is None and page:
            hit = keys.get(page)
        if hit is None and same_page:
            hit = keys.get(same_page)
        if hit is None and at:  # a branch: the same place from another source
            words = {w for w in core.split() if len(w) > 2 and w not in ("the", "and", "location")}
            hit = next((i for i, g in enumerate(out) if (p := _point(g)) and _metres(at, p) <= NEAR_M
                        and words & {w for w in _core(g["title"]).split()}), None)  # fmt: skip
        if hit is None:
            out.append({**f, "sources": [f["source"]]})
            for k in (key, page, same_page):
                if k:
                    keys.setdefault(k, len(out) - 1)
            continue
        g = out[hit]
        for k in ("url", "subject"):  # the one that links somewhere keeps the link
            if f.get(k) and not g.get(k):
                g[k] = f[k]
        if f["source"] not in g["sources"]:
            g["sources"].append(f["source"])
        if len(f["text"]) > len(g["text"]):
            g["text"] = f["text"]
        if LEVELS.index(level_of(f)) > LEVELS.index(level_of(g)):
            g["conf"], g["title"] = f["conf"], f["title"]
    for g in out:
        n = len(g.get("sources") or [])
        if n > 1:
            conf = dict(g.get("conf") or {"level": "unrated", "score": 0, "reasons": []})
            lvl = LEVELS.index(str(conf.get("level") or "unrated"))
            conf["level"] = LEVELS[min(max(lvl, 1) + 1, len(LEVELS) - 1)]
            conf["reasons"] = [*conf.get("reasons", []), f"confirmed by {n} sources: {', '.join(g['sources'])}"]
            g["conf"], g["source"] = conf, ", ".join(g["sources"])
    return out


def level_of(f: dict[str, Any]) -> str:
    return str((f.get("conf") or {}).get("level") or "unrated")


def subject_node(
    sid: str, kind: str, name: str, props: dict[str, Any] | None = None
) -> dict[str, Any]:
    return {
        "key": "s:" + sid,
        "label": "Subject",
        "id": sid,
        "name": name,
        "props": {"kind": kind, **(props or {})},
    }


def build(sid: str, kind: str, name: str, findings: list[dict[str, Any]], *, subject_props: dict[str, Any] | None = None,
          linked: dict[str, Any] | None = None) -> dict[str, Any]:  # fmt: skip
    """{nodes, edges}: the subject, its findings, and (if given) the part of the existing graph directly related to it."""
    top = subject_node(sid, kind, name, subject_props)
    nodes = [top]
    edges: list[dict[str, Any]] = []
    heads: dict[tuple[str, str], str] = {}  # (source, title) -> the node of a finding others are listed under
    items: dict[str, dict[str, Any]] = {}  # one spelling of a listed item -> its node
    for i, f in enumerate(findings[:MAX_FINDINGS]):
        props = {"source": f["source"], "text": f["text"], "confidence": level_of(f), "url": f.get("url"),
                 "confirmed by": ", ".join(f["sources"]) if len(f.get("sources") or []) > 1 else None,
                 "why": "; ".join(str(r) for r in (f.get("conf") or {}).get("reasons", []))}  # fmt: skip
        head = heads.get((f["source"], f.get("under") or "")) if f.get("under") else None
        if head:
            same = (_same(f["title"]) + "|" + _same(f["text"])).strip("|") or f"f{i}"
            node = items.get(same)
            if node is None:
                node = {"key": f"s:{sid}:i{len(items)}", "label": "Finding", "id": f"s:{sid}:i{len(items)}", "name": f["title"],
                        "props": {k: v for k, v in props.items() if v}, **({"subject": f["subject"]} if f.get("subject") else {})}  # fmt: skip
                items[same] = node
                nodes.append(node)
            edge = f"{head}:lists:{node['key']}"
            if not any(e["key"] == edge for e in edges):
                edges.append({"key": edge, "type": "LISTS", "from": head, "to": node["key"],
                              "props": {"level": level_of(f), "source": f["source"]}})  # fmt: skip
            continue
        key = f"s:{sid}:f{i}"
        heads.setdefault((f["source"], f["title"]), key)
        nodes.append(
            {
                "key": key,
                "label": "Finding",
                "id": key,
                "name": f["title"],
                "props": {k: v for k, v in props.items() if v},
                **({"subject": f["subject"]} if f.get("subject") else {}),
            }
        )
        edges.append(
            {
                "key": key + ":e",
                "type": "ABOUT",
                "from": key,
                "to": top["key"],
                "props": {"level": level_of(f), "source": f["source"], **({"label": f["rel"]} if f.get("rel") else {})},
            }
        )
    if linked:
        seen = {n["key"] for n in nodes}
        for n in linked.get("nodes", []):
            if n["key"] not in seen:
                nodes.append(n)
                seen.add(n["key"])
        edges.extend(linked.get("edges", []))
        for key in linked.get("same", []):
            edges.append(
                {
                    "key": f"{top['key']}:is:{key}",
                    "type": "IS",
                    "from": top["key"],
                    "to": key,
                    "props": {"level": "high", "source": "graph"},
                }
            )
    return {"nodes": nodes, "edges": edges}


# who does the job now, said first: an office's holder, a company's chief executive and chair, a place's leaders
LEAD = ("held by:", "chief executive:", "chair:", "director or manager:", "head of government:", "head of state:",
        "member of parliament for", "member of the house of lords", "party:", "government post:", "opposition post:")


def summary(name: str, kind: str, findings: list[dict[str, Any]], problems: list[str]) -> str:
    if not findings:
        return f"Nothing found about {name}." + (" " + " ".join(problems) if problems else "")
    by: dict[str, int] = {}
    for f in findings:
        for s in f.get("sources") or [f["source"]]:
            by[s] = by.get(s, 0) + 1
    parts = ", ".join(f"{n} from {s}" for s, n in sorted(by.items()))
    low = sum(1 for f in findings if level_of(f) in ("low", "unrated"))
    out = f"{name} ({kind}): {len(findings)} finding(s): {parts}."
    lead = [f for f in findings if not f.get("under") and f["title"].lower().startswith(LEAD)]
    lead = lead or [f for f in findings if not f.get("under")][:3]
    if lead:  # what it is, in words, not only how many things were found (6 Dec: the Prime Minister's name was missing)
        out += " " + "; ".join(f["title"] + (f", {f['text']}" if f.get("text") and len(f["text"]) < 60 else "") for f in lead) + "."
    both = sum(1 for f in findings if len(f.get("sources") or []) > 1)
    if both:
        out += f" {both} confirmed by more than one source."
    if low:
        out += f" {low} of them are low or unrated confidence: treat those as leads, not facts."
    if problems:
        out += " Not available: " + " ".join(problems)
    return out
