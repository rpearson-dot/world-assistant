"""A Tell me about answer as a summary report: the subject, the summary, then what was found grouped by where it came
from, each with how far to trust it and its link, what could not be read, and the sources. Pure: no network."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

SOURCE_NAMES = {
    "wikidata": "Wikidata", "wikipedia": "Wikipedia", "companies-house": "Companies House", "charity-commission": "Charity Commission",
    "parliament": "UK Parliament", "rdap": "Domain registry (RDAP)", "dns": "DNS records", "website": "The website itself",
    "web": "Other websites", "enrich": "Who is behind it", "buzz": "Social chatter", "gazette": "The Gazette",
    "openlibrary": "Open Library", "musicbrainz": "MusicBrainz", "imdb": "IMDb (links only)",
    "tmdb": "TMDB (this product uses the TMDB API but is not endorsed or certified by TMDB)",
    "authenticity": "Is it the official site?", "gleif": "Legal Entity Identifier register (GLEIF)",
    "prices": "Share price (delayed; not advice)", "tls": "Its certificate", "wayback": "Internet Archive", "spamhaus": "Spamhaus block list",
    "openphish": "OpenPhish", "land-registry": "HM Land Registry (company-owned land)",
}  # fmt: skip
ORDER = ["authenticity", "wikipedia", "wikidata", "openlibrary", "tmdb", "musicbrainz", "imdb", "parliament", "companies-house", "land-registry", "gleif", "prices", "charity-commission", "rdap", "dns", "website", "web", "gazette", "enrich"]


def _name(source: str) -> str:
    if source.startswith("here:"):
        return "Around it: " + source.split(":", 1)[1].replace("_", " ")
    return SOURCE_NAMES.get(source, source.replace("-", " ").replace("_", " ").capitalize())


def build(d: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """{id, name, kind, generated, summary, sections: [{source, title, findings}], problems, sources, markdown}."""
    now = now or datetime.now(UTC)
    groups: dict[str, list[dict[str, Any]]] = {}
    for f in d.get("findings") or []:
        lvl = (f.get("conf") or {}).get("level") or "unrated"
        groups.setdefault(f["source"], []).append({"title": f["title"] + (f", {f['rel']}" if f.get("rel") else ""), "text": f.get("text") or "", "confidence": lvl,
                                                   "url": f.get("url"), "under": f.get("under"),
                                                   "confirmed_by": f.get("sources") if len(f.get("sources") or []) > 1 else None})  # fmt: skip
    keys = sorted(groups, key=lambda s: (ORDER.index(s) if s in ORDER else len(ORDER), s))
    sections = [{"source": s, "title": _name(s), "findings": groups[s]} for s in keys]
    links = sorted({f["url"] for s in sections for f in s["findings"] if f.get("url")})
    out = {"id": d.get("id"), "name": d.get("name"), "kind": d.get("kind"), "generated": now.isoformat(timespec="minutes"),
           "summary": d.get("text") or "", "sections": sections, "problems": list(d.get("problems") or []), "sources": links}  # fmt: skip
    out["markdown"] = markdown(out)
    return out


def markdown(r: dict[str, Any]) -> str:
    lines = [f"# {r['name']}", "", f"_{(r.get('kind') or '').capitalize()} · report made {r['generated'].replace('T', ' ')} by World Assistant_", "",
             r["summary"], ""]  # fmt: skip
    for s in r["sections"]:
        lines += [f"## {s['title']}", ""]
        for f in s["findings"]:
            pad = "  " if f.get("under") else ""
            words = f" {f['text']}" if f["text"] else ""
            conf = f" _({f['confidence']}" + (", confirmed by " + ", ".join(f["confirmed_by"]) if f.get("confirmed_by") else "") + ")_"
            link = f" [link]({f['url']})" if f.get("url") else ""
            lines.append(f"{pad}- **{f['title']}**{words}{conf}{link}")
        lines.append("")
    if r["problems"]:
        lines += ["## Not available", ""] + [f"- {p}" for p in r["problems"]] + [""]
    if r["sources"]:
        lines += ["## Sources", ""] + [f"- {u}" for u in r["sources"][:60]] + [""]
    lines.append("_Confidence: high, medium, low or unrated, from where each finding came from and whether others agree._")
    return "\n".join(lines)
