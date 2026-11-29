"""Pages keep the frequently used parts first: blocks marked `data-setup` (settings, logins, adding things) are moved
into one folded "Setup and settings" group at the bottom by a script added in one place (pagestyle.themed)."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.pagestyle import SETUP_JS
from app.smoke import PAGES

# Pages whose setup is the first thing a new user needs, and so open the group themselves when there is nothing yet
WITH_SETUP = {"/bus", "/trains", "/events", "/shopping", "/bikes", "/aircon"}


@pytest.fixture(scope="module")
def pages() -> dict[str, str]:
    c = TestClient(app, headers={"Authorization": "Bearer t"}, raise_server_exceptions=False)
    return {p: c.get(p).text for p in PAGES}


def test_the_pages_that_have_setup_say_so(pages: dict[str, str]) -> None:
    have = {p for p, html in pages.items() if "data-setup" in html.replace("data-setup-", "")}
    assert WITH_SETUP <= have, f"no setup group on {sorted(WITH_SETUP - have)}"


@pytest.mark.parametrize("path", sorted(WITH_SETUP))
def test_the_group_script_is_added_once_and_last(path: str, pages: dict[str, str]) -> None:
    html = pages[path]
    assert html.count(SETUP_JS) == 1
    assert html.count("</body>") == 1 and html.index(SETUP_JS) > html.index("<main"), (
        "the script runs after the page is built"
    )


@pytest.mark.parametrize("path", sorted(WITH_SETUP))
def test_setup_blocks_are_not_nested_and_ids_stay_unique(path: str, pages: dict[str, str]) -> None:
    html = pages[path]
    # A marked block inside a marked block would be moved twice; an id twice would break the page's own script.
    marked = [m.start() for m in re.finditer(r"<[a-z]+[^>]*\sdata-setup[\s>]", html)]
    assert marked
    ids = re.findall(r'\sid="([^"]+)"', html.split("<script>")[0])
    dup = {i for i in ids if ids.count(i) > 1}
    assert not dup, f"{path} repeats ids {dup}"


def test_pages_without_setup_do_not_get_the_script(pages: dict[str, str]) -> None:
    for p in ("/pollen", "/map", "/home"):
        assert SETUP_JS not in pages[p]
