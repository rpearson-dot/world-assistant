"""An energy bill in the inbox (emailed, pasted or scanned) compared in Tariff Compare: its own house's use and tariffs,
which need not be this house's.

When you press Compare tariffs on the bill: its PDF goes to Tariff Compare's bill reader (POST /api/v1/bill) with the
text the inbox read from it (a scan's PDF holds pictures, not words), which gives the region, the yearly use and the
tariffs on the bill. The comparison is run there (POST /api/v1/compare) with the bill's tariffs as what that house is
on now, given in full and never saved: the bill may be another house's, and nothing here or there takes it for this
one. The answer is kept here, the newest few, without the bill's postcode or meter numbers, for the page and the
assistant.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import text

KEY = "tariffs.bills"
KEEP = 20
ENERGY_BILL = re.compile(r"comparing tariffs|about your tariff|tariff comparison rate", re.IGNORECASE)


class BillError(Exception):
    pass


async def _tc(client: httpx.AsyncClient, method: str, path: str, **kw: Any) -> Any:
    from app.config import get_settings

    s = get_settings()
    if not (s.tariffcompare_url and s.tariffcompare_token):
        raise BillError("give Tariff Compare's address and token on the Tariff comparison module first")
    try:
        r = await client.request(method, f"{s.tariffcompare_url}/api/v1{path}", headers={"Authorization": f"Bearer {s.tariffcompare_token}"},
                                 timeout=120, **kw)  # fmt: skip
    except httpx.HTTPError as exc:
        raise BillError(f"Tariff Compare could not be reached: {type(exc).__name__}") from exc
    if r.status_code >= 400:
        try:
            why = r.json().get("detail")
        except ValueError:
            why = None
        raise BillError(f"Tariff Compare: {why if isinstance(why, str) else 'HTTP ' + str(r.status_code)}")
    return r.json()


def _summary(bill: dict[str, Any], res: dict[str, Any], subject: str) -> dict[str, Any]:
    name = lambda s: f"{s['supplier']} {s['name']}" if s else None
    best = [{"electricity": name(b.get("electricity")), "gas": name(b.get("gas")), "pounds": b["annual_pounds"], "saving": b.get("saving_pounds"),
             "same_supplier": b.get("same_supplier")} for b in (res.get("bundles") or [])[:5]]  # fmt: skip
    fuels = {f: {k: v for k, v in x.items() if k in ("tariff", "kwh", "unit_p", "day_p", "night_p", "standing_p", "includes_vat", "payment")}
             for f, x in (bill.get("fuels") or {}).items()}  # fmt: skip
    return {"supplier": bill.get("supplier"), "region": bill.get("region"), "fuels": fuels, "subject": subject, "now_pounds": res.get("current_pounds"),
            "best": best, "assumptions": res.get("assumptions") or [], "warnings": bill.get("warnings") or []}  # fmt: skip


async def compare(engine: Any, mid: int, client: httpx.AsyncClient | None = None) -> dict[str, Any]:
    """Compare tariffs for the bill in message `mid`, in Tariff Compare."""
    from app.modules.inbox import pipeline as P

    async with engine.connect() as conn:
        m = (await conn.execute(text("SELECT raw, parts, body_text, coalesce(orig_subject, subject) AS subject FROM inbox_message "
                                     "WHERE id = :i AND status NOT IN ('quarantined', 'removed')"), {"i": mid})).mappings().first()  # fmt: skip
    if m is None:
        raise LookupError("no such email or document")
    parts = m["parts"] or []
    words = "\n\n".join([m["body_text"] or ""] + [t for p in parts for t in (p.get("texts") or []) if t])
    pdf = None
    if m["raw"]:
        for n, p in enumerate(parts):
            if p.get("kind") == "pdf" and not p.get("url"):
                got = P.attachment(bytes(m["raw"]), n)
                if got and got[2][:5] == b"%PDF-":
                    pdf = got
                    break
    if pdf is None and not ENERGY_BILL.search(words):
        raise BillError("this does not look like an energy bill (no PDF, and no tariff details in its words)")
    own = client is None
    client = client or httpx.AsyncClient(headers={"User-Agent": "world-assistant (self-hosted)"})
    try:
        files = {"file": (pdf[0] or "bill.pdf", pdf[2], "application/pdf")} if pdf else None
        got = await _tc(client, "POST", "/bill", files=files, data={"text": words[:20_000]})
        bill, tariffs = got["bill"], got.get("tariffs") or []
        current = {t["fuel"]: t for t in tariffs}  # compared against, never saved
        fuels = bill.get("fuels") or {}
        annual = {f: {"kwh": x["kwh"]} for f, x in fuels.items() if x.get("kwh")}
        if not annual:
            raise BillError("the bill gave no yearly use (its comparison QR code was not read)")
        if not bill.get("region"):
            raise BillError("the bill's region could not be told (its comparison QR code was not read)")
        pay = next((x.get("payment") for x in fuels.values() if x.get("payment")), None) or "direct_debit"
        e7 = (fuels.get("electricity") or {}).get("meter") == "economy7"
        if e7:
            annual["electricity"]["off_peak_share"] = 0.42
        res = await _tc(client, "POST", "/compare", json={"region": bill["region"], "payment": pay, "economy7": e7, "smart_meter": False,
                                                           "annual": annual, "current_tariffs": current})  # fmt: skip
    finally:
        if own:
            await client.aclose()
    out = {"message_id": mid, "at": datetime.now(UTC).isoformat(), **_summary(bill, res, str(m["subject"] or ""))}
    async with engine.begin() as conn:
        old = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": KEY})).scalar() or []
        kept = [out] + [o for o in old if isinstance(o, dict) and o.get("message_id") != mid][: KEEP - 1]
        await conn.execute(text("INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
                                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
                           {"k": KEY, "v": json.dumps(kept)})  # fmt: skip
    return out


async def latest(engine: Any) -> list[dict[str, Any]]:
    async with engine.connect() as conn:
        v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": KEY})).scalar()
    return [o for o in v or [] if isinstance(o, dict)]


def said(o: dict[str, Any]) -> str:
    """One bill's comparison in a sentence or two."""
    head = f"{o.get('supplier') or 'The'} bill ({o.get('subject') or 'an energy bill'})"
    if not o.get("best"):
        return head + ": nothing could be priced."
    b = o["best"][0]
    pair = " with ".join(x for x in (b["electricity"], b["gas"]) if x)
    text_ = f"{head}: cheapest is {pair}, about £{b['pounds']:,.0f} a year"
    if o.get("now_pounds") is not None:
        text_ += f", against about £{o['now_pounds']:,.0f} now" + (f" (saves £{b['saving']:,.0f})" if b.get("saving") and b["saving"] > 0 else "")
    return text_ + "."
