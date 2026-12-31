"""World Assistant as the charger's OCPP server: frames, answers, meter values, commands, and (with a database) a
charger connecting, booting, charging, being stopped and restarting, all recorded."""

from __future__ import annotations

import asyncio
import importlib
import json
import os
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
import sqlalchemy as sa
from sqlalchemy import text
from starlette.websockets import WebSocketDisconnect

from app.modules.ocpp import ha, protocol

URL = os.environ.get("WA_TEST_DATABASE_URL")


def test_frames_are_read_and_written() -> None:
    f = protocol.parse('[2,"a1","Heartbeat",{}]')
    assert (f.kind, f.unique_id, f.action, f.payload) == (2, "a1", "Heartbeat", {})
    r = protocol.parse('[3,"x",{"status":"Accepted"}]')
    assert r.kind == 3 and r.payload == {"status": "Accepted"}
    e = protocol.parse('[4,"x","NotSupported","no",{}]')
    assert (e.error_code, e.error_text) == ("NotSupported", "no")
    uid, raw = protocol.call("Reset", {"type": "Soft"})
    assert json.loads(raw) == [2, uid, "Reset", {"type": "Soft"}]
    for bad in ("nope", "{}", '[9,"x"]', '[2,"x","Heartbeat"]'):
        with pytest.raises(protocol.FrameError):
            protocol.parse(bad)
    with pytest.raises(protocol.FrameError) as exc:
        protocol.parse('[2,"keep","Heartbeat",[]]')
    assert exc.value.unique_id == "keep"  # answered with an error, by its id


def test_a_max_current_becomes_a_charging_profile() -> None:
    sp = protocol.command_payload("SetChargingProfile", {"amps": 16}, transaction_id=None)
    p = sp["csChargingProfiles"]
    assert sp["connectorId"] == 0 and p["chargingProfilePurpose"] == "TxDefaultProfile"
    assert p["chargingProfileId"] == protocol.CURRENT_PROFILE_ID
    sched = p["chargingSchedule"]
    assert sched["chargingRateUnit"] == "A" and sched["chargingSchedulePeriod"] == [
        {"startPeriod": 0, "limit": 16.0}
    ]
    assert protocol.command_payload("ClearChargingProfile", {}, transaction_id=None) == {
        "id": protocol.CURRENT_PROFILE_ID
    }
    for bad in (0, 200):
        with pytest.raises(ValueError, match="between 1 and 100"):
            protocol.command_payload("SetChargingProfile", {"amps": bad}, transaction_id=None)


def test_a_frame_is_read_whether_text_or_binary() -> None:
    # some chargers (the Sync EV) send OCPP-J in binary WebSocket frames; receive_text() would raise KeyError('text')
    from starlette.websockets import WebSocketDisconnect

    from app.modules.ocpp.server import _receive

    class FakeWS:
        def __init__(self, msg: dict) -> None:
            self.msg = msg

        async def receive(self) -> dict:
            return self.msg

    frame = '[2,"1","Heartbeat",{}]'
    assert asyncio.run(_receive(FakeWS({"type": "websocket.receive", "text": frame}))) == frame
    assert (
        asyncio.run(_receive(FakeWS({"type": "websocket.receive", "bytes": frame.encode()})))
        == frame
    )
    with pytest.raises(WebSocketDisconnect):
        asyncio.run(_receive(FakeWS({"type": "websocket.disconnect", "code": 1001})))


def test_the_api_runs_with_websocket_compression_and_pings_off() -> None:
    # The charger (Sync EV) could not decompress permessage-deflate frames (uvicorn's default 32 KB window) and is
    # disrupted by uvicorn's automatic pings, so every command WA sent went unanswered while the charger's own messages
    # arrived fine. app/serve.py must run uvicorn with both off (as HA's OCPP server does). Guard it against a refactor.
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    serve = root.joinpath("app", "serve.py").read_text()
    assert "ws_per_message_deflate=False" in serve
    assert "ws_ping_interval=None" in serve and "ws_ping_timeout=None" in serve
    assert (
        "app.serve" in root.joinpath("Dockerfile").read_text()
    )  # the API actually starts via the launcher


def test_a_restart_is_told_from_a_first_boot() -> None:
    boot = {
        "chargePointVendor": "SyncEV",
        "chargePointModel": "EVCP-7KW",
        "firmwareVersion": "1.6.2",
    }
    first = protocol.respond(
        "BootNotification", boot, connected_s=3, booted_before=False, transaction_id=0
    )
    assert first.answer["status"] == "Accepted" and first.answer["interval"] == protocol.HEARTBEAT_S
    assert first.events[0][1].startswith("Charger started up (SyncEV EVCP-7KW, firmware 1.6.2)")
    again = protocol.respond(
        "BootNotification", boot, connected_s=4000, booted_before=True, transaction_id=0
    )
    assert "restarted while still connected" in again.events[0][1]


def test_status_faults_and_sessions() -> None:
    e = protocol.respond("StatusNotification", {"connectorId": 1, "status": "Faulted", "errorCode": "GroundFailure",
                                                "vendorErrorCode": "E12"}, connected_s=60, booted_before=True,
                         transaction_id=0, last_status="Charging")  # fmt: skip
    assert e.charger["status"] == "Faulted" and e.charger["error_code"] == "GroundFailure"
    assert [k for k, _, _ in e.events] == ["fault", "status"] and "E12" in e.events[0][1]
    same = protocol.respond("StatusNotification", {"connectorId": 1, "status": "Charging", "errorCode": "NoError"},
                            connected_s=60, booted_before=True, transaction_id=0, last_status="Charging")  # fmt: skip
    assert same.events == []
    st = protocol.respond("StartTransaction", {"connectorId": 1, "idTag": "WorldAssistant", "meterStart": 1000,
                                               "timestamp": "2026-11-13T22:00:00Z"}, connected_s=60, booted_before=True, transaction_id=7)  # fmt: skip
    assert st.answer["transactionId"] == 7 and st.session_start["meter_start_wh"] == 1000
    sp = protocol.respond("StopTransaction", {"transactionId": 7, "meterStop": 5600, "reason": "Remote"},
                          connected_s=60, booted_before=True, transaction_id=0)  # fmt: skip
    assert sp.session_stop["reason"] == "Remote" and "stopped (Remote" in sp.events[0][1]
    assert (
        protocol.respond(
            "SomethingNew", {}, connected_s=1, booted_before=False, transaction_id=0
        ).error[0]
        == "NotImplemented"
    )


def test_meter_values_in_any_unit_and_phase() -> None:
    m = protocol.meter([
        {"timestamp": "2026-11-13T22:00:00Z", "sampledValue": [{"value": "12.5", "unit": "kWh"}]},
        {"timestamp": "2026-11-13T22:01:00Z", "sampledValue": [
            {"value": "12.6", "measurand": "Energy.Active.Import.Register", "unit": "kWh"},
            {"value": "4.6", "measurand": "Power.Active.Import", "unit": "kW"},
            {"value": "10", "measurand": "Current.Import", "unit": "A", "phase": "L1"},
            {"value": "10", "measurand": "Current.Import", "unit": "A", "phase": "L2"},
            {"value": "230", "measurand": "Voltage", "unit": "V", "phase": "L1-N"},
            {"value": "231", "measurand": "Voltage", "unit": "V", "phase": "L2-N"},
            {"value": "x", "measurand": "SoC"}]},
    ])  # fmt: skip
    assert m == {
        "energy_wh": 12600.0,
        "power_w": 4600.0,
        "current_a": 20.0,
        "voltage_v": 230.0,
        "at": "2026-11-13T22:01:00Z",
    }


def test_commands_are_checked_before_they_go() -> None:
    assert protocol.command_payload("RemoteStartTransaction", {}, transaction_id=None) == {
        "connectorId": 1,
        "idTag": "WorldAssistant",
    }
    assert protocol.command_payload("RemoteStopTransaction", {}, transaction_id=12) == {
        "transactionId": 12
    }
    with pytest.raises(ValueError, match="no charging session"):
        protocol.command_payload("RemoteStopTransaction", {}, transaction_id=None)
    with pytest.raises(ValueError):
        protocol.command_payload("Reset", {"type": "Explode"}, transaction_id=None)
    with pytest.raises(ValueError):
        protocol.command_payload("UpdateFirmware", {}, transaction_id=None)
    assert protocol.command_payload("TriggerMessage", {"message": "MeterValues", "connector": 1}, transaction_id=None) == \
        {"requestedMessage": "MeterValues", "connectorId": 1}  # fmt: skip


def test_home_assistant_sees_the_charger() -> None:
    msgs = ha.discovery("U1HKP")
    ids = [json.loads(p)["default_entity_id"] for _, p, _ in msgs]
    assert (
        "switch.wa_ocpp_charging" in ids
        and "sensor.wa_ocpp_status" in ids
        and "binary_sensor.wa_ocpp_connected" in ids
    )
    sw = next(json.loads(p) for topic, p, _ in msgs if "/switch/" in topic)
    assert sw["command_topic"].endswith("/ocpp/U1HKP/charging/set")
    st = ha.state({"status": "Charging", "meter": {"energy_wh": 13600, "power_w": 4600}, "error_code": "NoError"},
                  {"transaction_id": 3, "meter_start_wh": 12000, "last_meter_wh": 13600, "stopped_at": None})  # fmt: skip
    assert st == {"status": "Charging", "power_kw": 4.6, "energy_kwh": 13.6, "session_kwh": 1.6, "current_a": None,
                  "error": "NoError", "booted_at": None, "session": True, "transaction": 3, "mode": "auto"}  # fmt: skip
    idle = ha.state({"status": "Available", "meter": {"power_w": 4600}}, None)
    assert idle["power_kw"] == 0.0 and idle["session"] is False


# --- a charger's evening, end to end (database) ---------------------------------------------------------------------


class FakeRedis:
    def __init__(self) -> None:
        self.d: dict[str, Any] = {}

    async def get(self, k: str) -> Any:
        return self.d.get(k)

    async def set(self, k: str, v: Any, ex: int | None = None) -> None:
        self.d[k] = v

    async def delete(self, k: str) -> None:
        self.d.pop(k, None)

    async def publish(self, *_a: Any) -> None:
        return None


@pytest.fixture
def db() -> Iterator[str]:
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    mig = importlib.import_module("migrations.versions.0049_ocpp")
    mig_log = importlib.import_module("migrations.versions.0065_charger_log")
    tables = (
        "ocpp_log",
        "ocpp_session",
        "ocpp_event",
        "ocpp_message",
        "ocpp_charger",
        "app_setting",
    )
    sync = sa.create_engine(URL)  # type: ignore[arg-type]
    with sync.begin() as conn:
        for t in tables:
            conn.execute(text(f"DROP TABLE IF EXISTS {t}"))
        conn.execute(
            text(
                "CREATE TABLE app_setting (key text primary key, value jsonb not null, updated_at timestamptz not null default now())"
            )
        )
        with Operations.context(MigrationContext.configure(conn)):
            mig.upgrade()
            mig_log.upgrade()
    yield URL  # type: ignore[misc]
    with sync.begin() as conn:
        for t in tables:
            conn.execute(text(f"DROP TABLE IF EXISTS {t}"))
    sync.dispose()


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
def test_a_stop_closes_the_session_even_when_the_id_does_not_match(db: str) -> None:
    # The Sync EV reports StopTransaction with transactionId 0, not the id World Assistant assigned. The session must
    # still close, or open_transaction keeps returning it and the planner believes the car is charging forever.
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.ocpp import store

    async def go() -> None:
        engine = create_async_engine(URL)  # type: ignore[arg-type]
        try:
            async with engine.begin() as conn:
                tid = await store.next_transaction(conn, "U1HKP")
                assert tid == 1
                await store.session_start(
                    conn,
                    "U1HKP",
                    {
                        "transaction_id": tid,
                        "connector": 1,
                        "id_tag": None,
                        "started_at": "2026-11-20T21:00:00Z",
                        "meter_start_wh": 1000,
                    },
                )
                assert await store.open_transaction(conn, "U1HKP") == tid
                await store.session_meter(
                    conn, "U1HKP", {"transaction_id": 0, "energy_wh": 9000, "power_w": 6900}
                )
                await store.session_stop(
                    conn,
                    "U1HKP",
                    {
                        "transaction_id": 0,
                        "stopped_at": "2026-11-20T23:00:00Z",
                        "meter_stop_wh": 23000,
                        "reason": "EmergencyStop",
                    },
                )
                assert (
                    await store.open_transaction(conn, "U1HKP") is None
                )  # closed despite the id mismatch
                row = (
                    await conn.execute(
                        text(
                            "SELECT meter_stop_wh, reason, last_meter_wh FROM ocpp_session WHERE charger = 'U1HKP'"
                        )
                    )
                ).first()
                assert row[0] == 23000 and row[1] == "EmergencyStop" and row[2] == 9000
        finally:
            await engine.dispose()

    asyncio.run(go())


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
def test_the_charger_syslog_is_kept_matched_and_trimmed(db: str) -> None:
    import types

    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.logs import api as logs_api
    from app.modules.ocpp import store

    async def go() -> None:
        engine = create_async_engine(URL)  # type: ignore[arg-type]
        try:
            async with engine.begin() as conn:
                # a connection records the address the charger came from, for the listener to match on
                await store.charger(
                    conn, "U1HKP", last_seen="2026-11-21T12:00:00Z", peer="10.0.2.101"
                )
                await store.log(conn, [
                    {"charger": "U1HKP", "facility": 1, "severity": 6, "message": "EV plugged in", "raw": "<14>... EV plugged in", "from_ip": "10.0.2.101"},
                    {"charger": "U1HKP", "facility": 1, "severity": 3, "message": "fault F12", "raw": "<11>... fault F12", "from_ip": "10.0.2.101"},
                ])  # fmt: skip
            async with engine.connect() as conn:
                peers = await store.peers(conn)
                assert peers and peers[0]["id"] == "U1HKP" and peers[0]["peer"] == "10.0.2.101"

            # read back through the core logs API (never gated) — newest first, and filterable by severity
            req = types.SimpleNamespace(
                app=types.SimpleNamespace(state=types.SimpleNamespace(engine=engine))
            )
            out = await logs_api.charger(req, "U1HKP", limit=200, before=None, severity=None)  # type: ignore[arg-type]
            assert [l["message"] for l in out["lines"]] == ["fault F12", "EV plugged in"]
            assert out["lines"][0]["severity_word"] == "error"
            errs = await logs_api.charger(req, "U1HKP", limit=200, before=None, severity=3)  # type: ignore[arg-type]
            assert [l["message"] for l in errs["lines"]] == ["fault F12"]

            # the log is trimmed to a month: an old line goes, a recent one stays
            async with engine.begin() as conn:
                await conn.execute(
                    text(
                        "UPDATE ocpp_log SET at = now() - interval '40 days' WHERE message = 'EV plugged in'"
                    )
                )
                gone = await store.log_trim(conn)
            assert gone == 1
            after = await logs_api.charger(req, "U1HKP", limit=200, before=None, severity=None)  # type: ignore[arg-type]
            assert [l["message"] for l in after["lines"]] == ["fault F12"]
        finally:
            await engine.dispose()

    asyncio.run(go())


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
def test_a_charger_connects_charges_is_stopped_and_restarts(
    db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    from app.main import app
    from app.modules.ocpp import server

    monkeypatch.setenv("API_TOKEN", "s3cret")
    monkeypatch.setattr(server, "private_peer", lambda ws: True)
    monkeypatch.setattr(server, "proxied", lambda ws: False)
    monkeypatch.setattr(ha, "started", lambda hub, cid: None)
    monkeypatch.setattr(ha, "changed", lambda hub, cid, with_discovery=False: None)

    async def on(_m: str, _e: Any) -> bool:
        return True

    monkeypatch.setattr("app.modules.gate.is_enabled", on)

    async def no_meter(self: Any, link: Any, every: int) -> None:
        return None

    monkeypatch.setattr(server.Hub, "_meter", no_meter)
    app.state.engine = create_async_engine(db, poolclass=NullPool)
    app.state.redis = FakeRedis()
    server.HUB.engine, server.HUB.redis = app.state.engine, app.state.redis
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def quiet(_app: Any) -> Any:  # no real database or Redis start-up: the test sets them
        yield

    monkeypatch.setattr(app.router, "lifespan_context", quiet)
    with TestClient(app) as c:  # one event loop for the socket and the requests
        _evening(c, app)
    asyncio.run(app.state.engine.dispose())


def _evening(c: Any, app: Any) -> None:
    h = {"Authorization": "Bearer s3cret"}

    def call(ws: Any, uid: str, action: str, payload: dict[str, Any]) -> Any:
        ws.send_text(json.dumps([2, uid, action, payload]))
        return json.loads(ws.receive_text())

    with c.websocket_connect("/ocpp/U1HKP", subprotocols=["ocpp1.6"]) as ws:
        assert ws.accepted_subprotocol == "ocpp1.6"
        assert (
            call(
                ws,
                "1",
                "BootNotification",
                {"chargePointVendor": "SyncEV", "chargePointModel": "EVCP"},
            )[2]["status"]
            == "Accepted"
        )
        call(
            ws,
            "2",
            "StatusNotification",
            {"connectorId": 1, "status": "Preparing", "errorCode": "NoError"},
        )
        start = call(ws, "3", "StartTransaction", {"connectorId": 1, "idTag": "WorldAssistant", "meterStart": 12000,
                                                    "timestamp": datetime.now(UTC).isoformat()})  # fmt: skip
        assert start[2]["transactionId"] == 1
        call(
            ws,
            "4",
            "StatusNotification",
            {"connectorId": 1, "status": "Charging", "errorCode": "NoError"},
        )
        call(ws, "5", "MeterValues", {"connectorId": 1, "transactionId": 1, "meterValue": [
            {"timestamp": datetime.now(UTC).isoformat(), "sampledValue": [{"value": "13600", "unit": "Wh"},
                                                                           {"value": "4600", "measurand": "Power.Active.Import", "unit": "W"}]}]})  # fmt: skip

        # Stop from the API: the command goes down this socket; the "charger" answers it
        import threading

        got: dict[str, Any] = {}
        t = threading.Thread(
            target=lambda: got.update(r=c.post("/v1/ocpp/U1HKP/stop", headers=h).json())
        )
        t.start()
        cmd = json.loads(ws.receive_text())
        assert cmd[2] == "RemoteStopTransaction" and cmd[3] == {"transactionId": 1}
        ws.send_text(json.dumps([3, cmd[1], {"status": "Accepted"}]))
        t.join(10)
        assert got["r"]["ok"] is True and got["r"]["answer"] == {"status": "Accepted"}
        call(ws, "6", "StopTransaction", {"transactionId": 1, "meterStop": 13700, "reason": "Remote",
                                          "timestamp": datetime.now(UTC).isoformat()})  # fmt: skip
        # in Auto, with the plan wanting a charge: a fault, then back to ready, and the session is started again
        app.state.redis.d["wa:ocpp:wanted:U1HKP"] = "1"
        call(
            ws,
            "6a",
            "StatusNotification",
            {
                "connectorId": 1,
                "status": "Faulted",
                "errorCode": "OtherError",
                "vendorErrorCode": "E12",
            },
        )
        call(
            ws,
            "6b",
            "StatusNotification",
            {"connectorId": 1, "status": "Preparing", "errorCode": "NoError"},
        )
        again = json.loads(ws.receive_text())
        assert again[2] == "RemoteStartTransaction" and again[3]["connectorId"] == 1
        ws.send_text(json.dumps([3, again[1], {"status": "Accepted"}]))
        # it restarts without dropping the link
        call(
            ws, "7", "BootNotification", {"chargePointVendor": "SyncEV", "chargePointModel": "EVCP"}
        )
        bad = ws.send_text('[2,"8","Heartbeat",[]]') or json.loads(ws.receive_text())
        assert bad[0] == 4 and bad[1] == "8"
        ws.close()  # and let the server record the drop before the test client cancels it
        __import__("time").sleep(0.5)

    import time

    for _ in range(50):  # the drop is recorded as the socket closes, just after the client has gone
        ch = c.get("/v1/ocpp", headers=h).json()["chargers"][0]
        if ch["week"]["drops"]:
            break
        time.sleep(0.1)
    assert (
        ch["id"] == "U1HKP"
        and ch["boot"]["chargePointVendor"] == "SyncEV"
        and ch["week"]["boots"] == 2
    )
    assert ch["week"]["drops"] == 1 and ch["meter"]["energy_wh"] == 13600, c.get(
        "/v1/ocpp/U1HKP/events", headers=h
    ).json()
    s = c.get("/v1/ocpp/U1HKP/sessions", headers=h).json()["sessions"][0]
    assert (s["kwh"], s["reason"]) == (1.7, "Remote")
    ev = [e["text"] for e in c.get("/v1/ocpp/U1HKP/events", headers=h).json()["events"]]
    assert any("restarted while still connected" in e for e in ev) and any(
        e.startswith("Disconnected after") for e in ev
    )
    assert any(e == "RemoteStopTransaction: Accepted" for e in ev)
    assert any(e.startswith("Charging again after the charger stopped") for e in ev)
    assert any(e.startswith("Fault: OtherError (E12)") for e in ev)
    msgs = c.get("/v1/ocpp/U1HKP/messages", headers=h).json()["messages"]
    # 9 calls and their answers, the stop and the start sent again with their answers, the error
    assert {m["direction"] for m in msgs} == {"in", "out"} and len(msgs) == 23
    # not a listed charger: refused once any are listed
    assert c.put("/v1/ocpp/settings", json={"chargers": ["U1HKP"]}, headers=h).status_code == 200
    with pytest.raises(WebSocketDisconnect), c.websocket_connect("/ocpp/OTHER") as ws2:
        ws2.receive_text()
    assert c.post("/v1/ocpp/U1HKP/start", headers=h).status_code == 409  # not connected now
    # the address given as ws://<server>:8010/ocpp/ and the charger adding "/U1HKP" to it: //U1HKP still reaches it
    with c.websocket_connect("/ocpp//U1HKP", subprotocols=["ocpp1.6"]) as ws3:
        ws3.send_text(
            json.dumps(
                [
                    2,
                    "b",
                    "BootNotification",
                    {"chargePointVendor": "SyncEV", "chargePointModel": "EVCP"},
                ]
            )
        )
        assert json.loads(ws3.receive_text())[2]["status"] == "Accepted"


def test_the_master_switch_is_offered_to_home_assistant() -> None:
    from app.modules.ocpp import ha

    topics = {t: json.loads(p) for t, p, _ in ha.discovery("U1HKP")}
    sel = next(v for t, v in topics.items() if "/select/" in t)
    assert sel["options"] == ["Off", "On", "Auto", "Charge now"] and sel["command_topic"].endswith(
        "/ocpp/U1HKP/mode/set"
    )
    assert ha.state({"status": "Charging"}, None, "on")["mode"] == "on"


def test_the_address_given_to_a_charger_is_on_the_home_network() -> None:
    from app.modules.ocpp.api import address

    assert address("10.0.2.20:8010") == "ws://10.0.2.20:8010/ocpp/"
    assert address("192.168.1.5") == "ws://192.168.1.5:8010/ocpp/"
    for other in ("world-assistant.tailad4b24.ts.net", "100.101.2.3:8010", "localhost:8010", None):
        assert address(other) == "ws://<this server's home network address>:8010/ocpp/"
    assert (
        address("world-assistant.tailad4b24.ts.net", "10.0.2.49") == "ws://10.0.2.49:8010/ocpp/"
    )  # set on the page


# --- the ocpp2mqtt backend -------------------------------------------------------------------------------------


def test_ocpp2mqtt_commands_map_to_the_bridge_snake_case(monkeypatch: pytest.MonkeyPatch) -> None:
    # A World Assistant OCPP command (CamelCase action, camelCase payload) becomes ocpp2mqtt's snake_case action and
    # args (the ocpp library's keyword names), published on the charger's cmd topic.
    from app.modules.ocpp import bridge, protocol

    sent: list[tuple[str, str, dict[str, Any]]] = []

    async def fake_publish(
        engine: Any, cid: str, name: str, args: dict[str, Any]
    ) -> dict[str, Any]:
        sent.append((cid, name, args))
        return {"ok": True, "answer": None, "sent": {"action": name, "args": args}, "error": None}

    monkeypatch.setattr(bridge, "publish_command", fake_publish)

    async def charger_tx(engine: Any, cid: str) -> int:
        return 1  # ocpp2mqtt's own number, whatever World Assistant calls the session

    monkeypatch.setattr(bridge, "charger_transaction", charger_tx)

    async def go() -> None:
        for action, raw in [("RemoteStartTransaction", {}), ("RemoteStopTransaction", {"transaction_id": 7}),
                            ("TriggerMessage", {"message": "StatusNotification"}), ("ChangeAvailability", {"type": "Inoperative"}),
                            ("SetChargingProfile", {"amps": 16}), ("Reset", {"type": "Soft"})]:  # fmt: skip
            payload = protocol.command_payload(action, raw, transaction_id=None)
            await bridge.command(None, "U1HKP", action, payload)
        # an action ocpp2mqtt has no mapping for is refused, not published
        bad = await bridge.command(None, "U1HKP", "GetLocalListVersion", {})
        assert bad == {"ok": False, "error": "GetLocalListVersion is not available over ocpp2mqtt"}

    asyncio.run(go())
    by_name = {name: args for _cid, name, args in sent}
    assert by_name["remote_start_transaction"] == {"connector_id": 1, "id_tag": protocol.ID_TAG}
    assert by_name["remote_stop_transaction"] == {"transaction_id": 1}  # the charger's number, not ours (7)
    assert by_name["trigger_message"] == {"requested_message": "StatusNotification"}
    assert by_name["change_availability"] == {"connector_id": 0, "type": "Inoperative"}
    assert (
        by_name["set_charging_profile"]["connector_id"] == 0
        and "cs_charging_profiles" in by_name["set_charging_profile"]
    )
    assert by_name["reset"] == {"type": "Soft"}


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
def test_ocpp2mqtt_apply_mode_publishes_the_right_commands(
    db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.ocpp import bridge, protocol

    calls: list[tuple[str, dict[str, Any]]] = []

    async def fake_publish(
        engine: Any, cid: str, name: str, args: dict[str, Any]
    ) -> dict[str, Any]:
        calls.append((name, args))
        return {"ok": True, "answer": None, "sent": {"action": name, "args": args}, "error": None}

    monkeypatch.setattr(bridge, "publish_command", fake_publish)

    async def go() -> None:
        engine = create_async_engine(URL)  # type: ignore[arg-type]
        try:
            # off with no session open: just block charging (no RemoteStop without a transaction id)
            calls.clear()
            await bridge.apply_mode(engine, "U1HKP", "off")
            assert calls == [("charging_enabled", "OFF")]
            # on: enable the gate, then start a charge with World Assistant's tag (command() enables before starting)
            calls.clear()
            await bridge.apply_mode(engine, "U1HKP", "on")
            assert calls == [
                ("charging_enabled", "ON"),
                ("remote_start_transaction", {"connector_id": 1, "id_tag": protocol.ID_TAG}),
            ]
            # auto: block until the planner decides to charge (the charger does not free-vend)
            calls.clear()
            await bridge.apply_mode(engine, "U1HKP", "auto")
            assert calls == [("charging_enabled", "OFF")]
        finally:
            await engine.dispose()

    asyncio.run(go())


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
def test_ocpp2mqtt_state_is_recorded_and_a_session_inferred(
    db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.ocpp import bridge, store

    monkeypatch.setattr(ha, "changed", lambda hub, cid, with_discovery=False: None)

    async def go() -> None:
        engine = create_async_engine(URL)  # type: ignore[arg-type]
        try:
            b = bridge.Bridge()
            b.engine, b.redis = engine, FakeRedis()
            await b._state("U1HKP", "charge_point_vendor", "SyncEV")
            await b._state("U1HKP", "charge_point_model", "EVCP")
            await b._state("U1HKP", "firmware_version", "1.6.2")
            await b._state("U1HKP", "connection_state", "CONNECTED")
            await b._state("U1HKP", "energy_active_import_register", "12500")
            await b._state("U1HKP", "power_active_import", "6900")
            await b._state("U1HKP", "status", "Charging")  # starts a session
            async with engine.connect() as conn:
                rows = await store.chargers(conn)
                assert rows and rows[0]["connected"] is True and rows[0]["status"] == "Charging"
                assert (
                    rows[0]["meter"]["energy_wh"] == 12500 and rows[0]["meter"]["power_w"] == 6900
                )
                assert rows[0]["boot"]["charge_point_vendor"] == "SyncEV"
                assert await store.open_transaction(conn, "U1HKP") is not None
            await b._state("U1HKP", "status", "Available")  # unplugged: the session closes
            async with engine.connect() as conn:
                assert await store.open_transaction(conn, "U1HKP") is None
        finally:
            await engine.dispose()

    asyncio.run(go())


def test_the_meter_is_asked_for_while_a_car_is_plugged_in_and_not_too_often() -> None:
    """The Sync EV never sends meter values unprompted, so over ocpp2mqtt they have to be asked for."""
    from app.modules.ocpp.bridge import meter_due

    assert meter_due("Charging", True, None, 100.0, 60)
    assert not meter_due("Charging", True, 100.0, 130.0, 60)  # asked 30 s ago
    assert meter_due("Charging", True, 100.0, 160.0, 60)
    assert meter_due("Charging", True, 100.0, 116.0, 5)  # never faster than every 15 s
    assert not meter_due("Charging", False, None, 100.0, 60)  # not connected
    assert not meter_due("Available", True, None, 100.0, 60)  # nothing plugged in
    # A missed change to Charging (the charger drops off now and then) must not stop the readings: 0 kW all charge.
    for plugged in ("Preparing", "SuspendedEV", "SuspendedEVSE", "Finishing"):
        assert meter_due(plugged, True, None, 100.0, 60)


def test_a_connected_charger_is_asked_its_status_every_few_minutes() -> None:
    from app.modules.ocpp.bridge import status_due

    assert status_due(True, None, 100.0)
    assert not status_due(True, 100.0, 200.0)
    assert status_due(True, 100.0, 400.0)
    assert not status_due(False, None, 100.0)


def test_power_drawn_while_not_known_to_be_charging_asks_the_status_at_once() -> None:
    import asyncio

    from app.modules.ocpp import bridge as b

    br = b.Bridge()
    br.status["CP1"] = "SuspendedEV"
    br.status_asked["CP1"] = 1.0
    recorded: list = []

    async def rec(cid, **kw):
        recorded.append(kw)

    br._record = rec  # type: ignore[method-assign]
    asyncio.run(br._state("CP1", "power_active_import", "7100"))
    assert "CP1" not in br.status_asked and recorded[0]["meter"]["power_w"] == 7100
    br.status["CP1"] = "Charging"
    br.status_asked["CP1"] = 1.0
    asyncio.run(br._state("CP1", "power_active_import", "7100"))
    assert br.status_asked["CP1"] == 1.0


# --- the target guard (app/modules/ocpp/guard.py) and the ocpp2mqtt fixes of 0.105 ------------------------------------


def test_the_guard_acts_only_on_a_fresh_reading_at_or_past_the_target_without_boost() -> None:
    from app.modules.ocpp.guard import Car

    assert Car(soc=80, age_s=60, target=80, boost=False).at_target
    assert Car(soc=95, age_s=600, target=80, boost=False).at_target
    assert not Car(soc=79, age_s=60, target=80, boost=False).at_target
    assert not Car(soc=95, age_s=60, target=80, boost=True).at_target  # Boost to 100% overrides it
    assert not Car(soc=95, age_s=3600, target=80, boost=False).at_target  # stale: does nothing, rather than guess
    assert not Car(soc=None, age_s=None, target=80, boost=False).at_target


def _guard_car(monkeypatch: pytest.MonkeyPatch, **kw: Any) -> None:
    from app.modules.ocpp import guard

    c = guard.Car(**{"soc": 95.0, "age_s": 60.0, "target": 80.0, "boost": False, **kw})

    async def car(conn: Any, now: Any = None) -> Any:
        return c

    monkeypatch.setattr(guard, "car", car)


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
def test_a_repeated_connected_from_ocpp2mqtt_is_not_a_new_connection(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.ocpp import bridge

    applied: list[str] = []
    monkeypatch.setattr(ha, "changed", lambda hub, cid, with_discovery=False: None)

    async def after(cid: str) -> None:
        applied.append(cid)

    async def go() -> int:
        engine = create_async_engine(URL)  # type: ignore[arg-type]
        try:
            b = bridge.Bridge()
            b.engine, b.redis = engine, FakeRedis()
            monkeypatch.setattr(b, "_apply_after_connect", after)
            for _ in range(5):  # ocpp2mqtt said it five times
                await b._state("U1HKP", "connection_state", "CONNECTED")
                await asyncio.sleep(0)
            await b._state("U1HKP", "connection_state", "DISCONNECTED")
            await b._state("U1HKP", "connection_state", "CONNECTED")
            await asyncio.sleep(0)
            async with engine.connect() as conn:
                return int((await conn.execute(text("SELECT count(*) FROM ocpp_event WHERE kind = 'connected'"))).scalar())
        finally:
            await engine.dispose()

    assert asyncio.run(go()) == 2
    assert applied == ["U1HKP", "U1HKP"]  # the mode once per real connection, not every 10 seconds


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
def test_home_assistant_s_switch_now_reaches_an_ocpp2mqtt_charger(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.ocpp import bridge, store

    calls: list[tuple[str, Any]] = []
    monkeypatch.setattr(ha, "changed", lambda hub, cid, with_discovery=False: None)

    async def fake_publish(engine: Any, cid: str, name: str, args: Any, quiet: bool = False) -> dict[str, Any]:
        calls.append((name, args))
        return {"ok": True}

    monkeypatch.setattr(bridge, "publish_command", fake_publish)

    async def go() -> list[str]:
        engine = create_async_engine(URL)  # type: ignore[arg-type]
        try:
            b = bridge.Bridge()
            b.engine, b.redis = engine, FakeRedis()
            await b._state("U1HKP", "status", "Charging")  # a charge is running
            await b._ha_command("U1HKP/charging/set", b"OFF")  # control off (the default): nothing is sent
            assert calls == []
            async with engine.begin() as conn:
                await store.save_settings(conn, {**await store.settings(conn), "ha_control": True})
            await b._state("U1HKP", "transaction_id", "3")  # the charger's number for it, from its MeterValues
            _guard_car(monkeypatch, soc=60.0)
            await b._ha_command("U1HKP/charging/set", b"OFF")  # Home Assistant's plan: stop
            assert calls[-2] == ("remote_stop_transaction", {"transaction_id": 3})
            assert calls[-1] == ("charging_enabled", "OFF")
            calls.clear()
            await b._ha_command("U1HKP/charging/set", b"ON")  # below target: starts
            assert [c[0] for c in calls] == ["charging_enabled", "remote_start_transaction"]
            calls.clear()
            _guard_car(monkeypatch, soc=85.0)
            await b._ha_command("U1HKP/charging/set", b"ON")  # past its target: refused
            assert calls == []
            async with engine.connect() as conn:
                return [r[0] for r in (await conn.execute(text("SELECT text FROM ocpp_event WHERE kind = 'command' ORDER BY id"))).all()]
        finally:
            await engine.dispose()

    events = asyncio.run(go())
    assert events[0] == "Home Assistant asked to off: not done, Home Assistant may not start or stop charging (Charger page)"
    assert events[-1] == "Home Assistant asked to charge: not started: the car is at 85%, its target is 80%"
    _ = store


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
def test_the_guard_stops_a_charge_at_the_target_once_and_only_in_auto(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.ocpp import bridge, guard, server, store

    stops: list[Any] = []
    monkeypatch.setattr(ha, "changed", lambda hub, cid, with_discovery=False: None)

    async def fake_command(engine: Any, cid: str, action: str, payload: Any) -> dict[str, Any]:
        stops.append((action, payload))
        return {"ok": True}

    monkeypatch.setattr(bridge, "command", fake_command)

    async def go() -> None:
        engine = create_async_engine(URL)  # type: ignore[arg-type]
        redis = FakeRedis()
        try:
            async with engine.begin() as conn:
                await store.save_settings(conn, {**await store.settings(conn), "backend": "ocpp2mqtt", "mode": "auto"})
            b = bridge.Bridge()
            b.engine, b.redis = engine, redis
            await b._state("U1HKP", "status", "Charging")
            _guard_car(monkeypatch, soc=79.0)
            assert await guard.enforce(engine, redis) == []  # below target: left alone
            _guard_car(monkeypatch, soc=95.0, age_s=4000.0)
            assert await guard.enforce(engine, redis) == []  # stale reading: left alone
            _guard_car(monkeypatch, soc=81.0)
            redis.d[server.wanted_key("U1HKP")] = "1"
            assert len(await guard.enforce(engine, redis)) == 1
            assert stops[-1][0] == "RemoteStopTransaction"
            assert redis.d[server.wanted_key("U1HKP")] == "0"  # no restart picks it up again
            assert await guard.enforce(engine, redis) == []  # sent lately: not again for a while
            async with engine.begin() as conn:
                await store.save_settings(conn, {**await store.settings(conn), "mode": "on"})
            redis.d.clear()
            assert await guard.enforce(engine, redis) == []  # On means charge: left alone
        finally:
            await engine.dispose()

    asyncio.run(go())


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
def test_the_guard_reads_the_dashboard_figure_its_age_and_the_car_s_target() -> None:
    from datetime import UTC, datetime, timedelta

    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.ocpp import guard

    sync = sa.create_engine(URL)  # type: ignore[arg-type]
    with sync.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS vehicle"))
        conn.execute(text("DROP TABLE IF EXISTS ovms_metric"))
        conn.execute(text("CREATE TABLE vehicle (id text primary key, name text, kind text, target_soc int, charge_boost boolean)"))
        conn.execute(text("CREATE TABLE ovms_metric (vehicle text, metric text, value text, updated_at timestamptz, PRIMARY KEY (vehicle, metric))"))
        conn.execute(text("INSERT INTO vehicle VALUES ('car', 'Car', 'ev', 85, false)"))
        now = datetime.now(UTC)
        conn.execute(text("INSERT INTO ovms_metric VALUES ('V1', 'xnl.v.b.soc.instrument', '86', :t), ('V1', 'v.b.soc', '70', :t)"),
                     {"t": now - timedelta(minutes=4)})  # fmt: skip

    async def go() -> Any:
        engine = create_async_engine(URL)  # type: ignore[arg-type]
        try:
            async with engine.connect() as conn:
                return await guard.car(conn)
        finally:
            await engine.dispose()

    try:
        c = asyncio.run(go())
    finally:
        with sync.begin() as conn:
            conn.execute(text("DROP TABLE IF EXISTS vehicle"))
            conn.execute(text("DROP TABLE IF EXISTS ovms_metric"))
        sync.dispose()
    assert c.soc == 86 and c.target == 85 and not c.boost  # the dashboard figure, not the low GID one
    assert 200 < c.age_s < 300 and c.at_target


def test_without_home_assistant_control_the_switch_is_removed_and_the_mode_stays() -> None:
    topics = {t: body for t, body, _ in ha.discovery("U1HKP", control=False)}
    gone = [t for t, body in topics.items() if body == ""]
    assert len(gone) == 1 and "/switch/" in gone[0]
    assert any("/select/" in t and body for t, body in topics.items())  # Off/On/Auto stays, a manual override
    assert sum(1 for b in topics.values() if b) == len(ha.SENSORS) + 2  # the sensors, "connected" and the select
    on = {t: body for t, body, _ in ha.discovery("U1HKP", control=True)}
    assert all(on.values()) and any("/switch/" in t for t in on)


# --- what counts as a fault, a restart and a drop ----------------------------------------------------------------------------------


def test_a_fault_is_noted_when_it_begins_and_when_it_is_over() -> None:
    say = lambda code, was: [(k, t) for k, t, _ in protocol.fault_events(code, was)]
    assert say("GroundFailure", None) == say("GroundFailure", "NoError") == [("fault", "Fault: GroundFailure")]
    assert say("GroundFailure", "GroundFailure") == say("NoError", None) == []
    assert say("NoError", "WeakSignal") == [("status", "Fault over: WeakSignal")]
    assert [k for k, _ in say("WeakSignal", "GroundFailure")] == ["status", "fault"]
    p = {"connectorId": 1, "status": "Faulted", "errorCode": "GroundFailure"}
    again = protocol.respond("StatusNotification", p, connected_s=60, booted_before=True, transaction_id=0, last_status="Faulted", last_code="GroundFailure")
    assert again.events == []  # the built-in server too


@pytest.mark.skipif(not URL, reason="WA_TEST_DATABASE_URL not set")
def test_world_assistant_restarting_is_not_the_charger_restarting(db: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """The broker keeps the bridge's messages and gives them again to a World Assistant that has just started."""
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.ocpp import api, bridge

    monkeypatch.setattr(ha, "changed", lambda hub, cid, with_discovery=False: None)

    async def after(_self: object, _cid: str) -> None:
        return None

    monkeypatch.setattr(bridge.Bridge, "_apply_after_connect", after)
    now = {"t": 1000.0}

    async def go() -> list[list[tuple[str, str]]]:
        engine = create_async_engine(URL)  # type: ignore[arg-type]
        seen: list[list[tuple[str, str]]] = []

        async def feed(b: bridge.Bridge, said: list[tuple[str, str]], old: bool) -> None:
            for k, v in said:
                await b._message("wa/ocpp", f"wa/ocpp/CP1/state/{k}", v.encode(), old)

        async def new() -> list[tuple[str, str]]:
            async with engine.begin() as c:
                rows = (await c.execute(text("SELECT kind, text FROM ocpp_event ORDER BY id"))).all()
                await c.execute(text("DELETE FROM ocpp_event"))
            return [(r[0], r[1]) for r in rows]

        def one() -> bridge.Bridge:
            b = bridge.Bridge()
            b.engine, b.redis = engine, FakeRedis()
            return b

        try:
            monkeypatch.setattr(asyncio.get_running_loop(), "time", lambda: now["t"], raising=False)
            who = [("charge_point_vendor", "SyncEV"), ("charge_point_model", "EVCP"), ("firmware_version", "1.6.2")]
            b = one()
            await feed(b, [*who, ("error_code", "GroundFailure"), ("connection_state", "CONNECTED")], False)
            seen.append(await new())
            now["t"] += 300
            await feed(b, [("error_code", "GroundFailure"), ("connection_state", "CONNECTED")], False)  # its next status: nothing new
            seen.append(await new())
            b = one()  # World Assistant restarts, and is given all of it again
            await feed(b, [*who, ("error_code", "GroundFailure"), ("connection_state", "CONNECTED")], True)
            seen.append(await new())
            now["t"] += 300
            await feed(b, [*who, ("error_code", "NoError")], False)  # the charger really starts up, and the fault has gone
            seen.append(await new())
            b = one()  # it dropped off while World Assistant was away
            await feed(b, [("connection_state", "DISCONNECTED")], True)
            seen.append(await new())
            await feed(b, [("connection_state", "CONNECTED"), ("connection_state", "DISCONNECTED"), ("service_started", "x")], False)
            seen.append(await new())
            async with engine.begin() as c:  # a week of old lines: the same fault every five minutes for an hour and a half, and later again
                for mins, kind, words in [*((m, "fault", "Fault: GroundFailure") for m in range(600, 690, 5)), (100, "fault", "Fault: GroundFailure (x), status Faulted"),
                                          (50, "fault", "Fault: WeakSignal"), (45, "fault", "Fault: InternalError"), (40, "boot", "Charger: SyncEV"), (30, "boot", "Charger started up")]:  # fmt: skip
                    await c.execute(text("INSERT INTO ocpp_event (charger, kind, text, at) VALUES ('CP1', :k, :t, now() - make_interval(mins => :m))"), {"k": kind, "t": words, "m": mins})
                week = (await api.the_week(c))["CP1"]
            assert week == {"boots": 1, "drops": 0, "faults": 3, "weak_signal": 1, "main_fault": {"code": "GroundFailure", "words": "a ground (earth) fault", "times": 2}}
            return seen
        finally:
            await engine.dispose()

    first, same, restarted, real, away, bridge_restart = asyncio.run(go())
    assert [k for k, _ in first] == ["boot", "fault", "connected"]
    assert same == restarted == []
    assert real == [("boot", "Charger started up (SyncEV EVCP, firmware 1.6.2)"), ("status", "Fault over: GroundFailure")]
    assert [k for k, _ in away] == ["disconnected"]
    assert [k for k, _ in bridge_restart] == ["connected", "status"] and "itself restarted" in bridge_restart[1][1]


def test_the_week_in_words() -> None:
    from app.modules.ocpp.tools import week_words

    m = {"code": "GroundFailure", "words": "a ground (earth) fault", "times": 2}
    assert week_words({"boots": 1, "drops": 8, "faults": 3, "weak_signal": 1, "main_fault": m}) == "1 restart, 8 drops, weak signal 1 time, 3 faults (mostly a ground (earth) fault, GroundFailure)"
    assert week_words({"boots": 0, "drops": 0, "faults": 0, "weak_signal": 0, "main_fault": None}) == "0 restarts, 0 drops, 0 faults"
