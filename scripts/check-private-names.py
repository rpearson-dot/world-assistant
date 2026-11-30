#!/usr/bin/env python3
"""Fail if any word from a private list appears in a file tracked by git.

The repository is public; the household's names and addresses must never be in it. The list is not in the repository:
CI supplies it in WA_PRIVATE_DENYLIST (comma or newline separated). With it unset or empty this does nothing, so a
fork or a local run without the list passes. Matches are whole words, ignoring case; only file names and line numbers
are printed, never the word found.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path


def words(raw: str) -> list[str]:
    return [w.strip() for w in re.split(r"[,\n]", raw) if len(w.strip()) >= 3]


def scan(root: Path, listed: list[str]) -> list[str]:
    if not listed:
        return []
    pattern = re.compile(r"\b(" + "|".join(re.escape(w) for w in listed) + r")\b", re.IGNORECASE)
    files = (
        subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True)
        .stdout.decode()
        .split("\0")
    )
    hits = []
    for name in filter(None, files):
        p = root / name
        if p.name == "check-private-names.py" or not p.is_file():
            continue
        try:
            text = p.read_text(errors="ignore")
        except OSError:
            continue
        if pattern.search(name):
            hits.append(f"{name}: the file name")
        for n, line in enumerate(text.splitlines(), 1):
            if pattern.search(line):
                hits.append(f"{name}:{n}")
    return hits


def main() -> int:
    hits = scan(
        Path(__file__).resolve().parent.parent, words(os.environ.get("WA_PRIVATE_DENYLIST", ""))
    )
    if hits:
        print("Private names found (remove them; the list itself is not shown):")
        print("\n".join(hits[:50]))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
