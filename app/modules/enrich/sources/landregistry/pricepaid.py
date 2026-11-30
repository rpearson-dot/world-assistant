"""HM Land Registry Price Paid Data as plain dicts. Pure.

The file (gov.uk "Price paid data downloads": the complete file, a file for each year, and a monthly update) is a CSV
with NO heading row. Its columns, in order: transaction id, price, date of transfer, postcode, property type
(D detached, S semi-detached, T terraced, F flat or maisonette, O other), old or new (Y new build), duration (F freehold,
L leasehold), PAON (house number or name), SAON (flat), street, locality, town, district, county, category (A standard,
B additional) and record status (A added, C changed, D deleted).

The query tool on landregistry.data.gov.uk exports the same sales differently: tab-separated, dates as dd/mm/yyyy, the flat
(SAON) column before the house (PAON) one, no record status, and a link to the transaction as the last column. Both are read.

The data records the property, its price and its date: it has no name of a buyer or seller, and nothing here looks one
up. Contains HM Land Registry data © Crown copyright and database right; Open Government Licence v3.0. Royal Mail and
Ordnance Survey limit the address data to personal or non-commercial use, so it stays on the user's own server.
"""

from __future__ import annotations

import csv
import itertools
import re
from collections.abc import Iterable, Iterator
from datetime import date
from typing import Any

from app.modules.enrich.match import compact_pc

TYPES = {"D": "detached", "S": "semi-detached", "T": "terraced", "F": "flat or maisonette", "O": "other"}
TENURE = {"F": "freehold", "L": "leasehold"}
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
ATTRIBUTION = "Contains HM Land Registry data © Crown copyright and database right. Open Government Licence v3.0."


def _clean(v: Any) -> str:
    return " ".join(str(v or "").split())


def _when(v: str) -> str | None:
    """A date from 'yyyy-mm-dd ...' or 'dd/mm/yyyy'."""
    s = v.strip()[:10]
    try:
        if m := re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s):
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        return date.fromisoformat(s).isoformat()
    except ValueError:
        return None


def _address(c: list[str], flat_first: bool) -> str | None:
    """'Flat 2, 12 High Street, Epsom' from the SAON, PAON, street and town (the locality when there is no town)."""
    saon, paon = (_clean(c[7]), _clean(c[8])) if flat_first else (_clean(c[8]), _clean(c[7]))
    street, locality, town = (_clean(c[i]) for i in (9, 10, 11))
    first = " ".join(x for x in (paon, street) if x)
    bits = [x for x in (saon, first, locality if locality and locality != town else "", town) if x]
    return (", ".join(bits).title()[:300]) or None


def parse_row(c: list[str]) -> tuple[str, dict[str, Any]] | None:
    """(action, sale): action is "A" (add or change) or "D" (delete). None for a row that is not a sale."""
    if len(c) < 15:
        return None
    tx = _clean(c[0]).strip("{}").upper()[:40]
    flat_first = len(c) > 15 and _clean(c[15]).lower().startswith("http")  # the query tool's export
    status = _clean(c[15]).upper() if len(c) > 15 and not flat_first else "A"
    action = status if status in ("A", "C", "D") else "A"
    if not tx:
        return None
    if action == "D":
        return "D", {"tx_id": tx}
    try:
        price = int(float(_clean(c[1])))
    except ValueError:
        return None
    sold = _when(c[2])
    if price <= 0 or not sold:
        return None
    postcode = _clean(c[3]).upper()[:10] or None
    return "A", {"tx_id": tx, "price": price, "sold_on": sold, "postcode": postcode, "pc": compact_pc(postcode),
                 "ptype": _clean(c[4]).upper()[:1] or None, "new_build": _clean(c[5]).upper() == "Y",
                 "tenure": _clean(c[6]).upper()[:1] or None, "address": _address(c, flat_first)}  # fmt: skip


def parse_csv(lines: Iterable[str]) -> Iterator[tuple[str, dict[str, Any]]]:
    """Every sale in a file (a stream of lines, so a large file is never held whole). A heading row, if one was added, is skipped."""
    it = iter(lines)
    first = next(it, None)
    if first is None:
        return
    tab = "\t" in first  # the query tool's export is tab-separated
    for i, c in enumerate(csv.reader(itertools.chain([first], it), delimiter="\t" if tab else ",")):
        if i == 0 and c and "transaction" in c[0].lower():
            continue
        got = parse_row(c)
        if got:
            yield got


def day_words(iso: str) -> str:
    y, m, d = (int(x) for x in iso[:10].split("-"))
    return f"{d} {MONTHS[m - 1]} {y}"


def sale_words(s: dict[str, Any]) -> str:
    kind = " ".join(x for x in ("new build" if s.get("new_build") else "", TYPES.get(s.get("ptype") or "", ""), TENURE.get(s.get("tenure") or "", "")) if x)
    return f"£{int(s['price']):,}, {day_words(str(s['sold_on']))}" + (f", {kind}" if kind else "")


def summary_words(sm: dict[str, Any] | None, metres: int, years: int) -> str:
    """The count and median price of the sales around a point."""
    if not sm or not sm.get("n"):
        return f"No sales recorded within {metres} m in the last {years} years."
    n = int(sm["n"])
    return (f"{n} sale{'s' if n != 1 else ''} within {metres} m in the last {years} years, median £{int(sm['median']):,}"
            f" (from £{int(sm['low']):,} to £{int(sm['high']):,}).")


__all__ = ["ATTRIBUTION", "day_words", "parse_csv", "parse_row", "sale_words", "summary_words"]
