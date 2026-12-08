"""The keys panel ("where your keys are kept") is moved into the Secrets row of the module list, and the list is
redrawn: anything inside it must be reached through the kept reference, never looked up in the document, or the
second redraw fails with "$(...) is null" (seen on the Updates tab)."""

from __future__ import annotations

import re

from app.modules.page import MODULES_HTML, MODULES_JS
from app.settings_page import PAGE


def test_nothing_inside_the_moved_keys_panel_is_looked_up_by_id() -> None:
    panel = MODULES_HTML.split('<div id="msecrets"', 1)[1]
    inside = set(re.findall(r'id="([^"]+)"', panel)) | {"msecrets"}
    page = PAGE.replace("/*MODULES_JS*/", MODULES_JS)
    looked_up = set(re.findall(r"\$\('([^']+)'\)", page))
    assert looked_up & inside == {"msecrets"}  # only once, at the start, to keep hold of it
    assert page.count("$('msecrets')") == 1 and "body.append(MSEC)" in page
