"""Tariffs kept in Tariff Compare (https://github.com/rpearson-dot/tariffCompare), read when a comparison is run.

One request, made only when "Work it out again" runs (never on a timer): GET {url}/api/v1/tariffs?fuel=electricity&region=X
with the access token. Octopus's own tariffs are skipped (they are read live from Octopus); the rest are changed into the
same shape as a tariff typed from a quote, so they are priced on your real readings like any other. The data format is
docs/tariff-api.md in Tariff Compare's repository (schema version 1).

What is not counted, and said so in the answer: Economy 7 tariffs (the house has a smart meter, not a two-register one),
weekday/weekend rates (the comparison prices one typical day), and tariffs not sold by direct debit.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import httpx

from app.modules.tariffs import price

SCHEMA = 1
VAT = 1.05  # a price published without VAT is put on the footing of the rest (domestic energy is at 5%)


def convert(rec: dict[str, Any], today: date) -> tuple[dict[str, Any] | None, str | None]:
    """One Tariff Compare record as a tariff for the comparison, or (None, why it is left out)."""
    name = f"{rec.get('supplier', '')} {rec.get('name', '')}".strip()
    if rec.get("fuel") != "electricity":
        return None, None
    if (rec.get("source") or {}).get("kind") == "octopus_api":
        return None, None  # read live from Octopus
    if rec.get("payment") != "direct_debit":
        return None, f"{name}: not sold by direct debit"
    if rec.get("meter") == "economy7":
        return None, f"{name}: needs an Economy 7 meter"
    if rec.get("valid_to") and str(rec["valid_to"]) < today.isoformat():
        return None, f"{name}: no longer on sale"
    rates = rec.get("rates") or []
    plain = [r for r in rates if not r.get("bands")]
    if len(plain) != 1:
        return None, f"{name}: rates not understood"
    rows: list[dict[str, Any]] = []
    k = 1.0 if rec.get("includes_vat") else VAT
    for r in rates:
        for b in r.get("bands") or []:
            if b.get("days", "all") != "all":
                return None, f"{name}: has weekday and weekend rates, which this comparison cannot price"
            rows.append({"from": b["start"], "to": b["end"], "pence": float(r["pence_per_kwh"]) * k})
    rows.append({"from": "00:00", "to": "24:00", "pence": float(plain[0]["pence_per_kwh"]) * k})
    read_at = str((rec.get("source") or {}).get("read_at") or "")[:10]
    notes = [x for x in (rec.get("eligibility"), rec.get("notes")) if x]
    notes.append("from Tariff Compare" + (f", gathered {read_at}" if read_at else ""))
    tid = f"tc:{rec.get('id')}"
    return {
        "code": tid,
        "name": rec.get("name") or tid,
        "supplier": rec.get("supplier") or "",
        "direction": "import",
        "standing_p": float(rec.get("standing_charge_p_day") or 0) * k,
        "exit_fee_p": round(float(rec.get("exit_fee_gbp") or 0) * 100),
        "pattern": price.bands(rows),
        "averaged": False,
        "pairs_with": None,
        "conditions": notes,
        "source": "tariffcompare",
        "term_months": rec.get("term_months"),
        "variable": rec.get("kind") in ("variable", "tracker"),
    }, None


async def fetch(
    client: httpx.AsyncClient, url: str, token: str, region: str, today: date
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """The tariffs Tariff Compare keeps for this region, ready to price, and a line for each left out or failed."""
    try:
        r = await client.get(
            f"{url}/api/v1/tariffs",
            params={"fuel": "electricity", "region": region},
            headers={"Authorization": f"Bearer {token}"},
            timeout=20,
        )
        r.raise_for_status()
        body = r.json()
    except (httpx.HTTPError, ValueError) as exc:
        return [], [{"name": "Tariff Compare", "why": f"could not be read ({type(exc).__name__})"}]
    if int(body.get("schema_version", 0)) > SCHEMA:
        return [], [{"name": "Tariff Compare", "why": "is a newer format than this version reads: update World Assistant"}]
    out, skipped = [], []
    for rec in body.get("tariffs") or []:
        try:
            t, why = convert(rec, today)
        except (KeyError, TypeError, ValueError):
            t, why = None, f"{rec.get('supplier', '')} {rec.get('name', '')}: could not be read"
        if t:
            out.append(t)
        elif why:
            skipped.append({"name": why.split(":")[0], "why": why.split(": ", 1)[-1]})
    return out, skipped
