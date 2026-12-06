"""The bundled syslog server (`wa-logs`): keeps the logs it is sent in daily files.

World Assistant's own processes send here when the Logs page says "the provided server" (app/logship.py), over TCP
inside the stack. The database, Redis and the front door send here when the Logs page says so too (Docker's syslog log
driver, docker-compose.logging.yml, over UDP at 127.0.0.1:${WA_LOGS_PORT}): UDP on the same machine, so a log
server that is down can never stop them starting. While the Logs page says "a server you already have", what arrives
here is passed on to it unchanged (UDP, TCP or TLS 1.2 or later) instead of being kept.

Each message is written as one line to /logs/<sender>/<YYYY-MM-DD>.log, where the sender is the RFC 5424 app name
(wa-api, wa-worker, ...) or the RFC 3164 tag (a container's name). Files older than WA_LOG_KEEP_DAYS days (default 30)
are deleted, and the oldest files go first if the folder grows past WA_LOG_MAX_MB (default 2048).

    python -m app.logstore
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import queue
import re
import socket
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

log = logging.getLogger("wa.logstore")

PORT = 1514
# Every address inside the container (None or "" means all): Docker decides what reaches it, the stack's own network
# and 127.0.0.1 on the server (docker-compose.yml). WA_LOG_BIND narrows it.
BIND = os.environ.get("WA_LOG_BIND") or None
ROOT = Path(os.environ.get("WA_LOG_DIR", "/logs"))
KEEP_DAYS = int(os.environ.get("WA_LOG_KEEP_DAYS", "30"))
MAX_BYTES = int(os.environ.get("WA_LOG_MAX_MB", "2048")) * 1024 * 1024
TIDY_S = 3600.0
MAX_MESSAGE = 64 * 1024

RFC5424 = re.compile(rb"^<\d{1,3}>1 \S+ \S+ (?P<app>\S+) ")
RFC3164 = re.compile(rb"^<\d{1,3}>(?:\w{3} [ \d]\d \d\d:\d\d:\d\d |\S+ )?(?:\S+ )?(?P<tag>[^:\[\s]+)[\[:]")
SAFE = re.compile(r"[^a-z0-9_.-]")


def sender_of(msg: bytes) -> str:
    """Which file a message goes in: its app name or tag, made safe for a folder name."""
    m = RFC5424.match(msg)
    name = m.group("app") if m else None
    if name is None or name == b"-":
        m3 = RFC3164.match(msg)
        name = m3.group("tag") if m3 else b"other"
    clean = SAFE.sub("-", name.decode(errors="replace").lower()).strip(".-")[:64]
    return clean or "other"


def writable(root: Path) -> bool:
    try:
        root.mkdir(parents=True, exist_ok=True)
        probe = root / ".write-check"
        probe.touch()
        probe.unlink()
        return True
    except OSError:
        return False


class Store:
    def __init__(self, root: Path = ROOT) -> None:
        self.root = root
        self.files: dict[str, tuple[str, object]] = {}  # sender -> (day, open file)

    def write(self, msg: bytes) -> None:
        msg = msg.rstrip(b"\r\n\x00")[:MAX_MESSAGE]
        if not msg:
            return
        who = sender_of(msg)
        day = datetime.now(UTC).strftime("%Y-%m-%d")
        held = self.files.get(who)
        if held is None or held[0] != day:
            if held is not None:
                held[1].close()  # type: ignore[attr-defined]
            folder = self.root / who
            folder.mkdir(parents=True, exist_ok=True)
            held = (day, (folder / f"{day}.log").open("ab", buffering=0))
            self.files[who] = held
        held[1].write(msg.replace(b"\n", b"\\n") + b"\n")  # type: ignore[attr-defined]

    def close(self) -> None:
        for _, f in self.files.values():
            with contextlib.suppress(OSError):
                f.close()  # type: ignore[attr-defined]
        self.files.clear()

    def tidy(self, now: float | None = None, keep_days: int = KEEP_DAYS, max_bytes: int = MAX_BYTES) -> int:
        """Delete files past their days, then the oldest while the folder is too big. Returns how many went."""
        now = now if now is not None else time.time()
        files = sorted((p for p in self.root.glob("*/*.log") if p.is_file()), key=lambda p: p.stat().st_mtime)
        open_now = {str(Path(getattr(f, "name", ""))) for _, f in self.files.values()}
        gone = 0
        keep = []
        for p in files:
            if now - p.stat().st_mtime > keep_days * 86400 and str(p) not in open_now:
                p.unlink(missing_ok=True)
                gone += 1
            else:
                keep.append(p)
        total = sum(p.stat().st_size for p in keep)
        for p in keep:
            if total <= max_bytes:
                break
            if str(p) in open_now:
                continue
            total -= p.stat().st_size
            p.unlink(missing_ok=True)
            gone += 1
        return gone


class Relay:
    """Passes messages on to your own server, on a thread of its own from a bounded queue (app/logship.py's sender),
    so a slow server never holds up receiving."""

    def __init__(self, dest: Any) -> None:
        from app import logship

        self.dest = dest
        self.sender = logship.Sender(dest, "wa-logs", "world-assistant")
        self.q: queue.Queue[bytes | None] = queue.Queue(logship.QUEUE_MAX)
        self.thread = threading.Thread(target=self._run, name="wa-logs-relay", daemon=True)
        self.thread.start()

    def _run(self) -> None:
        while (msg := self.q.get()) is not None:
            self.sender.relay(msg)
        self.sender.close()

    def put(self, msg: bytes) -> None:
        from app import logship

        try:
            self.q.put_nowait(msg)
        except queue.Full:
            logship.stats["dropped"] += 1

    def stop(self) -> None:
        with contextlib.suppress(queue.Full):
            self.q.put(None, timeout=5)
        self.thread.join(timeout=10)


class Sink:
    """Where a received message goes: on to your server while the Logs page says "a server you already have",
    otherwise into the daily files."""

    def __init__(self, store: Store) -> None:
        self.store = store
        self.relay: Relay | None = None

    def write(self, msg: bytes) -> None:
        msg = msg.rstrip(b"\r\n\x00")[:MAX_MESSAGE]
        if not msg:
            return
        if self.relay is not None:
            self.relay.put(msg)
        else:
            self.store.write(msg)

    def follow(self, dest: Any) -> None:
        """Relay to `dest`, or keep files when it is None. A change takes effect for the next message."""
        if (self.relay.dest if self.relay else None) == dest:
            return
        old, self.relay = self.relay, (Relay(dest) if dest is not None else None)
        if old is not None:
            old.stop()
        log.info("received logs now go %s", f"on to {dest.protocol}://{dest.host}:{dest.port}" if dest else f"into {self.store.root}")


async def follow_settings(sink: Sink, reload_s: float = 30.0) -> None:
    """Read the Logs page's choice every half minute (the same settings the other processes follow)."""
    from app import logship
    from app.config import get_settings
    from app.db import make_engine

    engine = make_engine(get_settings().database_url, pool_size=1, max_overflow=0)
    try:
        while True:
            st = await logship.load(engine)
            sink.follow(logship.target(st) if st["mode"] == "external" else None)
            await asyncio.sleep(reload_s)
    finally:
        await engine.dispose()


class Udp(asyncio.DatagramProtocol):
    def __init__(self, store: Store | Sink) -> None:
        self.store = store

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        try:
            self.store.write(data)
        except OSError:
            log.exception("could not write a log line")


async def read_tcp(reader: asyncio.StreamReader, store: Store | Sink) -> None:
    """Octet-counted messages (RFC 6587: `LEN MSG`), or newline-terminated ones, on one connection."""
    while True:
        first = await reader.read(1)
        if not first:
            return
        if first.isdigit():
            digits = first + await reader.readuntil(b" ")
            try:
                n = int(digits[:-1])
            except ValueError:
                n = -1
            if 0 < n <= MAX_MESSAGE * 4:
                store.write(await reader.readexactly(n))
                continue
            store.write(digits + await reader.readline())
        else:
            store.write(first + await reader.readline())


async def main() -> None:
    from app.logging import configure_logging

    configure_logging(os.environ.get("WA_LOG_LEVEL", "INFO"))
    store = Store()
    sink = Sink(store)
    while not writable(ROOT):  # a folder Docker made for root: say so and wait, rather than restart over and over
        log.error("cannot write to %s: Settings > Updates > Update now puts it right", ROOT)
        await asyncio.sleep(300)
    loop = asyncio.get_running_loop()
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.bind((BIND or "", PORT))  # "" is every address (bind takes it; asyncio's name lookup does not)
    transport, _ = await loop.create_datagram_endpoint(lambda: Udp(sink), sock=udp)

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            await read_tcp(reader, sink)
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError):
            pass
        except OSError:
            log.exception("could not write a log line")
        finally:
            writer.close()

    server = await asyncio.start_server(handle, BIND, PORT, limit=MAX_MESSAGE * 4)
    log.info("keeping logs in %s (UDP and TCP %d), %d days", ROOT, PORT, KEEP_DAYS)
    following = asyncio.create_task(follow_settings(sink), name="settings")
    try:
        async with server:
            while True:
                gone = await asyncio.to_thread(store.tidy)
                if gone:
                    log.info("deleted %d old log files", gone)
                await asyncio.sleep(TIDY_S)
    finally:
        following.cancel()
        await asyncio.gather(following, return_exceptions=True)
        if sink.relay is not None:
            await asyncio.to_thread(sink.relay.stop)
        transport.close()
        store.close()


if __name__ == "__main__":
    asyncio.run(main())
