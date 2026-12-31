"""The logos on the Apps page: found on each app's own page by the server, kept, and shown from here.

A browser cannot do this alone: a page on https may not show a picture from an app on plain http, most apps do not keep
their icon at /favicon.ico, and away from home some cannot be reached at all. So World Assistant reads the app's page once,
follows the icon it names, and keeps the picture. An administrator can choose a picture instead.

Only the app's own host is read, nothing is signed in to, and only what is a picture by its first bytes is kept. An SVG is
served so that nothing in it can run.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from sqlalchemy import text

log = logging.getLogger("wa.apps")
MAX_PAGE, MAX_PICTURE, MAX_CHOSEN = 1 << 20, 1 << 20, 256 << 10
KEEP, RETRY = timedelta(days=30), timedelta(hours=1)
_locks: dict[str, asyncio.Lock] = {}


def picture_type(data: bytes) -> str | None:
    """What kind of picture this is, by its first bytes; None when it is not one."""
    for start, mime in ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF8", "image/gif"), (b"\x00\x00\x01\x00", "image/x-icon")):
        if data.startswith(start):
            return mime
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    head = data[:2000].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return "image/svg+xml" if head.startswith((b"<svg", b"<?xml", b"<!--", b"<!doctype svg")) and b"<svg" in head else None


class _Icons(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.base = ""
        self.found: list[tuple[int, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag == "base" and not self.base:
            self.base = a.get("href", "")
        rel = a.get("rel", "").lower().split()
        if tag != "link" or not a.get("href") or not ({"icon", "apple-touch-icon", "apple-touch-icon-precomposed"} & set(rel)):
            return
        sizes = [int(n) for n in re.findall(r"(\d{1,4})x\d", a.get("sizes", "").lower())]
        size = min(max(sizes), 256) if sizes else 180 if "icon" not in rel else 32
        if "svg" in a.get("type", "") or urlsplit(a["href"]).path.lower().endswith(".svg"):
            size = 300  # sharp at any size
        self.found.append((size, a["href"]))


def icons(page: str, url: str) -> list[str]:
    """The icons a page names, the best for a tile first, as full addresses on its own host."""
    p = _Icons()
    p.feed(page)
    base = urljoin(url, p.base) if p.base else url
    host, out = urlsplit(url).hostname, []
    for _, href in sorted(p.found, key=lambda f: -f[0]):
        full = urljoin(base, href)
        if urlsplit(full).scheme in ("http", "https") and urlsplit(full).hostname == host and full not in out:
            out.append(full)
    return out


async def _get(client: httpx.AsyncClient, url: str, most: int) -> tuple[str, bytes] | None:
    """(where it ended up, what is there), following redirects only on the same host."""
    host = urlsplit(url).hostname
    for _ in range(5):
        async with client.stream("GET", url) as r:
            if r.is_redirect:
                url = urljoin(url, r.headers.get("location", ""))
                if urlsplit(url).hostname != host or urlsplit(url).scheme not in ("http", "https"):
                    return None
                continue
            if r.status_code >= 500:
                return None
            data = bytearray()
            async for b in r.aiter_bytes():
                data += b
                if len(data) > most:
                    return None
            return url, bytes(data)
    return None


async def find(client: httpx.AsyncClient, url: str) -> tuple[str, bytes] | None:
    """An app's logo from its own page: (its type, the picture), or None."""
    root = "{0.scheme}://{0.netloc}/".format(urlsplit(url))
    tried: list[str] = []
    for page in dict.fromkeys((url, root)):
        try:
            got = await _get(client, page, MAX_PAGE)
        except httpx.HTTPError:
            continue
        for icon in icons(got[1].decode("utf-8", "replace"), got[0])[:4] if got else []:
            if icon in tried:
                continue
            tried.append(icon)
            if pic := await _picture(client, icon):
                return pic
    return await _picture(client, root + "favicon.ico")


async def _picture(client: httpx.AsyncClient, url: str) -> tuple[str, bytes] | None:
    try:
        got = await _get(client, url, MAX_PICTURE)
    except httpx.HTTPError:
        return None
    mime = picture_type(got[1]) if got else None
    return (mime, got[1]) if got and mime else None


def _due(row: Any, source: str, now: datetime) -> bool:
    if row is None:
        return True
    if row["chosen"]:
        return False
    if row["source"] != source:
        return True
    return now - row["tried_at"] > (KEEP if row["data"] is not None else RETRY)


async def _row(engine: Any, app_id: str) -> Any:
    async with engine.connect() as conn:
        return (await conn.execute(text("SELECT source, mime, data, chosen, tried_at FROM app_logo WHERE app_id = :i"), {"i": app_id})).mappings().first()


async def logo(engine: Any, app: dict[str, Any], client: httpx.AsyncClient | None = None) -> tuple[str, bytes] | None:
    """An app's logo, looked for when there is none yet, it is a month old, or the app has moved. One that cannot be
    found again is kept."""
    source = app["url"]
    row = await _row(engine, app["id"])
    if _due(row, source, datetime.now(UTC)):
        async with _locks.setdefault(app["id"], asyncio.Lock()):
            row = await _row(engine, app["id"])  # someone else may have just looked
            if _due(row, source, datetime.now(UTC)):
                got = await _look(app, client)
                async with engine.begin() as conn:
                    if got:
                        await conn.execute(text(
                            "INSERT INTO app_logo (app_id, source, mime, data) VALUES (:i, :s, :m, :d) ON CONFLICT (app_id) DO UPDATE SET source = :s, mime = :m, "
                            "changed_at = CASE WHEN app_logo.data IS DISTINCT FROM :d THEN now() ELSE app_logo.changed_at END, data = :d, tried_at = now() "
                            "WHERE NOT app_logo.chosen"), {"i": app["id"], "s": source, "m": got[0], "d": got[1]})  # fmt: skip
                    else:
                        await conn.execute(text("INSERT INTO app_logo (app_id, source) VALUES (:i, :s) ON CONFLICT (app_id) DO UPDATE SET source = :s, tried_at = now() "
                                                "WHERE NOT app_logo.chosen"), {"i": app["id"], "s": source})  # fmt: skip
                row = await _row(engine, app["id"])
    return (row["mime"], bytes(row["data"])) if row and row["data"] is not None else None


async def _look(app: dict[str, Any], client: httpx.AsyncClient | None) -> tuple[str, bytes] | None:
    own = client is None
    client = client or httpx.AsyncClient(timeout=5, follow_redirects=False, headers={"User-Agent": "world-assistant", "Accept": "text/html,image/*"})
    try:
        async with asyncio.timeout(15):
            for url in dict.fromkeys(u for u in (app.get("inner"), app["url"]) if u):  # by its container's name first
                if got := await find(client, url):
                    return got
    except (TimeoutError, httpx.InvalidURL, ValueError) as exc:
        log.info("apps: no logo for %s: %s", app["id"], exc or "it took too long")
    finally:
        if own:
            await client.aclose()
    return None


async def choose(conn: Any, app_id: str, data: bytes) -> None:
    """A picture chosen for an app, or ValueError when it is not one."""
    mime = picture_type(data)
    if mime not in ("image/png", "image/jpeg", "image/webp"):
        raise ValueError("that is not a PNG, JPEG or WebP picture")
    await conn.execute(text("INSERT INTO app_logo (app_id, mime, data, chosen) VALUES (:i, :m, :d, true) "
                            "ON CONFLICT (app_id) DO UPDATE SET mime = :m, data = :d, chosen = true, changed_at = now()"), {"i": app_id, "m": mime, "d": data})  # fmt: skip


async def forget(conn: Any, app_id: str) -> None:
    await conn.execute(text("DELETE FROM app_logo WHERE app_id = :i"), {"i": app_id})


async def versions(conn: Any) -> dict[str, dict[str, Any]]:
    """{app id: {v, chosen}}: v changes when the picture does, so a browser may keep it."""
    rows = await conn.execute(text("SELECT app_id, extract(epoch FROM changed_at)::bigint AS v, chosen FROM app_logo WHERE data IS NOT NULL"))
    return {r["app_id"]: {"v": int(r["v"]), "chosen": r["chosen"]} for r in rows.mappings()}
