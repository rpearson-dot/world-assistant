"""What is switched off is not talked about: a tool, a module's note and a page leave out what depends on it."""

from __future__ import annotations

from typing import Any

import pytest

from app import feeds
from app.assistant_base import tool_view
from app.modules import registry
from app.modules.here import here_page
from app.modules.here.tools import TOOLS

KEY = "what3words_api_key"


@pytest.fixture(autouse=True)
def keys(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WA_KEYS_DIR", str(tmp_path))
    feeds.forget_cache()


def test_the_here_tool_mentions_three_words_only_while_it_is_on() -> None:
    here = TOOLS[0]
    text, schema = tool_view(here)
    assert "what3words" in text and "words" in schema["properties"]
    feeds.switch(KEY, False)
    text, schema = tool_view(here)
    assert "what3words" not in text and "three words" not in text
    assert "words" not in schema["properties"] and "lat" in schema["properties"]
    feeds.switch(KEY, True)
    assert "words" in tool_view(here)[1]["properties"]


def test_a_tool_without_a_switch_is_shown_as_declared() -> None:
    from app.assistant import TOOLS as ALL

    other = next(t for t in ALL.values() if not t.feed)
    assert tool_view(other) == (other.description, other.schema)


def test_the_module_note_goes_while_its_switch_is_off() -> None:
    from types import SimpleNamespace

    from app.modules.routes import describe

    m = registry.get("here")
    assert m.note_feed == KEY and m.note
    assert describe(m, SimpleNamespace(), {}, {"here"}, {})["note"] == m.note
    feeds.switch(KEY, False)
    assert describe(m, SimpleNamespace(), {}, {"here"}, {})["note"] == ""
    feeds.switch(KEY, True)
    assert describe(m, SimpleNamespace(), {}, {"here"}, {})["note"] == m.note


async def test_the_here_page_label() -> None:
    from types import SimpleNamespace

    R = lambda: SimpleNamespace(cookies={}, headers={}, query_params={}, client=None)  # noqa: E731 - the page needs only its theme

    assert "///three.words" in here_page.PAGE
    feeds.switch(KEY, False)
    html = await here_page.here_page(R())  # type: ignore[arg-type]
    assert "three.words" not in html
