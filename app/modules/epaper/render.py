"""Drawing the e-paper screen: 800 by 480, black and white only (1 bit), the size of the SwitchBot Weather Station's
7.5-inch panel and of a TRMNL. A black band with the day and time, then up to six panels of text, each with its title.

Pure: it takes the words and returns the image. Pillow's own scalable font (no font file to ship). Characters the
panel cannot show (emoji, symbols) are dropped, and text that does not fit is cut at a word with "…"."""

from __future__ import annotations

import io
import re
import unicodedata
from datetime import datetime
from typing import Any

from PIL import Image, ImageDraw, ImageFont

W, H = 800, 480
BAND = 62
GAP = 8
BLACK, WHITE = 0, 1


def font(size: int) -> Any:
    return ImageFont.load_default(size=size)


def plain(text: str) -> str:
    """Only what a plain font and a 1-bit panel can show: no emoji, pictographs or private-use characters."""
    keep = []
    for ch in text:
        cat = unicodedata.category(ch)
        if (cat in ("So", "Cs", "Co", "Cn") and ch not in "°©®") or ord(ch) in (0xFE0F, 0x200D):
            continue
        keep.append(ch)
    return re.sub(r" ([.,;:])", r"\1", re.sub(r"[ \t]+", " ", "".join(keep))).strip()


def wrap(text: str, f: Any, width: int) -> list[str]:
    """The text in lines no wider than `width`, broken at spaces (a word longer than the line is cut)."""
    lines: list[str] = []
    for para in plain(text).split("\n"):
        line = ""
        for word in para.split():
            trial = f"{line} {word}".strip()
            if f.getlength(trial) <= width:
                line = trial
                continue
            if line:
                lines.append(line)
            while f.getlength(word) > width and len(word) > 1:  # a very long word (a link): cut it
                cut = len(word)
                while cut > 1 and f.getlength(word[:cut]) > width:
                    cut -= 1
                lines.append(word[:cut])
                word = word[cut:]
            line = word
        if line:
            lines.append(line)
    return lines


def fit(lines: list[str], f: Any, width: int, rows: int) -> list[str]:
    """At most `rows` lines; when some are left over, the last shown ends with "…"."""
    if len(lines) <= rows:
        return lines
    out = lines[:rows]
    last = out[-1]
    while last and f.getlength(last + " …") > width:
        last = last.rsplit(" ", 1)[0] if " " in last else last[:-1]
    out[-1] = (last + " …").strip()
    return out


def layout(n: int) -> list[tuple[int, int, int, int]]:
    """(x, y, w, h) of each panel: one full-width panel, two side by side, or a grid of two columns."""
    top, body = BAND + GAP, H - BAND - 2 * GAP
    if n <= 0:
        return []
    if n == 1:
        return [(GAP, top, W - 2 * GAP, body)]
    cols = 2
    rows = (n + 1) // 2
    cw, rh = (W - 3 * GAP) // cols, (body - (rows - 1) * GAP) // rows
    boxes = []
    for i in range(n):
        r, c = divmod(i, cols)
        wide = i == n - 1 and n % 2 == 1  # an odd last panel takes the whole row
        boxes.append((GAP + c * (cw + GAP), top + r * (rh + GAP), W - 2 * GAP if wide else cw, rh))
    return boxes


def draw(panels: list[dict[str, str]], now: datetime, heading: str = "", page: tuple[int, list[str]] | None = None) -> Image.Image:
    """The screen for these panels ([{title, text}], at most six) at this time. With `page` (which one, and every
    page's name), the band says which page this is, with a dot for each (the current one filled)."""
    img = Image.new("1", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W, BAND), fill=BLACK)
    big, small = font(34), font(18)
    day = now.strftime("%A %-d %B")
    left = plain(heading) or day
    d.text((GAP * 2, BAND // 2 - (7 if page else 0)), left, font=big, fill=WHITE, anchor="lm")
    if page:
        n, names = page
        x = GAP * 2
        for i in range(len(names)):  # a dot for each page, the current one filled
            d.ellipse((x, BAND - 14, x + 8, BAND - 6), outline=WHITE, fill=WHITE if i == n else BLACK)
            x += 14
        d.text((x + 4, BAND - 10), plain(names[n])[:24], font=font(15), fill=WHITE, anchor="lm")
    clock = now.strftime("%H:%M")
    d.text((W - GAP * 2, BAND // 2), clock, font=big, fill=WHITE, anchor="rm")
    if heading:
        d.text((W - GAP * 2 - big.getlength(clock) - 14, BAND // 2), day, font=small, fill=WHITE, anchor="rm")
    title_f, body_f = font(20), font(17)
    line_h = 21
    for (x, y, w, h), p in zip(layout(min(len(panels), 6)), panels[:6], strict=False):
        d.rectangle((x, y, x + w, y + h), outline=BLACK, width=2)
        d.text((x + 10, y + 8), plain(p.get("title") or "")[:60], font=title_f, fill=BLACK)
        d.line((x + 10, y + 33, x + w - 10, y + 33), fill=BLACK, width=1)
        inner = w - 20
        rows = max(1, (h - 44) // line_h)
        for i, line in enumerate(fit(wrap(p.get("text") or "", body_f, inner), body_f, inner, rows)):
            d.text((x + 10, y + 40 + i * line_h), line, font=body_f, fill=BLACK)
    return img


def encode(img: Image.Image, kind: str = "png") -> bytes:
    """The image as a 1-bit PNG (TRMNL and most) or a 1-bit BMP (older e-paper firmware)."""
    buf = io.BytesIO()
    img.save(buf, format="BMP" if kind == "bmp" else "PNG", optimize=kind != "bmp")
    return buf.getvalue()
