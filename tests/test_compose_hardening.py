"""The compose files keep their promises: nothing privileged, nothing on the host's network or process space, and the
Docker socket reaches only the updater (which exists to run Docker). A new exception has to be named here, on purpose."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
FILES = sorted(ROOT.glob("docker-compose*.yml"))
SOCKET_ALLOWED = {("docker-compose.yml", "wa-updater")}
CAPS_ALLOWED = {  # test containers need these to start Postgres and Samba as their own users
    ("docker-compose.tests.yml", "wa-test-db"),
    ("docker-compose.tests.yml", "wa-test-smb"),
}


def _services():
    for f in FILES:
        for name, svc in (yaml.safe_load(f.read_text()).get("services") or {}).items():
            yield f.name, name, svc or {}


@pytest.mark.parametrize(
    ("file", "name", "svc"), list(_services()), ids=lambda v: v if isinstance(v, str) else ""
)
def test_no_service_asks_for_more_than_it_needs(file: str, name: str, svc: dict) -> None:
    where = f"{file}:{name}"
    assert not svc.get("privileged"), f"{where} is privileged"
    assert svc.get("network_mode") != "host", f"{where} shares the host's network"
    assert svc.get("pid") != "host" and svc.get("ipc") != "host", (
        f"{where} shares the host's processes"
    )
    assert not svc.get("devices"), f"{where} is given host devices"
    mounts = [str(v) for v in (svc.get("volumes") or [])]
    if any("docker.sock" in m for m in mounts):
        assert (file, name) in SOCKET_ALLOWED, f"{where} mounts the Docker socket"
    if svc.get("cap_add"):
        assert (file, name) in CAPS_ALLOWED, f"{where} adds capabilities {svc['cap_add']}"
        assert "ALL" in [c.upper() for c in svc.get("cap_drop") or []], (
            f"{where} adds caps without dropping ALL first"
        )


def test_there_are_compose_files_to_check() -> None:
    assert len(FILES) >= 3


def test_world_assistant_containers_are_hardened_by_default() -> None:
    """Every container from World Assistant's own image runs with no capabilities and cannot gain privileges, without
    any extra file; the updater cannot gain privileges either (docs/security.md)."""
    base = yaml.safe_load((Path(__file__).resolve().parent.parent / "docker-compose.yml").read_text())
    ours = [n for n, s in base["services"].items() if "WA_IMAGE" in str(s.get("image", ""))]
    assert {"api", "worker", "migrate"} <= set(ours)
    for n in ours:
        s = base["services"][n]
        assert s.get("cap_drop") == ["ALL"], n
        assert "no-new-privileges:true" in s.get("security_opt", []), n
        assert not s.get("cap_add") and s.get("user") in (None, "10001:10001"), n
    assert "no-new-privileges:true" in base["services"]["wa-updater"].get("security_opt", [])
