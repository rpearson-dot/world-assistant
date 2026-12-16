"""Pocket ID's tailnet address, answered inside the stack (docker-compose.pocketid.yml, service id-bridge).

Browsers reach Pocket ID at https://id.<tailnet>.ts.net through its own Tailscale device, but containers cannot: they do
not see the tailnet. An app that signs people in with Pocket ID (Paperless-ngx, with django-allauth) must also call
that address itself, from its container, to finish each sign-in (discovery, the code exchange, the keys). So this bridge
takes the name on the stack's internal network (a Docker network alias), presents the same certificate Tailscale got
for it, and passes each connection to Pocket ID on the internal network (http://pocket-id:1411).

The certificate and key are read from the Pocket ID Tailscale device's state folder, mounted read-only. Tailscale
renews them in place, so they are read again every hour, and each new connection uses the newest. They are readable by
root only, so this runs as root, but with no capabilities, a read-only file system and nothing else mounted.

    python -m app.tls_bridge <certs folder> <name> <upstream host:port>
"""

from __future__ import annotations

import asyncio
import logging
import os
import ssl
import sys
import time
from pathlib import Path

log = logging.getLogger("wa.tls_bridge")
PORT = 443
RELOAD_S = 3600
IDLE_S = 300
CHUNK = 65536


class Bridge:
    def __init__(self, certs: Path, name: str, upstream: tuple[str, int]) -> None:
        self.cert, self.key = certs / f"{name}.crt", certs / f"{name}.key"
        self.upstream = upstream
        self.ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        self.ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        self.loaded = 0.0
        self.load()

    def load(self) -> bool:
        """Read the certificate again when it has changed (Tailscale renews it in place)."""
        mtime = max(self.cert.stat().st_mtime, self.key.stat().st_mtime)
        if mtime == self.loaded:
            return False
        self.ctx.load_cert_chain(self.cert, self.key)
        self.loaded = mtime
        log.info("certificate for %s loaded", self.cert.stem)
        return True

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            up_r, up_w = await asyncio.wait_for(asyncio.open_connection(*self.upstream), 10)
        except (OSError, TimeoutError):
            writer.close()
            return
        await asyncio.gather(pipe(reader, up_w), pipe(up_r, writer), return_exceptions=True)

    async def reload_forever(self) -> None:
        while True:
            await asyncio.sleep(RELOAD_S)
            try:
                self.load()
            except (OSError, ssl.SSLError) as exc:
                log.warning("the certificate could not be read again (%s): keeping the one loaded", type(exc).__name__)


async def pipe(src: asyncio.StreamReader, dst: asyncio.StreamWriter) -> None:
    try:
        while data := await asyncio.wait_for(src.read(CHUNK), IDLE_S):
            dst.write(data)
            await dst.drain()
    except (OSError, TimeoutError, ssl.SSLError, ConnectionError):
        pass
    finally:
        try:
            dst.close()
        except (OSError, RuntimeError):
            pass


async def serve(bridge: Bridge, host: str = "0.0.0.0", port: int = PORT) -> asyncio.Server:  # nosec B104 - its own container, internal network only
    return await asyncio.start_server(bridge.handle, host, port, ssl=bridge.ctx)


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - the container's entry point
    logging.basicConfig(level=os.environ.get("WA_LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 3 or ":" not in args[2]:
        print(__doc__, file=sys.stderr)
        return 2
    certs, name, up = Path(args[0]), args[1], args[2]
    host, port = up.rsplit(":", 1)
    for _ in range(60):  # Tailscale fetches the certificate the first time someone opens the address
        if (certs / f"{name}.crt").exists() and (certs / f"{name}.key").exists():
            break
        log.warning("no certificate for %s yet: open https://%s once in a browser", name, name)
        time.sleep(30)
    bridge = Bridge(certs, name, (host, int(port)))

    async def run() -> None:
        server = await serve(bridge)
        reloader = asyncio.create_task(bridge.reload_forever())
        async with server:
            await server.serve_forever()
        reloader.cancel()

    asyncio.run(run())
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
