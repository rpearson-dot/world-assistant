"""scripts/auto-deploy.sh with a pretend docker, curl and deploy script: every decision it can make."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
OLD = "ghcr.io/o/wa@sha256:" + "a" * 64
NEW = "ghcr.io/o/wa@sha256:" + "b" * 64

FAKE_DOCKER = r"""#!/usr/bin/env bash
echo "docker $*" >> "$T/calls"
case "$*" in
  "pull "*) [ -z "${FAKE_PULL_FAIL:-}" ] ;;
  *"RepoDigests"*) echo "$NEW_REF" ;;
  *"Config.Labels"*) echo "$NEW_VER" ;;
  "run --rm --entrypoint cat "*) echo "${NEW_REV:-1}" ;;
  "run --rm "*) [ -z "${FAKE_COSIGN_FAIL:-}" ] ;;
  *"psql"*) n=$(cat "$T/psql_n" 2>/dev/null || echo 0); echo $((n+1)) > "$T/psql_n"
            if [ "$n" = 0 ]; then echo "${SCHEMA_BEFORE:-0013}"; else echo "${SCHEMA_AFTER:-0013}"; fi ;;
  *"app.backup create"*) [ -z "${FAKE_BACKUP_FAIL:-}" ] || exit 1; echo "wrote wa-20261021-040000.tar.gz (12 KB)" ;;
  *"app.backup restore"*) [ -z "${FAKE_RESTORE_FAIL:-}" ] || { echo "error: schema version differs"; exit 1; } ;;
  "compose stop worker"*) [ -z "${FAKE_STOP_FAIL:-}" ] ;;
  *"alembic downgrade"*) [ -z "${FAKE_DOWNGRADE_FAIL:-}" ] ;;
esac
"""

FAKE_CURL = r"""#!/usr/bin/env bash
echo "curl $*" >> "$T/calls"
body=""; method=GET; url=""
while [ $# -gt 0 ]; do
  case "$1" in -X) method=$2; shift ;; -d) body=$2; shift ;; -H|--max-time) shift ;; -*) ;; *) url=$1 ;; esac
  shift
done
[ -z "${FAKE_API_DOWN:-}" ] || exit 7
case "$url" in *"/request/claim") echo claimed >> "$T/claims"; [ -z "${FAKE_CLAIM_FAIL:-}" ]; exit ;; esac
case "$url" in *"/progress"|*"/available") echo "$body" >> "$T/progress"; exit 0 ;; esac
case "$url" in *"/auto-deploy/server") [ -z "${FAKE_SERVER_FAIL:-}" ] || exit 22
  printf '{"compose":{"docker-compose.logging.yml":%s}}' "${LOGGING:-false}"; exit 0 ;; esac
if [ "$method" = POST ]; then echo "$body" >> "$T/reports"; exit 0; fi
[ -z "${FAKE_API_SLOW:-}" ] || { n=$(cat "$T/get_n" 2>/dev/null || echo 0); echo $((n+1)) > "$T/get_n"; [ "$n" -ne 1 ] || exit 7; }
printf '{"enabled":%s,"hold":{"held":%s,"why":"the car is charging"},"running":{"version":"%s","commit":"x"},"last_run":null,"request":%s,"pending":%s}' "$SWITCH" "${HELD:-false}" "$RUNNING" "${REQUEST:-null}" "${PENDING:-false}"
"""

FAKE_DEPLOY = r"""#!/usr/bin/env bash
if [ "${1:-}" = "--infra" ]; then echo "infra" >> "$T/infra"; [ -z "${FAKE_INFRA_FAIL:-}" ]; exit; fi
echo "deploy WA_IMAGE=${WA_IMAGE:-} env=$(grep '^WA_IMAGE=' .env 2>/dev/null || true) $*" >> "$T/calls"
n=$(cat "$T/deploy_n" 2>/dev/null || echo 0); echo $((n+1)) > "$T/deploy_n"
[ -z "${FAKE_WHY:-}" ] || printf '%s' "$FAKE_WHY" > "$WA_WHY_FILE"
case ",${DEPLOY_RESULTS:-0,0}," in *",$n:fail,"*) exit 1 ;; esac
exit "$(echo "${DEPLOY_RESULTS:-0,0}" | cut -d, -f$((n+1)))"
"""


FAKE_SYNC = r"""#!/usr/bin/env bash
echo "sync $*" >> "$T/calls"
[ -z "${FAKE_SYNC_FAIL:-}" ]
"""


def _exe(path: Path, text: str) -> None:
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


class Box:
    def __init__(self, tmp: Path) -> None:
        self.dir = tmp / "proj"
        (self.dir / "scripts").mkdir(parents=True)
        shutil.copy(ROOT / "scripts" / "auto-deploy.sh", self.dir / "scripts")
        _exe(self.dir / "scripts" / "deploy.sh", FAKE_DEPLOY)
        shutil.copy(ROOT / "scripts" / "lib-git.sh", self.dir / "scripts")
        shutil.copy(ROOT / "scripts" / "lib-env.sh", self.dir / "scripts")
        _exe(self.dir / "scripts" / "sync.sh", FAKE_SYNC)
        (self.dir / "COMPOSE_REVISION").write_text("1\n")
        self.data = tmp / "data"
        (tmp / "secrets").mkdir()
        (tmp / "secrets" / "api_token.txt").write_text("tok")
        self.t = tmp / "t"
        self.t.mkdir()
        bin_ = tmp / "bin"
        bin_.mkdir()
        _exe(bin_ / "docker", FAKE_DOCKER)
        _exe(bin_ / "curl", FAKE_CURL)
        self.env = {
            **os.environ, "PATH": f"{bin_}:{os.environ['PATH']}", "T": str(self.t),
            "WA_DATA_DIR": str(self.data), "WA_SECRETS_DIR": str(tmp / "secrets"),
            "NEW_REF": NEW, "NEW_VER": "0.6.0", "RUNNING": "0.5.0", "SWITCH": "true",
            "AUTO_DEPLOY_VERIFY": "true",
        }  # fmt: skip
        self.env.pop("WA_IMAGE", None)

    def make_checkout(self) -> str:
        """Turn the project folder into a git checkout; returns its commit."""
        git = ["git", "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run([*git, "init", "-q", "-b", "main"], cwd=self.dir, check=True)
        subprocess.run([*git, "add", "scripts", "COMPOSE_REVISION"], cwd=self.dir, check=True)
        subprocess.run([*git, "commit", "-qm", "x"], cwd=self.dir, check=True)
        return subprocess.run(
            [*git, "rev-parse", "HEAD"], cwd=self.dir, capture_output=True, text=True, check=True
        ).stdout.strip()

    def dot_env(self, text: str) -> None:
        (self.dir / ".env").write_text(text)

    def run(self, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(self.dir / "scripts" / "auto-deploy.sh"), *args],
            cwd=self.dir, env={**self.env, **env}, capture_output=True, text=True, timeout=60, check=False,
        )  # fmt: skip

    @property
    def calls(self) -> list[str]:
        f = self.t / "calls"
        return f.read_text().splitlines() if f.exists() else []

    @property
    def progress(self) -> list[dict[str, str]]:
        f = self.t / "progress"
        return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []

    @property
    def reports(self) -> list[dict[str, str]]:
        f = self.t / "reports"
        return [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []

    @property
    def dot_env_text(self) -> str:
        return (self.dir / ".env").read_text() if (self.dir / ".env").exists() else ""


@pytest.fixture
def box(tmp_path: Path) -> Box:
    return Box(tmp_path)


def test_switched_off_does_nothing(box: Box) -> None:
    r = box.run(SWITCH="false")
    assert r.returncode == 0 and "switched off" in r.stdout
    assert not any(c.startswith("docker") for c in box.calls) and box.reports == []


def test_api_down_is_an_error_not_a_silent_skip(box: Box) -> None:
    assert box.run(FAKE_API_DOWN="1").returncode == 1


def test_already_on_the_newest_release_reports_unchanged(box: Box) -> None:
    box.dot_env(f"WA_IMAGE={NEW}\n")
    r = box.run(WA_IMAGE=NEW)
    assert r.returncode == 0 and box.reports[-1]["result"] == "unchanged"
    assert not any(c.startswith("deploy") for c in box.calls)


def test_never_installs_an_older_release(box: Box) -> None:
    r = box.run(NEW_VER="0.4.0", RUNNING="0.5.0")
    assert r.returncode == 0 and box.reports[-1]["result"] == "unchanged"
    assert not any(c.startswith("deploy") for c in box.calls)


def test_a_newer_release_is_backed_up_installed_and_reported(box: Box) -> None:
    box.dot_env(f"WA_API_PORT=8010\nWA_IMAGE={OLD}\n")
    r = box.run(WA_IMAGE=OLD)
    assert r.returncode == 0, r.stdout + r.stderr
    deploys = [c for c in box.calls if c.startswith("deploy")]
    assert len(deploys) == 1 and f"WA_IMAGE={NEW}" in deploys[0] and "--skip-backup" in deploys[0]
    assert any("app.backup create" in c for c in box.calls)
    assert f"WA_IMAGE={NEW}" in box.dot_env_text and "WA_API_PORT=8010" in box.dot_env_text
    rep = box.reports[-1]
    assert (
        rep["result"] == "updated"
        and rep["from_version"] == "0.5.0"
        and rep["to_version"] == "0.6.0"
    )


def test_the_signature_check_matches_the_repository_name_in_any_case(box: Box) -> None:
    box.run()
    verify = next(c for c in box.calls if c.startswith("docker run --rm -v"))
    assert (
        "(?i)https://github.com/rpearson-dot/world-assistant/.github/workflows/release.yml@.*"
        in verify
    )


def test_a_bad_signature_is_refused_before_anything_changes(box: Box) -> None:
    r = box.run(FAKE_COSIGN_FAIL="1")
    assert r.returncode == 0 and box.reports[-1]["result"] == "refused"
    assert "signature" in box.reports[-1]["message"]
    assert not any(c.startswith("deploy") or "app.backup" in c for c in box.calls)


def test_a_release_needing_newer_compose_files_is_refused(box: Box) -> None:
    r = box.run(NEW_REV="2")
    assert r.returncode == 0 and box.reports[-1]["result"] == "refused"
    assert "newer compose files" in box.reports[-1]["message"]
    assert not any(c.startswith("deploy") for c in box.calls)


def test_a_failed_backup_changes_nothing(box: Box) -> None:
    r = box.run(FAKE_BACKUP_FAIL="1")
    assert r.returncode == 1 and box.reports[-1]["result"] == "failed"
    assert not any(c.startswith("deploy") for c in box.calls)


def test_a_failed_check_rolls_back_to_the_previous_image(box: Box) -> None:
    box.dot_env(f"WA_IMAGE={OLD}\n")
    r = box.run(WA_IMAGE=OLD, DEPLOY_RESULTS="1,0")
    deploys = [c for c in box.calls if c.startswith("deploy")]
    assert r.returncode == 1 and len(deploys) == 2
    assert f"WA_IMAGE={NEW}" in deploys[0] and f"WA_IMAGE={OLD}" in deploys[1]
    assert box.reports[-1]["result"] == "rolled_back"
    assert box.dot_env_text.strip() == f"WA_IMAGE={OLD}"
    assert not any("alembic downgrade" in c for c in box.calls)  # schema unchanged: no downgrade


def test_rollback_from_a_local_build_removes_the_image_line(box: Box) -> None:
    box.dot_env("WA_API_PORT=8010\n")
    box.run(DEPLOY_RESULTS="1,0")
    deploys = [c for c in box.calls if c.startswith("deploy")]
    assert "WA_IMAGE=" in deploys[0] and f"WA_IMAGE={NEW}" in deploys[0]
    assert deploys[1].startswith("deploy WA_IMAGE= env= ")
    assert "WA_IMAGE" not in box.dot_env_text


def test_a_changed_schema_is_downgraded_before_rolling_back(box: Box) -> None:
    box.dot_env(f"WA_IMAGE={OLD}\n")
    r = box.run(WA_IMAGE=OLD, DEPLOY_RESULTS="1,0", SCHEMA_BEFORE="0013", SCHEMA_AFTER="0014")
    down = [i for i, c in enumerate(box.calls) if "alembic downgrade 0013" in c]
    deploys = [i for i, c in enumerate(box.calls) if c.startswith("deploy")]
    assert r.returncode == 1 and down and deploys[0] < down[0] < deploys[1]
    assert box.reports[-1]["result"] == "rolled_back"


def test_if_the_downgrade_fails_it_stops_and_names_the_backup(box: Box) -> None:
    box.dot_env(f"WA_IMAGE={OLD}\n")
    r = box.run(
        WA_IMAGE=OLD,
        DEPLOY_RESULTS="1,0",
        SCHEMA_BEFORE="0013",
        SCHEMA_AFTER="0014",
        FAKE_DOWNGRADE_FAIL="1",
    )
    deploys = [c for c in box.calls if c.startswith("deploy")]
    assert r.returncode == 1 and len(deploys) == 1
    assert (
        box.reports[-1]["result"] == "failed"
        and "wa-20261021-040000.tar.gz" in box.reports[-1]["message"]
    )


def test_if_the_rollback_also_fails_it_says_so(box: Box) -> None:
    box.dot_env(f"WA_IMAGE={OLD}\n")
    box.run(WA_IMAGE=OLD, DEPLOY_RESULTS="1,1")
    assert (
        box.reports[-1]["result"] == "failed"
        and "wa-20261021-040000.tar.gz" in box.reports[-1]["message"]
    )


def test_dry_run_changes_and_reports_nothing(box: Box) -> None:
    box.dot_env(f"WA_IMAGE={OLD}\n")
    r = box.run("--dry-run", WA_IMAGE=OLD)
    assert r.returncode == 0 and "Dry run" in r.stdout
    assert box.reports == [] and box.dot_env_text.strip() == f"WA_IMAGE={OLD}"
    assert not any(c.startswith("deploy") or "app.backup" in c for c in box.calls)


def test_a_failed_pull_is_reported(box: Box) -> None:
    r = box.run(FAKE_PULL_FAIL="1")
    assert (
        r.returncode == 1
        and box.reports[-1]["result"] == "failed"
        and "logged in" in box.reports[-1]["message"]
    )


def test_a_checkout_moves_to_the_release_tag_after_the_backup_and_before_the_deploy(
    box: Box,
) -> None:
    head = box.make_checkout()
    r = box.run(NEW_REV="9")  # newer compose files are fine: the checkout will bring them
    assert r.returncode == 0, r.stdout + r.stderr
    kinds = [
        c.split()[0] + (" " + c.split()[1] if c.startswith("sync") else "")
        for c in box.calls
        if c.split()[0] in ("sync", "deploy")
    ]
    assert kinds == ["sync v0.6.0", "deploy"]
    backup = next(i for i, c in enumerate(box.calls) if "app.backup create" in c)
    sync = next(i for i, c in enumerate(box.calls) if c.startswith("sync"))
    assert backup < sync
    assert head and box.reports[-1]["result"] == "updated"


def test_a_failed_check_puts_the_project_files_back_before_the_old_image(box: Box) -> None:
    head = box.make_checkout()
    box.dot_env(f"WA_IMAGE={OLD}\n")
    r = box.run(WA_IMAGE=OLD, DEPLOY_RESULTS="1,0")
    syncs = [c for c in box.calls if c.startswith("sync")]
    assert r.returncode == 1 and syncs == ["sync v0.6.0", f"sync {head}"]
    order = [c.split()[0] for c in box.calls if c.split()[0] in ("sync", "deploy")]
    assert order == ["sync", "deploy", "sync", "deploy"]
    assert box.reports[-1]["result"] == "rolled_back"


def test_if_the_files_cannot_be_synced_nothing_is_updated(box: Box) -> None:
    box.make_checkout()
    r = box.run(FAKE_SYNC_FAIL="1")
    assert r.returncode == 1 and box.reports[-1]["result"] == "failed"
    assert not any(c.startswith("deploy") for c in box.calls)


def test_a_dry_run_on_a_checkout_does_not_sync(box: Box) -> None:
    box.make_checkout()
    r = box.run("--dry-run")
    assert "move the project files to v0.6.0" in r.stdout
    assert not any(c.startswith(("sync", "deploy")) for c in box.calls)


def test_every_minute_does_nothing_unless_update_now_was_pressed(box: Box) -> None:
    r = box.run("--if-requested", PENDING="false")
    assert (
        r.returncode == 0
        and r.stdout == ""
        and box.calls == [c for c in box.calls if c.startswith("curl")]
    )
    assert not (box.t / "claims").exists() and box.reports == []
    assert (
        box.run("--if-requested", FAKE_API_DOWN="1").returncode == 0
    )  # the api restarting: try again next minute


def test_update_now_is_claimed_then_runs_like_now_even_switched_off(box: Box) -> None:
    box.dot_env(f"WA_IMAGE={OLD}\n")
    r = box.run("--if-requested", PENDING="true", SWITCH="false", WA_IMAGE=OLD)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (box.t / "claims").read_text().count(
        "claimed"
    ) == 1 and "Update now was pressed" in r.stdout
    assert box.reports[-1]["result"] == "updated" and any(c.startswith("deploy") for c in box.calls)


def test_update_now_claimed_elsewhere_is_left_alone(box: Box) -> None:
    r = box.run("--if-requested", PENDING="true", FAKE_CLAIM_FAIL="1")
    assert (
        r.returncode == 0
        and not any(c.startswith("docker") for c in box.calls)
        and box.reports == []
    )


def test_the_nightly_run_also_refreshes_the_other_containers_but_update_now_does_not(
    box: Box,
) -> None:
    box.dot_env(f"WA_IMAGE={OLD}\n")
    assert box.run(WA_IMAGE=OLD).returncode == 0
    assert (box.t / "infra").read_text().count("infra") == 1
    (box.t / "infra").unlink()
    box.dot_env(f"WA_IMAGE={OLD}\n")
    assert box.run("--now", WA_IMAGE=OLD).returncode == 0 and not (box.t / "infra").exists()
    box.dot_env(f"WA_IMAGE={NEW}\n")
    assert (
        box.run(WA_IMAGE=NEW).returncode == 0 and (box.t / "infra").exists()
    )  # already up to date: still checked


def test_a_staged_update_that_failed_its_checks_leaves_the_old_version_and_its_database(
    box: Box,
) -> None:
    sha = box.make_checkout()
    box.dot_env(f"WA_IMAGE={OLD}\n")
    r = box.run(WA_IMAGE=OLD, DEPLOY_RESULTS="3", SCHEMA_BEFORE="0047", SCHEMA_AFTER="0048", FAKE_WHY="the new api failed: GET /v1/x")
    assert r.returncode == 1, r.stdout + r.stderr
    assert (
        box.reports[-1]["result"] == "rolled_back"
        and "answering throughout" in box.reports[-1]["message"]
    )
    assert "Why: the new api failed: GET /v1/x" in box.reports[-1]["message"]
    assert not any(
        "alembic downgrade" in c for c in box.calls
    )  # the old version runs on the added parts
    assert len([c for c in box.calls if c.startswith("deploy")]) == 1  # nothing to start again
    assert f"WA_IMAGE={OLD}" in box.dot_env_text and any(c == f"sync {sha}" for c in box.calls)


def test_a_staged_update_that_did_not_finish_is_reported_not_undone(box: Box) -> None:
    box.dot_env(f"WA_IMAGE={OLD}\n")
    r = box.run(WA_IMAGE=OLD, DEPLOY_RESULTS="4")
    assert (
        r.returncode == 1
        and box.reports[-1]["result"] == "failed"
        and "is running and answering" in box.reports[-1]["message"]
    )
    assert len([c for c in box.calls if c.startswith("deploy")]) == 1


def test_the_nightly_update_waits_while_the_car_charges(box: Box) -> None:
    r = box.run(HELD="true")
    assert r.returncode == 75 and "Holding the nightly update: the car is charging" in r.stdout
    assert box.reports[-1]["result"] == "held" and not any(
        c.startswith(("docker pull", "deploy")) for c in box.calls
    )
    box.run("--now", HELD="true")  # Update now is not held: you asked for it
    assert box.reports[-1]["result"] != "held"


def _steps(box: Box) -> list[str]:
    return [f"{p.get('step') or p.get('kind') or p['state']}:{p['state']}" for p in box.progress if "version" not in p]


def test_the_update_ticks_its_checklist_in_order(box: Box) -> None:
    r = box.run("--now")
    assert r.returncode == 0, r.stdout + r.stderr
    assert _steps(box) == [
        "update:start", "pull:running", "pull:done", "verify:running", "verify:done", "backup:running",
        "backup:done", "files:skipped", "deploy:running", "deploy:done",
    ]  # fmt: skip


def test_a_bad_signature_stops_the_checklist_at_that_step(box: Box) -> None:
    box.run("--now", FAKE_COSIGN_FAIL="1")
    assert _steps(box)[-2:] == ["verify:running", "verify:failed"]


def test_check_for_updates_installs_nothing_and_posts_what_is_newer(box: Box) -> None:
    r = box.run("--check")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not any(c.startswith("deploy") or "app.backup" in c for c in box.calls)
    assert _steps(box) == ["check:start", "pull:running", "pull:done", "notes:running", "notes:done", "finish:finish"]
    found = next(p for p in box.progress if "version" in p)
    assert found["version"] == "0.6.0" and found["newer"] is True and found["notes_missing"]
    assert box.reports == []  # a check is not an update: it leaves the last-update record alone


def test_update_now_and_the_nightly_run_also_keep_what_the_newest_release_is(box: Box) -> None:
    for args in (["--now"], []):
        box.run(*args)
        assert [p["version"] for p in box.progress if "version" in p][-1] == "0.6.0"
    n = len(box.progress)
    box.run("--dry-run")
    assert len(box.progress) == n


def test_check_when_up_to_date_says_nothing_is_newer(box: Box) -> None:
    box.run("--check", RUNNING="0.6.0")
    assert next(p for p in box.progress if "version" in p)["newer"] is False


def test_a_check_asked_on_the_page_is_run_every_minute_job_style(box: Box) -> None:
    req = '{"asked":"2026-11-30T10:00:00+00:00","claimed":null,"kind":"check","backup":null}'
    box.run("--if-requested", PENDING="true", REQUEST=req)
    assert "check:start" in _steps(box) and not any("app.backup" in c for c in box.calls)


def test_restore_takes_a_safety_copy_stops_the_worker_restores_and_restarts(box: Box) -> None:
    r = box.run("--restore", "wa-20261020-040000-v0.5.0.tar.gz", FAKE_API_SLOW="1")
    assert r.returncode == 0, r.stdout + r.stderr
    calls = [c for c in box.calls if c.startswith("docker compose")]
    order = [next(i for i, c in enumerate(calls) if k in c) for k in ("backup create", "stop worker", "backup restore", "restart api worker")]
    assert order == sorted(order)
    assert box.reports[-1]["result"] == "restored" and "wa-20261021-040000.tar.gz" in box.reports[-1]["message"]
    assert "check:done" in _steps(box)


def test_a_failed_restore_starts_the_worker_again_and_says_nothing_changed(box: Box) -> None:
    box.run("--restore", "wa-20261020-040000-v0.5.0.tar.gz", FAKE_RESTORE_FAIL="1")
    assert any("compose start worker" in c for c in box.calls)
    last = box.reports[-1]
    assert last["result"] == "failed" and "nothing was changed" in last["message"]
    assert not any("restart api worker" in c for c in box.calls)


def test_restore_stops_before_touching_anything_if_the_safety_backup_fails(box: Box) -> None:
    box.run("--restore", "wa-20261020-040000-v0.5.0.tar.gz", FAKE_BACKUP_FAIL="1")
    assert not any("stop worker" in c or "backup restore" in c for c in box.calls)
    assert box.reports[-1]["result"] == "failed"


def test_a_restore_asked_on_the_page_names_its_backup(box: Box) -> None:
    req = '{"asked":"x","claimed":null,"kind":"restore","backup":"wa-20261020-040000-v0.5.0.tar.gz"}'
    box.run("--if-requested", PENDING="true", REQUEST=req)
    assert any("backup restore wa-20261020-040000-v0.5.0.tar.gz" in c for c in box.calls)


# --- "apply": settings chosen in the app that need the server's files (Logs > Sending) --------------------------

APPLY = '{"asked":"2026-12-05T18:00:00+00:00","claimed":null,"kind":"apply","backup":null}'


def _compose(box: Box) -> str:
    return next((x.split("=", 1)[1] for x in box.dot_env_text.splitlines() if x.startswith("COMPOSE_FILE=")), "")


def test_apply_switches_the_other_containers_logs_on_and_restarts_only_them(box: Box) -> None:
    box.dot_env("COMPOSE_FILE=docker-compose.yml:docker-compose.mqtt.yml\n")
    r = box.run("--if-requested", PENDING="true", REQUEST=APPLY, LOGGING="true", SWITCH="false")
    assert r.returncode == 0, r.stdout + r.stderr
    assert _compose(box) == "docker-compose.yml:docker-compose.mqtt.yml:docker-compose.logging.yml"
    up = [c for c in box.calls if c.startswith("docker compose up")]
    assert up and up[0].endswith("wa-logs wa-db wa-redis wa-proxy")  # those, and nothing else, even with updates off
    assert not any("deploy WA_IMAGE" in c or c.startswith("docker pull") for c in box.calls)
    assert (box.data / "logs").is_dir()  # the provided server's folder, handed over too
    assert box.progress[0] == {"kind": "apply", "state": "start"} and box.progress[-1]["note"] == "applied"


def test_apply_switches_them_off_and_leaves_the_other_files_alone(box: Box) -> None:
    box.dot_env("WA_X=1\nCOMPOSE_FILE=docker-compose.yml:docker-compose.logging.yml:docker-compose.graph.yml\n")
    box.run("--if-requested", PENDING="true", REQUEST=APPLY, LOGGING="false")
    assert _compose(box) == "docker-compose.yml:docker-compose.graph.yml"
    assert "WA_X=1" in box.dot_env_text


def test_apply_with_nothing_to_change_says_so(box: Box) -> None:
    box.dot_env("COMPOSE_FILE=docker-compose.yml\n")
    box.run("--if-requested", PENDING="true", REQUEST=APPLY, LOGGING="false")
    assert _compose(box) == "docker-compose.yml"
    assert any(p.get("note") == "already as chosen" for p in box.progress)


def test_apply_changes_nothing_when_the_api_does_not_say_what(box: Box) -> None:
    box.dot_env("COMPOSE_FILE=docker-compose.yml\n")
    r = box.run("--if-requested", PENDING="true", REQUEST=APPLY, FAKE_SERVER_FAIL="1")
    assert r.returncode != 0
    assert _compose(box) == "docker-compose.yml"
    assert not any(c.startswith("docker compose up") for c in box.calls)


def test_compose_with_keeps_order_and_refuses_odd_names() -> None:
    def cw(*args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", "-c", f'. "{ROOT}/scripts/lib-env.sh"; compose_with "$@"', "_", *args],
            capture_output=True, text=True, check=False,
        )  # fmt: skip

    assert cw("docker-compose.mqtt.yml:docker-compose.yml", "docker-compose.logging.yml", "on").stdout == (
        "docker-compose.yml:docker-compose.mqtt.yml:docker-compose.logging.yml"
    )
    assert cw("", "docker-compose.logging.yml", "off").stdout == "docker-compose.yml"
    for bad in ("../x.yml", "docker-compose.yml.bak", "evil", "docker-compose.a/b.yml"):
        assert cw("docker-compose.yml", bad, "on").returncode == 2


FAKE_ROLL_DOCKER = r"""#!/usr/bin/env bash
echo "docker $*" >> "$T/calls"
case "$*" in
  "exec wa-api-next python -m app.smoke") printf '%b' "$NEW_SMOKE"; ! printf '%b' "$NEW_SMOKE" | grep -q '^FAIL' ;;
  "compose exec -T api python -m app.smoke") printf '%b' "$OLD_SMOKE"; ! printf '%b' "$OLD_SMOKE" | grep -q '^FAIL' ;;
  "exec wa-api-next python -c import json"*) echo 0 ;;
  "exec wa-api-next python -c"*) echo 0.6.0 ;;
  "inspect"*) echo healthy ;;
  "compose ps -q"*) echo abc ;;
  "compose exec -T wa-proxy"*) cat > /dev/null ;;
esac
"""
BAD = "FAIL GET /v1/bigevents/venues  (HTTP 500 Internal Server Error)\\n"


def _roll(tmp_path: Path, new: str, old: str) -> tuple[int, str, str, str]:
    """scripts/rollout.sh with a pretend docker: (exit code, output, why it went back, the docker calls)."""
    (tmp_path / "scripts").mkdir()
    (tmp_path / "bin").mkdir()
    shutil.copy(ROOT / "scripts" / "rollout.sh", tmp_path / "scripts")
    _exe(tmp_path / "bin" / "docker", FAKE_ROLL_DOCKER)
    _exe(tmp_path / "bin" / "sleep", "#!/bin/sh\n")
    why = tmp_path / "why"
    env = {**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "T": str(tmp_path), "COMPOSE_PROJECT_NAME": "wa", "NEW_SMOKE": new, "OLD_SMOKE": old,
           "WA_CANARY_S": "0", "WA_KEEP_S": "0", "WA_WHY_FILE": str(why)}  # fmt: skip
    r = subprocess.run(["bash", "scripts/rollout.sh"], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60, check=False)
    return r.returncode, r.stdout + r.stderr, why.read_text() if why.exists() else "", (tmp_path / "calls").read_text()


def test_a_new_version_that_breaks_a_check_goes_back_and_says_which(tmp_path: Path) -> None:
    code, _out, why, _calls = _roll(tmp_path, "ok   page /home\\n" + BAD, "ok   GET /v1/bigevents/venues  (HTTP 200)\\n")
    assert code == 3 and why == "the new api failed: GET /v1/bigevents/venues"


def test_a_fault_the_running_version_has_too_does_not_keep_the_update_out(tmp_path: Path) -> None:
    code, out, why, calls = _roll(tmp_path, BAD, BAD)
    assert code == 0 and "so they are not new: going on" in out and why == "" and "compose up -d --no-deps --no-build api worker" in calls
    other = tmp_path / "other"
    other.mkdir()
    code, _out, why, _calls = _roll(other, BAD + "FAIL page /home  (HTTP 500)\\n", BAD)
    assert code == 3 and why == "the new api failed: page /home"


def test_the_running_version_is_not_checked_when_the_new_one_passes(tmp_path: Path) -> None:
    code, _out, _why, calls = _roll(tmp_path, "ok   page /home\\n", "")
    assert code == 0 and "compose exec -T api python -m app.smoke" not in calls
