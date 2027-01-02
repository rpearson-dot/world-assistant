"""Printing straight to a printer on the home network, with the Internet Printing Protocol (IPP, RFC 8010 and 8011): what
AirPrint and Mopria printers speak. A page is sent as PWG raster (PWG 5102.4) or Apple raster, dot for dot, so nothing is
scaled to fit; as a JPEG only when a printer takes neither. Only what is asked for is sent, and only to the printer chosen.
"""

from __future__ import annotations

import io
import ssl
import struct
from typing import Any

import httpx
from PIL import Image

GET_PRINTER, PRINT_JOB, GET_JOB, CANCEL_JOB = 0x000B, 0x0002, 0x0009, 0x0008
PATHS = ("/ipp/print", "/ipp/printer", "/")
INT, BOOL, ENUM, RES, RANGE, BEGIN, END, MEMBER = 0x21, 0x22, 0x23, 0x32, 0x33, 0x34, 0x37, 0x4A
KEYWORD, NAME, TEXT, URI, CHARSET, LANG, MIME = 0x44, 0x42, 0x41, 0x45, 0x47, 0x48, 0x49
JOB = {3: "waiting", 4: "held", 5: "printing", 6: "stopped", 7: "cancelled", 8: "failed", 9: "printed"}
PRINTER = {3: "ready", 4: "printing", 5: "stopped"}
REASONS = {"media-empty": "it is out of paper", "media-needed": "it needs paper", "media-jam": "paper is jammed", "cover-open": "its cover is open",
           "door-open": "its door is open", "marker-supply-empty": "an ink is empty", "marker-supply-low": "an ink is low", "media-mismatch": "the paper loaded is not what it expects",
           "output-tray-missing": "its output tray is closed", "input-tray-missing": "its paper tray is out"}  # fmt: skip


class PrintError(ValueError):
    """What went wrong, in words for the person printing."""


class Refused(PrintError):
    """It answered, but not on this path."""


# What a printer that will not do as asked is called, in words: (what happened, what to do)
WEB = {401: "the printer wants a password before it will print: turn that off in its network settings, or use the PDF", 403: "the printer is set not to take pages from the network: look for AirPrint or IPP in its network settings, or use the PDF",
       404: "something answered at that address, but not a printer: check the printer's address in the Cards settings", 426: "the printer insists on a secure connection, and one could not be made: use the PDF"}  # fmt: skip
IPP = {0x0401: "the printer will not take pages from World Assistant: check its network settings, or use the PDF", 0x0402: "the printer wants a password before it will print: turn that off in its network settings, or use the PDF",
       0x0403: "the printer will not take pages from World Assistant: check its network settings, or use the PDF", 0x0408: "the page is too large for the printer: use the PDF", 0x040A: "the printer does not understand the page: use the PDF",
       0x040B: "the printer does not have the paper or tray chosen: choose The printer decides for both, and try again", 0x0502: "the printer is not ready: look at its screen", 0x0504: "the printer has a fault: look at its screen",
       0x0506: "the printer is not taking pages just now: look at its screen", 0x0507: "the printer is busy with another page: try again in a minute"}  # fmt: skip


def secure() -> ssl.SSLContext:
    """For a printer that takes only encrypted connections. A printer signs its own certificate, so there is nobody to ask
    whether it is the right one: this keeps a page from being read on the way, and is only ever used to an address on the
    home network. Older printers' keys are short, which OpenSSL otherwise refuses; TLS 1.2 is still the least."""
    c = ssl.create_default_context()
    c.check_hostname = False
    c.verify_mode = ssl.CERT_NONE
    c.minimum_version = ssl.TLSVersion.TLSv1_2
    c.set_ciphers("DEFAULT:@SECLEVEL=1")
    return c


# --- the messages ---------------------------------------------------------------------------------------------------


def _attr(tag: int, name: str, value: bytes) -> bytes:
    n = name.encode()
    return struct.pack(">BH", tag, len(n)) + n + struct.pack(">H", len(value)) + value


def put(tag: int, name: str, value: Any) -> bytes:
    """One attribute: a value, a list of them, or (BEGIN) a collection as a list of (tag, name, value)."""
    if isinstance(value, list) and tag != BEGIN:
        return b"".join(put(tag, name if i == 0 else "", v) for i, v in enumerate(value))
    if tag == BEGIN:
        inner = b"".join(_attr(MEMBER, "", m.encode()) + put(t, "", v) for t, m, v in value)
        return _attr(BEGIN, name, b"") + inner + _attr(END, "", b"")
    if tag in (INT, ENUM):
        raw = struct.pack(">i", value)
    elif tag == RES:
        raw = struct.pack(">iib", value, value, 3)
    elif tag == BOOL:
        raw = b"\x01" if value else b"\x00"
    else:
        raw = str(value).encode()
    return _attr(tag, name, raw)


def message(op: int, uri: str, groups: bytes, extra: bytes = b"", rid: int = 1) -> bytes:
    return (struct.pack(">BBHI", 2, 0, op, rid) + b"\x01" + put(CHARSET, "attributes-charset", "utf-8") + put(LANG, "attributes-natural-language", "en")
            + put(URI, "printer-uri", uri) + put(NAME, "requesting-user-name", "World Assistant") + extra + groups + b"\x03")  # fmt: skip


def _value(tag: int, v: bytes) -> Any:
    if tag in (INT, ENUM) and len(v) == 4:
        return struct.unpack(">i", v)[0]
    if tag == BOOL:
        return v == b"\x01"
    if tag == RES and len(v) == 9:
        x, y, u = struct.unpack(">iib", v)
        return min(x, y) if u == 3 else round(min(x, y) * 2.54)
    if tag == RANGE and len(v) == 8:
        return list(struct.unpack(">ii", v))
    return v.decode("utf-8", errors="replace")


def read(data: bytes) -> tuple[int, dict[str, list[Any]]]:
    """(status, attributes) of an answer. Every value is a list. A collection is read as {name: [values]}."""
    if len(data) < 9:
        raise PrintError("the printer gave an answer World Assistant does not understand: use the PDF")
    status, at, out = struct.unpack(">H", data[2:4])[0], 8, {}
    name = ""
    stack: list[tuple[dict[str, list[Any]], str]] = []
    here: dict[str, list[Any]] = out
    try:
        while at < len(data):
            tag = data[at]
            at += 1
            if tag == 3:
                break
            if tag < 0x10:
                continue
            n = struct.unpack(">H", data[at : at + 2])[0]
            key = data[at + 2 : at + 2 + n].decode("utf-8", errors="replace")
            at += 2 + n
            n = struct.unpack(">H", data[at : at + 2])[0]
            raw = data[at + 2 : at + 2 + n]
            at += 2 + n
            if tag == MEMBER:
                name = raw.decode("utf-8", errors="replace")
                continue
            if tag == END:
                if stack:
                    here, name = stack.pop()
                continue
            if key:
                name = key
            if tag == BEGIN:
                if len(stack) > 8:
                    raise PrintError("the printer gave an answer World Assistant does not understand: use the PDF")
                new: dict[str, list[Any]] = {}
                here.setdefault(name, []).append(new)
                stack.append((here, name))
                here = new
                continue
            here.setdefault(name, []).append(None if 0x10 <= tag < 0x20 else _value(tag, raw))
    except (struct.error, IndexError) as exc:
        raise PrintError("the printer gave an answer World Assistant does not understand: use the PDF") from exc
    return status, out


# --- a page as dots ---------------------------------------------------------------------------------------------------


def _rows(im: Image.Image) -> bytes:
    """The compression both rasters use: a line's repeats, then runs of one colour and stretches of 2 to 128 different dots."""
    w, h, raw = im.width, im.height, im.tobytes()
    stride = w * 3
    out = bytearray()
    white = b"\xff" * 384
    y = 0
    while y < h:
        row = raw[y * stride : (y + 1) * stride]
        n = 1
        while n < 256 and y + n < h and raw[(y + n) * stride : (y + n + 1) * stride] == row:
            n += 1
        out.append(n - 1)
        for x in range(0, stride, 384):
            part = row[x : x + 384]
            dots = len(part) // 3
            if dots == 1 or part == white[: len(part)] or part == part[:3] * dots:
                out.append(dots - 1)
                out += part[:3]
            else:
                out.append(257 - dots)
                out += part
        y += n
    return bytes(out)


def pwg(im: Image.Image, dpi: int, media: str = "", high: bool = True) -> bytes:
    """One page as PWG raster, sRGB, 24 bits."""
    h = bytearray(1796)

    def s(at: int, v: str) -> None:
        h[at : at + 63] = v.encode("ascii", "ignore")[:63].ljust(63, b"\0")

    def n(at: int, *v: int) -> None:
        struct.pack_into(f">{len(v)}I", h, at, *v)

    s(0, "PwgRaster")
    s(128, media)
    n(276, dpi, dpi)
    n(340, 1)
    n(352, 595, 842)
    n(372, im.width, im.height)
    n(384, 8, 24, im.width * 3, 0, 19)
    n(420, 3)
    n(452, 1, 1, 1)
    n(480, 0xFFFFFF)
    n(484, 5 if high else 4)
    s(1732, "iso_a4_210x297mm")
    return b"RaS2" + bytes(h) + _rows(im)


def urf(im: Image.Image, dpi: int, high: bool = True) -> bytes:
    """One page as Apple raster, sRGB, 24 bits."""
    return b"UNIRAST\0" + struct.pack(">I", 1) + struct.pack(">BBBBIIIIIII", 24, 1, 1, 5 if high else 4, 0, 0, im.width, im.height, dpi, 0, 0) + _rows(im)


# --- the printer ------------------------------------------------------------------------------------------------------


WANTED = ["printer-make-and-model", "printer-state", "printer-state-reasons", "printer-is-accepting-jobs", "document-format-supported", "media-type-supported",
          "media-source-supported", "media-supported", "media-col-supported", "sides-supported", "print-quality-supported", "print-scaling-supported",
          "print-color-mode-supported", "pwg-raster-document-resolution-supported", "pwg-raster-document-type-supported", "urf-supported", "printer-resolution-supported"]  # fmt: skip


class Printer:
    def __init__(self, address: str, client: httpx.AsyncClient, port: int = 631) -> None:
        self.address, self.http, self.port = address, client, port
        self.path = PATHS[0]
        self.scheme = "http"  # until the printer asks for better

    async def _ask(self, op: int, groups: bytes = b"", extra: bytes = b"", document: bytes = b"", path: str | None = None) -> tuple[int, dict[str, list[Any]]]:
        path = path or self.path
        safe = self.scheme == "https"
        body = message(op, f"{'ipps' if safe else 'ipp'}://{self.address}:{self.port}{path}", groups, extra) + document
        try:
            r = await self.http.post(f"{self.scheme}://{self.address}:{self.port}{path}", content=body, headers={"Content-Type": "application/ipp"})
        except httpx.TimeoutException as exc:
            raise PrintError("the printer did not answer: is it switched on, and on your Wi-Fi?") from exc
        except httpx.HTTPError as exc:
            if safe:
                raise PrintError("a secure connection to the printer could not be made: use the PDF") from exc
            raise PrintError(f"the printer could not be found at {self.address}: is it switched on, and on your Wi-Fi?") from exc
        if r.status_code == 426 and not safe:  # "upgrade required": the same again, encrypted
            self.scheme = "https"
            return await self._ask(op, groups, extra, document, path)
        if r.status_code != 200:
            raise Refused(WEB.get(r.status_code) or f"the printer could not do that just now: try again, or use the PDF (its code: {r.status_code})")
        return read(r.content[:2_000_000])

    async def about(self) -> dict[str, Any]:
        """What the printer is and can do."""
        last: PrintError | None = None
        for path in PATHS:
            try:
                st, a = await self._ask(GET_PRINTER, extra=put(KEYWORD, "requested-attributes", WANTED), path=path)
            except PrintError as exc:
                if not isinstance(exc, Refused):
                    raise
                last = last or exc
                continue
            if st < 0x0100 and a.get("document-format-supported"):
                self.path = path
                return summary(a)
            last = PrintError(IPP.get(st) or f"the printer would not say what it can do: use the PDF (its code: {st:#06x})")
        raise last or PrintError("the printer did not answer")

    async def send(self, page: Image.Image, can: dict[str, Any], name: str, media_type: str | None, source: str | None) -> int:
        """Print one A4 landscape page on one side; the job's number."""
        dpi, fmt = can["dpi"], can["format"]
        im = page.rotate(90, expand=True)  # paper goes in short edge first
        want = (round(210 * dpi / 25.4), round(297 * dpi / 25.4))
        if im.size != want:
            im = im.resize(want, Image.Resampling.LANCZOS)
        if fmt == "image/pwg-raster":
            doc = pwg(im, dpi, media_type or "")
        elif fmt == "image/urf":
            doc = urf(im, dpi)
        else:
            b = io.BytesIO()
            im.save(b, "JPEG", quality=95, dpi=(dpi, dpi))
            doc = b.getvalue()
        col: list[tuple[int, str, Any]] = [(BEGIN, "media-size", [(INT, "x-dimension", 21000), (INT, "y-dimension", 29700)])]
        has = set(can["media_col"])
        if media_type and "media-type" in has:
            col.append((KEYWORD, "media-type", media_type))
        if source and "media-source" in has:
            col.append((KEYWORD, "media-source", source))
        job = b"\x02" + put(INT, "copies", 1) + put(KEYWORD, "sides", "one-sided")
        job += put(BEGIN, "media-col", col) if "media-size" in has else put(KEYWORD, "media", "iso_a4_210x297mm")
        if 5 in can["quality"]:
            job += put(ENUM, "print-quality", 5)
        if "none" in can["scaling"]:
            job += put(KEYWORD, "print-scaling", "none")
        if "color" in can["colour"]:
            job += put(KEYWORD, "print-color-mode", "color")
        st, a = await self._ask(PRINT_JOB, job, put(NAME, "job-name", name[:100]) + put(MIME, "document-format", fmt), doc)
        if st >= 0x0100 or not a.get("job-id"):
            raise PrintError(IPP.get(st) or f"the printer did not take the page: try again, or use the PDF (its code: {st:#06x})")
        return int(a["job-id"][0])

    async def job(self, number: int) -> dict[str, Any]:
        st, a = await self._ask(GET_JOB, extra=put(INT, "job-id", number) + put(KEYWORD, "requested-attributes", ["job-state", "job-state-reasons"]))
        if st >= 0x0100:
            return {"state": "gone", "why": []}  # finished, and the printer has forgotten it
        return {"state": JOB.get((a.get("job-state") or [0])[0], "unknown"), "why": said(a.get("job-state-reasons") or [])}


def said(reasons: list[Any]) -> list[str]:
    """A printer's own reasons ("media-empty-error") in words; the ones that mean nothing to a person are left out."""
    out = []
    for r in reasons:
        k = str(r or "").rsplit("-", 1)
        base = k[0] if len(k) == 2 and k[1] in ("error", "warning", "report") else str(r or "")
        if base in REASONS and REASONS[base] not in out:
            out.append(REASONS[base])
    return out


def _dots(given: list[Any]) -> int | None:
    """The resolution to draw at: 300 to 400 if offered, else the nearest above, else the best."""
    ds = sorted({int(x) for x in given if isinstance(x, int) and 150 <= x <= 1200})
    return next((d for d in ds if d >= 300), ds[-1] if ds else None)


def summary(a: dict[str, list[Any]]) -> dict[str, Any]:
    """What matters of a printer's attributes: pages are sent in the first format here it takes."""
    formats = [str(f).lower() for f in a.get("document-format-supported") or []]
    u = [str(x) for x in a.get("urf-supported") or []]
    rs = [int(d) for x in u if x.startswith("RS") for d in x[2:].split("-") if d.isdigit()]
    types = [str(t) for t in a.get("pwg-raster-document-type-supported") or []]
    fmt, dpi = None, None
    if "image/pwg-raster" in formats and (not types or "srgb_8" in types):
        fmt, dpi = "image/pwg-raster", _dots(a.get("pwg-raster-document-resolution-supported") or [])
    if not dpi and "image/urf" in formats and ("SRGB24" in u or not u):
        fmt, dpi = "image/urf", _dots(rs)
    if not dpi and "image/jpeg" in formats:
        fmt, dpi = "image/jpeg", 300
    if not fmt or not dpi:
        raise PrintError("this printer does not take a page World Assistant can send: use the PDF")
    get = lambda k: [str(x) for x in a.get(k) or [] if x is not None]
    return {"name": (get("printer-make-and-model") or ["the printer"])[0], "state": PRINTER.get((a.get("printer-state") or [0])[0], "unknown"),
            "why": said(a.get("printer-state-reasons") or []), "accepting": (a.get("printer-is-accepting-jobs") or [True])[0] is not False,
            "format": fmt, "dpi": dpi, "media_types": get("media-type-supported"), "sources": get("media-source-supported"), "media_col": get("media-col-supported"),
            "quality": a.get("print-quality-supported") or [], "scaling": get("print-scaling-supported"), "colour": get("print-color-mode-supported"),
            "two_sided": any("two-sided" in x for x in get("sides-supported")), "exact": fmt != "image/jpeg"}  # fmt: skip
