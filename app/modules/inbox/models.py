"""The bundled Ollama's models, chosen on the Inbox page (docs/inbox.md, "The model").

World Assistant cannot download a model itself: Ollama has no route out, and only the updater container drives Docker.
So choosing a model here queues a job, and the updater's model runner (scripts/model-runner.py) picks it up within a
minute:

    1. writes the names to .env (WA_OLLAMA_MODEL, WA_OLLAMA_VISION_MODEL), so every later start uses them;
    2. runs ollama-pull (through the allowlisted proxy only: Ollama's library, or Hugging Face for hf.co/... names),
       then model-check (no network; the files against their published digests, the GGUF header and templates);
    3. starts Ollama again if the check passed, and reports back.

On success the Inbox page's settings switch to the new names (the bundled Ollama, so the address stays blank). A failed
check changes nothing that is in use: the job says what went wrong.

    GET  /v1/inbox/models                    the bundled models in use, and the last job
    POST /v1/inbox/models                    {"text": "phi4-mini", "vision": "granite3.2-vision:2b"}: download and check
    GET  /v1/inbox/models/runner/next        (the updater) the job waiting, if any
    POST /v1/inbox/models/runner/{id}/done   (the updater) {"ok": true, "log": "..."}
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from app.config import get_settings

KEY = "inbox.model_job"
NAME = re.compile(r"^(?!/)(?!.*//)(?!.*\.\.)[A-Za-z0-9._:/-]{1,200}$")
STALE = timedelta(hours=3)  # a job the runner took and never finished is dropped after this


def valid(name: str) -> bool:
    return bool(NAME.fullmatch(name or ""))


async def state(engine: Any) -> dict[str, Any]:
    from app.modules.inbox import llm
    from app.modules.inbox import pipeline as P

    st = await P.settings(engine)
    async with engine.connect() as conn:
        job = await P._get(conn, KEY)
    if job.get("state") == "running" and _age(job.get("taken_at")) > STALE:
        job = {**job, "state": "failed", "log": (job.get("log") or "") + "\nThe updater did not finish it (is it running?)."}
    vision = st["ai"].get("vision") or {}
    bundled_vision = vision.get("model") if vision.get("kind") == "ollama" and not vision.get("url") else get_settings().ollama_vision_model
    return {"bundled": bool(get_settings().ollama_url),
            "text": (st["ai"].get("model") if st["ai"].get("kind") == "ollama" and not st["ai"].get("url") else "") or get_settings().ollama_model or llm.DEFAULT_MODEL["ollama"],
            "vision": bundled_vision or "", "job": job or None, "suggested": {"text": ["phi4-mini"], "vision": ["granite3.2-vision:2b", "qwen2.5vl:7b"]}}  # fmt: skip


async def ask(engine: Any, text_model: str, vision_model: str, who: str | None) -> dict[str, Any]:
    from app.modules.inbox import pipeline as P

    if not get_settings().ollama_url:
        raise ValueError("there is no bundled Ollama: run scripts/setup.sh and answer yes to 'Add Ollama'")
    if not valid(text_model):
        raise ValueError("the text model's name: letters, digits and . _ : / - only")
    if vision_model and not valid(vision_model):
        raise ValueError("the vision model's name: letters, digits and . _ : / - only")
    async with engine.begin() as conn:
        cur = await P._get(conn, KEY)
        if cur.get("state") in ("waiting", "running") and _age(cur.get("taken_at") or cur.get("asked_at")) < STALE:
            raise ValueError("a download is already under way")
        job = {"id": uuid.uuid4().hex[:12], "text": text_model, "vision": vision_model, "state": "waiting",
               "asked_at": datetime.now(UTC).isoformat(), "by": who, "log": ""}  # fmt: skip
        await P._put(conn, KEY, job)
    return job


async def next_job(engine: Any) -> dict[str, Any] | None:
    from app.modules.inbox import pipeline as P

    async with engine.begin() as conn:
        job = await P._get(conn, KEY)
        if job.get("state") != "waiting":
            return None
        job = {**job, "state": "running", "taken_at": datetime.now(UTC).isoformat()}
        await P._put(conn, KEY, job)
    return {k: job[k] for k in ("id", "text", "vision")}


async def done(engine: Any, job_id: str, ok: bool, log: str) -> dict[str, Any]:
    from app.modules.inbox import pipeline as P

    async with engine.begin() as conn:
        job = await P._get(conn, KEY)
        if job.get("id") != job_id:
            raise LookupError("no such job")
        job = {**job, "state": "done" if ok else "failed", "log": log[-6000:], "done_at": datetime.now(UTC).isoformat()}
        await P._put(conn, KEY, job)
    if ok:  # the bundled Ollama's new models are the ones in use
        st = await P.settings(engine)
        ai = st["ai"]
        if ai.get("kind") in ("ollama", "none") and not ai.get("url"):
            ai = {**ai, "kind": "ollama", "model": job["text"]}
        v = ai.get("vision") or {}
        if (v.get("kind") in ("none", "ollama", None)) and not v.get("url"):
            ai["vision"] = {**v, "kind": "ollama", "url": "", "model": job["vision"]} if job["vision"] else {**v, "kind": "off"}
        await P.save_settings(engine, {**st, "ai": ai})
    return job


def _age(at: str | None) -> timedelta:
    try:
        return datetime.now(UTC) - datetime.fromisoformat(at or "")
    except ValueError:
        return timedelta(0)
