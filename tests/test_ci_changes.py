"""scripts/ci-changes.sh (which slow CI checks a change needs) and scripts/bump-version.sh, on throwaway git repos."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(shutil.which("git") is None, reason="needs git")


def _git(repo: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.test",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.test"}  # fmt: skip
    return subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True,
                          text=True).stdout.strip()  # fmt: skip


def _changes(tmp_path: Path, *files: str, event: str = "pull_request", base: str | None = None) -> dict[str, str]:
    repo = tmp_path / "r"
    repo.mkdir(parents=True)
    _git(repo, "init", "-q")
    (repo / "README.md").write_text("x")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "base")
    first = _git(repo, "rev-parse", "HEAD")
    for f in files:
        (repo / f).parent.mkdir(parents=True, exist_ok=True)
        (repo / f).write_text("changed")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", "change", "--allow-empty")
    out = subprocess.run(["bash", str(ROOT / "scripts" / "ci-changes.sh")], cwd=repo, check=True,
                         capture_output=True, text=True,
                         env={**os.environ, "EVENT": event, "BASE": first if base is None else base}).stdout  # fmt: skip
    return dict(line.split("=", 1) for line in out.split())


def test_an_app_change_skips_the_slow_checks(tmp_path: Path) -> None:
    assert _changes(tmp_path, "app/modules/ocpp/bridge.py", "docs/ocpp.md") == {
        "rollout": "false", "pg_upgrade": "false", "openbao": "false", "side_images": "false", "supermarket": "false"}  # fmt: skip


def test_a_migration_runs_the_rollout(tmp_path: Path) -> None:
    got = _changes(tmp_path, "migrations/versions/0098_x.py")
    assert got["rollout"] == "true" and got["pg_upgrade"] == "false"


def test_a_compose_change_runs_rollout_and_pg_upgrade(tmp_path: Path) -> None:
    got = _changes(tmp_path, "docker-compose.yml")
    assert got["rollout"] == got["pg_upgrade"] == "true" and got["supermarket"] == "false"


def test_the_updater_and_the_offsite_backup_images(tmp_path: Path) -> None:
    assert _changes(tmp_path, "deploy/offsite/Dockerfile")["side_images"] == "true"
    got = _changes(tmp_path / "b", "deploy/updater/Dockerfile")
    assert got["side_images"] == got["rollout"] == "true"


def test_the_supermarket_service_and_the_vault(tmp_path: Path) -> None:
    assert _changes(tmp_path, "services/supermarket/index.js")["supermarket"] == "true"
    assert _changes(tmp_path / "b", "scripts/openbao.sh")["openbao"] == "true"


def test_a_change_to_ci_itself_checks_everything(tmp_path: Path) -> None:
    assert set(_changes(tmp_path, ".github/workflows/ci.yml").values()) == {"true"}


def test_unsure_or_scheduled_runs_check_everything(tmp_path: Path) -> None:
    assert set(_changes(tmp_path, "app/x.py", event="schedule").values()) == {"true"}
    assert set(_changes(tmp_path / "b", "app/x.py", base="0" * 40).values()) == {"true"}
    assert set(_changes(tmp_path / "c", "app/x.py", base="f" * 40).values()) == {"true"}  # not in the history


def test_bump_version_sets_both_files(tmp_path: Path) -> None:
    (tmp_path / "scripts").mkdir()
    shutil.copy(ROOT / "scripts" / "bump-version.sh", tmp_path / "scripts")
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "x"\nversion = "1.2.3"\n\n[tool.x]\nversion = "9"\n')
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n\n## [Unreleased]\n\n### Fixed\n- a\n\n## [1.2.3] - d\n")
    run = ["bash", str(tmp_path / "scripts" / "bump-version.sh")]
    subprocess.run([*run, "1.3.0"], check=True, capture_output=True)
    assert 'version = "1.3.0"' in (tmp_path / "pyproject.toml").read_text()
    assert 'version = "9"' in (tmp_path / "pyproject.toml").read_text()  # only the first
    log = (tmp_path / "CHANGELOG.md").read_text()
    assert log.index("## [Unreleased]") < log.index("## [1.3.0] - ") < log.index("### Fixed")
    assert subprocess.run([*run, "1.3.0"], capture_output=True, check=False).returncode == 1  # not twice
    assert subprocess.run([*run, "v1.4"], capture_output=True, check=False).returncode == 2
