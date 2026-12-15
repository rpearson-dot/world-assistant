"""A small outbound proxy that lets a container reach only the hosts it is allowed to (HTTPS, through CONNECT).

    python -m app.egress_proxy --allow registry.ollama.ai,.r2.cloudflarestorage.com --port 3128 --idle-exit 600

It is the only way out for a container on an internal network (the bundled Ollama's model download first). Each
CONNECT names a host and port: the port must be 443, the host must be on the list (".example.com" allows that domain
and everything under it), and every address it resolves to must be public. The proxy then connects to the address it
checked, so a name cannot resolve to something else between the check and the connection. Anything else is refused
with 403 and logged. Plain HTTP requests are refused: only TLS tunnels pass, and the proxy never sees inside them.
With --idle-exit it stops after that many seconds with no open tunnel, so it is not left running once a download is
done.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import ipaddress
import logging
import socket
import sys
import time

log = logging.getLogger("wa.egress")
MAX_HEAD = 8192


def allowed(host: str, rules: list[str]) -> bool:
    h = host.lower().rstrip(".")
    for r in rules:
        r = r.lower().strip()
        if not r:
            continue
        if r.startswith("."):
            if h == r[1:] or h.endswith(r):
                return True
        elif h == r:
            return True
    return False


async def public_addresses(host: str) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    addrs = sorted({str(i[4][0]) for i in infos})
    if not addrs or not all(ipaddress.ip_address(a).is_global for a in addrs):
        raise PermissionError("not a public address")
    return addrs


class Proxy:
    def __init__(self, rules: list[str], idle_exit: float = 0, resolve=public_addresses) -> None:  # type: ignore[no-untyped-def]
        self.rules = rules
        self.idle_exit = idle_exit
        self.resolve = resolve
        self.open = 0
        self.last = time.monotonic()

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.open += 1
        try:
            await self._handle(reader, writer)
        except (ConnectionError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, TimeoutError):
            pass
        finally:
            self.open -= 1
            self.last = time.monotonic()
            with contextlib.suppress(Exception):
                writer.close()

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 15)
        if len(head) > MAX_HEAD:
            return await self._refuse(writer, "request too long")
        line = head.split(b"\r\n", 1)[0].decode("latin-1")
        parts = line.split()
        if len(parts) != 3 or parts[0] != "CONNECT":
            return await self._refuse(writer, f"only HTTPS tunnels are allowed ({parts[0] if parts else '?'})")
        host, _, port = parts[1].rpartition(":")
        host = host.strip("[]")
        if port != "443":
            return await self._refuse(writer, f"port {port} is not allowed for {host}")
        if not allowed(host, self.rules):
            return await self._refuse(writer, f"{host} is not on the allowed list")
        try:
            addrs = await self.resolve(host)
        except (OSError, PermissionError) as exc:
            return await self._refuse(writer, f"{host}: {exc}")
        try:
            up_r, up_w = await asyncio.wait_for(asyncio.open_connection(addrs[0], 443), 20)  # the address that was checked
        except (OSError, TimeoutError):
            writer.write(b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
            await writer.drain()
            return None
        log.info("egress: %s (%s) allowed", host, addrs[0])
        writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
        await writer.drain()
        await asyncio.gather(_pipe(reader, up_w), _pipe(up_r, writer))
        return None

    async def _refuse(self, writer: asyncio.StreamWriter, why: str) -> None:
        log.warning("egress: refused: %s", why)
        writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n")
        await writer.drain()

    async def serve(self, port: int) -> None:
        server = await asyncio.start_server(self.handle, "0.0.0.0", port)  # nosec B104 - its own network only
        log.info("egress: allowing %s on port %s", ", ".join(self.rules), port)
        async with server:
            while True:
                await asyncio.sleep(5)
                if self.idle_exit and not self.open and time.monotonic() - self.last > self.idle_exit:
                    log.info("egress: idle for %ss, stopping", int(self.idle_exit))
                    return


async def _pipe(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
    try:
        while data := await r.read(65536):
            w.write(data)
            await w.drain()
    except (ConnectionError, OSError):
        pass
    finally:
        with contextlib.suppress(Exception):
            w.close()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--allow", required=True, help="comma-separated hosts; a leading dot allows a whole domain")
    p.add_argument("--port", type=int, default=3128)
    p.add_argument("--idle-exit", type=float, default=0, help="stop after this many seconds with nothing open")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", stream=sys.stdout)
    asyncio.run(Proxy([r for r in a.allow.split(",") if r.strip()], a.idle_exit).serve(a.port))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
