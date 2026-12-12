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


def test_the_menu_shows_only_what_is_on() -> None:
    from app import pagestyle as S

    every = S.shown_pages(None, ())
    assert {"bikes", "graph", "home", "settings"} <= every
    graph_only = S.shown_pages(frozenset({"graph", "subject", "enrich", "here", "events", "environment", "people", "logs",
                                          "notifications"}), ("world-graph",))  # fmt: skip
    assert {"graph", "here", "map", "places", "settings", "people"} <= graph_only
    assert not graph_only & {"home", "bikes", "energy", "networking", "ha", "bus", "rooms"}
    nav = S.build_nav(graph_only, "World Graph")
    assert "<span>World Graph</span>" in nav and 'href="/bikes"' not in nav and 'data-g="inside"' not in nav
    assert 'href="/graph"' in nav and 'href="/settings"' in nav


async def test_the_front_door_is_the_product_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from app.webapp import start

    monkeypatch.setenv("WA_PRODUCTS", "bike-assistant")
    r = await start(SimpleNamespace())  # type: ignore[arg-type]
    assert r.headers["location"] == "/bikes"


async def test_the_graph_takes_the_home_map_from_world_assistant(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules import registry
    from app.modules.graph import build as B

    class _Conn:
        async def __aenter__(self) -> _Conn:  # noqa: PYI034
            return self

        async def __aexit__(self, *a: object) -> None:
            return None

    class _Engine:
        def connect(self) -> _Conn:
            return _Conn()

    async def places(conn: object, sql: str, params: object = None) -> list[object]:
        assert "FROM place" in sql
        return []

    monkeypatch.setattr(B, "rows_if_present", places)
    monkeypatch.setattr(registry, "provided_on", lambda point: [])  # World Graph on its own
    alone = await B.read(_Engine(), 1.0, 1.0)  # type: ignore[arg-type]
    assert alone["trip_rows"] == [] and alone["vehicle_rows"] == [] and "near_pairs" not in alone

    async def homemap(engine: object, ctx: dict) -> dict:
        return {"vehicle_rows": [{"id": "v1", "name": "Car", "kind": "car"}], "nonsense": [1]}

    monkeypatch.setattr(registry, "provided_on", lambda point: [("homemap", homemap)])
    withwa = await B.read(_Engine(), 1.0, 1.0)  # type: ignore[arg-type]
    assert withwa["vehicle_rows"][0]["id"] == "v1" and "nonsense" not in withwa
    src = (__import__("pathlib").Path(B.__file__)).read_text()
    for table in ("nh_corridor", "fuel_station", "ha_location", "vehicle", "trip", "ukpn_fault"):
        assert f"FROM {table}" not in src, f"the graph still reads {table}"


def test_the_home_map_comes_on_with_the_graph_for_a_chosen_set() -> None:
    mods = list(registry.modules())
    chosen = selection.Selection(mode="only", on=frozenset({"graph"}), chosen=True)
    assert "homemap" in selection.enabled_ids(mods, chosen)
    off = selection.Selection(mode="only", on=frozenset({"graph"}), off=frozenset({"homemap"}), chosen=True)
    assert "homemap" not in selection.enabled_ids(mods, off)
