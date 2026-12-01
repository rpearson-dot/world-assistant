"""HM Land Registry's Registered Leases and Restrictive Covenants as plain dicts. Pure.

Both are monthly CSV files from use-land-property-data.service.gov.uk (you agree each licence there). Each row ties a registered
title to one address; neither holds names (personal data is left out), and the covenants file says that a covenant exists, never
what it restricts. The rows carry no coordinates, so the postcode in the address places them (see docs/enrich.md).
"""

from __future__ import annotations

import csv
import re
from collections.abc import Iterable, Iterator
from typing import Any

from app.modules.enrich.match import compact_pc
from app.modules.enrich.sources.landregistry.normalise import _date, _field, _price, _s

_PC = re.compile(r"\b([A-Z]{1,2}[0-9][A-Z0-9]?)\s*([0-9][A-Z]{2})\b", re.IGNORECASE)


def postcode_in(*texts: str | None) -> str | None:
    """The first postcode written in any of the texts, without its space; None when there is none."""
    for t in texts:
        if t and (m := _PC.search(t.upper())):
            return compact_pc(m.group(1) + m.group(2))
    return None


def _yes(v: Any) -> bool | None:
    s = str(v or "").strip().lower()
    if s in ("y", "yes", "true", "1"):
        return True
    if s in ("n", "no", "false", "0"):
        return False
    return None


def _order(v: Any) -> int | None:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def parse_lease(row: dict[str, str]) -> dict[str, Any] | None:
    """One row of the Registered Leases file. None for the footer (a row count) or a row with no title."""
    title = _s(_field(row, "Unique Identifier"), 20)
    register = _s(_field(row, "Register Property Description"), 300)
    assoc = _s(_field(row, "Associated Property Description"), 300)
    if not title or not (register or assoc):
        return None
    return {"title_no": title, "reg_order": _order(_field(row, "Reg Order")), "address": assoc or register,
            "pc": postcode_in(assoc, register), "uprn": _s(_field(row, "UPRN"), 14), "tenure": _s(_field(row, "Tenure"), 20),
            "dated": _date(_field(row, "Date of Lease")), "term": _s(_field(row, "Term"), 120),
            "alienation": _yes(_field(row, "Alienation Clause Indicator")), "price": _price(_field(row, "Price Paid"))}  # fmt: skip


def parse_covenant(row: dict[str, str]) -> dict[str, Any] | None:
    """One row of the Restrictive Covenants file (a title and one of its addresses)."""
    title = _s(_field(row, "Unique Identifier"), 20)
    register = _s(_field(row, "Register Property Description"), 300)
    assoc = _s(_field(row, "Associated Property Description"), 300)
    if not title or not (register or assoc):
        return None
    return {"title_no": title, "address": assoc or register, "pc": postcode_in(assoc, register), "tenure": _s(_field(row, "Tenure"), 20)}


def parse_csv(lines: Iterable[str], dataset: str) -> Iterator[dict[str, Any]]:
    """Every record in a file (a stream of lines, so a large file is never held whole). dataset: leases or res_cov."""
    parse = parse_lease if dataset == "leases" else parse_covenant
    for row in csv.DictReader(lines):
        got = parse(row)
        if got:
            yield got


def lease_words(rec: dict[str, Any]) -> str:
    bits = []
    if rec.get("dated"):
        bits.append(f"lease dated {rec['dated']}")
    else:
        bits.append("registered lease")
    if rec.get("term"):
        bits.append(f"term: {rec['term']}")
    if rec.get("alienation"):
        bits.append("the register limits selling or subletting it")
    if rec.get("price"):
        bits.append(f"price paid £{rec['price']:,}")
    return ", ".join(bits)


def lease_summary(n: int, metres: int) -> str:
    return f"{n} registered lease{'s' if n != 1 else ''} within {metres} m (placed by postcode, so a neighbouring property can appear)."


def covenant_summary(n: int, metres: int) -> str:
    return (f"{n} registered title{'s' if n != 1 else ''} within {metres} m ha{'ve' if n != 1 else 's'} a restrictive covenant recorded against "
            "it. The data says one exists, not what it restricts.")  # fmt: skip


__all__ = ["covenant_summary", "lease_summary", "lease_words", "parse_covenant", "parse_csv", "parse_lease", "postcode_in"]
