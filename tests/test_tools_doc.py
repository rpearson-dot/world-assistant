"""docs/assistant.md lists every assistant tool, from the tools themselves (python scripts/tools-doc.py)."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_the_assistant_guide_lists_every_tool() -> None:
    from app.assistant import TOOLS

    spec = importlib.util.spec_from_file_location("tools_doc", ROOT / "scripts" / "tools-doc.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    doc = (ROOT / "docs" / "assistant.md").read_text()
    assert doc == mod.build(doc), "run: python scripts/tools-doc.py"
    assert set(re.findall(r"^\| `(\w+)` \|", doc, re.MULTILINE)) == set(TOOLS)


def test_no_guide_or_message_uses_the_old_menu_names() -> None:
    old = re.compile(r"Settings → (Home Assistant|Notifications|Updates|Backups|Setup|Keys|Modules|3rd party)|tab of Home and life")
    bad = [f"{p.relative_to(ROOT)}: {m.group()}" for p in [ROOT / "README.md", *(ROOT / "docs").glob("*.md"), *(ROOT / "app").rglob("*.py")]
           if p.name != "module-sdk.md" for m in old.finditer(p.read_text())]  # fmt: skip
    assert not bad, "\n".join(bad)
