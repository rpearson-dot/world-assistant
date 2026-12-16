"""scripts/setup.sh, driven with typed answers in a scratch copy of the project (it never starts anything here)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
KEYS = 0  # setup.sh no longer asks for keys: they come from the module checklist once the stack runs (app/setup_cli.py)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    (tmp_path / "scripts").mkdir()
    for name in ("setup.sh", "init-secrets.sh"):
        shutil.copy(ROOT / "scripts" / name, tmp_path / "scripts" / name)
    shutil.copy(ROOT / ".env.example", tmp_path / ".env.example")
    return tmp_path


def run(project: Path, answers: list[str], env_extra: dict[str, str] | None = None) -> str:
    import os

    r = subprocess.run(["bash", "scripts/setup.sh", "--no-start"], cwd=project, input="\n".join(answers) + "\n",
                       capture_output=True, text=True, timeout=60, check=False, env={**os.environ, **(env_extra or {})})  # fmt: skip
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout + r.stderr


def env(project: Path) -> dict[str, str]:
    out = {}
    for line in (project / ".env").read_text().splitlines():
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k] = v
    return out


def test_a_new_install_with_the_bundled_broker(project: Path) -> None:
    keys = [""] * KEYS
    run(project, ["", "", "", "2", "", "n", "n", "n", "n", "n", "n", "n", "n", "n", "n", "n", "", *keys])
    e = env(project)
    assert (
        e["WA_DATA_DIR"] == "./data"
        and e["WA_SECRETS_DIR"] == "./secrets"
        and e["WA_API_PORT"] == "8010"
    )
    assert e["WA_MQTT_HOST"] == "wa-mqtt" and e["WA_MQTT_USER"] == "wa"
    assert e["COMPOSE_FILE"] == "docker-compose.yml:docker-compose.mqtt.yml"
    s = project / "secrets"
    assert len((s / "mqtt_password.txt").read_text()) >= 32  # generated for the bundled broker
    assert (s / "api_token.txt").read_text()
    assert (project / "data" / "backups").is_dir()


def test_running_it_again_keeps_everything(project: Path) -> None:
    keys = [""] * KEYS
    run(project, ["", "", "9000", "2", "", "y", "y", "n", "y", "n", "n", "n", "n", "n", "n", "n", "", "ts-key", *keys])
    before, token = env(project), (project / "secrets" / "api_token.txt").read_text()
    run(project, ["", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", *([""] * KEYS)])
    assert env(project) == before and before["WA_API_PORT"] == "9000"
    assert before["COMPOSE_FILE"] == (
        "docker-compose.yml:docker-compose.mqtt.yml:docker-compose.routing.yml:docker-compose.graph.yml"
        ":docker-compose.tailscale.yml"
    )
    assert before["WA_GRAPH_ENABLED"] == "true"
    assert (project / "secrets" / "tailscale_authkey.txt").read_text() == "ts-key"
    assert (project / "secrets" / "api_token.txt").read_text() == token


def test_your_own_broker_or_none(project: Path) -> None:
    run(
        project,
        [
            "",
            "",
            "",
            "1",
            "192.168.1.10",
            "",
            "mqttuser",
            "n",
            "n",
            "n",
            "n",
            "n",
            "n",
            "n",
            "n",
            "n",
            "n",
            "n",
            "",
            "broker-pw",
            *([""] * KEYS),
        ],
    )
    e = env(project)
    assert (e["WA_MQTT_HOST"], e["WA_MQTT_PORT"], e["WA_MQTT_USER"]) == (
        "192.168.1.10",
        "1883",
        "mqttuser",
    )
    assert e["COMPOSE_FILE"] == "docker-compose.yml"
    assert (project / "secrets" / "mqtt_password.txt").read_text() == "broker-pw"
    run(project, ["", "", "", "3", "n", "n", "n", "n", "n", "n", "n", "n", "n", "n", "n", "", *([""] * KEYS)])
    assert env(project)["WA_MQTT_HOST"] == ""


def test_other_overlays_are_kept(project: Path) -> None:
    shutil.copy(project / ".env.example", project / ".env")
    with (project / ".env").open("a") as f:
        f.write(
            "COMPOSE_FILE=docker-compose.yml:docker-compose.vault.yml:docker-compose.mqtt.yml\n"
        )
    run(project, ["", "", "", "3", "n", "n", "n", "n", "n", "n", "n", "n", "n", "n", "n", "", *([""] * KEYS)])
    assert env(project)["COMPOSE_FILE"] == "docker-compose.yml:docker-compose.vault.yml"


def test_keys_can_live_in_your_own_vault_or_key_manager(project: Path) -> None:
    run(
        project,
        [
            "",
            "",
            "",
            "3",
            "n",
            "n",
            "n",
            "n",
            "n",
            "n",
            "n",
            "n",
            "n",
            "n",
            "n",
            "3",
            "https://vault.lan:8200",
            *([""] * KEYS),
        ],
    )
    e = env(project)
    assert e["WA_SECRETS_BACKEND"] == "vault" and e["WA_VAULT_ADDR"] == "https://vault.lan:8200"
    assert e["COMPOSE_FILE"] == "docker-compose.yml:docker-compose.vault.yml"
    run(
        project,
        [
            "",
            "",
            "",
            "3",
            "n",
            "n",
            "n",
            "n",
            "n",
            "n",
            "n",
            "n",
            "n",
            "n",
            "n",
            "4",
            "op read op://Home/{name}/credential",
            *([""] * KEYS),
        ],
    )
    e = env(project)
    again = run(
        project, ["", "", "", "3", "n", "n", "n", "n", "n", "n", "n", "n", "n", "n", "n", "4", "", *([""] * KEYS)]
    )  # Enter keeps it, quotes and all
    assert (
        "single quote" not in again
        and env(project)["WA_SECRETS_COMMAND"] == e["WA_SECRETS_COMMAND"]
    )
    assert (
        e["WA_SECRETS_BACKEND"] == "command"
        and e["WA_SECRETS_COMMAND"] == "'op read op://Home/{name}/credential'"
    )


def test_the_bundled_openbao_is_set_up_after_the_stack_starts(project: Path) -> None:
    text = run(project, ["", "", "", "3", "n", "n", "n", "n", "n", "n", "n", "n", "n", "n", "n", "2", *([""] * KEYS)])
    assert "scripts/openbao.sh setup" in text and env(project)["WA_SECRETS_BACKEND"] == "files"


def test_shopping_adds_kitchenowl_with_its_own_tailscale_key_and_the_supermarket_service(
    project: Path,
) -> None:
    # broker: none; routing, graph, tailscale: no; KitchenOwl: yes, the tailnet; supermarket: yes; key files; KitchenOwl's key
    run(
        project,
        [
            "",
            "",
            "",
            "3",
            "n",
            "n",
            "n",
            "n",
            "y",
            "tail1234.ts.net",
            "y",
            "n",
            "n",
            "n",
            "n",
            "n",
            "",
            "ko-key",
            *([""] * KEYS),
        ],
    )
    e = env(project)
    assert (
        e["COMPOSE_FILE"]
        == "docker-compose.yml:docker-compose.kitchenowl.yml:docker-compose.supermarket.yml"
    )
    assert e["WA_TAILNET"] == "tail1234.ts.net"
    s = project / "secrets"
    assert (s / "kitchenowl_tailscale_authkey.txt").read_text() == "ko-key"
    assert (
        len((s / "kitchenowl_jwt_secret.txt").read_text()) >= 32
        and len((s / "supermarket_api_token.txt").read_text()) >= 32
    )
    assert (project / "data" / "supermarket").is_dir()
    run(project, ["", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", *([""] * KEYS)])  # again: kept
    assert env(project)["COMPOSE_FILE"] == e["COMPOSE_FILE"]


def test_pocket_id_gets_its_own_tailscale_key_and_encryption_key(project: Path) -> None:
    # broker: none; the five optional overlays before it: no; Pocket ID: yes, the tailnet; Ollama: no; key files
    run(project, ["", "", "", "3", "n", "n", "n", "n", "n", "n", "y", "tail1234.ts.net", "n", "n", "n", "n", "", "pid-key", *([""] * KEYS)])
    e = env(project)
    assert e["COMPOSE_FILE"] == "docker-compose.yml:docker-compose.pocketid.yml" and e["WA_TAILNET"] == "tail1234.ts.net"
    s = project / "secrets"
    assert (s / "pocketid_tailscale_authkey.txt").read_text() == "pid-key"
    assert len((s / "pocketid_encryption_key.txt").read_text()) >= 32


def _direct_path(mnt: Path, path: str) -> str:
    fn = (ROOT / "scripts" / "setup.sh").read_text().split("direct_path() {", 1)[1].split("\n}\n", 1)[0]
    script = "direct_path() {" + fn + "\n}\ndirect_path \"$1\""
    r = subprocess.run(["bash", "-c", script, "x", path], env={"WA_MNT": str(mnt), "PATH": "/usr/bin:/bin"},
                       capture_output=True, text=True, check=True)  # fmt: skip
    return r.stdout


def test_ollama_is_offered_with_its_model_and_folder(project: Path) -> None:
    # broker: none; the six optional overlays before it: no; Ollama: yes, a bigger model; key files
    run(project, ["", "", "", "3", "n", "n", "n", "n", "n", "n", "n", "y", "n", "n", "n", "", *([""] * KEYS)])
    e = env(project)
    assert e["COMPOSE_FILE"] == "docker-compose.yml:docker-compose.ollama.yml" and e["WA_OLLAMA_MODEL"] == "phi4-mini"
    assert "WA_OLLAMA_VISION_MODEL" not in e  # chosen on the Inbox page
    assert e["WA_OLLAMA_DATA_DIR"].endswith("/ollama") and Path(e["WA_OLLAMA_DATA_DIR"]).is_dir()


def test_pocket_ids_database_goes_on_the_pools_own_path(tmp_path: Path) -> None:
    """SQLite on Unraid's merged /mnt/user view can be corrupted; a folder on one pool gets that pool's path."""
    (tmp_path / "user/appdata/wa/pocket-id").mkdir(parents=True)
    (tmp_path / "cache/appdata/wa/pocket-id").mkdir(parents=True)
    assert _direct_path(tmp_path, f"{tmp_path}/user/appdata/wa/pocket-id") == f"{tmp_path}/cache/appdata/wa/pocket-id"
    (tmp_path / "disk1/appdata/wa/pocket-id").mkdir(parents=True)  # now on two: stays on the merged view
    assert _direct_path(tmp_path, f"{tmp_path}/user/appdata/wa/pocket-id") == f"{tmp_path}/user/appdata/wa/pocket-id"
    assert _direct_path(tmp_path, "/srv/wa/pocket-id") == "/srv/wa/pocket-id"  # not Unraid: unchanged


def test_the_archive_and_the_scanner_are_offered(project: Path) -> None:
    # broker: none; the seven optional overlays before them: no; the archive: yes, the tailnet, where the documents live;
    # the scanner: yes, a bad then a good printer address, this server's address; key files; the archive's auth key
    run(project, ["", "", "", "3", "n", "n", "n", "n", "n", "n", "n", "n", "y", "tail1234.ts.net", "", "y", "a printer!",
                  "192.168.1.30", "192.168.1.5", "n", "", "pl-key", *([""] * KEYS)])  # fmt: skip
    e = env(project)
    assert e["COMPOSE_FILE"] == "docker-compose.yml:docker-compose.paperless.yml:docker-compose.scanner.yml"
    assert (e["WA_SCAN_PRINTER"], e["WA_SCAN_HOST"], e["WA_TAILNET"]) == ("192.168.1.30", "192.168.1.5", "tail1234.ts.net")
    assert e["WA_PAPERLESS_MEDIA_DIR"].endswith("/paperless/media") and Path(e["WA_PAPERLESS_DATA_DIR"]).is_dir()
    assert (project / "data" / "scans").is_dir()
    s = project / "secrets"
    assert (s / "paperless_tailscale_authkey.txt").read_text() == "pl-key"
    assert len((s / "paperless_admin_password.txt").read_text()) >= 32 and len((s / "paperless_secret_key.txt").read_text()) >= 32
    # again, keeping everything: each overlay once
    run(project, ["", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", *([""] * KEYS)])
    assert env(project)["COMPOSE_FILE"] == e["COMPOSE_FILE"]


def test_the_archive_can_sign_in_with_pocket_id(project: Path) -> None:
    # broker none; six overlays no; Pocket ID yes (tailnet); Ollama no; the archive yes (tailnet kept, documents
    # folder kept), signing in with Pocket ID yes, a bad then a good client ID; scanner no; key files; the archive's
    # auth key, a bad then a good client secret; Pocket ID's auth key
    run(project, ["", "", "", "3", "n", "n", "n", "n", "n", "n", "y", "tail1234.ts.net", "n", "y", "", "", "y", "bad id!", "paperless-client",
                  "n", "n", "", "pl-key", "no good!", "s3cret-XYZ", "pid-key", *([""] * KEYS)])  # fmt: skip
    import json as _json

    got = _json.loads((project / "secrets" / "paperless_oidc.txt").read_text())
    app = got["openid_connect"]["APPS"][0]
    assert (app["provider_id"], app["client_id"], app["secret"]) == ("pocketid", "paperless-client", "s3cret-XYZ")
    assert app["settings"]["server_url"] == "https://id.tail1234.ts.net"
    # again, keeping everything: the client is kept
    run(project, ["", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", *([""] * KEYS)])
    assert _json.loads((project / "secrets" / "paperless_oidc.txt").read_text())["openid_connect"]["APPS"][0]["secret"] == "s3cret-XYZ"
    # turned off: no provider
    run(project, ["", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "n", "", "", "", "", "", "", "", *([""] * KEYS)])
    assert (project / "secrets" / "paperless_oidc.txt").read_text() == "{}"



def test_the_off_site_backup_connects_onedrive_and_a_pc(project: Path, tmp_path: Path) -> None:
    # a pretend Microsoft Graph: the drive the sign-in can reach
    graph = tmp_path / "graph"
    (graph / "me").mkdir(parents=True)
    (graph / "me" / "drive").write_text('{"@odata.context":"x","id":"abc123DRIVE","driveType":"personal","owner":{"user":{"id":"u1"}}}')
    token = '{"access_token":"EwB-access","token_type":"Bearer","refresh_token":"M.R3-refresh","expiry":"2026-12-16T19:00:00Z"}'
    # broker none; the ten optional overlays no; off-site yes; the PC yes, a bad then a good address, the share, the
    # account; key files; the OneDrive sign-in; the PC's password
    out = run(project, ["", "", "", "3", "n", "n", "n", "n", "n", "n", "n", "n", "n", "n", "y", "y", "bad host!", "192.168.1.20", "Backups",
                        "person-a", "", token, "pc-pass", *([""] * KEYS)], {"WA_GRAPH_URL": graph.as_uri()})  # fmt: skip
    e = env(project)
    assert e["COMPOSE_FILE"] == "docker-compose.yml:docker-compose.offsite.yml"
    assert (e["WA_OFFSITE_PC_HOST"], e["WA_OFFSITE_PC_SHARE"], e["WA_OFFSITE_PC_USER"]) == ("192.168.1.20", "Backups", "person-a")
    conf = (project / "data" / "offsite" / "config" / "rclone.conf").read_text()
    assert conf == f"[onedrive]\ntype = onedrive\ntoken = {token}\ndrive_id = abc123DRIVE\ndrive_type = personal\n"
    s = project / "secrets"
    assert (s / "offsite_pc_password.txt").read_text() == "pc-pass" and len((s / "offsite_restic_password.txt").read_text()) >= 32
    assert "OneDrive connected (personal)" in out and "password manager" in out
    # again, keeping everything: the OneDrive login is kept
    run(project, [""] * 30 + [""] * KEYS, {"WA_GRAPH_URL": graph.as_uri()})
    assert (project / "data" / "offsite" / "config" / "rclone.conf").read_text() == conf
