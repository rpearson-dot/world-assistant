"""The Climate page folds heating, heat pump and air conditioning into sections; a page embedded in one drops its menu."""

from starlette.requests import Request

from app import climate_page, pagestyle


def req(query: str = "") -> Request:
    return Request({"type": "http", "method": "GET", "path": "/", "query_string": query.encode(), "headers": [],
                    "client": ("203.0.113.9", 1)})  # fmt: skip


def test_climate_has_no_tabs_but_keeps_the_top_bar_lit():
    html = pagestyle.themed(climate_page.PAGE, "climate", req())
    assert 'class="subtabs"' not in html and 'data-p="home" class' not in html  # no tab row
    assert 'class="here" aria-current="page" data-p="home"' in html
    nest = pagestyle.themed("<html><head></head><body><!--NAV--></body></html>", "nest", req())
    assert 'class="subtabs"' not in nest and 'aria-current="page" data-p="home"' in nest


def test_embedded_page_has_no_menu_and_reports_its_height():
    page = "<html><head></head><body><!--NAV--><main><h1>Heating</h1></main></body></html>"
    full = pagestyle.themed(page, "nest", req())
    emb = pagestyle.themed(page, "nest", req("embed=1"))
    assert 'class="appbar"' in full and "wa_h" not in full
    assert 'class="appbar"' not in emb and "wa_h" in emb and "display:none" in emb


def test_legend_swatches_do_not_use_the_page_wide_grid_class():
    """`.grid` is a layout class on every page, so a legend item called grid became a grid itself and its label wrapped."""
    from app.modules.energyflow import overview

    assert 'class="k grid"' not in overview.HTML and ".k.grid" not in overview.CSS and "k mains" in overview.HTML
