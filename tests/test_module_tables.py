"""A module reads another module's tables only when it declares that module, and what only that module keeps current is left
out while it is switched off (docs/module-sdk.md)."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from app.modules import registry

APP = Path(__file__).parent.parent / "app"
WRITES = re.compile(r"(?:INSERT INTO|DELETE FROM|UPDATE)\s+([a-z_][a-z0-9_]+)")
READS = re.compile(r"\b(?:FROM|JOIN)\s+([a-z_][a-z0-9_]+)")


def _code(module: str) -> str:
    return "\n".join(p.read_text() for p in sorted((APP / "modules" / module).rglob("*.py")))


def _owners() -> dict[str, set[str]]:
    """{table: the modules that write it}, without the core's own tables."""
    out: dict[str, set[str]] = defaultdict(set)
    for m in registry.modules():
        for t in WRITES.findall(_code(m.id)):
            out[t].add(m.id)
    core = {t for d in ("*.py", "people/*.py") for p in APP.glob(d) for t in WRITES.findall(p.read_text())}
    return {t: who for t, who in out.items() if t not in core}


def test_a_module_reads_only_the_tables_of_modules_it_declares() -> None:
    owners, bad = _owners(), []
    assert owners["flood_warning"] == {"floods"} and "place" not in owners  # the reading of the code works
    for m in registry.modules():
        declared = {m.id, *m.needs, *m.uses}
        for t in sorted(set(READS.findall(_code(m.id)))):
            if t in owners and not owners[t] & declared:
                bad.append(f"{m.id} reads {t}: declare {' or '.join(sorted(owners[t]))} in uses or needs")
    assert not bad, "\n".join(bad)


def test_the_home_map_leaves_out_a_module_that_is_off() -> None:
    from app.modules.homemap import rows as H

    every = set(H.OWNER.values())
    assert H.wanted(H.FLOODS, every) and not H.wanted(H.FLOODS, every - {"floods"})
    assert H.wanted(H.AREAS, set())  # areas stay true whatever is switched off
    # every table that is not reference data has its module named, and correctly
    owners = _owners()
    for t in H.TABLES:
        if t in owners and t not in ("boundary", "naptan_stop", "vehicle"):
            assert H.OWNER.get(t) in owners[t], t


async def test_a_map_layer_whose_module_is_off_is_empty_and_says_so(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from types import SimpleNamespace

    from app import map_layers as L
    from app.modules import gate

    class _Conn:
        async def __aenter__(self) -> None:
            return None

        async def __aexit__(self, *a: object) -> None:
            return None

    async def none(engine: object) -> set[str]:
        return set()

    monkeypatch.setattr(gate, "enabled", none)
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=SimpleNamespace(connect=_Conn))))
    got = await L.geojson(req, layers="floods,road_events", place=None, lat=51.5, lon=-0.1, radius_km=5, everywhere=False, fuel="E10")  # type: ignore[arg-type]
    assert got["layers"]["floods"]["features"] == [] and "switched off" in got["notes"]["floods"]
    assert set(got["notes"]) == {"floods", "road_events"}
    assert set(L.LAYER_MODULE.values()) <= {m.id for m in registry.modules()}
