"""Companies House's answers as plain dicts. Pure: nothing here touches the network or the database.

Only what a public role needs is kept. An officer is a name, a role and the dates they held it; a person with
significant control is a name and the kind of control. Home addresses, dates of birth and nationalities are never
read, so they cannot reach a page, a log, the graph or the assistant.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

PAGE = "https://find-and-update.company-information.service.gov.uk/company/"

# Companies House's own words for the control a person has, in plain English.
NATURES = {
    "ownership-of-shares-25-to-50-percent": "owns 25% to 50% of the shares",
    "ownership-of-shares-50-to-75-percent": "owns 50% to 75% of the shares",
    "ownership-of-shares-75-to-100-percent": "owns 75% or more of the shares",
    "voting-rights-25-to-50-percent": "holds 25% to 50% of the votes",
    "voting-rights-50-to-75-percent": "holds 50% to 75% of the votes",
    "voting-rights-75-to-100-percent": "holds 75% or more of the votes",
    "right-to-appoint-and-remove-directors": "can appoint and remove directors",
    "significant-influence-or-control": "has significant influence or control",
    "ownership-of-shares-25-to-50-percent-as-trust": "owns 25% to 50% of the shares, through a trust",
    "ownership-of-shares-50-to-75-percent-as-trust": "owns 50% to 75% of the shares, through a trust",
    "ownership-of-shares-75-to-100-percent-as-trust": "owns 75% or more of the shares, through a trust",
}

STATUS_WORDS = {
    "active": "active", "dissolved": "dissolved", "liquidation": "in liquidation", "receivership": "in receivership",
    "administration": "in administration", "voluntary-arrangement": "in a voluntary arrangement",
    "converted-closed": "converted or closed", "insolvency-proceedings": "in insolvency proceedings",
    "open": "open", "closed": "closed", "registered": "registered", "removed": "removed",
}  # fmt: skip
TROUBLED = {"liquidation", "receivership", "administration", "voluntary-arrangement", "insolvency-proceedings"}


def _s(v: Any, n: int = 200) -> str | None:
    s = str(v).strip() if v is not None else ""
    return s[:n] or None


def _d(v: Any) -> str | None:
    """An ISO date, or None."""
    s = str(v or "")[:10]
    try:
        return date.fromisoformat(s).isoformat()
    except ValueError:
        return None


def pretty(code: str | None) -> str:
    return (code or "").replace("-", " ").replace("_", " ")


def number(v: Any) -> str | None:
    """A company number as Companies House writes it: letters then digits, eight characters ('SC123456', '01234567')."""
    s = re.sub(r"\s+", "", str(v or "")).upper()
    if re.fullmatch(r"\d{1,8}", s):
        s = s.zfill(8)
    return s if re.fullmatch(r"[A-Z0-9]{8}", s) else None


def address_line(a: Any) -> str | None:
    """A registered office as one line. (A company's registered office is public, and often a solicitor's.)"""
    if not isinstance(a, dict):
        return _s(a)
    parts = [a.get(k) for k in ("premises", "address_line_1", "address_line_2", "locality", "region", "postal_code")]
    return ", ".join(str(p).strip() for p in parts if p and str(p).strip()) or None


def parse_search(d: Any) -> list[dict[str, Any]]:
    """/search/companies: candidates with their number, name, status and registered postcode."""
    out = []
    for it in (d or {}).get("items") or []:
        n = number(it.get("company_number"))
        if not n:
            continue
        a = it.get("address") or {}
        out.append({"number": n, "name": _s(it.get("title")), "status": _s(it.get("company_status")),
                    "type": _s(it.get("company_type")), "created": _d(it.get("date_of_creation")),
                    "postcode": _s(a.get("postal_code") if isinstance(a, dict) else None, 10),
                    "address": _s(it.get("address_snippet"))})  # fmt: skip
    return out


def parse_profile(d: Any) -> dict[str, Any]:
    """/company/{number}: the entry's name, status, dates, office and the signs of trouble."""
    d = d or {}
    status = _s(d.get("company_status"))
    office = d.get("registered_office_address") or {}
    prev = [{"name": _s(p.get("name")), "until": _d(p.get("ceased_on"))} for p in d.get("previous_company_names") or []
            if isinstance(p, dict) and p.get("name")]  # fmt: skip
    return {"number": number(d.get("company_number")), "name": _s(d.get("company_name")), "status": status,
            "status_words": STATUS_WORDS.get(status or "", pretty(status)), "type": _s(d.get("type")),
            "created": _d(d.get("date_of_creation")), "ceased": _d(d.get("date_of_cessation")),
            "postcode": _s(office.get("postal_code"), 10) if isinstance(office, dict) else None,
            "address": address_line(office), "sic": [str(x) for x in d.get("sic_codes") or []][:5],
            "troubled": bool(status in TROUBLED or d.get("has_insolvency_history")),
            "has_charges": bool(d.get("has_charges")), "previous_names": prev,
            "last_accounts": _d(((d.get("accounts") or {}).get("last_accounts") or {}).get("made_up_to")),
            "url": PAGE + str(d.get("company_number") or "")}  # fmt: skip


def parse_officers(d: Any) -> list[dict[str, Any]]:
    """/company/{number}/officers: who holds or held an office, with dates and the correspondence (service) address the
    register shows. Never a birth date; the register does not publish home addresses."""
    out = []
    for it in (d or {}).get("items") or []:
        if not it.get("name"):
            continue
        out.append({"name": _s(it.get("name")), "role": pretty(_s(it.get("officer_role"))),
                    "appointed": _d(it.get("appointed_on")), "resigned": _d(it.get("resigned_on")),
                    "corporate": "corporate" in str(it.get("officer_role") or ""),
                    "address": address_line(it.get("address") or {}) or None,
                    "officer_id": officer_id((it.get("links") or {}).get("officer") or {})})  # fmt: skip
    return out


def officer_id(links: dict[str, Any]) -> str | None:
    """The register's own id for a person or company holding offices, from its appointments link
    ("/officers/{id}/appointments"): the same id across every company they serve."""
    m = re.fullmatch(r"/officers/([A-Za-z0-9_-]{10,60})/appointments", str(links.get("appointments") or ""))
    return m[1] if m else None


def parse_appointments(d: Any) -> dict[str, Any]:
    """/officers/{id}/appointments: every company an officer serves or served, with the role and dates. Never a birth
    date."""
    d = d or {}
    items = []
    for it in d.get("items") or []:
        to = it.get("appointed_to") or {}
        num = _s(to.get("company_number"), 8)
        if not num:
            continue
        items.append({"company": _s(to.get("company_name")) or num, "number": num, "status": _s(to.get("company_status"), 30),
                      "role": pretty(_s(it.get("officer_role"))), "appointed": _d(it.get("appointed_on")),
                      "resigned": _d(it.get("resigned_on"))})  # fmt: skip
    return {"name": _s(d.get("name")), "total": int(d.get("total_results") or len(items)), "items": items,
            "active": int(d.get("active_count") or 0), "resigned": int(d.get("resigned_count") or 0)}  # fmt: skip


def parse_pscs(d: Any) -> list[dict[str, Any]]:
    """/company/{number}/persons-with-significant-control: who controls it, how, and when that began or ended."""
    out = []
    for it in (d or {}).get("items") or []:
        if not it.get("name"):
            continue
        kind = str(it.get("kind") or "")
        out.append({"name": _s(it.get("name")), "person": kind.startswith("individual"),
                    "kind": re.sub(r"-person-with.*$", "", kind) or None,
                    "control": [NATURES.get(n, pretty(n)) for n in it.get("natures_of_control") or []],
                    "notified": _d(it.get("notified_on")), "ceased_on": _d(it.get("ceased_on")),
                    "ceased": bool(it.get("ceased") or it.get("ceased_on")),
                    "address": address_line(it.get("address") or {}) or None})  # fmt: skip
    return out


def parse_filings(d: Any) -> list[dict[str, Any]]:
    """/company/{number}/filing-history: the date, category and description of each filing."""
    out = []
    for it in (d or {}).get("items") or []:
        desc = _s(it.get("description"), 160)
        out.append({"date": _d(it.get("date")), "category": _s(it.get("category"), 40), "type": _s(it.get("type"), 20),
                    "description": pretty(desc) if desc and re.fullmatch(r"[a-z0-9-]+", desc) else desc,
                    "id": _s(it.get("transaction_id"), 60)})  # fmt: skip
    return out


def parse_charges(d: Any) -> list[dict[str, Any]]:
    """/company/{number}/charges: loans secured on the company's property, and whether they are paid off."""
    out = []
    for it in (d or {}).get("items") or []:
        holders = [p.get("name") for p in it.get("persons_entitled") or [] if isinstance(p, dict) and p.get("name")]
        out.append({"status": _s(it.get("status"), 40), "created": _d(it.get("created_on")),
                    "satisfied": _d(it.get("satisfied_on")), "holders": holders[:3],
                    "what": _s(((it.get("classification") or {}).get("description")), 160)})  # fmt: skip
    return out
