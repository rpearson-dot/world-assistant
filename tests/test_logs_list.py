"""The one log list (GET /v1/logs): every source in one order, filtered, and paged without skipping or repeating a line."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Iterator
from typing import Any

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from app.main import app

URL = os.environ.get("WA_TEST_DATABASE_URL")
H = {"Authorization": "Bearer tok"}
TABLES = ("app_log", "audit_log", "ocpp_log", "ocpp_message", "ocpp_charger", "net_event", "net_device", "action_log", "person", "app_setting")
SCHEMA = (
    "CREATE TABLE app_log (id bigint GENERATED ALWAYS AS IDENTITY, at timestamptz, level text, process text, module text, logger text, message text, exc text, repeats int DEFAULT 1)",
    "CREATE TABLE audit_log (id bigint GENERATED ALWAYS AS IDENTITY, at timestamptz, client text, method text, path text, status int, peer text, person_id uuid)",
    "CREATE TABLE ocpp_charger (id text PRIMARY KEY)",
    "CREATE TABLE ocpp_log (id bigint GENERATED ALWAYS AS IDENTITY, at timestamptz, charger text, facility int, severity int, message text, raw text, from_ip text)",
    "CREATE TABLE ocpp_message (id bigint GENERATED ALWAYS AS IDENTITY, at timestamptz, charger text, direction text, kind int, unique_id text, action text, raw text)",
    "CREATE TABLE action_log (id bigint GENERATED ALWAYS AS IDENTITY, at timestamptz DEFAULT now(), module text, what text, why text DEFAULT '', who text, ok boolean DEFAULT true, detail text)",
    "CREATE TABLE net_device (mac text PRIMARY KEY, name text, alias text)",
    "CREATE TABLE net_event (id bigint GENERATED ALWAYS AS IDENTITY, at timestamptz, source text, kind text, mac text, ip text, action text, dest text, port int, proto text, detail jsonb)",
)
ROWS = (
    "INSERT INTO app_log (at, level, process, module, logger, message, exc) SELECT now() - make_interval(mins => i), CASE WHEN i % 3 = 0 THEN 'ERROR' WHEN i % 3 = 1 THEN 'WARNING' ELSE 'INFO' END, 'api', 'floods', 'wa', 'line ' || i, CASE WHEN i = 3 THEN 'Traceback' END FROM generate_series(1, 6) i",
    "INSERT INTO audit_log (at, client, method, path, status) VALUES (now() - interval '1 minute', 'home network', 'PUT', '/v1/modules', 200), (now() - interval '2 minutes', 'someone', 'POST', '/v1/x', 401)",
    "INSERT INTO ocpp_charger VALUES ('CP1'), ('CP2')",
    "INSERT INTO ocpp_log (at, charger, severity, message, raw) VALUES (now() - interval '4 minutes', 'CP1', 3, 'Ground fault', '<11>Ground fault'), (now() - interval '5 minutes', 'CP2', 6, 'Plugged in', 'Plugged in')",
    "INSERT INTO ocpp_message (at, charger, direction, kind, action, raw) VALUES (now() - interval '4 minutes', 'CP1', 'in', 2, 'MeterValues', '[2]'), (now() - interval '4 minutes', 'CP1', 'out', 4, NULL, '[4]')",
    "INSERT INTO net_device VALUES ('aa', 'tablet', 'Kitchen tablet')",
    "INSERT INTO net_event (at, source, kind, action, mac, dest, port) VALUES (now() - interval '1 minute', 'pihole', 'dns', 'block', 'aa', '100%.example.test', 53)",
)


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    if not URL:
        pytest.skip("WA_TEST_DATABASE_URL not set")
    monkeypatch.setenv("API_TOKEN", "tok")
    sync = sa.create_engine(URL)
    drop = [f"DROP TABLE IF EXISTS {t} CASCADE" for t in TABLES]
    with sync.begin() as c:
        for q in (*drop, *SCHEMA, *ROWS):
            c.exec_driver_sql(q.replace("%", "%%"))
    app.state.engine = create_async_engine(URL, poolclass=NullPool)
    try:
        yield TestClient(app)
    finally:
        asyncio.run(app.state.engine.dispose())
        del app.state.engine
        with sync.begin() as c:
            for q in drop:
                c.exec_driver_sql(q)
        sync.dispose()


def ask(c: TestClient, **p: Any) -> list[dict[str, Any]]:
    r = c.get("/v1/logs", headers=H, params=p)
    assert r.status_code == 200, r.text
    return r.json()["lines"]


def test_levels_show_more_as_you_ask_for_more(client: TestClient) -> None:
    assert {x["level"] for x in ask(client, level="error")} == {"error"} and len(ask(client, level="error")) == 3  # two of floods', the ground fault
    warn = ask(client)
    assert len(warn) == 3 + 2 + 1 + 1  # and two warnings, a refused token, the charger's error reply
    info = ask(client, level="info")
    assert len(info) == 6 + 2 + 2 + 1 and not any("MeterValues" in x["text"] for x in info)
    raw = ask(client, level="raw")
    assert len(raw) == 6 + 2 + 2 + 2 + 1
    assert [x["at"] for x in raw] == sorted((x["at"] for x in raw), reverse=True)


def test_by_where_it_came_from_and_by_words(client: TestClient) -> None:
    ocpp = ask(client, module="ocpp", level="raw")
    assert {x["name"] for x in ocpp} == {"Car charger"} and len(ocpp) == 4
    assert next(x for x in ocpp if x["text"] == "Ground fault")["detail"] == "<11>Ground fault"
    assert ask(client, module="changes", level="info")[0]["text"] == "home network: PUT /v1/modules (200)"
    assert "Kitchen tablet" in ask(client, module="network", level="raw")[0]["text"]
    assert len(ask(client, level="raw", q="fault")) == 1 and ask(client, level="info", q="line 3")[0]["detail"] == "Traceback"
    assert len(ask(client, level="raw", q="100%")) == 1  # a percent sign is a percent sign, not "anything"


def test_pages_neither_skip_nor_repeat_a_line(client: TestClient) -> None:
    whole = [(x["at"], x["text"]) for x in ask(client, level="raw", limit=100)]
    for size in (1, 2, 5):
        got, before = [], None
        for _ in range(40):
            p = {"level": "raw", "limit": size, **({"before": before} if before else {})}
            d = client.get("/v1/logs", headers=H, params=p).json()
            got += [(x["at"], x["text"]) for x in d["lines"]]
            before = d["next"]
            if not before:
                break
        assert got == whole, size
    assert client.get("/v1/logs", headers=H, params={"before": "nonsense"}).status_code == 422


def test_where_lines_came_from_most_trouble_first(client: TestClient) -> None:
    got = client.get("/v1/logs/from", headers=H).json()["from"]
    assert got[0]["id"] == "floods" and got[0]["errors"] == 2 and got[0]["warnings"] == 2
    assert {"changes", "ocpp", "network"} <= {x["id"] for x in got}
    assert client.get("/v1/logs").status_code == 401


def test_the_old_pages_go_to_the_list_with_their_filter() -> None:
    c = TestClient(app)
    for old, want in {"/logs/problems?module=floods": "/logs?module=floods", "/logs/charger": "/logs?module=ocpp&level=raw",
                      "/logs/network": "/logs?module=network&level=raw"}.items():  # fmt: skip
        assert c.get(old, follow_redirects=False).headers["location"] == want
    assert c.get("/logs/nonsense").status_code == 404 and c.get("/logs/forwarding").status_code == 200
