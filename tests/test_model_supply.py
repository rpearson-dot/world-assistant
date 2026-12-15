"""The bundled model's supply chain: the download proxy lets through only the model's sources, the model check refuses a
tampered or malformed model before Ollama starts, and World Assistant records the model's fingerprint and tells the
admins if it changes."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import struct
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

from app import egress_proxy as E
from app.modules.inbox import llm
from app.modules.inbox import modelcheck as M

ROOT = Path(__file__).resolve().parent.parent


# --- the download proxy -----------------------------------------------------------------------------------------------


def test_only_the_listed_hosts_are_allowed() -> None:
    rules = ["registry.ollama.ai", ".r2.cloudflarestorage.com", ".hf.co"]
    assert E.allowed("registry.ollama.ai", rules) and E.allowed("abc.r2.cloudflarestorage.com", rules)
    assert E.allowed("hf.co", rules) and E.allowed("cas-bridge.xethub.hf.co", rules)
    assert not E.allowed("evil-registry.ollama.ai.example", rules) and not E.allowed("r2.cloudflarestorage.com.evil", rules)
    assert not E.allowed("example.com", rules)


def _proxy_round(request: bytes, resolve: Any = None) -> bytes:
    async def go() -> bytes:
        async def res(host: str) -> list[str]:
            raise PermissionError("not a public address")

        p = E.Proxy(["registry.ollama.ai"], resolve=resolve or res)
        server = await asyncio.start_server(p.handle, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        async with server:
            r, w = await asyncio.open_connection("127.0.0.1", port)
            w.write(request)
            await w.drain()
            out = await asyncio.wait_for(r.read(200), 5)
            w.close()
            return out

    return asyncio.run(go())


def test_the_proxy_refuses_plain_http_other_ports_other_hosts_and_private_addresses() -> None:
    assert b"403" in _proxy_round(b"GET http://registry.ollama.ai/ HTTP/1.1\r\nHost: x\r\n\r\n")
    assert b"403" in _proxy_round(b"CONNECT registry.ollama.ai:22 HTTP/1.1\r\n\r\n")
    assert b"403" in _proxy_round(b"CONNECT example.com:443 HTTP/1.1\r\n\r\n")
    assert b"403" in _proxy_round(b"CONNECT registry.ollama.ai:443 HTTP/1.1\r\n\r\n")  # resolves to a private address


def test_public_addresses_refuses_private_ones() -> None:
    async def go() -> None:
        with pytest.raises(PermissionError):
            await E.public_addresses("localhost")

    asyncio.run(go())


def test_the_compose_file_gives_only_the_proxy_a_route_out() -> None:
    c = yaml.safe_load((ROOT / "docker-compose.ollama.yml").read_text())
    s, n = c["services"], c["networks"]
    assert n["ai"]["internal"] and n["model-pull"]["internal"] and not n["model-egress"].get("internal")
    assert s["ollama"]["networks"] == ["ai"] and s["ollama-pull"]["networks"] == ["model-pull"]
    assert set(s["model-proxy"]["networks"]) == {"model-pull", "model-egress"}
    assert s["model-check"]["network_mode"] == "none"
    assert s["ollama"]["depends_on"]["model-check"]["condition"] == "service_completed_successfully"
    assert s["model-check"]["depends_on"]["ollama-pull"]["condition"] == "service_completed_successfully"
    assert s["ollama-pull"]["environment"]["HTTPS_PROXY"] == "http://model-proxy:3128"
    pull = " ".join(s["ollama-pull"]["entrypoint"])
    assert 'ollama show "$$MODEL"' in pull and "REFRESH" in pull  # no silent refresh
    for name in ("ollama", "ollama-pull", "model-proxy", "model-check"):
        assert s[name]["cap_drop"] == ["ALL"] and s[name]["read_only"] and s[name]["user"] == "10001:10001"


# --- the model check --------------------------------------------------------------------------------------------------


def _s(t: str) -> bytes:
    b = t.encode()
    return struct.pack("<Q", len(b)) + b


def _gguf(template: str = "{% for m in messages %}{{ m.content }}{% endfor %}", align: int = 32, dims: int = 2,
          extra: bytes = b"") -> bytes:  # fmt: skip
    kv = [(_s("general.architecture") + struct.pack("<I", 8) + _s("phi3")),
          (_s("general.alignment") + struct.pack("<I", 4) + struct.pack("<I", align)),
          (_s("tokenizer.chat_template") + struct.pack("<I", 8) + _s(template)),
          (_s("tokenizer.ggml.tokens") + struct.pack("<I", 9) + struct.pack("<I", 8) + struct.pack("<Q", 3) + _s("a") + _s("b") + _s("c"))]  # fmt: skip
    tensor = _s("w") + struct.pack("<I", dims) + b"".join(struct.pack("<Q", 4) for _ in range(dims)) + struct.pack("<I", 0) + struct.pack("<Q", 0)
    head = b"GGUF" + struct.pack("<I", 3) + struct.pack("<Q", 1) + struct.pack("<Q", len(kv)) + b"".join(kv) + tensor + extra
    pad = (-len(head)) % 32
    return head + b"\0" * pad + b"\0" * 64


def _install(data: Path, name: str, model: bytes, template: bytes = b"{{ .Prompt }}", tamper: bool = False) -> None:
    models = data / "models"
    (models / "blobs").mkdir(parents=True, exist_ok=True)
    layers = []
    for mt, body in (("application/vnd.ollama.image.model", model), ("application/vnd.ollama.image.template", template)):
        d = "sha256:" + hashlib.sha256(body).hexdigest()
        (models / "blobs" / d.replace(":", "-")).write_bytes(body + (b"x" if tamper and mt.endswith("model") else b""))
        layers.append({"mediaType": mt, "digest": d, "size": len(body) + (1 if tamper and mt.endswith("model") else 0)})
    path = Path(M.manifest_path(str(models), name))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schemaVersion": 2, "layers": layers}))


def test_a_sound_model_passes_from_either_source(tmp_path: Path) -> None:
    _install(tmp_path, "phi4-mini", _gguf())
    got = M.check(str(tmp_path), "phi4-mini")
    assert got["ok"], got["problems"]
    assert got["file"]["architecture"] == "phi3" and got["digest"].startswith("sha256:")
    _install(tmp_path, "hf.co/owner/repo:Q4_K_M", _gguf())
    assert M.check(str(tmp_path), "hf.co/owner/repo:Q4_K_M")["ok"]
    assert M.manifest_path("/m", "hf.co/owner/repo:Q4_K_M") == "/m/manifests/hf.co/owner/repo/Q4_K_M"
    assert M.manifest_path("/m", "phi4-mini") == "/m/manifests/registry.ollama.ai/library/phi4-mini/latest"
    assert M.main([str(tmp_path), "phi4-mini"]) == 0 and json.loads((tmp_path / "wa-model-check.json").read_text())["ok"]


def test_a_tampered_or_malformed_model_stops_ollama_starting(tmp_path: Path) -> None:
    _install(tmp_path, "a", _gguf(), tamper=True)
    assert any("wrong size" in p or "digest" in p for p in M.check(str(tmp_path), "a")["problems"])
    _install(tmp_path, "b", _gguf(template="{{ ''.__class__.__mro__[1].__subclasses__() }}"))
    assert any("__class__" in p for p in M.check(str(tmp_path), "b")["problems"])
    _install(tmp_path, "c", _gguf(template="{% if x %}" * 100))
    assert any("nesting" in p for p in M.check(str(tmp_path), "c")["problems"])
    _install(tmp_path, "d", _gguf(align=3))
    assert any("alignment" in p for p in M.check(str(tmp_path), "d")["problems"])
    _install(tmp_path, "e", _gguf(dims=9))
    assert any("dimensions" in p for p in M.check(str(tmp_path), "e")["problems"])
    _install(tmp_path, "f", b"NOTGGUF" + b"\0" * 64)
    assert any("not a GGUF" in p for p in M.check(str(tmp_path), "f")["problems"])
    _install(tmp_path, "g", _gguf(), template=b"{{ .Prompt }}{{ index . \"__globals__\" }}")
    assert not M.check(str(tmp_path), "g")["ok"]
    assert "has not been downloaded" in M.check(str(tmp_path), "nothing")["problems"][0]
    assert M.main([str(tmp_path), "a"]) == 1
    with pytest.raises(M.Bad):
        M.manifest_path("/m", "../../etc:passwd")


def test_huge_counts_are_refused_without_reading_them(tmp_path: Path) -> None:
    body = b"GGUF" + struct.pack("<I", 3) + struct.pack("<Q", 1) + struct.pack("<Q", 1) + _s("k") + struct.pack("<I", 8) + struct.pack("<Q", 1 << 60)
    _install(tmp_path, "h", body)
    assert any("string of" in p for p in M.check(str(tmp_path), "h")["problems"])


# --- the fingerprint --------------------------------------------------------------------------------------------------


def test_the_models_fingerprint_comes_from_ollama() -> None:
    tags = {"models": [{"name": "phi4-mini:latest", "model": "phi4-mini:latest", "digest": "abc123", "size": 1,
                        "details": {"family": "phi3", "parameter_size": "3.8B", "quantization_level": "Q4_K_M"}}]}  # fmt: skip

    async def go() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=tags))) as c:
            got = await llm.ollama_model({"kind": "ollama", "url": "http://ollama:11434", "model": "phi4-mini"}, c)
            assert got == {"name": "phi4-mini", "digest": "abc123", "size": 1, "family": "phi3", "parameters": "3.8B",
                           "quantization": "Q4_K_M"}  # fmt: skip
            assert (await llm.ollama_model({"kind": "ollama", "url": "http://o:1", "model": "other"}, c))["missing"]
            assert await llm.ollama_model({"kind": "anthropic"}, c) is None

    asyncio.run(go())


URL = os.environ.get("WA_TEST_DATABASE_URL")


@pytest.mark.skipif(not URL, reason="needs WA_TEST_DATABASE_URL")
def test_a_changed_fingerprint_is_recorded_and_told(monkeypatch: pytest.MonkeyPatch) -> None:
    import sqlalchemy as sa
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import people
    from app.modules.inbox import pipeline as P

    sync = sa.create_engine(URL)  # type: ignore[arg-type]
    with sync.begin() as conn:
        conn.execute(text("CREATE TABLE IF NOT EXISTS app_setting (key text primary key, value jsonb not null, updated_at timestamptz not null default now())"))
        conn.execute(text("DELETE FROM app_setting WHERE key LIKE 'inbox.%'"))
    sync.dispose()
    told: list[str] = []

    async def tell(engine: Any, key: str, title: str, body: str, person: str | None) -> None:
        told.append(body)

    async def admins(engine: Any) -> list[Any]:
        return [people.Person("a", "Person A", "admin"), people.Person("b", "Person B", "user")]

    digest = {"d": "aaa111"}

    async def model(cfg: dict[str, Any], client: Any = None) -> dict[str, Any]:
        return {"name": "phi4-mini", "digest": digest["d"]}

    monkeypatch.setattr(P, "_tell", tell)
    monkeypatch.setattr(people, "everyone", admins)
    monkeypatch.setattr(llm, "ollama_model", model)

    async def go() -> None:
        engine = create_async_engine(URL)  # type: ignore[arg-type]
        try:
            await P.save_settings(engine, {**P.DEFAULTS, "ai": {**P.DEFAULTS["ai"], "kind": "ollama"}})
            first = await P.model_watch(engine)
            assert first and first["digest"] == "aaa111" and not told
            assert (await P.model_watch(engine))["first_seen"] == first["first_seen"]  # the same model: nothing said
            digest["d"] = "bbb222"
            changed = await P.model_watch(engine)
            assert changed and changed["previous"] == "aaa111" and changed["changed_at"]
            assert len(told) == 1 and "has changed" in told[0]  # to the admin only
        finally:
            await engine.dispose()

    asyncio.run(go())
