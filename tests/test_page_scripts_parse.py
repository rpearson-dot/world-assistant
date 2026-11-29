"""The scripts inside the pages are plain JavaScript in Python strings, where an apostrophe or a backslash can break them
without any Python test noticing. Check each one parses (needs node; skipped without it)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from app.ha_setup import PAGE as HA
from app.modules.airstage.page import PAGE as AIRCON
from app.modules.ecodan.page import PAGE as ECODAN
from app.modules.energyflow import overview as flow_overview
from app.modules.energyflow.page import PAGE as FLOW
from app.modules.planner import overview as plan_overview
from app.modules.planner.page import PAGE as PLAN

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def _filled(page: str, mod: object | None = None) -> str:
    if mod is not None:
        page = (
            page.replace("/*OVERVIEW_CSS*/", mod.CSS)
            .replace("<!--OVERVIEW-->", mod.HTML)
            .replace("/*OVERVIEW_JS*/", mod.JS)
        )  # type: ignore[attr-defined]
    return page


@pytest.mark.parametrize(
    "name,page",
    [
        ("planner", _filled(PLAN, plan_overview)),
        ("energyflow", _filled(FLOW, flow_overview)),
        ("aircon", AIRCON),
        ("ha", HA),
        ("ecodan", ECODAN),
    ],
)
def test_the_page_script_parses(name: str, page: str, tmp_path: Path) -> None:
    a, b = page.find("<script>"), page.rfind("</script>")
    assert 0 <= a < b, name
    f = tmp_path / f"{name}.js"
    f.write_text(page[a + len("<script>") : b])
    r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr[:400]
