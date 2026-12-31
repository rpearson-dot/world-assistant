"""View and change levels, what modules do on their own, and house settings (module SDK 8)."""

import asyncio
import os

import pytest

from app import access, house
from app.modules import registry
from app.modules.model import Module


def mod(**kw):
    return Module("m", "M", "does m", tools=("t1",), keys=("k1",), **kw)


def test_the_default_is_everyone_views_and_configure_changes_and_a_key_is_never_shown():
    m = mod()
    assert access.level(m, "tool", "t1") == {"view": "everyone", "change": "configure", "declared": False}
    assert access.level(m, "key", "k1") == {"view": "never", "change": "secrets", "declared": True}


def test_a_declared_level_wins_and_what_a_module_does_on_its_own_is_house_critical():
    m = mod(access={"tool:t1": ("admin", "act")}, acts=(("Starts the pump", "its page", "shadow"),))
    assert access.level(m, "tool", "t1") == {"view": "admin", "change": "act", "declared": True}
    assert access.level(m, "act", "Starts the pump")["change"] == "house_critical"
    assert {i["kind"] for i in access.items(m)} == {"tool", "key", "act"}


@pytest.mark.parametrize("m, word", [
    (mod(access={"tool:nope": ("admin", "act")}), "not one of the module's things"),
    (mod(access={"tool:t1": ("everybody", "act")}), "levels must be"),
    (mod(access={"tool:t1": ("admin", "whenever")}), "levels must be"),
    (mod(acts=(("x", "y", "sometimes"),)), "shadow"),
])
def test_bad_declarations_are_found(m, word):
    assert any(word in p for p in access.problems(m))


def test_every_built_in_module_declares_valid_levels_and_acts():
    for m in registry.modules():
        assert access.problems(m) == [], m.id


def test_the_modules_that_act_on_their_own_say_so():
    acting = {m.id for m in registry.modules() if m.acts}
    assert {"rooms", "ecodan", "sunsynk"} <= acting


def test_house_settings_are_typed_and_checked():
    flag, cur = house.BY_KEY["electric_only"], house.BY_KEY["currency"]
    assert house.clean(flag, True) is True and house.clean(cur, "EUR") == "EUR"
    for h, v in ((flag, "yes"), (cur, "JPY")):
        with pytest.raises(ValueError):
            house.clean(h, v)


def test_every_house_setting_has_valid_levels_and_a_default_of_its_own_type():
    for h in house.HOUSE:
        assert h.view in access.VIEW and h.change in access.CHANGE
        assert house.clean(h, h.default) == h.default


def test_a_module_may_only_read_house_settings_that_exist():
    for m in registry.modules():
        assert set(m.house) <= set(house.BY_KEY), m.id


@pytest.mark.skipif(not os.environ.get("WA_TEST_DATABASE_URL"), reason="WA_TEST_DATABASE_URL not set")
def test_an_answer_that_is_text_can_be_read_back() -> None:
    """It is kept as text in jsonb and arrives decoded: read once more as JSON, choosing a currency made /v1/house fail."""
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    from app import house

    async def go() -> list[object]:
        engine = create_async_engine(os.environ["WA_TEST_DATABASE_URL"])
        try:
            async with engine.begin() as c:
                await c.execute(text("CREATE TABLE IF NOT EXISTS app_setting (key text primary key, value jsonb not null, updated_at timestamptz not null default now())"))
            got = []
            for key, value in (("currency", "EUR"), ("electric_only", True)):
                await house.put(engine, key, value)
                got.append(await house.get(engine, key))
            return got
        finally:
            async with engine.begin() as c:
                await c.execute(text("DELETE FROM app_setting WHERE key LIKE 'house.%'"))
            await engine.dispose()

    assert asyncio.run(go()) == ["EUR", True]
