"""Which property a document is for, from its words: the property's postcode, or its electricity or gas meter number.
Never by anyone's name. And a property's details read off one of its bills (supply address, postcode, meter numbers).
"""

from __future__ import annotations

import re
from typing import Any

POSTCODE = re.compile(r"\b([A-Z]{1,2}\d[A-Z\d]?)\s*(\d[A-Z]{2})\b")
# The MPAN core's first two digits (the distributor) to the region letter
DISTRIBUTOR = {"10": "A", "11": "B", "12": "C", "13": "D", "14": "E", "15": "F", "16": "G", "17": "P", "18": "N", "19": "J",
               "20": "H", "21": "K", "22": "L", "23": "M"}  # fmt: skip


def postcode(s: str) -> str:
    """'b11aa' or 'B1 1AA' -> 'B1 1AA' ('' if it is not one)."""
    m = POSTCODE.search((s or "").upper())
    return f"{m.group(1)} {m.group(2)}" if m else ""


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", (s or "").upper())


def region_of(mpan: str) -> str:
    d = re.sub(r"\D", "", mpan or "")
    return DISTRIBUTOR.get(d[-13:][:2], "") if len(d) >= 13 else ""


def which(words: str, properties: list[dict[str, Any]]) -> tuple[int, str] | None:
    """(property id, how) for a document's words: a meter number first (the surest), then a postcode. None when no
    property's, or more than one property's postcode, is found."""
    digits = re.sub(r"[ \t]", "", words or "")
    for p in properties:
        for k in ("mpan", "mprn"):
            n = re.sub(r"\D", "", p.get(k) or "")
            if len(n) >= 6 and re.search(rf"(?<!\d){n}(?!\d)", digits):
                return int(p["id"]), "meter"
    up = (words or "").upper()

    def named(pc: str) -> bool:
        m = POSTCODE.fullmatch(_squash(pc)) or POSTCODE.fullmatch(pc.upper().strip())
        return bool(m) and re.search(rf"(?<![A-Z0-9]){m.group(1)}\s?{m.group(2)}(?![A-Z0-9])", up) is not None

    hits = [p for p in properties if p.get("postcode") and named(p["postcode"])]
    return (int(hits[0]["id"]), "postcode") if len(hits) == 1 else None


def from_bill(words: str) -> dict[str, str]:
    """A property's details as a bill gives them: the supply address and its postcode, the electricity meter's MPAN core
    and the gas meter's number, and the region from the MPAN."""
    t = re.sub(r"[ \t]+", " ", words or "")
    out: dict[str, str] = {}
    m = re.search(r"Supply address\s*:?\s*(.{5,200}?" + POSTCODE.pattern + ")", t, re.IGNORECASE | re.DOTALL)
    if m:
        out["address"] = re.sub(r"\s*\n\s*", " ", m.group(1)).strip()
        out["postcode"] = postcode(out["address"])
    mpan = re.search(r"(?:meter point|MPAN|supply number)[^\d\n]{0,40}(\d{2}\s?\d{4}\s?\d{4}\s?\d{3})(?!\d)", t, re.IGNORECASE)
    if mpan:
        out["mpan"] = re.sub(r"\D", "", mpan.group(1))
    mprn = re.search(r"(?:Meter point reference|MPRN|gas[^\n]{0,30}meter point)[^\d\n]{0,30}(\d{6,10})(?!\d)", t, re.IGNORECASE)
    if mprn and mprn.group(1) != out.get("mpan", "")[:10]:
        out["mprn"] = mprn.group(1)
    if out.get("mpan"):
        out["region"] = region_of(out["mpan"])
    if not out.get("postcode"):
        out["postcode"] = postcode(t) if "supply" in t.lower() else ""
    return {k: v for k, v in out.items() if v}
