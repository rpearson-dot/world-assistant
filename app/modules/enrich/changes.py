"""Reading a company's register entry for what has changed: pure functions from the parsed entry to dated changes.

The register shows what a company has filed, and a filing can come weeks after the event. So a change here is "recorded
on this date", and a possible change of ownership is a signal with its evidence, never a conclusion: a share sale
usually shows as someone new in control and someone ceasing, close together; an asset sale shows as nothing at all on
the seller's entry. Nothing here knows about the network or the database.
"""

from __future__ import annotations

import hashlib
from datetime import date, timedelta
from typing import Any

SOURCE = "companieshouse"
WINDOW_DAYS = 365  # how far back a refresh looks
SIGNAL_DAYS = 120  # a new controller and one ceasing this close together read as a change of ownership
STAFF_DAYS = 60

# A filing category and what it means here.
FILING_KINDS = {
    "gazette": ("gazette", "Gazette notice"),
    "insolvency": ("insolvency", "Insolvency filing"),
    "liquidation": ("insolvency", "Liquidation filing"),
    "change-of-name": ("name_changed", "Company name changed"),
    "address": ("address_changed", "Registered office changed"),
}


def _day(v: Any) -> date | None:
    try:
        return date.fromisoformat(str(v or "")[:10])
    except ValueError:
        return None


def _id(org: str, kind: str, on: str | None, key: str) -> str:
    return hashlib.sha1(f"{org}|{kind}|{on}|{key}".encode(), usedforsecurity=False).hexdigest()[:24]


def _change(org: str, kind: str, on: str | None, summary: str, key: str, url: str | None, **detail: Any) -> dict[str, Any]:
    return {"id": _id(org, kind, on, key), "org_id": org, "kind": kind, "happened_on": on, "summary": summary,
            "source": SOURCE, "url": url, "detail": detail}  # fmt: skip


def _recent(on: str | None, today: date, days: int = WINDOW_DAYS) -> bool:
    d = _day(on)
    return bool(d and today - timedelta(days=days) <= d <= today + timedelta(days=1))


def derive(org_id: str, profile: dict[str, Any], officers: list[dict[str, Any]], pscs: list[dict[str, Any]],
           filings: list[dict[str, Any]], charges: list[dict[str, Any]], *, today: date,
           previous_status: str | None = None) -> list[dict[str, Any]]:  # fmt: skip
    """Every dated change in the last year, then the ownership signal drawn from them."""
    url = profile.get("url")
    out: list[dict[str, Any]] = []
    for p in pscs:
        how = ", ".join(p.get("control") or []) or "significant control"
        if _recent(p.get("notified"), today):
            out.append(_change(org_id, "control_began", p["notified"], f"{p['name']} recorded as in control ({how})",
                               p["name"], url, who=p["name"], person=bool(p.get("person")), control=p.get("control")))  # fmt: skip
        if _recent(p.get("ceased_on"), today):
            out.append(_change(org_id, "control_ceased", p["ceased_on"], f"{p['name']} ceased to be in control",
                               p["name"], url, who=p["name"], person=bool(p.get("person"))))  # fmt: skip
    for o in officers:
        if _recent(o.get("appointed"), today):
            out.append(_change(org_id, "officer_appointed", o["appointed"], f"{o['name']} appointed ({o.get('role') or 'officer'})",
                               o["name"], url, who=o["name"], role=o.get("role")))  # fmt: skip
        if _recent(o.get("resigned"), today):
            out.append(_change(org_id, "officer_resigned", o["resigned"], f"{o['name']} resigned ({o.get('role') or 'officer'})",
                               o["name"], url, who=o["name"], role=o.get("role")))  # fmt: skip
    for f in filings:
        kind = FILING_KINDS.get(str(f.get("category") or ""))
        if kind and _recent(f.get("date"), today):
            out.append(_change(org_id, kind[0], f["date"], f"{kind[1]}: {f.get('description') or f.get('type') or 'filed'}",
                               str(f.get("id") or f.get("description")), url, category=f.get("category")))  # fmt: skip
    for c in charges:
        who = ", ".join(c.get("holders") or []) or "a lender"
        if _recent(c.get("created"), today):
            out.append(_change(org_id, "charge_created", c["created"], f"Loan secured on the company's property, held by {who}",
                               who + str(c["created"]), url, holders=c.get("holders")))  # fmt: skip
        if _recent(c.get("satisfied"), today):
            out.append(_change(org_id, "charge_satisfied", c["satisfied"], f"Loan held by {who} recorded as paid off",
                               who + str(c["satisfied"]), url, holders=c.get("holders")))  # fmt: skip
    for n in profile.get("previous_names") or []:
        if _recent(n.get("until"), today):
            out.append(_change(org_id, "name_changed", n["until"], f"Renamed: it was {n['name']}", n["name"], url, was=n["name"]))
    if previous_status and profile.get("status") and profile["status"] != previous_status:
        out.append(_change(org_id, "status", today.isoformat(),
                           f"Status changed from {previous_status} to {profile['status']}", profile["status"], url))  # fmt: skip
    sig = ownership_signal(org_id, out, profile, today)
    if sig:
        out.append(sig)
    out.sort(key=lambda c: c["happened_on"] or "", reverse=True)
    return out


def ownership_signal(org_id: str, changes: list[dict[str, Any]], profile: dict[str, Any], today: date) -> dict[str, Any] | None:
    """A possible change of ownership: someone new in control and someone ceasing, within SIGNAL_DAYS of each other, or
    several new officers and a resignation close together. Not raised for a company that has only just been formed."""
    created = _day(profile.get("created"))
    began = [c for c in changes if c["kind"] == "control_began"]
    ceased = [c for c in changes if c["kind"] == "control_ceased"]
    url = profile.get("url")
    for b in sorted(began, key=lambda c: c["happened_on"] or "", reverse=True):
        bd = _day(b["happened_on"])
        if not bd or (created and (bd - created).days < SIGNAL_DAYS):
            continue
        # someone else ceasing: the same party starting and stopping is not a handover
        near = [c for c in ceased if (d := _day(c["happened_on"])) and abs((d - bd).days) <= SIGNAL_DAYS
                and c["detail"]["who"] != b["detail"]["who"]]  # fmt: skip
        if near:
            gone = near[0]
            return _change(org_id, "ownership_signal", b["happened_on"],
                           f"Possible change of ownership: {b['detail']['who']} recorded as in control on {b['happened_on']}, "
                           f"{gone['detail']['who']} ceased on {gone['happened_on']}", "control", url,
                           began=b["detail"]["who"], ceased=gone["detail"]["who"], evidence=[b["id"], gone["id"]],
                           basis="control")  # fmt: skip
    appointed = [c for c in changes if c["kind"] == "officer_appointed"]
    resigned = [c for c in changes if c["kind"] == "officer_resigned"]
    if appointed and resigned:
        a = max(appointed, key=lambda c: c["happened_on"] or "")
        ad = _day(a["happened_on"])
        close = [c for c in resigned if ad and (d := _day(c["happened_on"])) and abs((d - ad).days) <= STAFF_DAYS]
        if ad and close and not (created and (ad - created).days < SIGNAL_DAYS):
            return _change(org_id, "ownership_signal", a["happened_on"],
                           f"Management changed: {a['detail']['who']} appointed {a['happened_on']}, "
                           f"{close[0]['detail']['who']} resigned {close[0]['happened_on']} (could be a sale, could be routine)",
                           "management", url, evidence=[a["id"], close[0]["id"]], basis="management")  # fmt: skip
    return None


def headline(changes: list[dict[str, Any]]) -> str | None:
    """The single most telling line for a card: the ownership signal if there is one, else the newest change."""
    for c in changes:
        if c["kind"] == "ownership_signal":
            return str(c["summary"])
    return str(changes[0]["summary"]) + f" ({changes[0]['happened_on']})" if changes else None
