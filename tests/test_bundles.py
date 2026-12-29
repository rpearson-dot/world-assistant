"""The setup wizard's bundles, and what a new install starts with (app/bundles.py, app/products.py)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app import bundles
from app import products as P
from app.modules import gate, registry, selection


def test_every_module_you_can_switch_is_in_exactly_one_bundle() -> None:
    mods = list(registry.modules())
    listed = [m for b in bundles.view(mods) for m in b["modules"]]
    assert sorted(listed) == sorted(m.id for m in mods if not m.core)
    assert len(bundles.view(mods)) == 10  # a handful to choose from, not a list to read


def test_a_bundle_shows_only_what_this_install_can_switch_on() -> None:
    allowed = P.allowed_modules("bike-assistant")
    assert allowed is not None
    got = bundles.view([m for m in registry.modules() if m.id in allowed])
    assert [b["id"] for b in got] == ["place", "transport", "bikes"]
    assert {m for b in got for m in b["modules"]} <= allowed


@pytest.mark.parametrize("product", ["", *(p.id for p in P.PRODUCTS)])
def test_a_new_install_can_open_its_front_door_with_no_key(monkeypatch: pytest.MonkeyPatch, product: str) -> None:
    monkeypatch.setenv("WA_PRODUCTS", product)
    mods = list(registry.modules())
    on = selection.enabled_ids(mods, selection.Selection("only", on=P.start_modules(), chosen=True))
    assert P.start_modules() <= on
    for p in P.installed():
        owner = registry.module_for_path(p.home)
        assert owner is None or owner in on


async def test_a_product_whose_own_module_is_off_opens_on_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.webapp import start

    async def off(module_id: str, engine: object) -> bool:
        return False

    monkeypatch.setenv("WA_PRODUCTS", "world-graph")
    monkeypatch.setattr(gate, "is_enabled", off)
    r = await start(SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=object()))))  # type: ignore[arg-type]
    assert r.headers["location"] == "/settings"


def test_the_wizard_and_the_modules_page_leave_nothing_out() -> None:
    """Both used to skip modules that are not a data source, and saving the wizard switched those off."""
    from app import settings_page
    from app.modules import page

    src = open(settings_page.__file__).read() + open(page.__file__).read()  # noqa: SIM115
    assert "m.listed" not in src
