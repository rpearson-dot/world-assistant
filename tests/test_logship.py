"""Sending the logs to a syslog server (app/logship.py) and the provided server that keeps them (app/logstore.py)."""

from __future__ import annotations

import asyncio
import logging
import os
import socket
import socketserver
import threading
import time
from pathlib import Path

import pytest

from app import logship, logstore


@pytest.fixture(autouse=True)
def _root_at_info():
    """As configure_logging sets it in the containers (WA_LOG_LEVEL, INFO by default)."""
    root = logging.getLogger()
    before = root.level
    root.setLevel(logging.INFO)
    yield
    root.setLevel(before)


# --- settings --------------------------------------------------------------------------------------------------


def test_settings_are_checked_and_filled_in() -> None:
    assert logship.clean(None)["mode"] == "off"
    s = logship.clean({"mode": "External", "host": " logs.lan ", "port": "6514", "protocol": "TLS", "level": "warning"})
    assert s == {"mode": "external", "host": "logs.lan", "port": 6514, "protocol": "tls", "level": "WARNING",
                 "ca_file": "", "containers": False}  # fmt: skip
    for bad in ({"mode": "sometimes"}, {"protocol": "carrier-pigeon"}, {"level": "LOUD"}, {"port": 0},
                {"port": "x"}, {"mode": "external", "host": ""}, {"mode": "external", "host": "a b"}):  # fmt: skip
        with pytest.raises(ValueError):
            logship.clean(bad)


def test_where_each_mode_sends() -> None:
    assert logship.target(logship.clean({"mode": "off"})) is None
    b = logship.target(logship.clean({"mode": "bundled", "protocol": "udp", "level": "ERROR"}))
    assert (b.host, b.port, b.protocol, b.level) == ("wa-logs", 1514, "tcp", "ERROR")  # inside the stack: always TCP
    e = logship.target(logship.clean({"mode": "external", "host": "10.0.0.9", "port": 514, "protocol": "udp"}))
    assert (e.host, e.port, e.protocol) == ("10.0.0.9", 514, "udp")


def test_a_line_is_rfc_5424_with_the_module_as_its_message_id() -> None:
    rec = logging.makeLogRecord({"name": "wa.ocpp.mqtt", "levelname": "ERROR", "created": 0.0})
    got = logship.line(rec, '{"msg": "x"}', "wa-listeners", "world-assistant").decode()
    assert got.startswith("<131>1 1970-01-01T00:00:00.000Z world-assistant wa-listeners ")  # local0.err = 16*8+3
    assert got.endswith(' ocpp - {"msg": "x"}')
    other = logging.makeLogRecord({"name": "uvicorn.error", "levelname": "INFO"})
    assert " core - " in logship.line(other, "y", "wa-api", "h").decode()


# --- sending, against real sockets -------------------------------------------------------------------------------


class _Tcp(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def _tcp_server() -> tuple[_Tcp, list[bytes]]:
    got: list[bytes] = []

    class H(socketserver.BaseRequestHandler):
        def handle(self) -> None:
            buf = b""
            while chunk := self.request.recv(65536):
                buf += chunk
                while b" " in buf:
                    n, _, rest = buf.partition(b" ")
                    if len(rest) < int(n):
                        break
                    got.append(rest[: int(n)])
                    buf = rest[int(n):]

    srv = _Tcp(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, got


def _wait(cond, seconds: float = 3.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_the_forwarder_sends_every_module_s_lines_over_tcp_and_follows_a_change_of_level() -> None:
    srv, got = _tcp_server()
    port = srv.server_address[1]
    fwd = logship.Forwarder("wa-worker")
    try:
        fwd.apply(logship.Target("127.0.0.1", port, "tcp", "INFO"))
        logging.getLogger("wa.nh").info("polled")
        logging.getLogger("wa.fuel").debug("not sent: below the level")
        logging.getLogger("wa.planner").error("failed", exc_info=(ValueError, ValueError("boom"), None))
        assert _wait(lambda: len(got) >= 2)
        text = [g.decode() for g in got]
        assert " wa-worker " in text[0] and " nh - " in text[0] and '"msg": "polled"' in text[0]
        assert " planner - " in text[1] and "ValueError: boom" in text[1]
        assert not any("not sent" in t for t in text)
        fwd.apply(logship.Target("127.0.0.1", port, "tcp", "ERROR"))
        logging.getLogger("wa.nh").info("quiet now")
        logging.getLogger("wa.nh").error("still sent")
        assert _wait(lambda: any("still sent" in g.decode() for g in got))
        assert not any("quiet now" in g.decode() for g in got)
    finally:
        fwd.stop()
        srv.shutdown()
        srv.server_close()


def test_udp_sends_one_datagram_per_line() -> None:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", 0))
    s.settimeout(3)
    fwd = logship.Forwarder("wa-api")
    try:
        fwd.apply(logship.Target("127.0.0.1", s.getsockname()[1], "udp", "WARNING"))
        logging.getLogger("wa.tfl").warning("a board is late")
        data = s.recv(65536).decode()
        assert data.startswith("<132>1 ") and "a board is late" in data
    finally:
        fwd.stop()
        s.close()


def test_an_absent_server_never_holds_the_process_up() -> None:
    dead = socket.socket()
    dead.bind(("127.0.0.1", 0))
    port = dead.getsockname()[1]
    dead.close()  # nothing listens there
    fwd = logship.Forwarder("wa-api")
    before = logship.stats["failed"]
    try:
        fwd.apply(logship.Target("127.0.0.1", port, "tcp", "INFO"))
        t = time.monotonic()
        for i in range(2000):
            logging.getLogger("wa.x").info("line %d", i)
        assert time.monotonic() - t < 1.0  # logging returned at once
        assert _wait(lambda: logship.stats["failed"] > before)
    finally:
        fwd.stop()


def test_off_removes_the_handler() -> None:
    srv, got = _tcp_server()
    fwd = logship.Forwarder("wa-api")
    try:
        fwd.apply(logship.Target("127.0.0.1", srv.server_address[1], "tcp", "INFO"))
        n = len(logging.getLogger().handlers)
        fwd.apply(None)
        assert len(logging.getLogger().handlers) == n - 1
        logging.getLogger("wa.x").error("after off")
        time.sleep(0.2)
        assert not any(b"after off" in g for g in got)
    finally:
        fwd.stop()
        srv.shutdown()
        srv.server_close()


def test_the_test_button_says_whether_a_line_went() -> None:
    srv, got = _tcp_server()
    try:
        ok = logship.send_test({"mode": "external", "host": "127.0.0.1", "port": srv.server_address[1], "protocol": "tcp"})
        assert ok["ok"] and _wait(lambda: any(b"a test line" in g for g in got))
    finally:
        srv.shutdown()
        srv.server_close()
    dead = socket.socket()
    dead.bind(("127.0.0.1", 0))
    port = dead.getsockname()[1]
    dead.close()
    bad = logship.send_test({"mode": "external", "host": "127.0.0.1", "port": port, "protocol": "tcp"})
    assert not bad["ok"] and "not sent" in bad["message"]
    assert logship.send_test({"mode": "off"})["ok"] is False


# --- the provided server ------------------------------------------------------------------------------------------


def test_each_sender_gets_its_own_folder() -> None:
    assert logstore.sender_of(b"<134>1 2026-12-05T10:00:00Z world-assistant wa-api 7 nh - {}") == "wa-api"
    # Docker's syslog driver, rfc5424micro, tag = container name
    assert logstore.sender_of(b"<30>1 2026-12-05T10:00:00.123456Z nas world-assistant-wa-db-1 99 - - LOG: x") == "world-assistant-wa-db-1"
    assert logstore.sender_of(b"<30>Dec  5 10:00:00 nas wa-redis[12]: ready") == "wa-redis"
    assert logstore.sender_of(b"<30>1 t h ../../etc 1 - - x") == "etc"  # never a path
    assert logstore.sender_of(b"junk") == "other"


def test_lines_go_into_a_file_per_sender_per_day(tmp_path: Path) -> None:
    st = logstore.Store(tmp_path)
    st.write(b"<134>1 2026-12-05T10:00:00Z h wa-api 7 nh - one\n")
    st.write(b"<134>1 2026-12-05T10:00:01Z h wa-api 7 nh - two\nwith a newline")
    st.write(b"<134>1 2026-12-05T10:00:02Z h wa-worker 8 fuel - three")
    st.close()
    api = list((tmp_path / "wa-api").glob("*.log"))
    assert len(api) == 1 and api[0].read_bytes().count(b"\n") == 2  # one line each, the inner newline escaped
    assert (tmp_path / "wa-worker").is_dir()


def test_old_files_and_too_much_go(tmp_path: Path) -> None:
    st = logstore.Store(tmp_path)
    old = tmp_path / "wa-api" / "2026-10-01.log"
    old.parent.mkdir()
    old.write_bytes(b"x" * 10)
    week = tmp_path / "wa-api" / "2026-11-28.log"
    week.write_bytes(b"y" * 600)
    new = tmp_path / "wa-api" / "2026-12-05.log"
    new.write_bytes(b"z" * 600)
    now = time.time()
    os.utime(old, (now - 40 * 86400, now - 40 * 86400))
    os.utime(week, (now - 7 * 86400, now - 7 * 86400))
    assert st.tidy(now, keep_days=30, max_bytes=10**6) == 1 and not old.exists()
    assert st.tidy(now, keep_days=30, max_bytes=1000) == 1 and not week.exists() and new.exists()  # oldest first


async def test_tcp_takes_octet_counted_and_plain_lines(tmp_path: Path) -> None:
    st = logstore.Store(tmp_path)
    r = asyncio.StreamReader()
    a, b = b"<134>1 t h wa-api 1 nh - counted", b"<134>1 t h wa-api 1 nh - plain"
    r.feed_data(str(len(a)).encode() + b" " + a + b + b"\n")
    r.feed_eof()
    await logstore.read_tcp(r, st)
    st.close()
    body = next((tmp_path / "wa-api").glob("*.log")).read_text()
    assert "counted" in body and "plain" in body


async def test_world_assistant_to_the_provided_server_end_to_end(tmp_path: Path) -> None:
    st = logstore.Store(tmp_path)

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            await logstore.read_tcp(reader, st)
        finally:
            writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    fwd = logship.Forwarder("wa-api")
    try:
        fwd.apply(logship.Target("127.0.0.1", port, "tcp", "INFO"))
        logging.getLogger("wa.environment").warning("summary slow")
        for _ in range(100):
            await asyncio.sleep(0.03)
            files = list((tmp_path / "wa-api").glob("*.log")) if (tmp_path / "wa-api").exists() else []
            if files and "summary slow" in files[0].read_text():
                break
        else:
            pytest.fail("the line never reached the file")
    finally:
        await asyncio.to_thread(fwd.stop)
        server.close()
        st.close()


@pytest.mark.skipif(not os.environ.get("WA_TEST_DATABASE_URL"), reason="needs WA_TEST_DATABASE_URL")
async def test_the_settings_are_saved_and_read_back() -> None:
    import sqlalchemy as sa
    from sqlalchemy.ext.asyncio import create_async_engine

    url = os.environ["WA_TEST_DATABASE_URL"]
    sync = sa.create_engine(url)
    with sync.begin() as conn:
        conn.execute(sa.text("CREATE TABLE IF NOT EXISTS app_setting (key text PRIMARY KEY, value jsonb, updated_at timestamptz)"))
        conn.execute(sa.text("DELETE FROM app_setting WHERE key = 'log_forwarding'"))
    engine = create_async_engine(url)
    try:
        assert (await logship.load(engine))["mode"] == "off"
        await logship.save(engine, {"mode": "external", "host": "logs.lan", "port": 514, "protocol": "tcp"})
        got = await logship.load(engine)
        assert (got["mode"], got["host"], got["protocol"], got["level"]) == ("external", "logs.lan", "tcp", "INFO")
        with pytest.raises(ValueError):
            await logship.save(engine, {"mode": "external", "host": ""})
    finally:
        async with engine.begin() as conn:
            await conn.execute(sa.text("DELETE FROM app_setting WHERE key = 'log_forwarding'"))
        await engine.dispose()
        sync.dispose()


def test_tls_is_1_2_at_the_least_and_checks_the_server() -> None:
    import ssl

    ctx = logship.tls_context()
    assert ctx.minimum_version >= ssl.TLSVersion.TLSv1_2
    assert ctx.maximum_version in (ssl.TLSVersion.MAXIMUM_SUPPORTED, ssl.TLSVersion.TLSv1_3)  # 1.3 when offered
    assert ctx.verify_mode == ssl.CERT_REQUIRED and ctx.check_hostname


def test_the_other_containers_follow_only_when_logs_go_somewhere() -> None:
    assert logship.clean({"mode": "bundled", "containers": True})["containers"] is True
    assert logship.clean({"mode": "off", "containers": True})["containers"] is False


async def test_the_updater_is_told_which_compose_file_to_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from app import autodeploy

    async def load(engine):
        return logship.clean(saved)

    monkeypatch.setattr(logship, "load", load)
    req = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=None)))
    saved = {"mode": "bundled", "containers": True}
    assert await autodeploy.server_parts(req) == {"compose": {"docker-compose.logging.yml": True}}
    saved = {"mode": "external", "host": "logs.lan", "containers": False}
    assert await autodeploy.server_parts(req) == {"compose": {"docker-compose.logging.yml": False}}
    assert "apply" in autodeploy.STEPS


def test_wa_logs_passes_lines_on_while_a_server_of_your_own_is_chosen(tmp_path: Path) -> None:
    srv, got = _tcp_server()
    sink = logstore.Sink(logstore.Store(tmp_path))
    try:
        sink.write(b"<30>1 t h world-assistant-wa-db-1 1 - - kept")  # no server chosen: a file
        sink.follow(logship.Target("127.0.0.1", srv.server_address[1], "tcp", "INFO"))
        sink.write(b"<30>1 t h world-assistant-wa-db-1 1 - - passed on")
        assert _wait(lambda: any(b"passed on" in g for g in got))
        assert got[-1] == b"<30>1 t h world-assistant-wa-db-1 1 - - passed on"  # unchanged
        sink.follow(None)  # back to the provided server
        sink.write(b"<30>1 t h world-assistant-wa-db-1 1 - - kept again")
        body = next((tmp_path / "world-assistant-wa-db-1").glob("*.log")).read_text()
        assert "kept" in body and "kept again" in body and "passed on" not in body
    finally:
        sink.follow(None)
        sink.store.close()
        srv.shutdown()
        srv.server_close()
