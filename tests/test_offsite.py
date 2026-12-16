"""Off-site backups: the status World Assistant reads, the daily nudge, and the backup script itself (with stand-in
restic and rclone)."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from app import offsite

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 16, 9, 7, tzinfo=UTC)


def write(d: Path, target: str, ok: bool, finished: datetime, error: str = "") -> None:
    (d / f"{target}.json").write_text(json.dumps({"target": target, "ok": ok, "error": error, "finished": finished.isoformat()}))


def test_not_set_up_without_the_overlay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WA_OFFSITE_STATUS", raising=False)
    assert offsite.status() == {"set_up": False, "targets": {}}


def test_status_marks_old_or_failed_runs_stale(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WA_OFFSITE_STATUS", str(tmp_path))
    write(tmp_path, "onedrive", True, NOW - timedelta(hours=7))
    write(tmp_path, "pc", True, NOW - timedelta(days=15))
    st = offsite.status(NOW)
    assert st["set_up"] and not st["targets"]["onedrive"]["stale"] and st["targets"]["pc"]["stale"]
    assert st["targets"]["pc"]["label"] == "The PC"
    write(tmp_path, "onedrive", False, NOW, "Fatal: unable to open repository")
    assert offsite.status(NOW)["targets"]["onedrive"]["stale"]
    (tmp_path / "pc.json").write_text("not json")
    assert "pc" not in offsite.status(NOW)["targets"]


def test_status_lists_targets_before_their_first_copy_and_while_copying(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WA_OFFSITE_STATUS", str(tmp_path))
    monkeypatch.setenv("WA_OFFSITE_AT", "03:15")
    monkeypatch.delenv("WA_OFFSITE_PC", raising=False)
    st = offsite.status(NOW)
    assert st["at"] == "03:15" and list(st["targets"]) == ["onedrive"]  # no PC set up
    assert st["targets"]["onedrive"]["never"] and not st["targets"]["onedrive"]["stale"]
    monkeypatch.setenv("WA_OFFSITE_PC", "192.168.1.20")
    (tmp_path / "onedrive.running").write_text('{"started":"2026-12-16T19:58:00Z"}')
    st = offsite.status(NOW)
    assert st["targets"]["pc"]["never"] and st["targets"]["onedrive"]["running"] == "2026-12-16T19:58:00Z"


def test_watch_tells_admins_about_failures_and_gaps(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.jobs
    import app.notify

    sent: list[tuple[str, str, str]] = []

    async def send(engine: Any, kind: str, key: str, title: str, body: str, **_: Any) -> None:
        sent.append((kind, key, body))

    async def tracked(engine: Any, name: str, go: Any, **_: Any) -> Any:
        return await go()

    monkeypatch.setattr(app.notify, "send", send)
    monkeypatch.setattr(app.jobs, "tracked", tracked)
    monkeypatch.setenv("WA_OFFSITE_STATUS", str(tmp_path))
    # nothing yet
    assert asyncio.run(offsite.watch({"engine": None}))["told"] == ["none"]
    # OneDrive failed; the PC two weeks ago
    sent.clear()
    write(tmp_path, "onedrive", False, datetime.now(UTC), "token expired")
    write(tmp_path, "pc", True, datetime.now(UTC) - timedelta(days=20))
    assert sorted(asyncio.run(offsite.watch({"engine": None}))["told"]) == ["onedrive", "pc"]
    bodies = " ".join(b for _, _, b in sent)
    assert "token expired" in bodies and "switch it on" in bodies and all(k == "health" for k, _, _ in sent)
    # all well: quiet
    sent.clear()
    write(tmp_path, "onedrive", True, datetime.now(UTC))
    write(tmp_path, "pc", True, datetime.now(UTC))
    assert asyncio.run(offsite.watch({"engine": None}))["told"] == [] and sent == []
    monkeypatch.delenv("WA_OFFSITE_STATUS")
    assert "skipped" in asyncio.run(offsite.watch({"engine": None}))


FAKE_RESTIC = """#!/bin/bash
echo "restic $*" >> "$LOG"
[ "$1" = -o ] && shift 2
case "$1" in
  cat) [ -e "$STATE/init" ] || { echo "Fatal: repository does not exist" >&2; exit 10; } ;;
  snapshots) if [[ " $* " == *" /world-assistant.tar "* ]]; then echo '[{"tags":["nightly","file=wa-20261216-020000-v0.141.0.tar.gz"]},{"tags":["nightly","file=wa-20261215-020000-v0.141.0.tar.gz"]}]'; exit 0; fi
             [ -e "$STATE/legacy" ] && echo '[{"time":"x","tree":"'"$(printf 'b%.0s' {1..64})"'","paths":["/src/archive","/src/world-assistant"],"id":"'"$(printf 'a%.0s' {1..64})"'","short_id":"aaaaaaaa"}]' || echo '[]' ;;
  init) [ -e "$STATE/broken" ] && { echo 'rclone: 2026/12/16 19:56:25 ERROR : onedrive: token expired' >&2; echo 'Fatal: unable to open repository: context deadline exceeded' >&2; exit 1; }
        touch "$STATE/init" ;;
  backup) if [[ " $* " == *" --stdin-from-command "* ]]; then
            args=("$@"); for i in "${!args[@]}"; do [ "${args[$i]}" = -- ] && cmd=("${args[@]:$((i+1))}"); done
            "${cmd[@]}" > "$STATE/stdin" || exit 1
          fi
          echo '{"message_type":"summary","snapshot_id":"abc123","data_added":2048}' ;;
esac
"""


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
def test_the_backup_script_initialises_backs_up_and_reports(tmp_path: Path) -> None:
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "restic").write_text(FAKE_RESTIC)
    (bin_ / "rclone").write_text('#!/bin/bash\necho "rclone $*" >> "$LOG"\n[ "$1" = obscure ] && echo OBSCURED\n')
    for f in bin_.iterdir():
        f.chmod(0o755)
    src, status, secrets, state = (tmp_path / n for n in ("src", "status", "secrets", "state"))
    for d in (src / "world-assistant", src / "archive", src / "empty", status, secrets, state):
        d.mkdir(parents=True)
    import gzip
    import time

    for i, name in enumerate(("wa-20261214-020000-v0.140.0.tar.gz", "wa-20261216-020000-v0.141.0.tar.gz")):
        f = src / "world-assistant" / name
        f.write_bytes(gzip.compress(f"backup {i}".encode()))
        os.utime(f, (time.time() - 100 + i * 50,) * 2)
    (src / "archive" / "manifest.json").write_text("[]")
    (secrets / "offsite_restic_password").write_text("pw")
    (secrets / "offsite_pc_password").write_text("pcpw")
    log = tmp_path / "log"
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "LOG": str(log), "STATE": str(state),
           "WA_OFFSITE_SRC": str(src), "WA_OFFSITE_STATUS_DIR": str(status), "WA_OFFSITE_SECRETS": str(secrets),
           "WA_OFFSITE_PC_HOST": "192.168.1.20", "WA_OFFSITE_PC_SHARE": "Backups", "WA_OFFSITE_PC_USER": "person-a"}  # fmt: skip
    r = subprocess.run(["bash", str(ROOT / "deploy" / "offsite" / "offsite.sh"), "pc"], env=env, capture_output=True,
                       text=True, timeout=60, check=False)  # fmt: skip
    assert r.returncode == 0, r.stdout + r.stderr
    s = json.loads((status / "pc.json").read_text())
    assert s["ok"] and s["snapshot"] == "abc123" and s["added_bytes"] == 4096 and s["target"] == "pc"
    calls = log.read_text()
    assert not (status / "pc.running").exists()  # gone once the run ends
    assert json.loads((status / "pc.files.json").read_text()) == ["wa-20261215-020000-v0.141.0.tar.gz", "wa-20261216-020000-v0.141.0.tar.gz"]
    assert "rclone.timeout=5m init" in calls and "/archive" in calls and "empty" not in calls
    # only the newest of World Assistant's backups, unpacked, under one steady name (so restic can tell what changed)
    assert "--stdin-filename world-assistant.tar" in calls and "file=wa-20261216-020000-v0.141.0.tar.gz" in calls
    assert (state / "stdin").read_text() == "backup 1" and "20261214" not in calls
    assert "forget" not in calls.replace("forget --prune", "")
    # a repository with a snapshot from before: it is dropped once the new one is made
    (state / "legacy").touch()
    r = subprocess.run(["bash", str(ROOT / "deploy" / "offsite" / "offsite.sh"), "pc"], env=env, capture_output=True,
                       text=True, timeout=60, check=False)  # fmt: skip
    assert r.returncode == 0, r.stdout + r.stderr
    assert f"forget {'a' * 64}" in log.read_text()
    # a bad target is refused
    r = subprocess.run(["bash", str(ROOT / "deploy" / "offsite" / "offsite.sh"), "nas"], env=env, capture_output=True,
                       text=True, timeout=60, check=False)  # fmt: skip
    assert r.returncode != 0


def test_a_failure_reports_rclones_own_error(tmp_path: Path) -> None:
    bin_, status, secrets, state, src = (tmp_path / n for n in ("bin", "status", "secrets", "state", "src"))
    for d in (bin_, status, secrets, state, src / "world-assistant"):
        d.mkdir(parents=True)
    (bin_ / "restic").write_text(FAKE_RESTIC)
    (bin_ / "restic").chmod(0o755)
    (src / "world-assistant" / "b").write_text("x")
    (state / "broken").touch()
    (tmp_path / "rclone.conf").write_text("[onedrive]\ntype = onedrive\n")
    log = tmp_path / "log"
    env = {**os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "LOG": str(log), "STATE": str(state),
           "WA_OFFSITE_SRC": str(src), "WA_OFFSITE_STATUS_DIR": str(status), "WA_OFFSITE_SECRETS": str(secrets),
           "RCLONE_CONFIG": str(tmp_path / "rclone.conf")}  # fmt: skip
    r = subprocess.run(["bash", str(ROOT / "deploy" / "offsite" / "offsite.sh"), "onedrive"], env=env,
                       capture_output=True, text=True, timeout=60, check=False)  # fmt: skip
    assert r.returncode == 1
    s = json.loads((status / "onedrive.json").read_text())
    assert not s["ok"] and s["error"].endswith("ERROR : onedrive: token expired")
    assert "-o rclone.timeout=5m" in log.read_text()


def test_where_each_backup_is_held(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.backups as B
    from app import backup

    status, folder = tmp_path / "status", tmp_path / "backups"
    status.mkdir()
    folder.mkdir()
    monkeypatch.setenv("WA_OFFSITE_STATUS", str(status))
    monkeypatch.setattr(backup, "backup_dir", lambda: folder)
    monkeypatch.setattr(backup, "current_head", lambda: "0104")
    monkeypatch.setattr(backup, "annotate", lambda items, head: items)
    here = "wa-20261216-020000-v0.141.0.tar.gz"
    (folder / here).write_bytes(b"x")
    (status / "onedrive.files.json").write_text(json.dumps([here, "wa-20261101-020000-v0.130.0.tar.gz"]))
    (status / "pc.files.json").write_text(json.dumps([here]))
    got = {b["name"]: b for b in asyncio.run(B.list_all())["backups"]}
    assert got[here]["held"] == ["nas", "onedrive", "pc"]
    old = got["wa-20261101-020000-v0.130.0.tar.gz"]
    assert old["offsite_only"] and old["held"] == ["onedrive"]
