"""Attachments as text: PDFs (with OCR for scanned pages), Word and Excel files, photos of letters, and calendar files.

PDFs are read with poppler's pdftotext, page by page, keeping their layout so tables (term dates, kit lists) stay readable.
A page with next to no text is a scan: it is drawn at 300 dpi with pdftoppm and read with Tesseract (English), at most
MAX_OCR_PAGES an email. Each program runs in its own process with a time, memory and output limit; a PDF's scripts and
embedded files are never run or opened. Word (.docx) and Excel (.xlsx) files are zip files of XML, read here with a cap
on how much they may unpack to. Calendar files (.ics) are read for their events.
"""

from __future__ import annotations

import io
import logging
import os
import re
import shutil
import subprocess  # nosec B404 - fixed programs (poppler, tesseract) with fixed arguments, no shell
import tempfile
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any
from xml.etree import (
    ElementTree as ET,  # nosec B405 - only zip members we unpack ourselves, with entity limits below
)

log = logging.getLogger("wa.inbox")
MAX_FILE = 25_000_000
MAX_PAGES = 60
MAX_OCR_PAGES = 20
MAX_UNZIP = 20_000_000
MAX_TEXT = 200_000
SCAN_CHARS = 40
TIMEOUT_S = 60
# How well a page was read (docs/inbox.md, "Hard to read"). Tesseract scores each word 0-100; a page is hard to read when
# its words score low on average, when many of them do, when it gave next to no words, or when most of it is pictures
# (a flyer, a poster: what the pictures say is not in its text).
LOW_WORD = 60  # a word scored below this is doubtful
POOR_MEAN = 70
POOR_SHARE = 0.25
FEW_WORDS = 12
PICTURES = 0.45  # share of a PDF page covered by pictures
MAX_BOXES = 40


@dataclass
class Doc:
    name: str
    kind: str  # pdf, docx, xlsx, image, ics, text, other
    pages: list[str] = field(default_factory=list)  # text, one entry a page (one for non-PDFs)
    ocr_pages: list[int] = field(default_factory=list)  # 1-based pages read by OCR
    form: bool = False  # a PDF with fillable fields
    events: list[dict[str, Any]] = field(default_factory=list)  # from a calendar file
    note: str = ""
    # How well each page read by OCR (or covered by pictures) was read: see judge()
    quality: list[dict[str, Any]] = field(default_factory=list)

    def view(self) -> dict[str, Any]:
        return {"name": self.name, "kind": self.kind, "pages": len(self.pages), "ocr_pages": self.ocr_pages, "form": self.form,
                "events": len(self.events), "note": self.note, "chars": sum(len(p) for p in self.pages), "quality": self.quality,
                "hard": [q["page"] for q in self.quality if q.get("poor")]}  # fmt: skip


def judge(q: dict[str, Any]) -> dict[str, Any]:
    """Whether a page was read well enough to trust, and why not, in words."""
    why = []
    if q.get("own_text") and q.get("pictures", 0) >= PICTURES:  # a scan is all picture by nature: its words' scores say how it read
        why.append(f"mostly pictures ({round(q['pictures'] * 100)}% of the page)")
    if q.get("ocr"):
        if q.get("words", 0) < FEW_WORDS:
            why.append("next to no words found")
        elif q.get("mean", 100) < POOR_MEAN:
            why.append(f"words read with {round(q['mean'])}% confidence")
        elif q.get("low_share", 0) > POOR_SHARE:
            why.append(f"{round(q['low_share'] * 100)}% of the words doubtful")
    return {**q, "poor": bool(why), "why": "; ".join(why)}


def tsv_quality(tsv: str) -> dict[str, Any]:
    """Tesseract's word scores (its TSV output) as a page's quality: words, mean score, share doubtful, and the boxes of
    the lines holding doubtful words (fractions of the page, for highlighting)."""
    width = height = 0
    lines: dict[tuple[str, str, str], list[tuple[int, int, int, int, float]]] = {}
    words, scores = 0, []
    for row in tsv.splitlines()[1:]:
        f = row.split("\t")
        if len(f) < 12:
            continue
        try:
            level, left, top, w, h, conf = int(f[0]), int(f[6]), int(f[7]), int(f[8]), int(f[9]), float(f[10])
        except ValueError:
            continue
        if level == 1:
            width, height = w, h
        if level != 5 or not f[11].strip() or conf < 0:
            continue
        words += 1
        scores.append(conf)
        lines.setdefault((f[2], f[3], f[4]), []).append((left, top, w, h, conf))
    boxes = []
    for ws in lines.values():
        bad = [x for x in ws if x[4] < LOW_WORD]
        if not bad or not width or not height:
            continue
        x0, y0 = min(x[0] for x in bad), min(x[1] for x in bad)
        x1, y1 = max(x[0] + x[2] for x in bad), max(x[1] + x[3] for x in bad)
        boxes.append([round(x0 / width, 4), round(y0 / height, 4), round((x1 - x0) / width, 4), round((y1 - y0) / height, 4)])
    boxes.sort(key=lambda b: (b[1], b[0]))
    return {"ocr": True, "words": words, "mean": round(sum(scores) / len(scores), 1) if scores else 0.0,
            "low_share": round(sum(1 for c in scores if c < LOW_WORD) / len(scores), 3) if scores else 0.0,
            "boxes": boxes[:MAX_BOXES]}  # fmt: skip


def _ocr(tmp: str, img: str) -> tuple[str, dict[str, Any]]:
    """A page image read by Tesseract: its text, and how well it read."""
    _run(["tesseract", img, "ocr", "-l", "eng", "--psm", "3", "txt", "tsv"], tmp)
    with open(os.path.join(tmp, "ocr.txt"), encoding="utf-8", errors="replace") as f:
        words = f.read()
    with open(os.path.join(tmp, "ocr.tsv"), encoding="utf-8", errors="replace") as f:
        q = tsv_quality(f.read())
    return _tidy(words), q


def pictures(tmp: str, pdf_name: str, n_pages: int) -> dict[int, float]:
    """The share of each PDF page covered by pictures (pdfimages -list), for pages that have any."""
    try:
        out = _run(["pdfimages", "-list", "-l", str(n_pages), pdf_name], tmp).decode("utf-8", errors="replace")
        sizes = _run(["pdfinfo", "-l", str(n_pages), pdf_name], tmp).decode("utf-8", errors="replace")
    except (FileNotFoundError, RuntimeError, subprocess.TimeoutExpired):
        return {}
    area: dict[int, float] = {}
    for line in sizes.splitlines():  # "Page    1 size: 595.276 x 841.89 pts (A4)"
        f = line.split()
        if len(f) >= 6 and f[0] == "Page" and f[2] == "size:":
            try:
                area[int(f[1])] = float(f[3]) * float(f[5]) / (72 * 72)
            except ValueError:
                continue
    if not area:
        m = next((ln for ln in sizes.splitlines() if ln.startswith("Page size:")), "")
        f = m.split()
        try:
            a = float(f[2]) * float(f[4]) / (72 * 72)
            area = dict.fromkeys(range(1, n_pages + 1), a)
        except (IndexError, ValueError):
            return {}
    covered: dict[int, float] = {}
    for line in out.splitlines()[2:]:  # page num type width height color comp bpc enc interp object ID x-ppi y-ppi size ratio
        f = line.split()
        if len(f) < 14 or f[2] not in ("image", "stencil"):
            continue
        try:
            page, w, h, xppi, yppi = int(f[0]), int(f[3]), int(f[4]), float(f[12]), float(f[13])
        except ValueError:
            continue
        if xppi > 0 and yppi > 0:
            covered[page] = covered.get(page, 0.0) + (w / xppi) * (h / yppi)
    return {p: round(min(1.0, c / area[p]), 3) for p, c in covered.items() if area.get(p)}


def kind_of(name: str, ctype: str) -> str:
    n, c = name.lower(), ctype.lower()
    if n.endswith(".pdf") or c == "application/pdf":
        return "pdf"
    if n.endswith(".docx"):
        return "docx"
    if n.endswith(".xlsx"):
        return "xlsx"
    if n.endswith(".ics") or "calendar" in c:
        return "ics"
    if c.startswith("image/") and c.split("/")[1] in ("png", "jpeg", "jpg", "tiff", "gif", "bmp", "webp"):
        return "image"
    if c in ("text/plain", "text/csv"):
        return "text"
    return "other"


def _limits() -> None:  # pragma: no cover - runs in the child process
    import resource

    resource.setrlimit(resource.RLIMIT_AS, (1_500_000_000, 1_500_000_000))
    resource.setrlimit(resource.RLIMIT_CPU, (TIMEOUT_S, TIMEOUT_S))
    resource.setrlimit(resource.RLIMIT_FSIZE, (200_000_000, 200_000_000))


def _run(args: list[str], cwd: str) -> bytes:
    prog = shutil.which(args[0])
    if prog is None:
        raise FileNotFoundError(args[0])
    r = subprocess.run([prog, *args[1:]], cwd=cwd, capture_output=True, timeout=TIMEOUT_S, preexec_fn=_limits, check=False,  # nosec B603
                       env={"PATH": "/usr/bin:/bin:/usr/local/bin", "OMP_THREAD_LIMIT": "2", "LC_ALL": "C.UTF-8"})  # fmt: skip
    if r.returncode != 0:
        raise RuntimeError(f"{args[0]} failed ({r.returncode}): {r.stderr[:200].decode(errors='replace')}")
    return r.stdout


def available() -> dict[str, bool]:
    return {p: shutil.which(p) is not None for p in ("pdftotext", "pdftoppm", "tesseract")}


def pdf(name: str, data: bytes) -> Doc:
    d = Doc(name, "pdf", form=b"/AcroForm" in data)
    with tempfile.TemporaryDirectory(prefix="wa-inbox-") as tmp:
        path = os.path.join(tmp, "in.pdf")
        with open(path, "wb") as f:
            f.write(data)
        try:
            out = _run(["pdftotext", "-layout", "-enc", "UTF-8", "-l", str(MAX_PAGES), "in.pdf", "-"], tmp)
        except FileNotFoundError:
            d.note = "pdftotext is not installed"
            return d
        except (RuntimeError, subprocess.TimeoutExpired) as exc:
            d.note = f"could not be read ({str(exc)[:80]})"
            return d
        pages = out.decode("utf-8", errors="replace").split("\f")
        if pages and not pages[-1].strip():
            pages = pages[:-1]
        d.pages = [_tidy(p) for p in pages][:MAX_PAGES]
        cover = pictures(tmp, "in.pdf", len(d.pages))
        # Scanned pages (no text of their own), and pages that are mostly pictures (what the pictures say is not in
        # the text): drawn and read by OCR. A page with its own text keeps it, with the pictures' words added.
        ocr = [i for i, p in enumerate(d.pages) if len(p.strip()) < SCAN_CHARS or cover.get(i + 1, 0) >= PICTURES][:MAX_OCR_PAGES]
        for i in ocr:
            try:
                _run(["pdftoppm", "-r", "300", "-gray", "-png", "-f", str(i + 1), "-l", str(i + 1), "-singlefile", "in.pdf", "page"], tmp)
                words, q = _ocr(tmp, "page.png")
                own = d.pages[i] if len(d.pages[i].strip()) >= SCAN_CHARS else ""
                d.pages[i] = (own + "\n\n[words in its pictures]\n" + words) if own else words
                d.quality.append(judge({"page": i + 1, **q, "pictures": cover.get(i + 1, 0.0), "own_text": bool(own)}))
                d.ocr_pages.append(i + 1)
            except FileNotFoundError:
                d.note = "a scanned page could not be read: Tesseract is not installed"
                break
            except (RuntimeError, subprocess.TimeoutExpired) as exc:
                log.info("inbox: OCR of page %s failed: %s", i + 1, exc)
        if not d.note and len([p for p in pages if len(p.strip()) < SCAN_CHARS]) > MAX_OCR_PAGES:
            d.note = f"only the first {MAX_OCR_PAGES} scanned pages were read"
    return d


def render_page(data: bytes, page: int, dpi: int = 150) -> bytes | None:
    """One page of a PDF drawn as a PNG (for the vision model, and to show where it was hard to read)."""
    with tempfile.TemporaryDirectory(prefix="wa-inbox-") as tmp:
        with open(os.path.join(tmp, "in.pdf"), "wb") as f:
            f.write(data)
        try:
            _run(["pdftoppm", "-r", str(int(dpi)), "-png", "-f", str(int(page)), "-l", str(int(page)), "-singlefile", "in.pdf", "page"], tmp)
            with open(os.path.join(tmp, "page.png"), "rb") as f:
                return f.read()
        except (FileNotFoundError, RuntimeError, subprocess.TimeoutExpired, OSError):
            return None


def image(name: str, data: bytes) -> Doc:
    d = Doc(name, "image")
    with tempfile.TemporaryDirectory(prefix="wa-inbox-") as tmp:
        with open(os.path.join(tmp, "in.img"), "wb") as f:
            f.write(data)
        try:
            words, q = _ocr(tmp, "in.img")
            d.pages = [words]
            d.ocr_pages = [1]
            d.quality = [judge({"page": 1, **q})]
        except FileNotFoundError:
            d.note = "Tesseract is not installed"
        except (RuntimeError, subprocess.TimeoutExpired) as exc:
            d.note = f"could not be read ({str(exc)[:80]})"
    return d


def _tidy(t: str) -> str:
    t = re.sub(r"[ \t]+\n", "\n", t.replace("\r", ""))
    return re.sub(r"\n{3,}", "\n\n", t).strip()[:MAX_TEXT]


def _zip_xml(data: bytes, members: list[str]) -> list[ET.Element]:
    """Parsed XML members of a zip, refusing a zip that unpacks too large or XML with a DTD (no entity tricks)."""
    out = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        if sum(i.file_size for i in z.infolist()) > MAX_UNZIP:
            raise ValueError("unpacks too large")
        names = set(z.namelist())
        for m in members:
            if m not in names:
                continue
            raw = z.read(m)
            if b"<!DOCTYPE" in raw[:2000].upper() or b"<!ENTITY" in raw.upper():
                raise ValueError("has a DTD")
            out.append(ET.fromstring(raw))  # nosec B314 - no DTD (checked above), size capped
    return out


def docx(name: str, data: bytes) -> Doc:
    d = Doc(name, "docx")
    try:
        roots = _zip_xml(data, ["word/document.xml"])
    except (zipfile.BadZipFile, ValueError, ET.ParseError) as exc:
        d.note = f"could not be read ({exc})"
        return d
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paras = []
    for root in roots:
        for p in root.iter(w + "p"):
            paras.append("".join(t.text or "" for t in p.iter(w + "t")))
    d.pages = [_tidy("\n".join(paras))]
    return d


def xlsx(name: str, data: bytes) -> Doc:
    d = Doc(name, "xlsx")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            sheets = sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))[:10]
        roots = _zip_xml(data, ["xl/sharedStrings.xml", *sheets])
    except (zipfile.BadZipFile, ValueError, ET.ParseError) as exc:
        d.note = f"could not be read ({exc})"
        return d
    s = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    shared: list[str] = []
    rows: list[str] = []
    for root in roots:
        if root.tag == s + "sst":
            shared = ["".join(t.text or "" for t in si.iter(s + "t")) for si in root.iter(s + "si")]
            continue
        for row in root.iter(s + "row"):
            cells = []
            for c in row.iter(s + "c"):
                v = c.find(s + "v")
                if c.get("t") == "s" and v is not None and (v.text or "").isdigit():
                    i = int(v.text or 0)
                    cells.append(shared[i] if i < len(shared) else "")
                elif c.get("t") == "inlineStr":
                    cells.append("".join(t.text or "" for t in c.iter(s + "t")))
                elif v is not None:
                    cells.append(_cell_number(v.text or ""))
            if any(x.strip() for x in cells):
                rows.append(" | ".join(cells))
    d.pages = [_tidy("\n".join(rows))]
    return d


def _cell_number(v: str) -> str:
    """A number as written; one in Excel's date range shown as a date too (school sheets keep dates as serials)."""
    try:
        f = float(v)
    except ValueError:
        return v
    if 40000 < f < 60000 and f == int(f):
        return (date(1899, 12, 30) + timedelta(days=int(f))).isoformat()
    return v


# --- calendar files ----------------------------------------------------------------------------------------------------


def _unfold(text: str) -> list[str]:
    out: list[str] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line[:1] in (" ", "\t") and out:
            out[-1] += line[1:]
        else:
            out.append(line)
    return out


def _unescape(v: str) -> str:
    return v.replace("\\n", "\n").replace("\\N", "\n").replace("\\,", ",").replace("\\;", ";").replace("\\\\", "\\")


def ics_time(value: str, params: dict[str, str], tz: Any) -> tuple[datetime | date | None, bool]:
    """(when, all day) from a DTSTART or DTEND: a date, a UTC time (Z), or a local time (in its TZID, else the household's)."""
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    v = value.strip()
    try:
        if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", v):
            return date(int(v[:4]), int(v[4:6]), int(v[6:8])), True
        dt = datetime.strptime(v.rstrip("Z")[:15], "%Y%m%dT%H%M%S").replace(tzinfo=UTC)  # the zone is set below
    except ValueError:
        return None, False
    if v.endswith("Z"):
        return dt, False
    zone = tz
    if params.get("TZID"):
        try:
            zone = ZoneInfo(params["TZID"].strip('"'))
        except (ZoneInfoNotFoundError, ValueError):
            zone = tz
    return dt.replace(tzinfo=zone), False


def ics(name: str, data: bytes, tz: Any) -> Doc:
    """A calendar file's events: {uid, summary, start, end, all_day, location, description, method, status}."""
    d = Doc(name, "ics")
    text = data.decode("utf-8", errors="replace")[:MAX_TEXT]
    method = ""
    cur: dict[str, Any] | None = None
    for line in _unfold(text):
        if ":" not in line:
            continue
        head, value = line.split(":", 1)
        prop, *ps = head.split(";")
        prop = prop.upper()
        params = {k.upper(): v for k, _, v in (p.partition("=") for p in ps)}
        if prop == "METHOD" and cur is None:
            method = value.strip().upper()
        elif prop == "BEGIN" and value.strip().upper() == "VEVENT":
            cur = {"method": method}
        elif prop == "END" and value.strip().upper() == "VEVENT" and cur is not None:
            if cur.get("start"):
                d.events.append(cur)
            cur = None
        elif cur is not None:
            if prop in ("DTSTART", "DTEND"):
                when, all_day = ics_time(value, params, tz)
                if when is not None:
                    cur["start" if prop == "DTSTART" else "end"] = when
                    if prop == "DTSTART":
                        cur["all_day"] = all_day
            elif prop in ("SUMMARY", "LOCATION", "DESCRIPTION", "UID", "STATUS", "RRULE"):
                cur[prop.lower()] = _unescape(value.strip())[:2000]
    d.pages = ["\n".join(f"{e.get('summary', '')} {e['start']}" for e in d.events)]
    return d


def read(name: str, ctype: str, data: bytes, tz: Any) -> Doc:
    """One attachment as text (or events), whatever it is."""
    k = kind_of(name, ctype)
    if len(data) > MAX_FILE:
        return Doc(name, k, note="too large to read")
    if k == "pdf":
        return pdf(name, data)
    if k == "docx":
        return docx(name, data)
    if k == "xlsx":
        return xlsx(name, data)
    if k == "ics":
        return ics(name, data, tz)
    if k == "image":
        if len(data) < 20_000:  # a logo or a tracking image, not a letter
            return Doc(name, k, note="a small image (a logo), not read")
        return image(name, data)
    if k == "text":
        return Doc(name, k, pages=[_tidy(data.decode("utf-8", errors="replace"))])
    return Doc(name, k, note="not a kind of file that is read")
