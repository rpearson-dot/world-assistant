"""Everyday pages carry no settings: blocks marked `data-setup` (settings, logins, adding things) are shown only at
/page?settings=1, which the module's row in Modules links to (pagestyle.themed)."""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.pagestyle import SETUP_JS
from app.smoke import PAGES

WITH_SETUP = {
    "/bus", "/trains", "/events", "/shopping", "/bikes", "/aircon", "/charger", "/planner", "/energyflow", "/tariffs", "/solar",
    "/sunsynk", "/ecodan", "/recipes", "/vehicles", "/inbox", "/scans", "/archive", "/cards",
}  # fmt: skip


@pytest.fixture(scope="module")
def pages() -> dict[str, str]:
    c = TestClient(app, headers={"Authorization": "Bearer t"}, raise_server_exceptions=False)
    return {p: c.get(p).text for p in {*PAGES, *WITH_SETUP}}


def test_the_pages_that_have_setup_say_so(pages: dict[str, str]) -> None:
    have = {p for p, html in pages.items() if "data-setup" in html.replace("data-setup-", "")}
    # the shell's own style names data-setup on every page; a block of the page's own has it in a tag
    have = {p for p in have if re.search(r"<[a-z]+[^>]*\sdata-setup[\s>]", pages[p])}
    assert WITH_SETUP <= have, f"no settings on {sorted(WITH_SETUP - have)}"


def test_every_page_with_settings_is_reached_from_its_module(pages: dict[str, str]) -> None:
    from app.modules import registry

    linked = {m.settings for m in registry.modules() if m.settings}
    assert linked == {p for p, html in pages.items() if re.search(r"<[a-z]+[^>]*\sdata-setup[\s>]", html)}


def test_settings_are_a_view_of_their_own_under_admin() -> None:
    from types import SimpleNamespace as NS

    from app import pagestyle, view

    html = "<html><head></head><body><!--NAV--><main><h1>X</h1><div data-setup></div></main></body></html>"

    def page(v: view.View, q: dict[str, str]) -> str:
        return pagestyle.themed(html, "energy", NS(state=NS(wa_view=v), url=NS(path="/energy"), headers={}, query_params=q, client=None))  # type: ignore[arg-type]

    admin, user = view.View(name="Person A", why="known"), view.View(admin=False, name="Person B", why="known")
    assert 'class="app"' in page(admin, {}) and 'data-g="admin" aria-label="Admin">' not in page(admin, {})
    got = page(admin, {"settings": "1"})
    assert 'class="app setmode"' in got and 'data-g="admin" aria-label="Admin">' in got
    assert 'class="app"' in page(user, {"settings": "1"})  # not theirs
    # with Tailscale down, an administrator with a token is somebody unknown to the page: its address still opens
    assert "setmode" in page(view.View(admin=False, why="unknown"), {"settings": "1"})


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


def test_nothing_of_a_page_s_own_is_called_setup(pages: dict[str, str]) -> None:
    """The shell hides #setup on the everyday page and shows it only with data-setup blocks. A page that used the name for
    settings of its own (the Inbox did, 0.165.0 to 0.170.0) had them hidden with no way to reach them."""
    for path, html in pages.items():
        assert not re.search(r'<[a-z]+[^>]*\sid="setup"', html.split("<script>")[0] + html.split("<main", 1)[-1].split("<script>")[0]), path
