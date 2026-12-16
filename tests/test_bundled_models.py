"""The bundled Ollama's models chosen on the Inbox page: a job for the updater's model runner, which writes the names to
.env, downloads through the proxy, checks, and reports; on success the new models are the ones in use."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from app.modules.inbox import models
from tests.test_inbox import _people, db  # noqa: F401 - db is a fixture

ROOT = Path(__file__).resolve().parent.parent


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("model_runner", ROOT / "scripts" / "model-runner.py")
    mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(mod)  # type: ignore[union-attr]
    return mod


def test_model_names() -> None:
    assert models.valid("phi4-mini") and models.valid("hf.co/owner/repo:Q4_K_M") and models.valid("granite3.2-vision:2b")
    for bad in ("", "a b", "/etc/passwd", "a//b", "../x", "x;rm", "a$(b)"):
        assert not models.valid(bad), bad


def test_the_runner_writes_env_pulls_checks_and_starts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    R = _runner()
    (tmp_path / ".env").write_text("# mine\nWA_OLLAMA_MODEL=phi4-mini\nCOMPOSE_PROFILES=updater\n")
    monkeypatch.setattr(R, "PROJECT", tmp_path)
    calls: list[tuple[str, ...]] = []
    monkeypatch.setattr(R, "compose", lambda *a, **k: (calls.append(a), (0, ""))[1])
    exits = {"ollama-pull": 0, "model-check": 0}
    monkeypatch.setattr(R, "wait", lambda svc, limit: (exits[svc], f"{svc} log"))
    got = R.run({"id": "j1", "text": "qwen3:4b", "vision": "granite3.2-vision:2b"})
    assert got["ok"] and "model-check: done" in got["log"]
    assert (tmp_path / ".env").read_text() == "# mine\nWA_OLLAMA_MODEL=qwen3:4b\nCOMPOSE_PROFILES=updater\nWA_OLLAMA_VISION_MODEL=granite3.2-vision:2b\n"
    assert calls == [("up", "-d", "--no-deps", "--force-recreate", "model-proxy", "ollama-pull"),
                     ("up", "-d", "--no-deps", "--force-recreate", "model-check"), ("up", "-d", "--no-deps", "ollama")]  # fmt: skip
    assert R.ENV == {"WA_OLLAMA_MODEL": "qwen3:4b", "WA_OLLAMA_VISION_MODEL": "granite3.2-vision:2b"}  # wins over the updater's old copy
    exits["model-check"] = 1
    got = R.run({"id": "j2", "text": "qwen3:4b", "vision": ""})
    assert not got["ok"] and "model-check: FAILED" in got["log"]
    assert not R.run({"id": "j3", "text": "x;rm -rf /", "vision": ""})["ok"]


def test_choosing_models_on_the_page(db: str, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    from fastapi import FastAPI
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.auth import require_token
    from app.modules.inbox import api as A
    from app.modules.inbox import pipeline as P

    s = SimpleNamespace(ollama_url="http://ollama:11434", ollama_model="phi4-mini", ollama_vision_model="", local_tz="Europe/London")
    monkeypatch.setattr(models, "get_settings", lambda: s)

    async def go() -> None:
        engine = create_async_engine(db)
        app = FastAPI()
        app.state.engine = engine
        app.include_router(A.router)
        app.dependency_overrides[require_token] = lambda: None
        try:
            async with engine.begin() as conn:
                await conn.run_sync(_people)
            await P.save_settings(engine, {**P.DEFAULTS, "ai": {**P.DEFAULTS["ai"], "kind": "ollama"}})
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
                st = (await c.get("/v1/inbox/models")).json()
                assert (st["bundled"], st["text"], st["vision"], st["job"]) == (True, "phi4-mini", "", None)
                assert (await c.post("/v1/inbox/models", json={"text": "a b"})).status_code == 409
                r = await c.post("/v1/inbox/models", json={"text": "phi4-mini", "vision": "granite3.2-vision:2b"})
                assert r.status_code == 202 and r.json()["state"] == "waiting"
                assert (await c.post("/v1/inbox/models", json={"text": "phi4-mini"})).status_code == 409  # one at a time
                job = (await c.get("/v1/inbox/models/runner/next")).json()
                assert job == {"id": r.json()["id"], "text": "phi4-mini", "vision": "granite3.2-vision:2b"}
                assert (await c.get("/v1/inbox/models/runner/next")).json() is None
                assert (await c.get("/v1/inbox/models")).json()["job"]["state"] == "running"
                await c.post(f"/v1/inbox/models/runner/{job['id']}/done", json={"ok": True, "log": "model-check: done"})
                st = await P.settings(engine)
                assert (st["ai"]["model"], st["ai"]["vision"]["kind"], st["ai"]["vision"]["model"]) == ("phi4-mini", "ollama", "granite3.2-vision:2b")
                assert (await c.get("/v1/inbox/models")).json()["vision"] == "granite3.2-vision:2b"
                # a failed check changes nothing in use
                r = await c.post("/v1/inbox/models", json={"text": "qwen3:4b", "vision": ""})
                job = (await c.get("/v1/inbox/models/runner/next")).json()
                await c.post(f"/v1/inbox/models/runner/{job['id']}/done", json={"ok": False, "log": "digest mismatch"})
                st = await P.settings(engine)
                assert st["ai"]["model"] == "phi4-mini" and (await c.get("/v1/inbox/models")).json()["job"]["state"] == "failed"
                assert (await c.post("/v1/inbox/models/runner/nope/done", json={"ok": True})).status_code == 404
        finally:
            await engine.dispose()

    asyncio.run(go())
