"""The Charity Commission's register as plain dicts. Pure.

Field names are from the Commission's published data definition (API v1.2): GetSearchCharityByName,
GetCharityDetails and GetCharityTrusteeNamesV2. Trustees are a public role, so their names are kept; a charity's
contact details are the charity's own and are public, but only its website is kept here.
"""

from __future__ import annotations

from datetime import date
from typing import Any

PAGE = "https://register-of-charities.charitycommission.gov.uk/charity-details/?regid="


def _s(v: Any, n: int = 200) -> str | None:
    s = str(v).strip() if v is not None else ""
    return s[:n] or None


def _d(v: Any) -> str | None:
    try:
        return date.fromisoformat(str(v or "")[:10]).isoformat()
    except ValueError:
        return None


def _money(v: Any) -> int | None:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def parse_search(d: Any) -> list[dict[str, Any]]:
    """Search by name: a list of {reg_charity_number, charity_name, reg_status, ...}."""
    rows = d if isinstance(d, list) else (d or {}).get("results") or []
    out = []
    for r in rows:
        n = r.get("reg_charity_number")
        if n in (None, ""):
            continue
        out.append({"number": str(n), "suffix": int(r.get("group_subsid_suffix") or 0), "name": _s(r.get("charity_name")),
                    "status": _s(r.get("reg_status"), 40), "registered": _d(r.get("date_of_registration")),
                    "removed": _d(r.get("date_of_removal"))})  # fmt: skip
    return out


def parse_details(d: Any) -> dict[str, Any]:
    d = d or {}
    n = d.get("reg_charity_number")
    addr = ", ".join(str(d[k]).strip() for k in (f"address_line_{w}" for w in ("one", "two", "three", "four", "five"))
                     if d.get(k) and str(d[k]).strip())  # fmt: skip
    return {"number": str(n) if n not in (None, "") else None, "name": _s(d.get("charity_name")),
            "status": _s(d.get("reg_status"), 40), "registered": _d(d.get("date_of_registration")),
            "removed": _d(d.get("date_of_removal")), "removal_reason": _s(d.get("removal_reason"), 120),
            "income": _money(d.get("latest_income")), "spending": _money(d.get("latest_expenditure")),
            "year_end": _d(d.get("latest_acc_fin_year_end_date")), "postcode": _s(d.get("address_post_code"), 10),
            "address": addr or None, "web": _s(d.get("web"), 200), "insolvent": bool(d.get("insolvent")),
            "in_administration": bool(d.get("in_administration")), "type": _s(d.get("charity_type"), 60),
            "url": PAGE + str(n) if n not in (None, "") else None}  # fmt: skip


def parse_trustees(d: Any) -> list[dict[str, Any]]:
    """Trustee names (GetCharityTrusteeNamesV2). A trustee is a public role; nothing else about them is read."""
    rows = d if isinstance(d, list) else (d or {}).get("results") or []
    return [{"name": _s(r.get("trustee_name") or r.get("name"))} for r in rows if (r.get("trustee_name") or r.get("name"))]
