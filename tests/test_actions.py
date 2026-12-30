"""What World Assistant did and why (app/actions.py), and that each module notes it where it acts."""

from __future__ import annotations

import asyncio
import os
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app import actions
from app.main import app

URL = os.environ.get("WA_TEST_DATABASE_URL")
MIGRATION = Path("migrations/versions/0116_action_log.py").read_text()


@pytest.fixture
def engine(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    if not URL:
        pytest.skip("WA_TEST_DATABASE_URL not set")
    monkeypatch.setenv("API_TOKEN", "tok")
    sync = sa.create_engine(URL)
    with sync.begin() as c:
        c.exec_driver_sql("DROP TABLE IF EXISTS action_log")
        c.exec_driver_sql(re.search(r"CREATE TABLE action_log .*?\n        \)", MIGRATION, re.DOTALL).group(0))  # type: ignore[union-attr]
    e = create_async_engine(URL, poolclass=NullPool)
    app.state.engine = e
    try:
        yield e
    finally:
        asyncio.run(e.dispose())
        del app.state.engine
        with sync.begin() as c:
            c.exec_driver_sql("DROP TABLE action_log")
        sync.dispose()


def ask(**p: Any) -> dict[str, Any]:
    r = TestClient(app).get("/v1/actions", headers={"Authorization": "Bearer tok"}, params=p)
    assert r.status_code == 200, r.text
    return r.json()


def test_what_why_and_who(engine: Any) -> None:
    async def go() -> None:
        await actions.did(engine, "planner", "Started charging the car", "cheap until 05:30", who=actions.ITSELF)
        actions.asker.set("Person B")  # someone using a page
        await actions.did(engine, "airstage", "Set Lounge to 20°")
        await actions.did(engine, "airstage", "Turned Lounge off", who="Home Assistant")
        await actions.did(engine, "rooms", "Warming Lounge early", "it is cold", who=actions.ITSELF)

    asyncio.run(go())
    got = ask()["actions"]
    assert [(a["what"], a["who"]) for a in got] == [("Warming Lounge early", None), ("Turned Lounge off", "Home Assistant"),
                                                   ("Set Lounge to 20°", "Person B"), ("Started charging the car", None)]  # fmt: skip
    assert got[-1]["why"] == "cheap until 05:30" and got[-1]["ok"]
    assert [a["what"] for a in ask(by_itself=True)["actions"]] == ["Warming Lounge early", "Started charging the car"]


def test_the_same_failure_is_noted_once_an_hour_and_a_success_every_time(engine: Any) -> None:
    async def go() -> None:
        for _ in range(3):
            await actions.did(engine, "planner", "Started charging the car", ok=False, detail="no answer")
        for _ in range(2):
            await actions.did(engine, "planner", "Started charging the car")

    asyncio.run(go())
    assert [a["ok"] for a in ask()["actions"]] == [True, True, False]


def test_pages_of_it(engine: Any) -> None:
    async def go() -> None:
        for i in range(5):
            await actions.did(engine, "rooms", f"thing {i}")

    asyncio.run(go())
    seen, before = [], None
    while True:
        d = ask(limit=2, **({"before": before} if before else {}))
        seen += [a["what"] for a in d["actions"]]
        before = d["next"]
        if not before:
            break
    assert seen == [f"thing {i}" for i in (4, 3, 2, 1, 0)]


async def test_a_note_never_gets_in_the_way() -> None:
    class Down:
        def begin(self) -> Any:
            raise RuntimeError("no database")

    await actions.did(Down(), "rooms", "Warming Lounge early")  # nothing raised: the room was warmed all the same


# Every place a module sends a command that changes something in the house, by the call that sends it. A new one belongs on the
# Activity page: note it with actions.did where it is sent, and add it here.
SENDS = {
    "planner/api.py": "send(", "ocpp/guard.py": "RemoteStopTransaction", "ocpp/chargenow.py": "RemoteStartTransaction", "ocpp/api.py": "_send(",
    "rooms/api.py": "ha_stats.set_target(", "rooms/preheat.py": "devices.control(", "airstage/api.py": "unit.write(", "nest/api.py": "sdm.execute(",
    "ecodan/control.py": "melcloud.write(", "sunsynk/api.py": "cloud.write_settings(", "ovms/api.py": "commands.run(", "pihole/api.py": "ph.block(",
}  # fmt: skip


def test_each_module_that_acts_notes_it() -> None:
    root = Path("app/modules")
    for f, call in SENDS.items():
        src = (root / f).read_text()
        assert call in src and "actions.did(" in src, f
    writes = re.compile(r"\b(?:ha_stats\.set_target|unit\.write|sdm\.execute|melcloud\.write|cloud\.write_settings|devices\.control)\(")
    others = {str(p.relative_to(root)) for p in root.rglob("*.py") if writes.search(p.read_text())} - set(SENDS)
    assert not others, f"these act and are not listed: {others}"


def test_an_air_conditioner_change_in_words() -> None:
    from app.modules.airstage.api import _said

    assert _said("Lounge", {"power": False}) == "Turned Lounge off"
    assert _said("Lounge", {"power": True, "mode": "heat", "target_c": 20.5}) == "Turned Lounge on: 20.5°, heat"
    assert _said("Lounge", {"power": True}) == "Turned Lounge on"
    assert _said("Lounge", {"fan": "medium_low", "low_noise": True}) == "Set Lounge to fan medium low, low noise on"
