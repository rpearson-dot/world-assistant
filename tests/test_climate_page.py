"""The Climate page folds heating, heat pump and air conditioning into sections; a page embedded in one drops its menu."""

from starlette.requests import Request

from app import climate_page, pagestyle


def req(query: str = "") -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "query_string": query.encode(), "headers": [],
                    "client": ("203.0.113.9", 1)})  # fmt: skip


def test_in_the_home_has_one_row_of_tabs_that_stays_put():
    """As Energy's does: the same row on every page of the area, the current page lit, Heating and the like lighting Climate."""
    import re

    def row(here: str) -> tuple[list[str], str | None]:
        html = pagestyle.themed(climate_page.PAGE, here, req())
        nav = html[
            html.index('<nav class="subtabs"') : html.index(
                "</nav>", html.index('<nav class="subtabs"')
            )
        ]
        labels = re.findall(r">([^<]+)</a>", nav)
        lit = re.search(r'class="here" aria-current="page">([^<]+)</a>', nav)
        return labels, lit.group(1) if lit else None

    labels, lit = row("home")
    assert labels[:4] == ["Overview", "Climate", "Rooms", "Networking"] and lit == "Overview"
    for here, tab in (("climate", "Climate"), ("nest", "Climate"), ("ecodan", "Climate"), ("aircon", "Climate"),
                      ("rooms", "Rooms"), ("networking", "Networking")):  # fmt: skip
        got, lit = row(here)
        assert got == labels and lit == tab, here
    html = pagestyle.themed(climate_page.PAGE, "nest", req())
    assert (
        'class="here" aria-current="page" data-p="home"' in html
    )  # the top bar stays on In the home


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
