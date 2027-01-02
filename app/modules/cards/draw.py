"""A card drawn for A4: its outside, its inside, a plain-paper insert, an envelope and the test sheet, each with lines to cut and fold on.

The card lies in the middle of a landscape sheet, so the two sides of a sheet line up however it is turned. Looking at the
outside, the back is on the left and the front on the right. The picture runs 3 mm past the cut (the bleed), so a cut a
little out leaves no white edge; cut marks stand clear of it. An insert is smaller than the card on every open side.
Pure: no database, no network. Sizes are in millimetres and turned into dots here.
"""

from __future__ import annotations

import io
import tempfile
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from app.modules.cards import ink

W, H = 297.0, 210.0  # A4, landscape
BLEED, GAP, MARK = 3.0, 4.0, 8.0  # past the cut; from the cut to a mark; a mark's length
LESS = 3.0  # an insert is this much smaller on each open side
MAX_PIXELS = 80_000_000
KEEP = 3200  # dots on the longer side of a kept picture: more than 400 dpi on the larger card
# the folded card, (width, height). C6 envelopes are 114 by 162 mm: 2 mm to spare all round
SIZES = {"c6": (110.0, 158.0, "Fits a C6 envelope (110 × 158 mm)"), "5x7": (127.0, 178.0, "5 × 7 inch (127 × 178 mm)")}
FONTS = {"serif": "Classic", "plain": "Plain", "hand": "Handwritten", "script": "Formal script", "fun": "Fun"}
FRONT_PT = {"small": 20, "medium": 30, "large": 46}
INSIDE_PT = {"small": 15, "medium": 20, "large": 28}
GREY, RED, INK = (150, 150, 150), (200, 40, 40), (0, 0, 0)
SOLID = 0.5  # the line a cutting machine follows
FOLDER = Path(__file__).parent / "fonts"


class PictureError(ValueError):
    pass


@lru_cache(maxsize=256)
def font(name: str, px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FOLDER / f"{name if name in FONTS else 'plain'}.ttf", px)


@lru_cache(maxsize=4096)
def _has(name: str, ch: str) -> bool:
    f = font(name, 40)
    return ch.isspace() or bytes(f.getmask(ch)) != bytes(f.getmask("\U0010fffd")) or f.getlength(ch) != f.getlength("\U0010fffd")


def printable(words: str, name: str) -> tuple[str, list[str]]:
    """The words without what this font cannot draw (emoji, say), and what was left out."""
    words = words.replace("\r\n", "\n").replace("\t", " ")
    joiners = {"\ufe0f", "\u200d", "\u200b"}
    out = [c for c in words if c not in joiners and not _has(name, c)]
    return "".join(c for c in words if c not in joiners and c not in out), sorted(set(out))


def is_heic(data: bytes) -> bool:
    """An iPhone's own kind of photo (HEIC), by its first bytes."""
    return data[4:8] == b"ftyp" and any(b in data[8:40] for b in (b"heic", b"heix", b"heim", b"heis", b"mif1", b"msf1"))


def from_heic(data: bytes) -> bytes:
    """An iPhone photo as a JPEG, already the right way up. Read by libheif in a process of its own with limits, as the
    inbox's PDFs are: nothing of it runs in World Assistant itself."""
    from app.modules.inbox.docs import _run

    with tempfile.TemporaryDirectory(prefix="wa-cards-") as tmp:
        (Path(tmp) / "in.heic").write_bytes(data)
        for prog in ("heif-dec", "heif-convert"):  # its newer name, then its older one
            try:
                _run([prog, "-q", "95", "in.heic", "out.jpg"], tmp)
            except FileNotFoundError:
                continue
            except Exception as exc:
                raise PictureError("that iPhone photo (HEIC) could not be read: save it as a JPEG and try again") from exc
            out = sorted(Path(tmp).glob("out*.jpg"))  # a file holding several pictures gives out-1.jpg, out-2.jpg
            if out:
                return out[0].read_bytes()
    raise PictureError("iPhone photos (HEIC) cannot be read here: save it as a JPEG and try again")


def keep(data: bytes) -> bytes:
    """An uploaded picture, turned the right way up and made no larger than a card needs, as a JPEG with nothing else in
    it (a phone's pictures say where they were taken)."""
    heic = is_heic(data)
    if heic:
        data = from_heic(data)
    try:
        im = Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP"))
        if im.width * im.height > MAX_PIXELS:
            raise PictureError("that picture is too large: 80 megapixels at most")
        im.draft("RGB", (KEEP, KEEP))
        im = im if heic else ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "PA", "P"):
            im = im.convert("RGBA")
            im = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im)
        im = im.convert("RGB")
    except PictureError:
        raise
    except Exception as exc:  # whatever Pillow makes of a file that is not a picture
        raise PictureError("that is not a picture World Assistant can read: use a JPEG, PNG, WebP or HEIC") from exc
    im.thumbnail((KEEP, KEEP), Image.Resampling.LANCZOS)
    b = io.BytesIO()
    im.save(b, "JPEG", quality=93)
    return b.getvalue()


@dataclass
class Sheet:
    im: Image.Image
    d: ImageDraw.ImageDraw
    dpi: int

    def px(self, mm: float) -> int:
        return round(mm * self.dpi / 25.4)

    def line(self, x0: float, y0: float, x1: float, y1: float, colour: tuple[int, int, int] = RED, mm: float = 0.25) -> None:
        self.d.line([self.px(x0), self.px(y0), self.px(x1), self.px(y1)], fill=colour, width=max(1, self.px(mm)))

    def dashes(self, x0: float, y0: float, x1: float, y1: float, colour: tuple[int, int, int] = GREY, on: float = 3, off: float = 2) -> None:
        n = max(abs(x1 - x0), abs(y1 - y0))
        ux, uy, at = (x1 - x0) / n, (y1 - y0) / n, 0.0
        while at < n:
            to = min(at + on, n)
            self.line(x0 + ux * at, y0 + uy * at, x0 + ux * to, y0 + uy * to, colour)
            at += on + off

    def say(self, x: float, y: float, words: str, pt: float = 8, anchor: str = "la", colour: tuple[int, int, int] = (90, 90, 90)) -> None:
        self.d.text((self.px(x), self.px(y)), words, font=font("plain", max(4, round(pt * self.dpi / 72))), fill=colour, anchor=anchor)


def blank(dpi: int) -> Sheet:
    im = Image.new("RGB", (round(W * dpi / 25.4), round(H * dpi / 25.4)), "white")
    return Sheet(im, ImageDraw.Draw(im), dpi)


def box(size: str, insert: bool = False) -> tuple[float, float, float, float]:
    """The open card on the sheet: left, top, right, bottom."""
    w, h, _ = SIZES.get(size, SIZES["c6"])
    if insert:
        w, h = w - LESS, h - 2 * LESS
    return W / 2 - w, (H - h) / 2, W / 2 + w, (H + h) / 2


def marks(s: Sheet, b: tuple[float, float, float, float], note: str, cut: bool = True) -> None:
    x0, y0, x1, y1 = b
    if cut:
        for x in (x0, x1):
            s.line(x, y0 - GAP - MARK, x, y0 - GAP)
            s.line(x, y1 + GAP, x, y1 + GAP + MARK)
        for y in (y0, y1):
            s.line(x0 - GAP - MARK, y, x0 - GAP, y)
            s.line(x1 + GAP, y, x1 + GAP + MARK, y)
    for a, z in ((y0 - GAP - MARK, y0 - GAP), (y1 + GAP, y1 + GAP + MARK)):
        s.dashes(W / 2, a, W / 2, z, (60, 60, 60), 1.5, 1)
    s.say(W / 2 + 2, y1 + GAP + MARK, "fold", 7, "ls")
    s.say(x0 + 3, y1 + GAP + MARK, note, 7, "ls")


def border(s: Sheet, b: tuple[float, float, float, float]) -> None:
    """For a machine that scans a sheet and cuts round what it sees: one solid line whose outer edge is the cut, and nothing
    else near it."""
    x0, y0, x1, y1 = (s.px(v) for v in b)
    s.d.rectangle([x0, y0, x1 - 1, y1 - 1], outline=INK, width=max(1, s.px(SOLID)))


def lines_of(words: str, f: ImageFont.FreeTypeFont, width: float) -> list[str]:
    out: list[str] = []
    for para in words.split("\n"):
        line = ""
        for w in para.split():
            while f.getlength(w) > width and len(w) > 1:  # one long word: broken where it must be
                n = next((i for i in range(len(w) - 1, 0, -1) if f.getlength(w[:i]) <= width), 1)
                if line:
                    out.append(line)
                    line = ""
                out.append(w[:n])
                w = w[n:]
            t = f"{line} {w}".strip()
            if line and f.getlength(t) > width:
                out.append(line)
                line = w
            else:
                line = t
        out.append(line)
    while out and not out[-1]:
        out.pop()
    return out


def write(s: Sheet, area: tuple[float, float, float, float], words: str, name: str, pt: float, colour: str, where: str = "middle", look: str = "plain", left: bool = False) -> None:
    """Words centred in an area (mm), made smaller until they fit. left: the block is centred, its lines start together. look: plain, outline, or panel (a pale box behind)."""
    words, _ = printable(words, name)
    if not words.strip():
        return
    x0, y0, x1, y1 = (s.px(v) for v in area)
    pad = s.px(4) if look == "panel" else 0
    size, least = pt * s.dpi / 72, 6 * s.dpi / 72
    while True:
        f = font(name, max(3, round(size)))
        up, down = f.getmetrics()
        step = round((up + down) * 1.05)
        ls = lines_of(words, f, x1 - x0 - 2 * pad)
        if (step * len(ls) <= y1 - y0 - 2 * pad and len(ls) < 200) or size <= least:
            break
        size *= 0.94
    tall = step * len(ls)
    top = {"top": y0 + pad, "bottom": y1 - pad - tall}.get(where, (y0 + y1 - tall) // 2)
    cx = (x0 + x1) // 2
    if look == "panel":
        wide = max(f.getlength(ln) for ln in ls) / 2 + pad
        lay = Image.new("L", s.im.size, 0)
        ImageDraw.Draw(lay).rounded_rectangle([cx - wide, top - pad, cx + wide, top + tall + pad], radius=s.px(2.5), fill=215)
        s.im.paste("white" if _dark(colour) else (30, 34, 42), mask=lay)
    edge = max(1, round(size / 16)) if look == "outline" else 0
    x = cx - max(f.getlength(ln) for ln in ls) / 2 if left else cx
    for i, ln in enumerate(ls):
        s.d.text((x, top + step * i + up), ln, font=f, fill=colour, anchor="ls" if left else "ms", stroke_width=edge, stroke_fill="white" if _dark(colour) else (20, 24, 32))


def _dark(colour: str) -> bool:
    r, g, b = (int(colour[i : i + 2], 16) for i in (1, 3, 5))
    return 0.3 * r + 0.59 * g + 0.11 * b < 140


def place(s: Sheet, pic: Image.Image, area: tuple[float, float, float, float], zoom: float, x: float, y: float) -> None:
    """The picture filling an area (mm): zoom 1 just covers it; x and y (-1 to 1) choose which part shows."""
    l, t, r, b = (s.px(v) for v in area)
    w, h = r - l, b - t
    k = max(w / pic.width, h / pic.height) * max(1.0, zoom)
    cw, ch = w / k, h / k
    cx, cy = (pic.width - cw) * (1 + x) / 2, (pic.height - ch) * (1 + y) / 2
    s.im.paste(pic.resize((w, h), Image.Resampling.LANCZOS, box=(max(0, cx), max(0, cy), min(pic.width, cx + cw), min(pic.height, cy + ch))), (l, t))


def outside(c: dict[str, Any], picture: bytes | None, dpi: int = 300, machine: bool = False) -> Image.Image:
    """The back and the front. machine: with a solid border for a cutting machine, and no picture past it."""
    s, b = blank(dpi), box(c["size"])
    x0, y0, x1, y1 = b
    mid, f, p = W / 2, c["front"], c["picture"]
    pic = None
    if picture:
        pic = Image.open(io.BytesIO(picture))
        pic.draft("RGB", (round(KEEP * dpi / 300), round(KEEP * dpi / 300)))
        pic = pic.convert("RGB")
    if p["fill"] == "frame" and pic:
        m = 9.0
        low = y1 - m - (y1 - y0) * 0.26 if f["text"].strip() else y1 - m
        place(s, pic, (mid + m, y0 + m, x1 - m, low), p["zoom"], p["x"], p["y"])
        write(s, (mid + m, low + 3, x1 - m, y1 - 6), f["text"], f["font"], FRONT_PT[f["size"]], f["colour"])
    else:
        past = 0 if machine else BLEED
        full = (mid, y0 - past, x1 + past, y1 + past)
        if pic:
            place(s, pic, full, p["zoom"], p["x"], p["y"])
        else:
            s.d.rectangle([s.px(v) for v in full], fill=c["background"])
        write(s, (mid + 9, y0 + 10, x1 - 9, y1 - 10), f["text"], f["font"], FRONT_PT[f["size"]], f["colour"], f["where"], f["look"] if pic else "plain")
    write(s, (x0 + 15, y1 - 30, mid - 15, y1 - 8), c["back"], "plain", 9, ink.SMALL, "bottom")
    if machine:
        border(s, b)
    else:
        marks(s, b, "Print at actual size (100%). Cut at the red marks, then fold.")
    return s.im


def inside(c: dict[str, Any], dpi: int = 300, insert: bool = False, turn: bool = False, dx: float = 0, dy: float = 0, machine: bool = False) -> Image.Image:
    """The inside: on the back of the card (turned or moved to suit the printer, with no cut marks: the front has them), or
    an insert on plain paper."""
    s, b = blank(dpi), box(c["size"], insert)
    x0, y0, x1, y1 = b
    i = c["inside"]
    for words, area in ((i["left"], (x0 + 9, y0 + 10, W / 2 - 9, y1 - 10)), (i["right"], (W / 2 + 9, y0 + 10, x1 - 9, y1 - 10))):
        write(s, area, words, i["font"], INSIDE_PT[i["size"]], i["colour"])
    if insert and machine:
        border(s, b)
        return s.im
    if insert:
        marks(s, b, "Insert, for plain paper. Cut, fold, and glue along the fold.")
        return s.im
    return _for_back(s, turn, dx, dy)


# An envelope from one sheet: its front in the middle, tabs above and below to glue, the back on the right, and the flap that
# closes it on the left. (room beside the card, room above and below it together, a tab's height)
ENVELOPES = {"c6": (5.0, 6.0, 16.0), "5x7": (4.0, 4.0, 10.0)}
BACK, FLAP = 98.0, 48.0


def envelope_box(size: str) -> tuple[float, float, float, float]:
    """The envelope's front on the sheet: left, top, right, bottom."""
    w, h, _ = SIZES.get(size, SIZES["c6"])
    more_w, more_h, _ = ENVELOPES.get(size, ENVELOPES["c6"])
    w, h = w + more_w, h + more_h
    x0 = (W - FLAP - w - BACK) / 2 + FLAP
    return x0, (H - h) / 2, x0 + w, (H + h) / 2


def envelope(c: dict[str, Any], dpi: int = 300, machine: bool = False) -> Image.Image:
    """Cut, folded back along the dashes with the words outside, and glued. It opens along a long side, so its words run
    along the long way: the flap is the top, seen from the front and from the back."""
    s, e = blank(dpi), c["envelope"]
    x0, y0, x1, y1 = envelope_box(c["size"])
    tab = ENVELOPES.get(c["size"], ENVELOPES["c6"])[2]
    for words, area, turn, pt, where in ((e["to"], (x0, y0, x1, y1), 90, 20, "middle"), (e["sender"], (x1 + 4, y0 + 12, x1 + 44, y1 - 12), -90, 10, "middle")):
        if not words.strip():
            continue
        wide, tall = area[3] - area[1], area[2] - area[0]
        im = Image.new("RGB", (s.px(wide), s.px(tall)), "white")
        t = Sheet(im, ImageDraw.Draw(im), dpi)
        if turn == 90:  # the front: the address below the middle and to the right, clear of the stamp
            write(t, (wide * 0.28, tall * 0.36, wide - 10, tall - 10), words, e["font"], pt, e["colour"], where, left=True)
        else:
            write(t, (4, 4, wide - 4, tall - 4), words, e["font"], pt, e["colour"], where)
        s.im.paste(im.rotate(turn, expand=True), (s.px(area[0]), s.px(area[1])))
    for a, b in (((x0, y0), (x0, y1)), ((x1, y0), (x1, y1)), ((x0, y0), (x1, y0)), ((x0, y1), (x1, y1))):
        s.dashes(*a, *b, (170, 170, 170), 3, 2)
    cut = [(x0, y0), (x0 + 6, y0 - tab), (x1 - 6, y0 - tab), (x1, y0), (x1 + 8, y0 + 2), (x1 + BACK, y0 + 2), (x1 + BACK, y1 - 2), (x1 + 8, y1 - 2), (x1, y1),
           (x1 - 6, y1 + tab), (x0 + 6, y1 + tab), (x0, y1), (x0 - FLAP * 0.55, y1 - 10), (x0 - FLAP, y1 - 46), (x0 - FLAP, y0 + 46), (x0 - FLAP * 0.55, y0 + 10), (x0, y0)]  # fmt: skip
    for a, b in pairwise(cut):
        s.line(*a, *b, INK if machine else (120, 120, 120), SOLID if machine else 0.25)
    for y in (y0 - tab / 2, y1 + tab / 2):
        s.say((x0 + x1) / 2, y, "glue", 7, "mm", (170, 170, 170))
    if machine:
        return s.im
    s.say(x1 + 10, y0 - 7, "Print at actual size (100%). Cut along the solid line. Fold back along the", 6.5, "ls")
    s.say(x1 + 10, y0 - 3.5, "dashes, words outside: tabs first, then the back, glued to the tabs. The flap closes it.", 6.5, "ls")
    return s.im


def _for_back(s: Sheet, turn: bool, dx: float, dy: float) -> Image.Image:
    im = s.im
    if dx or dy:
        im = Image.new("RGB", s.im.size, "white")
        im.paste(s.im, (s.px(dx), s.px(dy)))
    return im.rotate(180) if turn else im


def tests(size: str, dpi: int = 300, turn: bool = False, dx: float = 0, dy: float = 0) -> list[Image.Image]:
    """Two sides to print on one plain sheet: whether the second comes out the right way up, and how far out it is."""
    out = []
    for n, name in enumerate(("OUTSIDE", "INSIDE")):
        s, b = blank(dpi), box(size)
        for x, side in ((W / 2 - 55, "left"), (W / 2 + 55, "right")):
            s.line(x, 70, x, 125, (40, 40, 40), 1)
            s.d.polygon([(s.px(x - 7), s.px(72)), (s.px(x + 7), s.px(72)), (s.px(x), s.px(58))], fill=(40, 40, 40))
            s.say(x, 52, "TOP", 16, "ms", (40, 40, 40))
            s.say(x, 138, f"{name}, {side}", 14, "ms", (40, 40, 40))
        s.say(W / 2, 30, f"Card test sheet, side {n + 1}", 12, "ms")
        marks(s, b, "Print at actual size (100%).")
        for k in range(-5, 6):  # a ruler each way at the middle, to see how far out the second side is
            s.line(W / 2 + k, 148, W / 2 + k, 154 if k else 160, (40, 40, 40), 0.15)
            s.line(W / 2 + 12, 154 + k, W / 2 + (18 if k else 24), 154 + k, (40, 40, 40), 0.15)
        out.append(_for_back(s, turn, dx, dy) if n else s.im)
    return out


def face(c: dict[str, Any], picture: bytes | None, which: str, dpi: int = 110) -> Image.Image:
    """What the finished card looks like: its front, its back or the inside, cut to size. The envelope is shown flat."""
    if which == "envelope":
        return envelope(c, dpi)
    insert = which == "inside" and c["inside"]["how"] == "insert"
    im = inside(c, dpi, insert) if which == "inside" else outside(c, picture, dpi)
    x0, y0, x1, y1 = box(c["size"], insert)
    if which == "inside":  # the fold, to see which side words are on: on the screen only
        Sheet(im, ImageDraw.Draw(im), dpi).dashes(W / 2, y0, W / 2, y1, (205, 205, 205))
    if which != "inside":
        x0, x1 = (W / 2, x1) if which == "front" else (x0, W / 2)
    return im.crop(tuple(round(v * dpi / 25.4) for v in (x0, y0, x1, y1)))  # type: ignore[arg-type]


def pdf(pages: list[Image.Image], dpi: int, title: str) -> bytes:
    b = io.BytesIO()
    pages[0].save(b, "PDF", save_all=True, append_images=pages[1:], resolution=dpi, quality=95, title=title)
    return b.getvalue()


def jpeg(im: Image.Image) -> bytes:
    b = io.BytesIO()
    im.save(b, "JPEG", quality=85)
    return b.getvalue()
