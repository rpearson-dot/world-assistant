"""scripts/run-tests.sh --record writes a result to read afterwards. Docker is replaced by a stub that answers the
few commands the script gives it, so this checks the script's own behaviour: the file, its verdict and the exit code."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

STUB = """#!/bin/bash
# fake docker: `compose ... ps -q` lists a container only when BUSY is set; `run` prints and exits as FAKE_RC says
case " $* " in
  *" ps "*) [ -n "${BUSY:-}" ] && echo abc123; exit 0 ;;
  *" run "*) echo "collected tests"; echo "ARGS: $*" | sed 's/.* wa-tests//'; exit "${FAKE_RC:-0}" ;;
  *) exit 0 ;;
esac
"""


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / "scripts").mkdir()
    shutil.copy(ROOT / "scripts" / "run-tests.sh", tmp_path / "scripts")
    (tmp_path / "pyproject.toml").write_text('[project]\nversion = "9.9.9"\n')
    (tmp_path / "docker-compose.tests.yml").write_text("services: {}\n")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    d = bin_ / "docker"
    d.write_text(STUB)
    d.chmod(d.stat().st_mode | stat.S_IEXEC)
    return tmp_path


def run(project: Path, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    e = {**os.environ, "PATH": f"{project / 'bin'}:{os.environ['PATH']}", **env}
    return subprocess.run(
        ["bash", "scripts/run-tests.sh", *args],
        check=False,
        cwd=project,
        env=e,
        text=True,
        capture_output=True,
        timeout=60,
    )


def test_a_passing_run_is_recorded(project: Path) -> None:
    r = run(project, "--record")
    assert r.returncode == 0, r.stderr
    text = (project / ".test-results" / "latest.txt").read_text()
    assert (
        text.startswith("World Assistant tests: PASSED")
        and "version 9.9.9" in text
        and "collected tests" in text
    )


def test_a_failing_run_is_recorded_and_still_fails(project: Path) -> None:
    r = run(project, "--record", "tests/test_x.py", FAKE_RC="1")
    assert r.returncode == 1
    text = (project / ".test-results" / "latest.txt").read_text()
    assert "FAILED (exit 1)" in text and "arguments: tests/test_x.py" in text


def test_a_run_already_going_is_left_alone(project: Path) -> None:
    r = run(project, "--record", BUSY="1")
    assert r.returncode == 0 and "already going" in r.stdout
    assert not (project / ".test-results").exists()


def test_only_the_last_ten_are_kept(project: Path) -> None:
    out = project / ".test-results"
    out.mkdir()
    for i in range(12):
        f = out / f"test-2026010{i % 10}-0000{i:02d}.txt"
        f.write_text("old")
        os.utime(f, (1_000_000 + i, 1_000_000 + i))
    assert run(project, "--record").returncode == 0
    assert len(list(out.glob("test-*.txt"))) == 10 and (out / "latest.txt").exists()


def test_the_results_folder_is_not_in_git() -> None:
    assert ".test-results/" in (ROOT / ".gitignore").read_text()
