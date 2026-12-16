#!/usr/bin/env python3
"""The bundled Ollama's model runner: downloads and checks the models chosen on the Inbox page (app/modules/inbox/
models.py). It runs in the updater container, which drives Docker, and takes its work from World Assistant's API:

    GET  /v1/inbox/models/runner/next           the job waiting, if any
    POST /v1/inbox/models/runner/{id}/done      {"ok": ..., "log": ...}

A job: the names written to .env (WA_OLLAMA_MODEL, WA_OLLAMA_VISION_MODEL); ollama-pull run again (it downloads only
through the allowlisted proxy), then model-check (no network: digests, GGUF header, templates); Ollama started if the
check passed. A download can take a long time, so `once` hands the job to a background run of itself and returns at
once: the updater's minute loop (scripts/updater.sh) is never held up. A lock file keeps it to one at a time.

Standard library only (the updater image adds python3).

    python3 scripts/model-runner.py once
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

API = os.environ.get("AUTO_DEPLOY_API", "http://wa-proxy:8000").rstrip("/")
SECRETS = Path(os.environ.get("WA_SECRETS_DIR", "/mnt/user/appdata/world-assistant/secrets"))
DATA = Path(os.environ.get("WA_DATA_DIR", "/mnt/user/appdata/world-assistant"))
PROJECT = Path(__file__).resolve().parent.parent
NAME = re.compile(r"^(?!/)(?!.*//)(?!.*\.\.)[A-Za-z0-9._:/-]{1,200}$")
PULL_S = 3600
CHECK_S = 900


def api(method: str, path: str, body: Any = None) -> Any:
    token = (SECRETS / "api_token.txt").read_text().strip()
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})  # fmt: skip
    with urllib.request.urlopen(req, timeout=60) as r:  # nosec B310 - World Assistant's own address, http(s) only
        return json.loads(r.read() or b"null")


def set_env(path: Path, values: dict[str, str]) -> None:
    """Set keys in .env, keeping every other line as it is."""
    lines = path.read_text().splitlines() if path.exists() else []
    seen: set[str] = set()
    out = []
    for line in lines:
        key = line.split("=", 1)[0].strip()
        if key in values:
            out.append(f"{key}={values[key]}")
            seen.add(key)
        else:
            out.append(line)
    out += [f"{k}={v}" for k, v in values.items() if k not in seen]
    tmp = path.with_suffix(".tmp")
    tmp.write_text("\n".join(out) + "\n")
    os.replace(tmp, path)


ENV: dict[str, str] = {}  # the new names: the updater read .env when it started, and its copy would win over the file


def compose(*args: str, timeout: int = 600) -> tuple[int, str]:
    r = subprocess.run(["docker", "compose", *args], cwd=PROJECT, capture_output=True, text=True, timeout=timeout, check=False,  # nosec B603 B607
                       env={**os.environ, **ENV})  # fmt: skip
    return r.returncode, (r.stdout + r.stderr)[-4000:]


def wait(service: str, timeout: int) -> tuple[int, str]:
    """A one-off service run to its end: its exit code and the end of its log."""
    code, cid = compose("ps", "-aq", service)
    cid = cid.strip().splitlines()[-1] if code == 0 and cid.strip() else ""
    if not cid:
        return 1, f"{service} did not start"
    r = subprocess.run(["docker", "wait", cid], capture_output=True, text=True, timeout=timeout, check=False)  # nosec B603 B607
    _, log = compose("logs", "--no-color", "--tail", "30", service)
    try:
        return int(r.stdout.strip() or "1"), log
    except ValueError:
        return 1, log


def run(job: dict[str, Any]) -> dict[str, Any]:
    text_model, vision = str(job.get("text") or ""), str(job.get("vision") or "")
    if not NAME.fullmatch(text_model) or (vision and not NAME.fullmatch(vision)):
        return {"ok": False, "log": "not a model name"}
    log = [f"Models: {text_model}" + (f" and {vision}" if vision else "")]
    ENV.update({"WA_OLLAMA_MODEL": text_model, "WA_OLLAMA_VISION_MODEL": vision})
    set_env(PROJECT / ".env", ENV)
    for service, limit in (("ollama-pull", PULL_S), ("model-check", CHECK_S)):
        code, out = compose("up", "-d", "--no-deps", "--force-recreate", *(["model-proxy"] if service == "ollama-pull" else []), service)
        if code != 0:
            return {"ok": False, "log": "\n".join([*log, f"{service} could not start:", out])}
        code, out = wait(service, limit)
        log += [f"{service}: {'done' if code == 0 else 'FAILED'}", out]
        if code != 0:
            return {"ok": False, "log": "\n".join(log)}
    code, out = compose("up", "-d", "--no-deps", "ollama")
    log.append("ollama: " + ("running" if code == 0 else "did not start: " + out))
    return {"ok": code == 0, "log": "\n".join(log)}


def once() -> int:
    """Start the waiting job in the background (if none is running) and return straight away."""
    lock = DATA / "model-runner.lock"
    if lock.exists():
        try:
            os.kill(int(lock.read_text().strip() or "0"), 0)
            return 0  # one is running
        except (ValueError, ProcessLookupError, PermissionError):
            lock.unlink(missing_ok=True)
    job = api("GET", "/v1/inbox/models/runner/next")
    if not job:
        return 0
    with open(DATA / "model-runner.log", "a") as out:
        p = subprocess.Popen([sys.executable, __file__, "run", json.dumps(job)], stdout=out, stderr=out, start_new_session=True)  # nosec B603
    lock.write_text(str(p.pid))
    return 1


def background(job: dict[str, Any]) -> None:
    try:
        result = run(job)
    except Exception as exc:  # noqa: BLE001 - reported back, never left hanging
        result = {"ok": False, "log": f"{type(exc).__name__}: {exc}"[:500]}
    finally:
        (DATA / "model-runner.lock").unlink(missing_ok=True)
    print(result["log"])
    api("POST", f"/v1/inbox/models/runner/{job['id']}/done", result)


if __name__ == "__main__":
    if sys.argv[1:] == ["once"]:
        try:
            once()
        except Exception as exc:  # noqa: BLE001 - the updater's loop carries on
            print(f"model runner: {exc}", file=sys.stderr)
    elif len(sys.argv) == 3 and sys.argv[1] == "run":
        background(json.loads(sys.argv[2]))
    else:
        print(__doc__)
