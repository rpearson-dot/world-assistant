"""A tool that calls a web route's function directly must not leave a FastAPI default (``Query(...)``) unfilled:
called outside FastAPI the parameter arrives as the ``Query`` object itself. Tools go through
``app.assistant_base.call_route``, which fills them in. These tests catch a tool that forgets."""

from __future__ import annotations

import ast
import asyncio
from pathlib import Path
from typing import Any

import pytest
from fastapi import Query, Request

from app.assistant_base import call_route

APP = Path(__file__).resolve().parent.parent / "app"
FASTAPI_PARAMS = {"Query", "Body", "Path", "Header", "Cookie", "Form"}


def _param_kind(default: ast.expr | None) -> str | None:
    if isinstance(default, ast.Call):
        f = default.func
        name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
        if name in FASTAPI_PARAMS:
            return name
    return None


def _route_signatures(path: Path) -> dict[str, tuple[list[str], list[str]]]:
    """name -> (parameters with a FastAPI default, all parameter names in order) for each function in a module."""
    out: dict[str, tuple[list[str], list[str]]] = {}
    for n in ast.walk(ast.parse(path.read_text())):
        if isinstance(n, (ast.AsyncFunctionDef, ast.FunctionDef)):
            a = n.args
            pos = a.posonlyargs + a.args
            defaults: list[ast.expr | None] = [None] * (len(pos) - len(a.defaults)) + list(
                a.defaults
            )
            fast = [p.arg for p, d in zip(pos, defaults, strict=True) if _param_kind(d)]
            fast += [
                p.arg for p, d in zip(a.kwonlyargs, a.kw_defaults, strict=True) if _param_kind(d)
            ]
            out[n.name] = (fast, [p.arg for p in pos + a.kwonlyargs])
    return out


def _module_file(module: str) -> Path | None:
    p = APP.parent / Path(*module.split("."))
    for cand in (p.with_suffix(".py"), p / "__init__.py"):
        if cand.exists():
            return cand
    return None


def _direct_calls_missing_defaults() -> list[str]:
    problems: list[str] = []
    files = sorted(APP.rglob("tools.py")) + [APP / "assistant_more.py"]
    for tf in files:
        tree = ast.parse(tf.read_text())
        imported: dict[str, tuple[str, str]] = {}  # local name -> (module, original name)
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom) and n.module and n.module.startswith("app.modules"):
                for a in n.names:
                    imported[a.asname or a.name] = (n.module, a.name)
        sigs: dict[Path, dict[str, tuple[list[str], list[str]]]] = {}
        for n in ast.walk(tree):
            if not (
                isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in imported
            ):
                continue
            module, original = imported[n.func.id]
            mf = _module_file(module)
            if mf is None:
                continue
            fast, order = sigs.setdefault(mf, _route_signatures(mf)).get(original, ([], []))
            given = {k.arg for k in n.keywords if k.arg} | set(order[: len(n.args)])
            missing = [p for p in fast if p not in given]
            if missing:
                problems.append(
                    f"{tf.relative_to(APP.parent)}:{n.lineno} calls {original}() without {missing}"
                )
    return problems


def test_no_tool_calls_a_route_function_with_defaults_unfilled() -> None:
    problems = _direct_calls_missing_defaults()
    assert not problems, (
        "call route functions through call_route(fn, request, ...) so FastAPI defaults are filled in:\n"
        + "\n".join(problems)
    )


def test_call_route_fills_in_declared_defaults() -> None:
    async def route(
        request: Any,
        place: str | None = Query(None),
        lat: float | None = Query(None),
        source: str = Query("all"),
        limit: int = 5,
        need: int = Query(...),
    ) -> tuple[Any, ...]:
        return place, lat, source, limit, need

    assert asyncio.run(call_route(route, "r", place="home", need=3)) == ("home", None, "all", 5, 3)
    # what is given always wins, positionally or by name
    assert asyncio.run(call_route(route, "r", "x", 51.0, source="skiddle", need=1)) == (
        "x",
        51.0,
        "skiddle",
        5,
        1,
    )


@pytest.mark.parametrize(
    ("module", "tool", "route", "expect"),
    [
        ("app.modules.pollen.tools", "pollen_tool", "pollen_near", {"lat": None, "lon": None}),
        (
            "app.modules.events.tools",
            "events_tool",
            "events_near",
            {"lat": None, "lon": None, "source": "all", "show_muted": False},
        ),
    ],
)
def test_the_tools_that_broke_over_mcp_now_pass_real_values(
    monkeypatch: pytest.MonkeyPatch, module: str, tool: str, route: str, expect: dict[str, Any]
) -> None:
    import importlib

    mod = importlib.import_module(module)
    seen: dict[str, Any] = {}

    async def fake(request: Request, **kw: Any) -> dict[str, Any]:
        seen.update(kw)
        return {
            "place": "Home",
            "events": [],
            "total": 0,
            "allergens": [],
            "allergy_risk_label": [None],
        }

    # call_route reads the real signature, so wrap the real route's signature around the fake
    import functools

    real = getattr(mod, route)

    @functools.wraps(real)
    async def wrapped(request: Request, *a: Any, **kw: Any) -> dict[str, Any]:
        import inspect

        got = (
            inspect.signature(real).bind(request, *a, **kw).arguments
        )  # however the call spelled them
        return await fake(request, **{k: v for k, v in got.items() if k != "request"})

    monkeypatch.setattr(mod, route, wrapped)
    asyncio.run(getattr(mod, tool)(None, {}))  # type: ignore[arg-type]
    for k, v in expect.items():
        assert seen[k] == v, f"{route} got {k}={seen.get(k)!r}"
