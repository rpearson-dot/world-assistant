"""The assistant's tools, written into docs/assistant.md from the tools themselves.

    python scripts/tools-doc.py           rewrite the list in docs/assistant.md
    python scripts/tools-doc.py --check   exit 1 if it is out of date (a test runs this)
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.assistant import TOOLS
from app.modules import registry
from app.modules.model import CATEGORIES

DOC = ROOT / "docs" / "assistant.md"
START, END = "<!-- tools: written by scripts/tools-doc.py -->", "<!-- /tools -->"


def listing() -> str:
    groups: dict[str, list[str]] = defaultdict(list)
    for name, t in TOOLS.items():
        mid = registry.module_of_tool(name)
        m = registry.get(mid) if mid else None
        group = CATEGORIES.get(m.category, m.category) if m and not m.core else "Always there"
        need = set(t.schema.get("required") or [])
        args = ", ".join(f"`{a}`" + ("" if a in need else "?") for a in t.schema.get("properties", {}))
        does = ("**Changes something.** " if t.kind == "action" else "") + t.summary.rstrip(".").replace("|", "\\|")
        groups[group].append(f"| `{name}` | {does} | {args} |")
    order = ["Always there", *dict.fromkeys(CATEGORIES.values())]
    out = [f"{len(TOOLS)} tools. An argument with a ? can be left out."]
    for g in sorted(groups, key=lambda g: order.index(g) if g in order else 99):
        out.append(f"### {g}\n\n| Tool | What it does | Arguments |\n|---|---|---|\n" + "\n".join(sorted(groups[g])))
    return "\n\n".join(out)


def build(doc: str) -> str:
    a, b = doc.index(START) + len(START), doc.index(END)
    return doc[:a] + "\n" + listing() + "\n" + doc[b:]


if __name__ == "__main__":
    now = DOC.read_text()
    new = build(now)
    if "--check" in sys.argv:
        sys.exit(0 if new == now else 1)
    DOC.write_text(new)
    print(f"wrote {DOC} ({len(TOOLS)} tools)")
