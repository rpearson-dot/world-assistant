"""Findings about a subject as a small graph, in the shape the graph page draws.

A subject becomes one node, each finding a node linked to it, and the link carries how sure we are (`level`) and where
it came from. Nothing here reads a source: `plan.py` gathers findings and this only shapes them."""

from __future__ import annotations

from typing import Any

SUBJECT_LABELS = {
    "place": "Place",
    "organisation": "Organisation",
    "person": "Person",
    "topic": "Topic",
}
MAX_FINDINGS = 40


def finding(
    source: str,
    title: str,
    text: str = "",
    *,
    conf: dict[str, Any] | None = None,
    url: str | None = None,
) -> dict[str, Any]:
    """One thing found: where from, a short title, a sentence or two, how sure (a `confidence.rate` dict or None) and a link."""
    return {"source": source, "title": title[:90], "text": text[:400], "conf": conf, "url": url}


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
    for i, f in enumerate(findings[:MAX_FINDINGS]):
        key = f"s:{sid}:f{i}"
        props = {"source": f["source"], "text": f["text"], "confidence": level_of(f), "url": f.get("url"),
                 "why": "; ".join(str(r) for r in (f.get("conf") or {}).get("reasons", []))}  # fmt: skip
        nodes.append(
            {
                "key": key,
                "label": "Finding",
                "id": key,
                "name": f["title"],
                "props": {k: v for k, v in props.items() if v},
            }
        )
        edges.append(
            {
                "key": key + ":e",
                "type": "ABOUT",
                "from": key,
                "to": top["key"],
                "props": {"level": level_of(f), "source": f["source"]},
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


def summary(name: str, kind: str, findings: list[dict[str, Any]], problems: list[str]) -> str:
    if not findings:
        return f"Nothing found about {name}." + (" " + " ".join(problems) if problems else "")
    by: dict[str, int] = {}
    for f in findings:
        by[f["source"]] = by.get(f["source"], 0) + 1
    parts = ", ".join(f"{n} from {s}" for s, n in sorted(by.items()))
    low = sum(1 for f in findings if level_of(f) in ("low", "unrated"))
    out = f"{name} ({kind}): {len(findings)} finding(s): {parts}."
    if low:
        out += f" {low} of them are low or unrated confidence: treat those as leads, not facts."
    if problems:
        out += " Not available: " + " ".join(problems)
    return out
