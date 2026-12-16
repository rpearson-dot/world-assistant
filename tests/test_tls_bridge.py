"""Pocket ID's tailnet address inside the stack: the bridge presents the certificate Tailscale got for the name, passes
each connection to Pocket ID, and picks up a renewed certificate."""

from __future__ import annotations

import asyncio
import os
import shutil
import ssl
import subprocess
from pathlib import Path

import pytest

from app import tls_bridge

NAME = "id.tail1234.ts.net"


def _cert(folder: Path) -> None:
    subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "2",
                    "-subj", f"/CN={NAME}", "-addext", f"subjectAltName=DNS:{NAME}",
                    "-keyout", str(folder / f"{NAME}.key"), "-out", str(folder / f"{NAME}.crt")], check=True, capture_output=True)  # fmt: skip


@pytest.mark.skipif(shutil.which("openssl") is None, reason="needs openssl")
def test_the_bridge_answers_the_name_and_passes_connections_on(tmp_path: Path) -> None:
    _cert(tmp_path)

    async def go() -> None:
        async def pocket_id(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
            head = await r.readuntil(b"\r\n\r\n")
            body = b'{"issuer":"https://' + NAME.encode() + b'"}'
            w.write(b"HTTP/1.1 200 OK\r\nContent-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body + b" " + head.split(b" ")[1])
            await w.drain()
            w.close()

        upstream = await asyncio.start_server(pocket_id, "127.0.0.1", 0)
        bridge = tls_bridge.Bridge(tmp_path, NAME, ("127.0.0.1", upstream.sockets[0].getsockname()[1]))
        server = await tls_bridge.serve(bridge, "127.0.0.1", 0)
        port = server.sockets[0].getsockname()[1]
        ctx = ssl.create_default_context(cafile=str(tmp_path / f"{NAME}.crt"))
        r, w = await asyncio.open_connection("127.0.0.1", port, ssl=ctx, server_hostname=NAME)
        w.write(f"GET /.well-known/openid-configuration HTTP/1.1\r\nHost: {NAME}\r\n\r\n".encode())
        await w.drain()
        got = await r.read()
        assert got.startswith(b"HTTP/1.1 200 OK") and b'"issuer":"https://id.tail1234.ts.net"' in got and got.endswith(b"/.well-known/openid-configuration")
        w.close()
        # a renewed certificate is picked up; an unchanged one is not read again
        assert not bridge.load()
        _cert(tmp_path)
        os.utime(tmp_path / f"{NAME}.crt", (1e9 + 5, 2e9))
        assert bridge.load()
        server.close()
        upstream.close()

    asyncio.run(go())
