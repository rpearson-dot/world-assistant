"""GLEIF records and price quotes reduced to what Tell me about shows. Pure: no network."""

from __future__ import annotations

import re
from typing import Any

# A stock exchange as Wikidata names it -> its market identifier code (ISO 10383). Matched on the exchange's English label,
# so a listing on an exchange not in this list is still shown, only without a price.
EXCHANGES = {
    "london stock exchange": "XLON", "alternative investment market": "XLON", "aim": "XLON",
    "new york stock exchange": "XNYS", "nasdaq": "XNAS", "nasdaq stock market": "XNAS", "nyse american": "XASE",
    "nyse arca": "ARCX", "toronto stock exchange": "XTSE", "tsx venture exchange": "XTSX", "frankfurt stock exchange": "XFRA",
    "xetra": "XETR", "euronext paris": "XPAR", "euronext amsterdam": "XAMS", "euronext brussels": "XBRU", "euronext dublin": "XDUB",
    "euronext lisbon": "XLIS", "euronext milan": "XMIL", "borsa italiana": "XMIL", "six swiss exchange": "XSWX",
    "bolsa de madrid": "XMAD", "nasdaq stockholm": "XSTO", "nasdaq copenhagen": "XCSE", "nasdaq helsinki": "XHEL",
    "oslo stock exchange": "XOSL", "tokyo stock exchange": "XTKS", "hong kong stock exchange": "XHKG",
    "stock exchange of hong kong": "XHKG", "australian securities exchange": "XASX", "johannesburg stock exchange": "XJSE",
    "bombay stock exchange": "XBOM", "national stock exchange of india": "XNSE", "shanghai stock exchange": "XSHG",
    "shenzhen stock exchange": "XSHE", "korea exchange": "XKRX", "singapore exchange": "XSES",
}  # fmt: skip
US = {"XNYS", "XNAS", "XASE", "ARCX", "BATS"}
# Alpha Vantage's symbol endings for the exchanges it covers ("TSCO.LON"); US symbols have none
ALPHA_SUFFIX = {"XLON": ".LON", "XTSE": ".TRT", "XTSX": ".TRV", "XETR": ".DEX", "XFRA": ".FRK", "XBOM": ".BSE", "XSHG": ".SHH",
                "XSHE": ".SHZ", **{m: "" for m in US}}  # fmt: skip
CURRENCY = {"XLON": "GBX", "XTSE": "CAD", "XTSX": "CAD", "XETR": "EUR", "XFRA": "EUR", "XPAR": "EUR", "XAMS": "EUR", "XBRU": "EUR",
            "XDUB": "EUR", "XLIS": "EUR", "XMIL": "EUR", "XMAD": "EUR", "XSWX": "CHF", "XSTO": "SEK", "XCSE": "DKK", "XHEL": "EUR",
            "XOSL": "NOK", "XTKS": "JPY", "XHKG": "HKD", "XASX": "AUD", "XJSE": "ZAC", "XBOM": "INR", "XNSE": "INR", "XSHG": "CNY",
            "XSHE": "CNY", "XKRX": "KRW", "XSES": "SGD", **{m: "USD" for m in US}}  # fmt: skip
SYMBOLS = {"GBP": "£", "USD": "$", "EUR": "€", "JPY": "¥"}


def mic_of(exchange_label: str) -> str | None:
    return EXCHANGES.get(" ".join(re.sub(r"[^a-z0-9 ]", " ", exchange_label.lower()).split()))


def _num(x: Any) -> float | None:
    try:
        return float(str(x).strip().rstrip("%"))
    except (TypeError, ValueError):
        return None


def money(amount: float, currency: str) -> str:
    """'£12.34' (a London price in pence is shown in pounds), '$5.10', '1,234.00 CHF'."""
    if currency in ("GBX", "GBp", "GBXp"):
        amount, currency = amount / 100, "GBP"
    elif currency == "ZAC":
        amount, currency = amount / 100, "ZAR"
    sym = SYMBOLS.get(currency)
    return f"{sym}{amount:,.2f}" if sym else f"{amount:,.2f} {currency}"


def alpha_quote(d: Any, mic: str) -> dict[str, Any]:
    q = (d or {}).get("Global Quote") or {} if isinstance(d, dict) else {}
    price = _num(q.get("05. price"))
    if price is None:
        return {}
    return {"symbol": str(q.get("01. symbol") or ""), "price": price, "change": _num(q.get("09. change")),
            "change_pct": _num(q.get("10. change percent")), "currency": CURRENCY.get(mic, ""), "at": str(q.get("07. latest trading day") or ""),
            "source": "Alpha Vantage"}  # fmt: skip


def twelve_quote(d: Any, mic: str) -> dict[str, Any]:
    if not isinstance(d, dict):
        return {}
    price = _num(d.get("close"))
    if price is None:
        return {}
    cur = str(d.get("currency") or CURRENCY.get(mic, ""))
    return {"symbol": str(d.get("symbol") or ""), "price": price, "change": _num(d.get("change")), "change_pct": _num(d.get("percent_change")),
            "currency": "GBX" if cur in ("GBp", "GBX") else cur, "at": str(d.get("datetime") or "")[:16], "source": "Twelve Data",
            "open": bool(d.get("is_market_open"))}  # fmt: skip


def quote_words(q: dict[str, Any]) -> str:
    """'£12.34, up 0.52% (6.4p) on the day' and so on."""
    s = money(q["price"], q.get("currency") or "")
    pct = q.get("change_pct")
    if pct is not None:
        s += f", {'up' if pct > 0 else 'down' if pct < 0 else 'unchanged'}" + (f" {abs(pct):.2f}%" if pct else "") + " on the day"
    return s


def _address(a: dict[str, Any]) -> str:
    bits = [*(a.get("addressLines") or []), a.get("city"), a.get("postalCode"), a.get("country")]
    return ", ".join(str(b).strip() for b in bits if b and str(b).strip())


def gleif_entity(d: dict[str, Any]) -> dict[str, Any]:
    """{lei, name, status, registration, jurisdiction, number, address, since, renewal} from one GLEIF lei-record."""
    if not isinstance(d, dict) or not d.get("id"):
        return {}
    a = d.get("attributes") or {}
    e, reg = a.get("entity") or {}, a.get("registration") or {}
    return {"lei": str(d["id"]), "name": str((e.get("legalName") or {}).get("name") or d["id"]), "status": str(e.get("status") or ""),
            "registration": str(reg.get("status") or ""), "jurisdiction": str(e.get("jurisdiction") or ""),
            "number": str(e.get("registeredAs") or ""), "address": _address(e.get("legalAddress") or {}),
            "since": str(reg.get("initialRegistrationDate") or "")[:10], "renewal": str(reg.get("nextRenewalDate") or "")[:10]}  # fmt: skip


def ch_number(e: dict[str, Any]) -> str | None:
    """The Companies House number of a GLEIF entity registered in the UK, in the register's own eight characters."""
    if not e.get("jurisdiction", "").startswith("GB"):
        return None
    v = re.sub(r"\s", "", e.get("number") or "").upper()
    if not re.fullmatch(r"[A-Z0-9]{1,8}", v):
        return None
    return v.zfill(8) if v.isdigit() else v if len(v) == 8 else None
