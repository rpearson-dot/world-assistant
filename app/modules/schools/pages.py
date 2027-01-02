"""A school's web pages and documents as plain lines, for the readers of exam boards (boards.py) and term dates (calendar.py).

A table is read by row and column: where its headings name terms, levels, or a start and an end, each cell is given with its
row's and its column's heading ("Half term, Spring: 15 to 19 February"), so a date is never taken for the next column's. Any
other row is one line. The page's menus and footer are left out of the lines (their links are kept).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from html.parser import HTMLParser

GAP = " ¦ "  # between the cells of a row, or the columns of a PDF
BLOCKS = {"p", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "div", "section", "article", "main", "aside", "br", "hr", "dt", "dd", "option", "header", "form",
          "table", "caption", "figure", "blockquote", "details", "summary"}  # fmt: skip
SILENT = {"script", "style", "noscript", "svg", "template"}
MENUS = {"nav", "footer"}
BEGIN = r"from|start(?:s|ing)?(?: date)?|begin(?:s|ning)?|first day|opens?|term starts?"
END = r"to|end(?:s|ing)?(?: date)?|finish(?:es)?|last day|closes?|term ends?"
_BEGIN, _END = re.compile(rf"^(?:{BEGIN})\b", re.IGNORECASE), re.compile(rf"^(?:{END})\b", re.IGNORECASE)
COLUMN = re.compile(rf"^(?:{BEGIN}|{END}|autumn|spring|summer|michaelmas|lent|trinity|term \d|half[\s-]?term|inse[td]|holidays?|gcses?|igcse|a[\s-]?levels?|as[\s-]levels?|btec|ks[45]|key stage [45])\b", re.IGNORECASE)  # fmt: skip


@dataclass
class Line:
    text: str
    link: bool = False  # the whole line is a link to somewhere else: it may name another page's year


@dataclass
class Page:
    lines: list[Line] = field(default_factory=list)
    links: list[tuple[str, str]] = field(default_factory=list)  # (address as written, its words)
    title: str = ""


def squash(s: str) -> str:
    return " ".join(s.replace("\u200b", "").split())


def row_lines(rows: list[list[str]]) -> list[str]:
    """A table's rows as lines: see the top of this file."""
    out: list[str] = []
    head: list[str] | None = None
    for cells in rows:
        full = [c for c in cells if c]
        if not full:
            continue
        if len(full) == 1:  # a heading across the table
            out.extend(x for x in full[0].split("\n") if x)
            continue
        flat = [squash(c) for c in cells]
        if sum(1 for c in flat if COLUMN.match(c)) >= 2 and not any(re.search(r"\d{1,2}(?:st|nd|rd|th)?\s+[A-Z][a-z]{2}|\d/\d", c) for c in flat):
            head = flat
            continue
        if head is None or len(head) != len(cells):
            if len(full) == 2 and "\n" in full[1]:
                out.extend(f"{squash(full[0])}: {x}" for x in full[1].split("\n") if x)
            else:
                out.append(GAP.join(squash(c) for c in full))
            continue
        label = f"{head[0]} {flat[0]}" if flat[0].isdigit() and head[0].lower() == "term" else flat[0]
        b = next((i for i, h in enumerate(head) if i and _BEGIN.match(h)), None)
        e = next((i for i, h in enumerate(head) if i and _END.match(h)), None)
        done = set()
        if b is not None and e is not None and flat[b] and flat[e]:
            out.append(f"{label}: {flat[b]} to {flat[e]}")
            done = {b, e}
        for i, c in enumerate(cells):
            if i and c and i not in done:
                out.extend(f"{label}{', ' if label and head[i] else ''}{head[i]}: {x}" for x in c.split("\n") if x)
    return out


class _Parser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.page = Page()
        self.menu: list[Line] = []
        self.buf: list[tuple[str, bool]] = []
        self.silent = self.menus = 0
        self.a: str | None = None
        self.a_text: list[str] = []
        self.in_title = False
        self.tables: list[dict[str, object]] = []

    # --- text -----------------------------------------------------------------
    def _end_line(self) -> None:
        t = squash("".join(x for x, _ in self.buf))
        link = bool(t) and all(lk for x, lk in self.buf if x.strip())
        self.buf = []
        if not t:
            return
        cell = self.tables[-1].get("cell") if self.tables else None
        if isinstance(cell, list):
            cell.append(t)
        else:
            (self.menu if self.menus else self.page.lines).append(Line(t, link))

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.page.title += data
        elif not self.silent:
            self.buf.append((data, self.a is not None and not self.a.startswith(("#", "javascript:"))))
            if self.a is not None:
                self.a_text.append(data)

    # --- tables ---------------------------------------------------------------
    def _end_cell(self) -> None:
        self._end_line()
        t = self.tables[-1]
        cell = t.get("cell")
        if isinstance(cell, list):
            t["row"].append(("\n".join(cell), t["cols"], t["down"]))  # type: ignore[attr-defined]
            t["cell"] = None

    def _end_row(self) -> None:
        self._end_cell()
        t = self.tables[-1]
        row, over = t["row"], t["over"]  # cells of this row; cells reaching down from the rows above, by column
        out: list[str] = []
        todo = list(row)  # type: ignore[call-overload]
        col = 0
        while todo or col in over:  # type: ignore[operator]
            if col in over:  # type: ignore[operator]
                text, left = over[col]  # type: ignore[index]
                out.append(text)
                over[col] = (text, left - 1)  # type: ignore[index]
                if left <= 1:
                    del over[col]  # type: ignore[attr-defined]
                col += 1
                continue
            text, cols, down = todo.pop(0)
            for i in range(cols):
                out.append(text if i == 0 else "")
                if down > 1:
                    over[col] = (text if i == 0 else "", down - 1)  # type: ignore[index]
                col += 1
        if out:
            t["rows"].append(out)  # type: ignore[attr-defined]
        t["row"] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        d = dict(attrs)
        if tag == "title" and not self.silent:
            self.in_title = True
        if tag in SILENT:
            self.silent += 1
        if tag in MENUS:
            self._end_line()
            self.menus += 1
        if tag in BLOCKS:
            self._end_line()
        if tag == "a" and d.get("href"):
            self._end_link()
            self.a = str(d["href"])
        elif tag in ("iframe", "embed") and d.get("src"):
            self.page.links.append((str(d["src"]), squash(str(d.get("title") or d.get("aria-label") or ""))))
        elif tag == "table":
            self.tables.append({"rows": [], "row": [], "over": {}, "cell": None, "cols": 1, "down": 1})
        elif tag == "tr" and self.tables:
            self._end_row()
        elif tag in ("td", "th") and self.tables:
            self._end_cell()

            def n(k: str) -> int:
                v = str(d.get(k) or "")
                return min(max(int(v), 1), 40) if v.isdigit() else 1

            self.tables[-1].update(cell=[], cols=n("colspan"), down=n("rowspan"))

    def _end_link(self) -> None:
        if self.a is not None:
            self.page.links.append((self.a, squash("".join(self.a_text))))
        self.a, self.a_text = None, []

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.in_title = False
        if tag in SILENT:
            self.silent = max(0, self.silent - 1)
        if tag == "a":
            self._end_link()
        if tag in ("td", "th") and self.tables:
            self._end_cell()
        elif tag == "tr" and self.tables:
            self._end_row()
        elif tag == "table" and self.tables:
            self._end_row()
            rows = self.tables.pop()["rows"]
            got = [Line(x) for x in row_lines(rows)]  # type: ignore[arg-type]
            cell = self.tables[-1].get("cell") if self.tables else None
            if isinstance(cell, list):
                cell.extend(x.text for x in got)
            else:
                (self.menu if self.menus else self.page.lines).extend(got)
        elif tag in BLOCKS:
            self._end_line()
        if tag in MENUS:
            self._end_line()
            self.menus = max(0, self.menus - 1)

    def close(self) -> None:
        super().close()
        self._end_line()
        self._end_link()
        while self.tables:
            self._end_row()
            self.page.lines.extend(Line(x) for x in row_lines(self.tables.pop()["rows"]))  # type: ignore[arg-type]


def read_html(page: str) -> Page:
    p = _Parser()
    p.feed(page)
    p.close()
    if not p.page.lines:  # a menu that was never closed: better all of it than nothing
        p.page.lines = p.menu
    p.page.lines = [Line(x.text[:600], x.link) for x in p.page.lines]
    p.page.title = squash(p.page.title)
    return p.page


def read_layout(text: str) -> Page:
    """A PDF's text as pdftotext lays it out: columns are two spaces or more apart."""
    rows = [[squash(c) for c in re.split(r"\s{2,}|\t", x.strip())] for x in text.replace("\f", "\n").split("\n")]
    return Page(lines=[Line(GAP.join(c for c in r if c)[:600]) for r in rows if any(r)])


def read_rows(sheets: dict[str, list[list[str]]]) -> Page:
    """A spreadsheet: each sheet's name, then its rows."""
    out: list[Line] = []
    for name, rows in sheets.items():
        out.append(Line(squash(name)))
        out.extend(Line(x[:600]) for x in row_lines([[str(c or "").strip() for c in r] for r in rows[:2000]]))
    return Page(lines=out)
