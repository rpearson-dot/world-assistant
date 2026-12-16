"""Checks the bundled Ollama's model before Ollama is allowed to start (the `model-check` service).

    python -m app.modules.inbox.modelcheck /data qwen2.5:3b

A model file (GGUF) holds data, not code, so it cannot carry a program the way pickled models can. What can go wrong
is in reading it: parsers have had bugs with oversized counts, lengths and alignments, and a model's chat template
has been used for template injection in some tools. This check, with no network and only the model folder:

  1. finds the model's manifest (Ollama's library, or hf.co/... from Hugging Face) and its layers;
  2. checks each layer's SHA-256 against the digest the manifest names, so the file is the one that was published;
  3. reads the GGUF header and every metadata entry with limits on counts, lengths, nesting and alignment, without
     loading the model, and checks the tensor table points inside the file;
  4. checks the chat templates (the GGUF's own and Ollama's) for template-injection patterns and runaway nesting.

It writes what it found to <data>/wa-model-check.json and exits 1 on any problem, which stops Ollama starting
(docker-compose.ollama.yml). The model's digest is also what World Assistant shows on the Inbox page and alerts on
if it ever changes.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import struct
import sys
from datetime import UTC, datetime
from typing import Any, BinaryIO

MAX_KV = 10_000
MAX_TENSORS = 200_000
MAX_STRING = 4_000_000
MAX_ARRAY = 20_000_000
MAX_DIMS = 4
MAX_ALIGN = 1 << 16
MAX_TEMPLATE_DEPTH = 64
SUSPECT = re.compile(
    r"__\w+__|\bimport\b|\bos\.|subprocess|\beval\b|\bexec\b|popen|\bgetattr\b|\bcycler\b|\bjoiner\b|\blipsum\b|"
    r"\bnamespace\s*\.|\bself\._|\bconfig\.|request\.|\bmro\b|globals|builtins",
    re.IGNORECASE,
)
SCALAR = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}


class Bad(Exception):
    pass


def manifest_path(models: str, name: str) -> str:
    """Where Ollama keeps a model's manifest: library names under registry.ollama.ai/library, others by their host."""
    name = name.strip()
    tag = "latest"
    base = name
    if ":" in name.rsplit("/", 1)[-1]:
        base, tag = name.rsplit(":", 1)
    parts = base.split("/")
    if len(parts) == 1:
        parts = ["registry.ollama.ai", "library", parts[0]]
    elif len(parts) == 2:
        parts = ["registry.ollama.ai", *parts]
    if any(p in ("", ".", "..") for p in [*parts, tag]):
        raise Bad("not a model name")
    return os.path.join(models, "manifests", *parts, tag)


def blob_path(models: str, digest: str) -> str:
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
        raise Bad(f"not a digest: {digest!r}")
    return os.path.join(models, "blobs", digest.replace(":", "-"))


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(4 << 20):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def _read(f: BinaryIO, n: int) -> bytes:
    b = f.read(n)
    if len(b) != n:
        raise Bad("the file ends inside its header")
    return b


def _u(f: BinaryIO, fmt: str) -> Any:
    return struct.unpack(fmt, _read(f, struct.calcsize(fmt)))[0]


def _string(f: BinaryIO, limit: int = MAX_STRING) -> str:
    n = _u(f, "<Q")
    if n > limit:
        raise Bad(f"a string of {n} bytes (more than {limit})")
    return _read(f, n).decode("utf-8", errors="replace")


def _value(f: BinaryIO, t: int, depth: int = 0) -> Any:
    if t in SCALAR:
        return _u(f, SCALAR[t])
    if t == 8:
        return _string(f)
    if t == 9:
        if depth > 1:
            raise Bad("arrays nested too deep")
        et, n = _u(f, "<I"), _u(f, "<Q")
        if n > MAX_ARRAY:
            raise Bad(f"an array of {n} entries")
        if et in SCALAR:  # skip numbers without keeping them
            size = struct.calcsize(SCALAR[et])
            f.seek(size * n, 1)
            return f"<{n} numbers>"
        if et == 8:
            for _ in range(n):
                _string(f, 65536)
            return f"<{n} strings>"
        if et == 9:
            for _ in range(n):
                _value(f, 9, depth + 1)
            return f"<{n} arrays>"
        raise Bad(f"an array of unknown type {et}")
    raise Bad(f"an unknown value type {t}")


def gguf(path: str) -> dict[str, Any]:
    """The GGUF header and metadata read with limits; raises Bad on anything out of bounds."""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        if _read(f, 4) != b"GGUF":
            raise Bad("not a GGUF file")
        version = _u(f, "<I")
        if version not in (2, 3):
            raise Bad(f"GGUF version {version} is not one this check knows")
        n_tensors, n_kv = _u(f, "<Q"), _u(f, "<Q")
        if n_tensors > MAX_TENSORS or n_kv > MAX_KV:
            raise Bad(f"{n_tensors} tensors and {n_kv} metadata entries is more than a model has")
        meta: dict[str, Any] = {}
        for _ in range(n_kv):
            key = _string(f, 1024)
            meta[key] = _value(f, _u(f, "<I"))
        align = meta.get("general.alignment", 32)
        if not isinstance(align, int) or align <= 0 or align > MAX_ALIGN or align & (align - 1):
            raise Bad(f"an alignment of {align!r}")
        offsets = []
        for _ in range(n_tensors):
            _string(f, 1024)
            dims = _u(f, "<I")
            if dims == 0 or dims > MAX_DIMS:
                raise Bad(f"a tensor with {dims} dimensions")
            shape = [_u(f, "<Q") for _ in range(dims)]
            total = 1
            for d in shape:
                total *= d
                if d == 0 or total > (1 << 40):
                    raise Bad("a tensor with an impossible shape")
            _u(f, "<I")  # its type
            off = _u(f, "<Q")
            if off % align:
                raise Bad("a tensor that is not aligned")
            offsets.append(off)
        data_start = (f.tell() + align - 1) // align * align
        if offsets and data_start + max(offsets) >= size:
            raise Bad("a tensor that points past the end of the file")
    return {"version": version, "tensors": n_tensors, "metadata": len(meta),
            "architecture": meta.get("general.architecture"), "template": meta.get("tokenizer.chat_template") or "",
            "license": meta.get("general.license")}  # fmt: skip


def template_problems(t: str) -> list[str]:
    """Signs of template injection or runaway nesting in a chat template (Jinja in a GGUF, or Ollama's own). Only the
    template's own code is looked at (inside {{ }} and {% %}), not the words around it."""
    out: list[str] = []
    code = " ".join(a or b for a, b in re.findall(r"\{\{(.*?)\}\}|\{%(.*?)%\}", t, re.DOTALL))
    for m in SUSPECT.finditer(code):
        out.append(f"'{m.group(0)}' in a template")
        if len(out) >= 5:
            break
    depth = peak = 0
    for ch in code:
        if ch in "([":
            depth += 1
            peak = max(peak, depth)
        elif ch in ")]":
            depth -= 1
    blocks = 0
    for m in re.finditer(r"\{%-?\s*(\w+)|\{\{-?\s*(if|range|with|block|define)\b|\{\{-?\s*(end)\b", t):
        w = m.group(1) or m.group(2) or m.group(3)
        if w in ("if", "for", "macro", "call", "filter", "block", "with", "range", "define"):
            blocks += 1
            peak = max(peak, blocks)
        elif w.startswith("end"):
            blocks -= 1
    if peak > MAX_TEMPLATE_DEPTH:
        out.append(f"nesting {peak} deep in a template")
    if len(t) > 200_000:
        out.append("a template over 200 kB")
    return out


def check(data: str, name: str) -> dict[str, Any]:
    models = os.path.join(data, "models")
    out: dict[str, Any] = {"model": name, "at": datetime.now(UTC).isoformat(), "ok": False, "problems": []}
    try:
        mpath = manifest_path(models, name)
        if not os.path.isfile(mpath):
            raise Bad(f"{name} has not been downloaded")
        with open(mpath, "rb") as f:
            manifest = json.loads(f.read(1_000_000))
        out["digest"] = "sha256:" + hashlib.sha256(open(mpath, "rb").read()).hexdigest()  # noqa: SIM115 - small
        layers = manifest.get("layers") or []
        model_layers = [x for x in layers if x.get("mediaType") == "application/vnd.ollama.image.model"]
        if len(model_layers) != 1:
            raise Bad("the manifest does not name exactly one model file")
        for layer in layers:
            path = blob_path(models, str(layer.get("digest")))
            if not os.path.isfile(path):
                raise Bad(f"a part of the model is missing ({layer.get('mediaType')})")
            if os.path.getsize(path) != int(layer.get("size") or -1):
                raise Bad(f"a part of the model is the wrong size ({layer.get('mediaType')})")
            if sha256(path) != layer["digest"]:
                raise Bad(f"a part of the model does not match its published digest ({layer.get('mediaType')})")
            if layer.get("mediaType") == "application/vnd.ollama.image.template":
                with open(path, encoding="utf-8", errors="replace") as f:
                    out["problems"] += template_problems(f.read(300_000))
        info = gguf(blob_path(models, model_layers[0]["digest"]))
        out["problems"] += template_problems(info.pop("template"))
        out.update({"file": info, "model_digest": model_layers[0]["digest"]})
    except Bad as exc:
        out["problems"].append(str(exc))
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        out["problems"].append(f"could not be read ({type(exc).__name__})")
    out["ok"] = not out["problems"]
    return out


def main(argv: list[str] | None = None) -> int:
    """Check each model named (the text model, and the vision model when there is one); any problem stops Ollama."""
    argv = [a for a in (argv if argv is not None else sys.argv[1:]) if a.strip()]
    if len(argv) < 2:
        print("usage: python -m app.modules.inbox.modelcheck <ollama data folder> <model name> [<model name>...]", file=sys.stderr)
        return 2
    data, names = argv[0], argv[1:]
    results = [check(data, name) for name in names]
    try:
        with open(os.path.join(data, "wa-model-check.json"), "w", encoding="utf-8") as f:
            json.dump({**results[0], "others": results[1:]}, f, indent=1)
    except OSError:
        pass
    bad = 0
    for name, got in zip(names, results, strict=True):
        if got["ok"]:
            print(f"model check: {name} is fine ({got.get('model_digest', '')[:19]})")
        else:
            bad += 1
            print(f"model check: {name} was NOT started: " + "; ".join(got["problems"]), file=sys.stderr)
    return 1 if bad else 0

if __name__ == "__main__":
    raise SystemExit(main())
