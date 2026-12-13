"""Reading a spreadsheet (.xlsx) with the standard library alone: every sheet's cells as text, row by row.

Scotland's and Northern Ireland's school lists are published as spreadsheets. They are small (hundreds of KB), so the
cells are read straight from the file's XML: shared strings, inline strings and numbers. Formatting, formulas and
dates as numbers are not interpreted. Also finds a table's header row, and its columns by name.
"""

from __future__ import annotations

import io
import re
import zipfile
from typing import Any
from xml.etree import (
    ElementTree as ET,  # nosec B405 - published spreadsheets; expat limits entity expansion and ElementTree fetches nothing
)

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}  # fmt: skip
MAX_ROWS = 50_000
MAX_PART = 64 << 20  # no part of a small published spreadsheet unpacks to more than this (a zip bomb would)


def _col(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group(0):  # type: ignore[union-attr]
        n = n * 26 + ord(ch) - 64
    return n - 1


def _text(el: Any) -> str:
    return "".join(t.text or "" for t in el.iter(f"{{{NS['m']}}}t"))


def sheets(data: bytes) -> dict[str, list[list[str]]]:
    """{sheet name: rows of cell text}. Empty cells are empty strings."""
    z = zipfile.ZipFile(io.BytesIO(data))
    if any(i.file_size > MAX_PART for i in z.infolist()):
        raise ValueError("a part of the spreadsheet is too large to be a school list")
    names = set(z.namelist())
    shared = []
    if "xl/sharedStrings.xml" in names:
        shared = [_text(si) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS)]  # nosec B314
    wb = ET.fromstring(z.read("xl/workbook.xml"))  # nosec B314
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))  # nosec B314
    target = {r.get("Id"): r.get("Target") for r in rels}
    out: dict[str, list[list[str]]] = {}
    for s in wb.findall("m:sheets/m:sheet", NS):
        t = str(target.get(s.get(f"{{{NS['r']}}}id")) or "")
        path = t.lstrip("/") if t.startswith("/") else "xl/" + t
        if path not in names:
            continue
        rows: list[list[str]] = []
        for r in ET.fromstring(z.read(path)).iter(f"{{{NS['m']}}}row"):  # nosec B314
            cells: dict[int, str] = {}
            for c in r.findall("m:c", NS):
                v = c.find("m:v", NS)
                if c.get("t") == "s" and v is not None and (v.text or "").isdigit():
                    i = int(v.text or 0)
                    val = shared[i] if i < len(shared) else ""
                elif c.get("t") == "inlineStr":
                    val = _text(c)
                else:
                    val = v.text if v is not None and v.text is not None else ""
                    if re.fullmatch(r"-?\d+\.0", val):
                        val = val[:-2]
                cells[_col(c.get("r") or "A")] = " ".join(val.split())
            rows.append([cells.get(i, "") for i in range(max(cells) + 1)] if cells else [])
            if len(rows) >= MAX_ROWS:
                break
        out[str(s.get("name") or path)] = rows
    return out


def norm(h: str) -> str:
    return re.sub(r"[^a-z0-9]", "", h.lower())


def table(rows: list[list[str]], must: tuple[str, ...]) -> list[dict[str, str]]:
    """The table under the first header row (within the first 20) that has a column containing each word in `must`
    (compared without spaces or punctuation). Each row as {normalised header: text}."""
    for i, r in enumerate(rows[:20]):
        heads = [norm(h) for h in r]
        if all(any(m in h for h in heads) for m in must):
            out = []
            for row in rows[i + 1:]:
                if not any(row):
                    continue
                out.append({h: (row[j] if j < len(row) else "") for j, h in enumerate(heads) if h})
            return out
    return []


def pick(d: dict[str, str], *names: str) -> str:
    """The first column whose normalised header equals, then contains, one of the names."""
    for n in names:
        if d.get(n):
            return d[n]
    for n in names:
        for k, v in d.items():
            if n in k and v:
                return v
    return ""
