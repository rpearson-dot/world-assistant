"""Sending World Assistant's logs to a syslog server: the bundled one (`wa-logs`) or one you already have.

Every module logs through Python's logging, so one handler in each process (api, worker, listeners, the network
listener) covers them all. Chosen on the Logs page and saved in `app_setting` (`log_forwarding`):

    mode      off (the default), bundled (the wa-logs container in this stack) or external
    host      external: the server's address
    port      external: its port (514 for UDP and TCP, 6514 for TLS, usually)
    protocol  udp, tcp or tls (tls: TLS 1.2 at the least and 1.3 when the server has it; the server's certificate is
              checked against the system's trusted roots, or `ca_file`)
    level     the lowest level sent: DEBUG, INFO, WARNING or ERROR
    ca_file   tls only, optional: a CA certificate file inside the container (e.g. /keys/syslog-ca.pem)
    containers  also the database, Redis and the front door: Docker sends their output to wa-logs over UDP on this
              machine (docker-compose.logging.yml, switched by the updater's "apply" job; a log server that is down
              can then never stop them starting), and wa-logs keeps it or passes it on to your server

Each line is RFC 5424 (`<PRI>1 TIME HOST APP PROCID MODULE - MESSAGE`), the message being the same JSON line the
process writes to its own output. TCP and TLS use octet counting (RFC 6587). Sending happens on a background thread
from a bounded queue, so a slow or absent server never holds up the process: when the queue is full, lines are dropped
and counted. Logs hold postcodes, addresses and device names, so for a server off this machine use TCP or TLS on your
own network.

The settings are read again every RELOAD_S seconds, so a change on the Logs page applies everywhere within a minute.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import logging.handlers
import os
import queue
import socket
import ssl
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text

KEY = "log_forwarding"
BUNDLED_HOST = "wa-logs"
BUNDLED_PORT = 1514
RELOAD_S = 30.0
QUEUE_MAX = 10_000
UDP_MAX = 8192  # longer lines are cut for UDP (TCP and TLS send them whole)
LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR")
PROTOCOLS = ("udp", "tcp", "tls")
MODES = ("off", "bundled", "external")
FACILITY = 16  # local0
SEVERITY = {"CRITICAL": 2, "ERROR": 3, "WARNING": 4, "INFO": 6, "DEBUG": 7}
DEFAULTS: dict[str, Any] = {
    "mode": "off", "host": "", "port": 514, "protocol": "udp", "level": "INFO", "ca_file": "", "containers": False,
}  # fmt: skip

log = logging.getLogger("wa.logship")
stats: dict[str, Any] = {"sent": 0, "dropped": 0, "failed": 0, "last_error": None, "target": None}


@dataclass(frozen=True)
class Target:
    host: str
    port: int
    protocol: str
    level: str
    ca_file: str = ""


def clean(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Saved settings with the defaults filled in and anything odd put right. Raises ValueError for what cannot be
    put right (an unknown mode or protocol, a port out of range, an external server with no address)."""
    s = {**DEFAULTS, **(raw or {})}
    s["mode"] = str(s["mode"]).lower()
    s["protocol"] = str(s["protocol"]).lower()
    s["level"] = str(s["level"]).upper()
    s["host"] = str(s["host"] or "").strip()
    s["ca_file"] = str(s["ca_file"] or "").strip()
    if s["mode"] not in MODES:
        raise ValueError(f"mode is one of {', '.join(MODES)}")
    if s["protocol"] not in PROTOCOLS:
        raise ValueError(f"protocol is one of {', '.join(PROTOCOLS)}")
    if s["level"] not in LEVELS:
        raise ValueError(f"level is one of {', '.join(LEVELS)}")
    try:
        s["port"] = int(s["port"])
    except (TypeError, ValueError) as exc:
        raise ValueError("port is a number") from exc
    if not 1 <= s["port"] <= 65535:
        raise ValueError("port is between 1 and 65535")
    s["containers"] = bool(s["containers"]) and s["mode"] != "off"  # nothing to send them to when off
    if s["mode"] == "external" and not s["host"]:
        raise ValueError("an existing server needs its address")
    if any(c.isspace() for c in s["host"]):
        raise ValueError("the address has no spaces")
    return {k: s[k] for k in DEFAULTS}


def target(settings: dict[str, Any]) -> Target | None:
    """Where to send, or None when forwarding is off."""
    if settings["mode"] == "off":
        return None
    if settings["mode"] == "bundled":
        return Target(BUNDLED_HOST, BUNDLED_PORT, "tcp", settings["level"])
    return Target(settings["host"], settings["port"], settings["protocol"], settings["level"], settings["ca_file"])


async def load(engine: Any) -> dict[str, Any]:
    try:
        async with engine.connect() as conn:
            v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": KEY})).scalar()
    except Exception:  # noqa: BLE001 - no table yet: off
        return dict(DEFAULTS)
    raw = json.loads(v) if isinstance(v, str) else v
    try:
        return clean(raw if isinstance(raw, dict) else None)
    except ValueError:
        return dict(DEFAULTS)


async def save(engine: Any, settings: dict[str, Any]) -> dict[str, Any]:
    good = clean(settings)
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"
            ),
            {"k": KEY, "v": json.dumps(good)},
        )
    return good


# --- the line ----------------------------------------------------------------------------------------------------


def _module(name: str) -> str:
    parts = name.split(".")
    return parts[1] if len(parts) > 1 and parts[0] == "wa" else "core"


def line(record: logging.LogRecord, body: str, app: str, hostname: str) -> bytes:
    """One RFC 5424 message (without framing). `body` is the formatted log line."""
    pri = FACILITY * 8 + SEVERITY.get(record.levelname, 6)
    ts = datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    msgid = "".join(c for c in _module(record.name) if c.isalnum() or c in "-_")[:32] or "-"
    return f"<{pri}>1 {ts} {hostname} {app} {os.getpid()} {msgid} - {body}".encode(errors="replace")


# --- sending -------------------------------------------------------------------------------------------------------


def tls_context(ca_file: str = "") -> ssl.SSLContext:
    """Checks the server's certificate and name; TLS 1.2 at the least, and TLS 1.3 whenever the server has it (the
    newest both sides speak is always chosen)."""
    ctx = ssl.create_default_context(cafile=ca_file or None)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    return ctx


class Sender(logging.Handler):
    """Runs on the queue listener's thread: frames each line and sends it, reconnecting when needed."""

    def __init__(self, dest: Target, app: str, hostname: str) -> None:
        super().__init__()
        self.dest, self.app, self.hostname = dest, app, hostname
        self.sock: socket.socket | None = None
        self.retry_at = 0.0

    def _connect(self) -> socket.socket:
        d = self.dest
        if d.protocol == "udp":
            info = socket.getaddrinfo(d.host, d.port, type=socket.SOCK_DGRAM)[0]
            s = socket.socket(info[0], socket.SOCK_DGRAM)
            s.connect(info[4])
            return s
        s = socket.create_connection((d.host, d.port), timeout=5)
        if d.protocol == "tls":
            s = tls_context(d.ca_file).wrap_socket(s, server_hostname=d.host)
        s.settimeout(5)
        return s

    def emit(self, record: logging.LogRecord) -> None:
        if time.monotonic() < self.retry_at:
            stats["dropped"] += 1
            return
        try:
            self.send_raw(line(record, self.format(record), self.app, self.hostname))
        except Exception as exc:  # noqa: BLE001 - never let sending logs fail the process; wait and try again
            stats["failed"] += 1
            stats["last_error"] = f"{type(exc).__name__}: {exc}"[:200]
            self.close_socket()
            self.retry_at = time.monotonic() + 30

    def send_raw(self, body: bytes) -> None:
        """One whole syslog message, framed for the protocol (raises when it cannot be sent)."""
        if self.sock is None:
            self.sock = self._connect()
        if self.dest.protocol == "udp":
            self.sock.send(body[:UDP_MAX])
        else:
            self.sock.sendall(str(len(body)).encode() + b" " + body)
        stats["sent"] += 1

    def relay(self, body: bytes) -> None:
        """For wa-logs: pass a message on as it came; on failure wait 30 seconds before trying again (lines meanwhile
        are dropped and counted)."""
        if time.monotonic() < self.retry_at:
            stats["dropped"] += 1
            return
        try:
            self.send_raw(body)
        except Exception as exc:  # noqa: BLE001
            stats["failed"] += 1
            stats["last_error"] = f"{type(exc).__name__}: {exc}"[:200]
            self.close_socket()
            self.retry_at = time.monotonic() + 30

    def close_socket(self) -> None:
        if self.sock is not None:
            with contextlib.suppress(OSError):
                self.sock.close()
            self.sock = None

    def close(self) -> None:
        self.close_socket()
        super().close()


class _Queue(logging.handlers.QueueHandler):
    """Puts records on the queue without waiting; a full queue drops the line (and counts it)."""

    def enqueue(self, record: logging.LogRecord) -> None:
        try:
            self.queue.put_nowait(record)
        except queue.Full:
            stats["dropped"] += 1

    def prepare(self, record: logging.LogRecord) -> logging.LogRecord:
        # format now, on the caller's thread (exception text included), and keep the record small
        msg = self.format(record)
        record = logging.makeLogRecord({**record.__dict__, "msg": msg, "args": None, "exc_info": None,
                                        "exc_text": None, "stack_info": None})  # fmt: skip
        return record


class Forwarder:
    """The handler a process installs: it follows the saved settings, starting, changing or stopping the sending."""

    def __init__(self, app: str) -> None:
        self.app = app
        self.hostname = (os.environ.get("WA_LOG_HOSTNAME") or "world-assistant").replace(" ", "-")[:64]
        self.current: Target | None = None
        self.handler: _Queue | None = None
        self.listener: logging.handlers.QueueListener | None = None
        self.lock = threading.Lock()

    def apply(self, dest: Target | None) -> None:
        with self.lock:
            if dest == self.current:
                return
            self._stop()
            self.current = dest
            stats["target"] = None if dest is None else f"{dest.protocol}://{dest.host}:{dest.port}"
            if dest is None:
                return
            from app.logging import JsonFormatter

            q: queue.Queue[logging.LogRecord] = queue.Queue(QUEUE_MAX)
            sender = Sender(dest, self.app, self.hostname)
            sender.setFormatter(logging.Formatter("%(message)s"))  # the JSON line is made before queueing
            self.handler = _Queue(q)
            self.handler.setFormatter(JsonFormatter())
            self.handler.setLevel(dest.level)
            self.listener = logging.handlers.QueueListener(q, sender, respect_handler_level=False)
            self.listener.start()
            logging.getLogger().addHandler(self.handler)

    def _stop(self) -> None:
        if self.handler is not None:
            logging.getLogger().removeHandler(self.handler)
            self.handler = None
        if self.listener is not None:
            self.listener.stop()  # sends what is queued, then stops the thread
            for h in self.listener.handlers:
                h.close()
            self.listener = None

    def stop(self) -> None:
        with self.lock:
            self._stop()
            self.current = None


async def follow(engine: Any, app: str, reload_s: float = RELOAD_S) -> None:
    """Run for the life of the process: apply the saved settings now and whenever they change."""
    fwd = Forwarder(app)
    try:
        while True:
            try:
                fwd.apply(target(await load(engine)))
            except Exception:
                log.debug("could not read the log forwarding settings", exc_info=True)
            await asyncio.sleep(reload_s)
    finally:
        await asyncio.to_thread(fwd.stop)


def start(engine: Any, app: str) -> asyncio.Task[None]:
    return asyncio.create_task(follow(engine, app), name="logship")


async def stop(task: asyncio.Task[None] | None) -> None:
    if task is None:
        return
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


def send_test(settings: dict[str, Any], app: str = "wa-api") -> dict[str, Any]:
    """Send one line now, straight away (not through the queue), and say whether it went. Blocking: run in a thread."""
    dest = target(clean(settings))
    if dest is None:
        return {"ok": False, "message": "forwarding is off"}
    sender = Sender(dest, app, (os.environ.get("WA_LOG_HOSTNAME") or "world-assistant")[:64])
    sender.setFormatter(logging.Formatter("%(message)s"))
    rec = logging.makeLogRecord({"name": "wa.logship", "levelname": "WARNING", "levelno": logging.WARNING,
                                 "msg": json.dumps({"msg": "a test line from World Assistant's Logs page"})})  # fmt: skip
    before = stats["failed"]
    sender.emit(rec)
    sender.close()
    if stats["failed"] > before:
        return {"ok": False, "message": f"not sent: {stats['last_error']}"}
    where = f"{dest.protocol}://{dest.host}:{dest.port}"
    if dest.protocol == "udp":
        return {"ok": True, "message": f"sent to {where} (UDP cannot confirm it arrived: look for it on the server)"}
    return {"ok": True, "message": f"sent to {where}, and the server took it"}
