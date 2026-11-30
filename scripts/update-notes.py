#!/usr/bin/env python3
"""What changed between the running release and the newest one, as the body for POST /v1/auto-deploy/available.

    python3 scripts/update-notes.py CHANGELOG.md RUNNING NEWEST     (CHANGELOG.md may be "-" or missing: no notes)

Reads the Keep a Changelog file, keeps each `## [x.y.z]` section newer than RUNNING and no newer than NEWEST, newest
first, and prints one line of JSON. Used by scripts/auto-deploy.sh; it needs nothing but Python.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HEADING = re.compile(r"^## \[(\d+\.\d+\.\d+)\](?:\s*-\s*(\S+))?\s*$")
MAX_SECTIONS = 40
MAX_CHARS = 19000


def _key(v: str) -> tuple[int, ...]:
    return tuple(int(p) for p in v.split("."))


def sections(text: str) -> list[tuple[str, str]]:
    """(version, body) for each released section, in file order. The body keeps its date heading line out."""
    found: list[tuple[str, str]] = []
    cur: str | None = None
    lines: list[str] = []
    for line in text.splitlines():
        m = HEADING.match(line)
        if line.startswith("## "):
            if cur:
                found.append((cur, "\n".join(lines).strip()))
            cur, lines = (m.group(1) if m else None), []
            if m and m.group(2):
                lines.append(f"Released {m.group(2)}")
            continue
        if cur:
            lines.append(line)
    if cur:
        found.append((cur, "\n".join(lines).strip()))
    return found


def build(text: str | None, running: str, newest: str) -> dict[str, object]:
    ok = re.fullmatch(r"\d+\.\d+\.\d+", running) and re.fullmatch(r"\d+\.\d+\.\d+", newest)
    newer = bool(ok) and _key(newest) > _key(running)
    out: dict[str, object] = {"version": newest, "newer": newer, "notes": [], "notes_missing": ""}
    if not newer:
        return out
    if not text:
        out["notes_missing"] = "this release's change log could not be read"
        return out
    keep = [(v, b) for v, b in sections(text) if _key(running) < _key(v) <= _key(newest)]
    keep.sort(key=lambda x: _key(x[0]), reverse=True)
    out["notes"] = [{"version": v, "text": b[:MAX_CHARS]} for v, b in keep[:MAX_SECTIONS]]
    if not keep:
        out["notes_missing"] = "the change log has nothing for this release"
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: update-notes.py CHANGELOG.md RUNNING NEWEST", file=sys.stderr)
        return 2
    path, running, newest = argv
    try:
        text = Path(path).read_text(encoding="utf-8") if path not in ("", "-") else None
    except OSError:
        text = None
    print(json.dumps(build(text, running, newest), separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
