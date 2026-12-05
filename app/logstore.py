"""The bundled syslog server (`wa-logs`): keeps the logs it is sent in daily files.

World Assistant's own processes send here when the Logs page says "the provided server" (app/logship.py), over TCP
inside the stack. Other containers can send here too through Docker's syslog log driver
(docker-compose.logging.yml), on UDP or TCP at 127.0.0.1:${WA_LOGS_PORT}.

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
import re
import socket
import time
from datetime import UTC, datetime
from pathlib import Path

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


class Udp(asyncio.DatagramProtocol):
    def __init__(self, store: Store) -> None:
        self.store = store

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        try:
            self.store.write(data)
        except OSError:
            log.exception("could not write a log line")


async def read_tcp(reader: asyncio.StreamReader, store: Store) -> None:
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
    while not writable(ROOT):  # a folder Docker made for root: say so and wait, rather than restart over and over
        log.error("cannot write to %s: as root on the server, chown 10001:10001 the data folder's logs directory", ROOT)
        await asyncio.sleep(300)
    loop = asyncio.get_running_loop()
    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    udp.bind((BIND or "", PORT))  # "" is every address (bind takes it; asyncio's name lookup does not)
    transport, _ = await loop.create_datagram_endpoint(lambda: Udp(store), sock=udp)

    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            await read_tcp(reader, store)
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError):
            pass
        except OSError:
            log.exception("could not write a log line")
        finally:
            writer.close()

    server = await asyncio.start_server(handle, BIND, PORT, limit=MAX_MESSAGE * 4)
    log.info("keeping logs in %s (UDP and TCP %d), %d days", ROOT, PORT, KEEP_DAYS)
    try:
        async with server:
            while True:
                gone = await asyncio.to_thread(store.tidy)
                if gone:
                    log.info("deleted %d old log files", gone)
                await asyncio.sleep(TIDY_S)
    finally:
        transport.close()
        store.close()


if __name__ == "__main__":
    asyncio.run(main())
