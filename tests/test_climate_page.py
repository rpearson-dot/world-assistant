"""Menu shape (Inside, Networking, Rooms) and the redirect from the old Climate page; a page embedded in one drops its menu."""

from starlette.requests import Request

from app import climate_page, pagestyle
from app.modules.rooms import page as rooms_page


def req(query: str = "") -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "query_string": query.encode(), "headers": [],
                    "client": ("203.0.113.9", 1)})  # fmt: skip


def test_networking_has_one_row_of_tabs_that_stays_put():
    """Networking's tabs are the same on every page of it, the current one lit; Heating and the like belong to Rooms."""
    import re

    def row(here: str) -> tuple[list[str], str | None]:
        html = pagestyle.themed(rooms_page.PAGE, here, req())
        if '<nav class="subtabs"' not in html:
            return [], None
        nav = html[html.index('<nav class="subtabs"') : html.index("</nav>", html.index('<nav class="subtabs"'))]
        lit = re.search(r'class="here" aria-current="page">([^<]+)</a>', nav)
        return re.findall(r">([^<]+)</a>", nav), lit.group(1) if lit else None

    labels, lit = row("networking")
    assert labels[0] == "Overview" and lit == "Overview" and "Devices" in labels
    assert row("network")[0] == labels and row("network")[1] == "Devices"
    assert row("rooms") == (["Rooms", "Plan"], "Rooms") and row("roomplan") == (["Rooms", "Plan"], "Plan")  # the floor plan
    assert row("home") == ([], None)  # no tabs of its own


def test_menu_inside_row_and_the_parts_of_rooms():
    html = pagestyle.themed(rooms_page.PAGE, "nest", req())
    assert 'class="here" aria-current="page" data-p="rooms"' in html  # Heating keeps Rooms lit
    inside = next(g for g in pagestyle.GROUPS if g[0] == "inside")
    assert inside[3] == ("home", "household", "rooms", "energy", "networking", "shopping")
    assert "climate" not in pagestyle.SECTION_OF and "home" not in pagestyle.SECTIONS


def test_old_climate_link_goes_to_rooms():
    import asyncio

    r = asyncio.run(climate_page.climate_page())
    assert r.headers["location"] == "/rooms" and r.status_code == 308


def test_embedded_page_has_no_menu_and_reports_its_height():
    page = "<html><head></head><body><!--NAV--><main><h1>Heating</h1></main></body></html>"
    full = pagestyle.themed(page, "nest", req())
    emb = pagestyle.themed(page, "nest", req("embed=1"))
    assert 'class="appbar"' in full and "wa_h" not in full
    assert 'class="appbar"' not in emb and "wa_h" in emb and "display:none" in emb


def test_legend_swatches_do_not_use_the_page_wide_grid_class():
    """`.grid` is a layout class on every page, so a legend item called grid became a grid itself and its label wrapped."""
    from app.modules.energyflow import overview

    assert (
        'class="k grid"' not in overview.HTML
        and ".k.grid" not in overview.CSS
        and "k mains" in overview.HTML
    )
