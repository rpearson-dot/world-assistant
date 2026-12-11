"""Products (app/products.py): every module belongs to the core, the shared modules or one product; a module needs only
what will be installed with it; WA_PRODUCTS switches whole products off and nothing else."""

from __future__ import annotations

import pytest

from app import products as P
from app.modules import registry, selection


def test_every_module_belongs_to_exactly_one_place() -> None:
    ids = {m.id for m in registry.modules()}
    places = [P.CORE, P.SHARED, *(p.modules for p in P.PRODUCTS)]
    assert not [m for m in ids if not P.product_of(m)], "a module in no product: add it to app/products.py"
    for i, a in enumerate(places):
        for b in places[i + 1 :]:
            assert not a & b, f"in two places: {sorted(a & b)}"
    assert not set().union(*places) - ids, "app/products.py names a module that does not exist"


def test_core_modules_are_the_core() -> None:
    core = {m.id for m in registry.modules() if m.core}
    assert core <= P.CORE


def test_a_module_needs_only_what_comes_with_it() -> None:
    bad = []
    for m in registry.modules():
        mine = P.product_of(m.id)
        for need in m.needs:
            theirs = P.product_of(need)
            ok = theirs == "core" or (theirs == "shared" and mine != "core") or theirs == mine
            if not ok:
                bad.append(f"{m.id} ({mine}) needs {need} ({theirs}): declare it as `uses` and cope without it")
    assert not bad, "\n".join(bad)


def test_choosing_products() -> None:
    assert P.installed("") == P.PRODUCTS and P.allowed_modules("") is None
    assert [p.id for p in P.installed("world-graph, nonsense")] == ["world-graph"]
    allowed = P.allowed_modules("bike-assistant")
    assert allowed is not None and "bikes" in allowed and "people" in allowed and "environment" in allowed
    assert "graph" not in allowed and "ocpp" not in allowed


def test_a_product_not_installed_is_off(monkeypatch: pytest.MonkeyPatch) -> None:
    mods = list(registry.modules())
    everything = selection.enabled_ids(mods, selection.Selection())
    monkeypatch.setenv("WA_PRODUCTS", "world-graph")
    on = selection.enabled_ids(mods, selection.Selection())
    assert {"graph", "subject", "enrich", "people", "codepoint"} <= on
    assert not on & {"ocpp", "bikes", "planner", "sunsynk"}
    assert on < everything
    monkeypatch.setenv("WA_PRODUCTS", "")
    assert selection.enabled_ids(mods, selection.Selection()) == everything
