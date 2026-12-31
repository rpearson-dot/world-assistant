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


def scan_settings() -> dict[str, Any]:
    f = folder()
    try:
        v = json.loads((f / "scan-settings.json").read_text()) if f else {}
    except (OSError, ValueError):
        v = {}
    return v if isinstance(v, dict) else {}


def choose(high_dpi: int | None = None, recipe: bool | None = None, look: bool = False) -> None:
    """The extra names on the printer's panel: "World Assistant (archive)", scanning at `high_dpi` (0: not offered), and
    "World Assistant (recipe)"; `look` asks the printer again what resolutions it offers. The listener follows within seconds."""
    f = folder()
    if f is None:
        raise OSError("no scans folder")
    v = scan_settings()
    if high_dpi is not None:
        v["high_dpi"] = int(high_dpi)
    if recipe is not None:
        v["recipe"] = bool(recipe)
    if look:
        v["look"] = datetime.now(UTC).isoformat()
    tmp = f / ".scan-settings.json.part"
    tmp.write_text(json.dumps(v))
    os.replace(tmp, f / "scan-settings.json")


def choose_high_dpi(dpi: int) -> None:
    """Offer "World Assistant (archive)" on the printer's panel, scanning at `dpi` (0: stop offering it)."""
    choose(high_dpi=dpi)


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
    try:
        high = int(scan_settings().get("high_dpi") or 0)
    except (ValueError, TypeError):
        high = 0
    return {"installed": True, **{k: st.get(k) for k in ("name", "printer", "subscribed", "error", "since", "renewed", "last_scan", "looked", "dpi")},
            "chosen": chosen or None, "high_dpi": high or None, "recipe": bool(scan_settings().get("recipe")), "resolutions": st.get("resolutions") or {},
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
    def kind_of(p: Path) -> str:  # the name scanned to: "World Assistant (recipe)" or "(archive)"; never one letter with another kind
        return next((k for k in ("recipe", "archive") if p.stem.endswith("-" + k)), "post")

    groups = [(g, k) for k in ("post", "recipe", "archive") for g in batches([p for p in files if kind_of(p) == k], gap)]
    for group, kind in groups:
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
            mid = await letter(engine, [p.read_bytes() for p in mine if p.stat().st_size <= MAX_PAGE_BYTES], when, reader=reader,
                               kind=kind)  # fmt: skip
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


async def letter(engine: Any, pages: list[bytes], when: datetime, reader: Any = None, kind: str = "post") -> int:
    """One scanned letter into the inbox (read straight away with no model, otherwise queued for it). A recipe is handed
    straight on to the Recipes page instead (its text is read from the pages, but not by the model as post); something
    to archive is only filed, and kept for good."""
    from app.modules.inbox import pipeline as P

    st = await P.settings(engine)
    msg = message_of(pages, when)
    raw = bytes(msg)
    async with engine.connect() as conn:
        uid = int((await conn.execute(text("SELECT coalesce(max(uid), 0) + 1 FROM inbox_message WHERE mailbox = :m"), {"m": MAILBOX})).scalar())
    mid, _ = await P._ingest(engine, st, MAILBOX, 0, uid, when, msg, raw, "", str(msg["Subject"]), None, "scanned at the printer",
                             reader, receipt=False, kind=kind)  # fmt: skip
    n = f"{len(pages)} page{'s' if len(pages) != 1 else ''}"
    title, then = {"recipe": ("Recipe scanned", "it will be on the Recipes page in a few minutes"),
                   "archive": ("Scanned to archive", "reading it now, to file and keep")}.get(kind, ("Post scanned", "reading it now"))  # fmt: skip
    await P._tell(engine, f"inbox:scan:{mid}", title, f"{n} scanned: {then}.", None)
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


def turned(data: bytes, degrees: int, crop: list[float] | None = None) -> bytes:
    """A page turned clockwise by 90, 180 or 270 degrees, then cropped to [left, top, right, bottom] (fractions of the
    turned page). Its resolution is kept, so the archive's PDF stays the right size."""
    from PIL import Image

    if degrees % 360 == 0 and not crop:
        return data
    with Image.open(io.BytesIO(data)) as im:
        dpi = im.info.get("dpi") or (300, 300)
        page = im.convert("RGB" if im.mode not in ("L", "RGB") else im.mode).rotate(-degrees, expand=True)
        if crop:
            w, h = page.size
            x0, y0, x1, y1 = crop
            page = page.crop((round(x0 * w), round(y0 * h), round(x1 * w), round(y1 * h)))
        out = io.BytesIO()
        page.save(out, "JPEG", quality=92, dpi=tuple(round(float(d)) for d in dpi[:2]))
    return out.getvalue()


def pdf_of(pages: list[bytes]) -> bytes:
    """The pages as one PDF, each at its scan's resolution, for the archive. A JPEG page (as scanners send) goes in as
    it is, never decoded or compressed again: no loss, and little memory even at 1200 dpi; any other picture is made a
    JPEG first."""
    from PIL import Image

    objs: list[bytes] = []
    kids = []
    for data in pages:
        with Image.open(io.BytesIO(data)) as im:
            dpi = float((im.info.get("dpi") or (300, 300))[0] or 300)
            if im.format == "JPEG" and im.mode in ("RGB", "L"):
                jpeg, (w, h), mode = data, im.size, im.mode
            else:
                buf = io.BytesIO()
                rgb = im.convert("RGB")
                rgb.save(buf, "JPEG", quality=90)
                jpeg, (w, h), mode = buf.getvalue(), rgb.size, "RGB"
        n = 3 + len(objs)  # 1 catalog, 2 pages; then image, contents, page for each
        pw, ph = w / dpi * 72, h / dpi * 72
        cs = "/DeviceRGB" if mode == "RGB" else "/DeviceGray"
        objs.append(f"<< /Type /XObject /Subtype /Image /Width {w} /Height {h} /ColorSpace {cs} /BitsPerComponent 8 "
                    f"/Filter /DCTDecode /Length {len(jpeg)} >>\nstream\n".encode() + jpeg + b"\nendstream")
        draw = f"q {pw:.2f} 0 0 {ph:.2f} 0 0 cm /Im0 Do Q".encode()
        objs.append(f"<< /Length {len(draw)} >>\nstream\n".encode() + draw + b"\nendstream")
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {pw:.2f} {ph:.2f}] /Contents {n + 1} 0 R "
                    f"/Resources << /XObject << /Im0 {n} 0 R >> >> >>".encode())
        kids.append(n + 2)
    if not kids:
        raise ValueError("no pages")
    allobjs = [b"<< /Type /Catalog /Pages 2 0 R >>",
               f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>".encode(), *objs]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for k, body in enumerate(allobjs, 1):
        offsets.append(out.tell())
        out.write(f"{k} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(allobjs) + 1}\n0000000000 65535 f \n".encode())
    out.write("".join(f"{o:010d} 00000 n \n" for o in offsets).encode())
    out.write(f"trailer\n<< /Size {len(allobjs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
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


async def edit(engine: Any, mid: int, order: list[int] | None = None, turn: dict[int, int] | None = None,
               crop: dict[int, list[float]] | None = None) -> dict[str, Any]:
    """Put a scanned letter's pages in another order (pages left out are taken out), turn and crop any of them; it is
    read again."""
    m = await _scan(engine, mid)
    pages = pages_of(bytes(m["raw"]))
    order = list(range(len(pages))) if order is None else [i for i in order if 0 <= i < len(pages)]
    if not order:
        raise ValueError("a letter needs at least one page (remove it instead)")
    new = [turned(pages[i], int((turn or {}).get(i, 0)), (crop or {}).get(i)) for i in order]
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
