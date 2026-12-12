"""Products and modules switch on and off independently: a module's page or code may call another module's API only
when it declares that module (`needs`, or `uses` for one it copes without), and the pages are told which modules are on
(window.WA_ON, WA.has) so a control for a switched-off module can hide instead of failing."""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from app.modules import registry

ROOT = Path(__file__).resolve().parent.parent
API = re.compile(r"['\"`](/v1/[a-z0-9_\-/]+)")


def _owner(path: str, prefixes: list[tuple[str, object]]) -> object | None:
    for p, m in prefixes:
        if path == p or path.startswith(p + "/"):
            return m
    return None


def test_a_module_calls_only_the_modules_it_declares() -> None:
    mods = list(registry.modules())
    prefixes = sorted(((p, m) for m in mods for p in m.prefixes if not p.startswith("re:")), key=lambda x: -len(x[0]))
    bad = []
    for m in mods:
        folder = ROOT / "app" / "modules" / m.id
        if m.core or not folder.is_dir():
            continue
        for f in folder.rglob("*.py"):
            for path in set(API.findall(f.read_text())):
                o = _owner(path, prefixes)
                if o is None or o is m or o.core or o.id in (*m.needs, *m.uses):  # type: ignore[attr-defined]
                    continue
                bad.append(f"{f.relative_to(ROOT)} calls {path} ({o.id}) without declaring it")  # type: ignore[attr-defined]
    assert not bad, "\n".join(sorted(bad))


def test_pages_are_told_which_modules_are_on() -> None:
    from app.pagestyle import on_script, themed

    page = themed("<html><head></head><body><!--NAV--></body></html>", "events")
    assert "window.WA_ON=" in page and "WA.has=" in page
    assert "WA.has=function(m){return !window.WA_ON" in on_script()  # unknown: show the control, as before


def test_the_venue_lookup_hides_without_enrichment() -> None:
    src = (ROOT / "app/modules/events/events.py").read_text()
    assert "e.venue && WA.has('enrich')" in src


URL = os.environ.get("WA_TEST_DATABASE_URL")


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
async def test_the_graph_skips_what_is_not_installed() -> None:
    from sqlalchemy.exc import ProgrammingError
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    from app.db import rows_if_present, union_if_present

    e = create_async_engine(URL, poolclass=NullPool)  # type: ignore[arg-type]
    try:
        async with e.connect() as conn:
            assert await rows_if_present(conn, "SELECT id FROM no_such_module_table") == []
            got = await union_if_present(conn, "SELECT 1 AS x\nUNION ALL\nSELECT 2 FROM no_such_module_table\nUNION ALL\nSELECT 3")
            assert [r[0] for r in got] == [1, 3]
            with pytest.raises(ProgrammingError):  # a real mistake still stops the rebuild
                await rows_if_present(conn, "SELEC 1")
    finally:
        await e.dispose()


# Pages that call a module they only `use` and cope another way (a try that says so, or the server leaves the part out).
COPES = {
    ("network", "pihole"): "the Pi-hole card says it is switched off",
    ("vehicles", "ovms"): "no cars from OVMS when it is off",
    ("vehicles", "vehiclechecks"): "checks hidden when switched off",
    ("rooms", "household"): "the plan's jobs are left out when it fails",
    ("rooms", "airstage"): "the loads are read inside a try",
    ("here", "*"): "the server leaves out parts of products not installed and says which are switched off",
    ("subject", "enrich"): "only reads enrich's link format, makes no call",
}


def test_a_page_hides_what_needs_a_module_that_is_off() -> None:
    mods = list(registry.modules())
    prefixes = sorted(((p, m) for m in mods for p in m.prefixes if not p.startswith("re:")), key=lambda x: -len(x[0]))
    bad = []
    for m in mods:
        folder = ROOT / "app" / "modules" / m.id
        if m.core or not folder.is_dir():
            continue
        for f in folder.rglob("*.py"):
            src = f.read_text()
            for path in set(API.findall(src)):
                o = _owner(path, prefixes)
                if o is None or o is m or o.core or o.id in m.needs:  # type: ignore[attr-defined]
                    continue
                oid = o.id  # type: ignore[attr-defined]
                if (m.id, oid) in COPES or (m.id, "*") in COPES or f"WA.has('{oid}')" in src:
                    continue
                bad.append(f"{f.relative_to(ROOT)} calls {path} ({oid}) with no WA.has('{oid}') to hide it when off")
    assert not bad, "\n".join(sorted(bad))


def test_here_leaves_out_parts_of_products_not_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.here import here

    monkeypatch.setenv("WA_PRODUCTS", "world-graph")
    titles = {p[0] for p in here.all_parts()}
    assert "fuel" not in titles and "power" not in titles and "buses" not in titles
    assert {"floods", "air", "crime"} <= titles  # shared sources stay
    monkeypatch.setenv("WA_PRODUCTS", "")
    assert "fuel" in {p[0] for p in here.all_parts()}
