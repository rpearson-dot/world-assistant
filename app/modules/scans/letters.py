"""Scanned post: the pages the scan listener saves (app/modules/scans/listener.py) become letters in the shared inbox.

The printer's glass takes one page at a time, so a letter is several scans. Pages that arrive within GAP minutes of each
other are one letter: once no page has come for that long (or someone presses "Finish now" on the Inbox page), they are
put together, oldest first, and read like an email with each page attached (Tesseract reads each page). On the Inbox
page a scanned letter's pages can be turned, put in another order, taken out, split into two letters or joined to
another, as long as nothing from it has been accepted yet; it is then read again.

A scanned letter is kept until it is filed (or its "File" suggestion is turned down), not for the inbox's usual time:
the paper may be gone.
"""

from __future__ import annotations

import io
import json
import logging
import os
from datetime import UTC, datetime, timedelta
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import default as default_policy
from pathlib import Path
from typing import Any

from sqlalchemy import text

from app.config import get_settings

log = logging.getLogger("wa.inbox")
GAP_MINUTES = 3
MAILBOX = "scan"
MAX_PAGES = 15  # the inbox reads 15 attachments of a message at most
MAX_PAGE_BYTES = 60_000_000


def folder() -> Path | None:
    d = get_settings().scans_dir
    return Path(d) if d else None


def _incoming() -> list[Path]:
    f = folder()
    if f is None or not (f / "incoming").is_dir():
        return []
    return sorted(p for p in (f / "incoming").iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png") and not p.name.startswith("."))


def batches(files: list[Path], gap: timedelta) -> list[list[Path]]:
    """Pages in the order they arrived, split wherever more than `gap` passed between two."""
    out: list[list[Path]] = []
    last: float | None = None
    for p in sorted(files, key=lambda x: (x.stat().st_mtime, x.name)):
        t = p.stat().st_mtime
        if last is None or t - last > gap.total_seconds() or len(out[-1]) >= MAX_PAGES:
            out.append([])
        out[-1].append(p)
        last = t
    return out


def choose_printer(address: str) -> None:
    """Write the printer's address for the scan listener (it looks every few seconds); OSError if there is no folder."""
    f = folder()
    if f is None:
        raise OSError("no scans folder")
    tmp = f / ".printer.json.part"
    tmp.write_text(json.dumps({"address": address}))
    os.replace(tmp, f / "printer.json")


def status(now: datetime | None = None) -> dict[str, Any]:
    """For the Inbox page: whether the listener is on the printer's panel, and any pages waiting to be put together."""
    f = folder()
    if f is None:
        return {"installed": False}
    try:
        st = json.loads((f / "status.json").read_text())
    except (OSError, ValueError):
        st = {}
    files = _incoming()
    now = now or datetime.now(UTC)
    newest = max((p.stat().st_mtime for p in files), default=None)
    try:
        chosen = str(json.loads((f / "printer.json").read_text()).get("address") or "")
    except (OSError, ValueError, AttributeError):
        chosen = ""
    return {"installed": True, **{k: st.get(k) for k in ("name", "printer", "subscribed", "error", "since", "renewed", "last_scan")},
            "chosen": chosen or None,
            "waiting_pages": len(files),
            "closes_in_s": max(0, int(GAP_MINUTES * 60 - (now.timestamp() - newest))) if newest else None}  # fmt: skip


async def take(engine: Any, force: bool = False, now: datetime | None = None, reader: Any = None) -> dict[str, Any]:
    """Letters whose last page came more than GAP minutes ago (all of them when forced), read into the inbox."""
    files = _incoming()
    if not files:
        return {"letters": 0}
    now = now or datetime.now(UTC)
    gap = timedelta(minutes=GAP_MINUTES)
    done = []
    for group in batches(files, gap):
        if not force and now.timestamp() - group[-1].stat().st_mtime <= gap.total_seconds():
            continue  # more pages may come
        when = datetime.fromtimestamp(group[0].stat().st_mtime, UTC)
        taking = group[0].parent.parent / "taking"
        taking.mkdir(exist_ok=True)
        mine: list[Path] = []
        for p in group:  # claimed by moving them: a second run at the same time finds them gone
            try:
                p.rename(taking / p.name)
                mine.append(taking / p.name)
            except FileNotFoundError:
                continue
        if not mine:
            continue
        try:
            mid = await letter(engine, [p.read_bytes() for p in mine if p.stat().st_size <= MAX_PAGE_BYTES], when, reader=reader)
        except Exception:
            for p in mine:  # put back, to be tried again next minute
                p.rename(group[0].parent / p.name)
            raise
        for p in mine:
            p.unlink(missing_ok=True)
        done.append(mid)
    return {"letters": len(done), "ids": done}


def message_of(pages: list[bytes], when: datetime) -> EmailMessage:
    m = EmailMessage()
    m["Subject"] = "Post scanned " + when.astimezone(_tz()).strftime("%a %-d %b %H:%M")
    m["From"] = "scanner@inbox.invalid"
    m.set_content(f"{len(pages)} page{'s' if len(pages) != 1 else ''} scanned at the printer.")
    for i, data in enumerate(pages, 1):
        sub = "png" if data[:8] == b"\x89PNG\r\n\x1a\n" else "jpeg"
        m.add_attachment(data, maintype="image", subtype=sub, filename=f"page-{i}.{'png' if sub == 'png' else 'jpg'}")
    return m


async def letter(engine: Any, pages: list[bytes], when: datetime, reader: Any = None) -> int:
    """One scanned letter into the inbox (read straight away with no model, otherwise queued for it)."""
    from app.modules.inbox import pipeline as P

    st = await P.settings(engine)
    msg = message_of(pages, when)
    raw = bytes(msg)
    async with engine.connect() as conn:
        uid = int((await conn.execute(text("SELECT coalesce(max(uid), 0) + 1 FROM inbox_message WHERE mailbox = :m"), {"m": MAILBOX})).scalar())
    mid, _ = await P._ingest(engine, st, MAILBOX, 0, uid, when, msg, raw, "", str(msg["Subject"]), None, "scanned at the printer",
                             reader, receipt=False)  # fmt: skip
    await P._tell(engine, f"inbox:scan:{mid}", "Post scanned", f"{len(pages)} page{'s' if len(pages) != 1 else ''} scanned: reading it now.", None)
    return mid


def pages_of(raw: bytes) -> list[bytes]:
    msg = message_from_bytes(raw, policy=default_policy)
    out = []
    for part in msg.iter_attachments():
        if part.get_content_maintype() == "image":
            data = part.get_payload(decode=True)
            if isinstance(data, bytes):
                out.append(data)
    return out


def turned(data: bytes, degrees: int) -> bytes:
    """A page turned clockwise by 90, 180 or 270 degrees."""
    from PIL import Image

    if degrees % 360 == 0:
        return data
    with Image.open(io.BytesIO(data)) as im:
        out = io.BytesIO()
        im.convert("RGB").rotate(-degrees, expand=True).save(out, "JPEG", quality=85)
    return out.getvalue()


def pdf_of(pages: list[bytes]) -> bytes:
    """The pages as one PDF (A4 at the scan's resolution), for the archive."""
    from PIL import Image

    imgs = []
    for data in pages:
        with Image.open(io.BytesIO(data)) as im:
            dpi = im.info.get("dpi", (300, 300))[0] or 300
            imgs.append((im.convert("RGB"), dpi))
    if not imgs:
        raise ValueError("no pages")
    out = io.BytesIO()
    first, dpi = imgs[0]
    first.save(out, "PDF", save_all=True, append_images=[i for i, _ in imgs[1:]], resolution=float(dpi))
    return out.getvalue()


async def _scan(engine: Any, mid: int) -> dict[str, Any]:
    async with engine.connect() as conn:
        m = (await conn.execute(text("SELECT id, mailbox, raw, received_at, status FROM inbox_message WHERE id = :i"), {"i": mid})).mappings().first()
        acted = (await conn.execute(text("SELECT count(*) FROM inbox_proposal WHERE message_id = :i AND state = 'accepted'"), {"i": mid})).scalar()
    if m is None or m["mailbox"] != MAILBOX or m["status"] in ("removed", "quarantined"):
        raise LookupError("no such scanned letter")
    if not m["raw"]:
        raise ValueError("its pages are no longer kept")
    if acted:
        raise ValueError("something from it has been accepted already, so its pages stay as they are")
    return dict(m)


async def _replace(engine: Any, old: list[int], letters: list[list[bytes]], when: datetime) -> list[int]:
    async with engine.begin() as conn:
        for mid in old:
            await conn.execute(text("DELETE FROM inbox_message WHERE id = :i"), {"i": mid})
    return [await letter(engine, pages, when) for pages in letters if pages]


async def edit(engine: Any, mid: int, order: list[int] | None = None, turn: dict[int, int] | None = None) -> dict[str, Any]:
    """Put a scanned letter's pages in another order (pages left out are taken out) and turn any of them; it is read again."""
    m = await _scan(engine, mid)
    pages = pages_of(bytes(m["raw"]))
    order = list(range(len(pages))) if order is None else [i for i in order if 0 <= i < len(pages)]
    if not order:
        raise ValueError("a letter needs at least one page (remove it instead)")
    new = [turned(pages[i], int((turn or {}).get(i, 0))) for i in order]
    ids = await _replace(engine, [mid], [new], m["received_at"] or datetime.now(UTC))
    return {"id": ids[0], "pages": len(new)}


async def split(engine: Any, mid: int, at: int) -> dict[str, Any]:
    """Two letters: the pages before page `at` (counted from 0) and the rest."""
    m = await _scan(engine, mid)
    pages = pages_of(bytes(m["raw"]))
    if not 0 < at < len(pages):
        raise ValueError("split between two pages")
    ids = await _replace(engine, [mid], [pages[:at], pages[at:]], m["received_at"] or datetime.now(UTC))
    return {"ids": ids}


async def join(engine: Any, mid: int, other: int) -> dict[str, Any]:
    """One letter: this one's pages, then the other's."""
    if mid == other:
        raise ValueError("choose another letter to join")
    a, b = await _scan(engine, mid), await _scan(engine, other)
    pages = pages_of(bytes(a["raw"])) + pages_of(bytes(b["raw"]))
    if len(pages) > MAX_PAGES:
        raise ValueError(f"{MAX_PAGES} pages at most")
    ids = await _replace(engine, [mid, other], [pages], min(x["received_at"] or datetime.now(UTC) for x in (a, b)))
    return {"id": ids[0], "pages": len(pages)}


def _tz() -> Any:
    from zoneinfo import ZoneInfo

    return ZoneInfo(get_settings().local_tz)
