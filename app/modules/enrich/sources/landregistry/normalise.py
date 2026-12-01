"""HM Land Registry's company-ownership data as plain dicts. Pure.

The two datasets (UK companies that own property in England and Wales, formerly CCOD, and overseas companies,
formerly OCOD) are monthly CSV files downloaded from use-land-property-data.service.gov.uk after agreeing the licence.
They cover land owned by companies only, never by private individuals. The licence puts conditions on reusing the
addresses (Ordnance Survey and Royal Mail rights), so this module keeps them for the user's own server and never
publishes or sends them anywhere: see docs/enrich.md.
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Iterator
from datetime import date
from typing import Any

from app.modules.enrich.match import compact_pc


def _s(v: Any, n: int = 300) -> str | None:
    s = str(v).strip() if v is not None else ""
    return s[:n] or None


def _date(v: Any) -> str | None:
    """A date from 'dd-mm-yyyy', 'dd/mm/yyyy' or 'yyyy-mm-dd'."""
    s = str(v or "").strip()[:10]
    if m := re.fullmatch(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})", s):
        d, mo, y = (int(x) for x in m.groups())
    elif m := re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s):
        y, mo, d = (int(x) for x in m.groups())
    else:
        return None
    try:
        return date(y, mo, d).isoformat()
    except ValueError:
        return None


def _price(v: Any) -> int | None:
    s = re.sub(r"[^\d.]", "", str(v or ""))
    try:
        return int(float(s)) if s else None
    except ValueError:
        return None


def _field(row: dict[str, str], *names: str) -> str | None:
    """A column by any of its names, ignoring case and the spacing of the heading (the file's headings have changed)."""
    low = {re.sub(r"[^a-z0-9]", "", k.lower()): v for k, v in row.items() if k}
    for n in names:
        v = low.get(re.sub(r"[^a-z0-9]", "", n.lower()))
        if v not in (None, ""):
            return v
    return None


def parse_row(row: dict[str, str], dataset: str) -> dict[str, Any] | None:
    """One CSV row as a title with its owners (up to four proprietors). None for a row with no title number."""
    title = _s(_field(row, "Title Number"), 20)
    if not title:
        return None
    owners = []
    for i in range(1, 5):
        name = _field(row, f"Proprietor Name ({i})")
        if not name:
            continue
        no = _field(row, f"Company Registration No. ({i})", f"Company Registration No ({i})")
        owners.append({"name": _s(name, 200), "company_no": _s(no, 12), "category": _s(_field(row, f"Proprietorship Category ({i})"), 80)})
    postcode = _s(_field(row, "Postcode"), 10)
    return {"title_no": title, "dataset": dataset, "tenure": _s(_field(row, "Tenure"), 20),
            "address": _s(_field(row, "Property Address")), "postcode": postcode, "pc": compact_pc(postcode),
            "owners": owners, "company_no": next((o["company_no"] for o in owners if o["company_no"]), None),
            "price": _price(_field(row, "Price Paid")), "added_on": _date(_field(row, "Date Proprietor Added"))}  # fmt: skip


def parse_csv(lines: Iterable[str], dataset: str) -> Iterator[dict[str, Any]]:
    """Every title in a file (a stream of lines, so a large file is never held whole)."""
    for row in csv.DictReader(lines):
        t = parse_row(row, dataset)
        if t:
            yield t


def dataset_of(filename: str) -> str:
    """'ccod', 'ocod', 'leases' or 'res_cov' from the file's name (CCOD_FULL_2026_11.csv, LEASES_FULL_2026_11.csv, RES_COV_FULL_...)."""
    low = filename.lower()
    if "res_cov" in low:
        return "res_cov"
    if "lease" in low:
        return "leases"
    return "ocod" if "ocod" in low else "ccod"


def title_words(t: dict[str, Any]) -> str:
    own = "; ".join(o["name"] for o in t.get("owners") or [] if o.get("name")) or "an owner not named"
    when = f", since {t['added_on']}" if t.get("added_on") else ""
    paid = f", price paid £{t['price']:,}" if t.get("price") else ""
    return f"{t.get('address') or t['title_no']}: {t.get('tenure') or 'title'} held by {own}{when}{paid}"


__all__ = ["dataset_of", "date", "parse_csv", "parse_row", "title_words"]
