"""scripts/update-notes.py: what changed between the running release and the newest."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("update_notes", ROOT / "scripts" / "update-notes.py")
assert spec and spec.loader
notes = importlib.util.module_from_spec(spec)
spec.loader.exec_module(notes)

LOG = """# Changelog

## [Unreleased]

### Added
- not out yet

## [0.9.0] - 2026-11-30

### Fixed
- nine

## [0.8.1] - 2026-11-20
- eight one

## [0.8.0] - 2026-11-10
- eight

## [0.2.0]
- ancient
"""


def test_only_releases_after_the_running_one_up_to_the_newest_newest_first() -> None:
    r = notes.build(LOG, "0.8.0", "0.9.0")
    assert r["newer"] is True and r["notes_missing"] == ""
    assert [n["version"] for n in r["notes"]] == ["0.9.0", "0.8.1"]
    assert "Released 2026-11-30" in r["notes"][0]["text"] and "- nine" in r["notes"][0]["text"]
    assert "not out yet" not in json.dumps(r)


def test_versions_compare_as_numbers_not_text() -> None:
    log = "## [0.10.0] - d\n- ten\n## [0.9.0] - d\n- nine\n"
    assert [n["version"] for n in notes.build(log, "0.9.0", "0.10.0")["notes"]] == ["0.10.0"]


def test_nothing_newer_means_no_notes() -> None:
    r = notes.build(LOG, "0.9.0", "0.9.0")
    assert r == {"version": "0.9.0", "newer": False, "notes": [], "notes_missing": ""}
    assert notes.build(LOG, "0.9.0", "0.8.0")["newer"] is False  # never offers an older release


def test_a_missing_change_log_or_section_is_said_not_hidden() -> None:
    assert "could not be read" in notes.build(None, "0.8.0", "0.9.0")["notes_missing"]
    assert (
        "nothing for this release"
        in notes.build("## [0.7.0]\n- x\n", "0.8.0", "0.9.0")["notes_missing"]
    )


def test_a_version_that_is_not_a_release_number_is_not_newer() -> None:
    assert notes.build(LOG, "sha-abc", "0.9.0")["newer"] is False


def test_the_script_prints_one_line_of_json(tmp_path: Path) -> None:
    f = tmp_path / "c.md"
    f.write_text(LOG)
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "update-notes.py"), str(f), "0.8.0", "0.9.0"],
        capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    assert json.loads(out)["notes"][0]["version"] == "0.9.0" and out.count("\n") == 1
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "update-notes.py"), str(tmp_path / "no.md"), "0.8.0", "0.9.0"],
        capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    assert json.loads(out)["notes_missing"]
