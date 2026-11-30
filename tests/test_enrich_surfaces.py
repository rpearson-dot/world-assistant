"""Enrich: how it reaches the graph, Here and the assistant, and how it is declared. It is its own module: the others only
ask for it through the registry, and nothing else of theirs changes."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

from app.assistant_base import ToolError
from app.modules import registry
from app.modules.enrich import enrich as E
from app.modules.enrich import graphpart, tools
from app.modules.enrich import profile as P
from app.modules.graph import build, model

# --- the graph --------------------------------------------------------------------------------------------------------
ORGS = [{"id": "ch:01234567", "name": "CROWN INN LTD", "kind": "ltd", "status": "active", "source": "companieshouse", "postcode": "KT17 4AA", "facts": {"card": {"troubled": True}}}]
OWNS = [{"org": "ch:01234567", "label": "Place", "thing": "home", "tenure": "Freehold", "added_on": date(2021, 3, 4)},
        {"org": "ch:99999999", "label": "Place", "thing": "home", "tenure": None, "added_on": None}]  # fmt: skip
OPERATES = [{"org": "ch:01234567", "label": "Venue", "thing": "v1", "confidence": "likely"}]
NEAR = [{"org": "ch:01234567", "place": "home", "km": 0.12345}]
CHANGES = [{"id": "c1", "org_id": "ch:01234567", "kind": "ownership_signal", "happened_on": date(2026, 10, 5), "summary": "Possible change of ownership"},
           {"id": "c2", "org_id": "ch:55555555", "kind": "status", "happened_on": None, "summary": "orphan"}]  # fmt: skip


def test_the_graph_part_holds_only_organisations_it_knows_and_what_ties_them_to_things() -> None:
    got = graphpart.shape(OWNS, OPERATES, NEAR, ORGS, CHANGES)
    assert [(n["label"], n["id"]) for n in got["nodes"]] == [("Organisation", "ch:01234567"), ("OrgChange", "c1")]
    assert got["nodes"][0]["props"]["troubled"] is True
    rels = {(r["type"], r["start"], r["end"]) for r in got["rels"]}
    assert rels == {("OWNS", ("Organisation", "ch:01234567"), ("Place", "home")),
                    ("OPERATES", ("Organisation", "ch:01234567"), ("Venue", "v1")),
                    ("NEAR", ("Organisation", "ch:01234567"), ("Place", "home")),
                    ("AFFECTS", ("OrgChange", "c1"), ("Organisation", "ch:01234567"))}  # fmt: skip
    own = next(r for r in got["rels"] if r["type"] == "OWNS")
    assert own["props"] == {"tenure": "Freehold", "since": "2021-03-04", "level": "medium"}
    assert next(r for r in got["rels"] if r["type"] == "NEAR")["props"]["km"] == 0.12


def test_the_graph_knows_the_new_labels_and_types() -> None:
    assert {"Organisation", "OrgChange"} <= set(model.LABELS) and {"OWNS", "OPERATES"} <= set(model.TYPES)


async def test_the_graph_merges_a_contribution_and_drops_what_does_not_join(monkeypatch: pytest.MonkeyPatch) -> None:
    base = model.Graph([model.Node("Place", "home", {"name": "Home"})], [])

    async def good(engine: Any, ctx: dict[str, Any]) -> dict[str, Any]:
        assert ctx["near_m"] == 3000.0
        return {"nodes": [{"label": "Organisation", "id": "ch:1", "props": {"name": "A LTD"}},
                          {"label": "Mystery", "id": "x", "props": {}}],
                "rels": [{"type": "OWNS", "start": ("Organisation", "ch:1"), "end": ("Place", "home"), "props": {}},
                         {"type": "OWNS", "start": ("Organisation", "ch:1"), "end": ("Venue", "gone"), "props": {}},
                         {"type": "TELEPORTS", "start": ("Organisation", "ch:1"), "end": ("Place", "home"), "props": {}}]}  # fmt: skip

    async def broken(engine: Any, ctx: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("boom")

    monkeypatch.setattr(registry, "provided", lambda point: [("enrich", good), ("bad", broken)] if point == "graph.contribute" else [])
    got = await build.merge_contributions(None, base, 3000.0)  # type: ignore[arg-type]
    assert [n.key() for n in got.nodes] == [("Place", "home"), ("Organisation", "ch:1")]  # the unknown label is dropped
    assert [(r.type, r.end) for r in got.rels] == [("OWNS", ("Place", "home"))]  # a relationship to nothing, or of an unknown type, is dropped
    assert base.nodes == [model.Node("Place", "home", {"name": "Home"})]  # what was passed in is left alone


# --- how it is declared ------------------------------------------------------------------------------------------------
def test_the_module_is_declared_with_everything_it_plugs_into() -> None:
    m = registry.get("enrich")
    assert m and m.sdk == 4 and m.category == "place" and m.any_key
    assert set(m.keys) == {"companies_house_api_key", "land_registry_api_key", "charity_commission_api_key", "guardian_api_key"}
    assert set(m.provides) == {"assistant.tools", "key.test", "graph.contribute", "here.parts"} and m.prefixes == ("/v1/enrich",)
    assert registry.import_string(m.provides["graph.contribute"]) is graphpart.contribute
    assert {t.name for t in tools.TOOLS} == set(m.tools)
    assert [p[0] for p in registry.import_string(m.provides["here.parts"])] == ["enrich"]


def test_the_keys_can_be_saved_from_the_settings_page_and_are_read_as_secrets() -> None:
    from app.config import Settings
    from app.secretstore import KNOWN, WEB_KEYS

    for k in ("companies_house_api_key", "land_registry_api_key", "charity_commission_api_key", "guardian_api_key"):
        assert k in WEB_KEYS and k in {x.name for x in KNOWN} and isinstance(getattr(Settings, k), property)


async def test_a_key_test_with_no_key_says_what_to_add() -> None:
    from app.modules.enrich.keytest import test_key

    ok, said = await test_key(SimpleNamespace(companies_house_api_key="", land_registry_api_key="", charity_commission_api_key="", guardian_api_key=""))  # type: ignore[arg-type]
    assert not ok and "companies_house_api_key" in said


# --- the assistant ----------------------------------------------------------------------------------------------------
class _Conn:
    async def __aenter__(self) -> _Conn:  # noqa: PYI034
        return self

    async def __aexit__(self, *a: object) -> None:
        return None


def _request() -> Any:
    engine = SimpleNamespace(connect=lambda: _Conn())
    return SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine, redis=None)))


@asynccontextmanager
async def _no_clients(redis: Any, settings: Any = None) -> Any:
    yield P.Clients()


async def test_who_is_behind_asks_for_a_name_and_answers_in_words(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: dict[str, Any] = {}

    async def fake(engine: Any, clients: Any, name: str, postcode: Any, lat: Any, lon: Any, town: Any, *a: Any, **k: Any) -> dict[str, Any]:
        asked.update(name=name, postcode=postcode, town=town, lat=lat)
        return {"text": "Likely THE CROWN INN LTD (active).", "name": name, "matches": [], "card": None, "charity": None, "owners": [], "press": [], "problems": [], "honest": "x"}

    monkeypatch.setattr(P, "business_lookup", fake)
    monkeypatch.setattr(E, "open_clients", _no_clients)
    got = await tools.who_is_behind_tool(_request(), {"name": "The Crown Inn", "postcode": "KT17 4AA", "town": "Epsom", "lat": 51.33, "lon": -0.27})
    assert got["text"].startswith("Likely THE CROWN INN") and asked == {"name": "The Crown Inn", "postcode": "KT17 4AA", "town": "Epsom", "lat": 51.33}
    with pytest.raises(ToolError, match="Which business"):
        await tools.who_is_behind_tool(_request(), {"name": " "})


async def test_ownership_changes_are_read_from_what_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    async def fake(conn: Any, lat: float, lon: float, km: float, days: int, limit: int, kinds: Any = None) -> list[dict[str, Any]]:
        seen.update(lat=lat, km=km, days=days, kinds=kinds)
        return [{"kind": "ownership_signal", "org_name": "CROWN INN LTD", "summary": "Possible change of ownership", "happened_on": "2026-10-05"}]

    from app.modules.enrich import store as S

    monkeypatch.setattr(S, "changes_near", fake)
    got = await tools.ownership_changes_tool(_request(), {"lat": 51.3, "lon": -0.27, "days": 30, "signals_only": True})
    assert seen == {"lat": 51.3, "km": 2.0, "days": 30, "kinds": ["ownership_signal"]}
    assert got["text"] == "1 possible change of ownership nearby. CROWN INN LTD: Possible change of ownership (2026-10-05)."


def test_the_tools_carry_what_siri_and_the_app_need() -> None:
    for t in tools.TOOLS:
        assert t.title and t.summary and t.phrases and t.schema["type"] == "object"


# --- the routes' small rules ---------------------------------------------------------------------------------------------
def test_a_subject_is_a_kind_and_an_id() -> None:
    assert E._subject("business:555") == ("business", "555") and E._subject("venue:abc") == ("venue", "abc")
    assert E._subject("tree:1") is None and E._subject("venue:") is None and E._subject(None) is None


def test_changes_are_summed_up_with_possible_handovers_first() -> None:
    assert E.changes_words([]) == "No recorded changes in the organisations near here."
    rows = [{"kind": "officer_resigned", "org_name": "A", "summary": "x resigned", "happened_on": "2026-11-01"},
            {"kind": "ownership_signal", "org_name": "B", "summary": "Possible change of ownership", "happened_on": "2026-10-05"}]  # fmt: skip
    assert E.changes_words(rows).startswith("1 possible change of ownership nearby. B:")


async def test_the_land_registry_upload_and_the_company_number_are_checked_before_anything_is_done() -> None:
    with pytest.raises(HTTPException) as e:
        await E.put_titles(_request(), "nonsense")
    assert e.value.status_code == 404
    with pytest.raises(HTTPException) as e2:
        await E.get_company(_request(), "not-a-number")
    assert e2.value.status_code == 422


async def test_the_clients_that_are_set_up_are_the_ones_with_keys() -> None:
    s = SimpleNamespace(companies_house_api_key="", charity_commission_api_key="", guardian_api_key="")
    async with E.open_clients(None, s) as c:
        assert c.ch is None and c.cc is None and c.planning is not None and c.press is not None
    s2 = SimpleNamespace(companies_house_api_key="k", charity_commission_api_key="k2", guardian_api_key="")
    async with E.open_clients(None, s2) as c2:
        assert c2.ch is not None and c2.cc is not None


def test_a_place_with_nothing_found_says_so_and_is_blank() -> None:
    o = {"constraints": [], "titles": [], "changes": [], "businesses": [], "problems": [], "titles_loaded": 5}
    assert P.place_words(o) == "Nothing from the registers here yet." and P.place_sections(o) == []
    loaded = {**o, "titles_loaded": 0}
    assert "No Land Registry file has been loaded" in P.place_sections(loaded)[0]["text"]


def test_a_business_is_looked_into_by_a_path_the_page_fetches_when_asked() -> None:
    path = P.lookup_path({"id": "555", "name": "The Crown Inn", "postcode": "KT17 4AA", "lat": 51.33, "lon": -0.27})
    assert path.startswith("/v1/enrich/lookup?name=The+Crown+Inn&postcode=KT17+4AA&subject=business%3A555") and "lat=51.33" in path


def test_what_the_registers_say_carries_how_far_to_trust_it() -> None:
    assert P.change_conf({"kind": "officer_resigned"})["level"] == "high"
    sig = P.change_conf({"kind": "ownership_signal"})
    assert sig["level"] == "medium" and any("lag" in r for r in sig["reasons"])  # an inference from filings is never 'high'
    assert P.PRESS["level"] == "medium" and P.LAND["level"] == "medium" and P.REGISTER["level"] == "high"
    secs = P.lookup_sections({"card": {"name": "CROWN INN LTD", "number": "01234567", "changes": []}, "matches": [{"number": "01234567", "confidence": "possible"}], "honest": "x",
                              "owners": [], "press": [], "problems": [], "charity": None})  # fmt: skip
    assert secs[0]["conf"]["level"] == "low"  # a possible name match is low however good the register is
    got = graphpart.shape([], [OPERATES[0]], [], ORGS, CHANGES)
    assert next(r for r in got["rels"] if r["type"] == "OPERATES")["props"]["level"] == "medium"
    assert next(n for n in got["nodes"] if n["label"] == "OrgChange")["props"]["level"] == "medium"
