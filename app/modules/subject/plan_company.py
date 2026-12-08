"""A company's listing and group: whether and where its shares trade (Wikidata, by the company's own item), its Legal Entity
Identifier with the parent it reports and its subsidiaries (GLEIF), and a delayed share price (with a price key).

Everything is found by identity, never by name: the Wikidata item is the subject itself or the one recorded with its
Companies House number or LEI, and GLEIF is asked by LEI or by company number. Every source fails soft, as in plan.py."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from typing import Any

from app.confidence import rate
from app.modules.subject import graph as G
from app.modules.subject.sources.markets import normalise as MN
from app.modules.subject.sources.wikidata import normalise as WN

log = logging.getLogger(__name__)
WD_STATED = rate([(3, "a statement on Wikidata")])
WD_BY_ID = rate([(3, "a statement on Wikidata"), (1, "its item found by its company number or LEI, not by name")])
GLEIF_REG = rate([(4, "the Legal Entity Identifier register (GLEIF)")])
GLEIF_REL = rate([(4, "the Legal Entity Identifier register (GLEIF)"), (-1, "as the company itself reports it")])
PRICE = rate([(3, "a market data service"), (-1, "delayed, and only as good as the service")])
MAX_QUOTES = 2  # a free key's allowance is small: the first two current listings


@dataclass
class Markets:
    gleif: Any = None
    prices: Any = None


@asynccontextmanager
async def open_markets(redis: Any, settings: Any = None) -> AsyncIterator[Markets]:
    from app.config import get_settings
    from app.modules.subject.sources.markets.client import Gleif, Prices
    from app.ratelimit import SlidingWindowLimiter

    s = settings or get_settings()

    def lim(name: str, n: int, window: float) -> Any:
        return SlidingWindowLimiter(redis, name, n, window) if redis is not None else None

    async with AsyncExitStack() as stack:
        m = Markets(gleif=await stack.enter_async_context(Gleif(redis=redis, limiter=lim("gleif", 30, 60.0))))
        alpha, twelve = getattr(s, "alpha_vantage_api_key", "") or "", getattr(s, "twelve_data_api_key", "") or ""
        if alpha or twelve:  # Alpha Vantage: 5 a minute; Twelve Data: 8 a minute
            m.prices = await stack.enter_async_context(Prices(alpha_key=alpha, twelve_key=twelve, redis=redis, limiter=lim("prices", 5, 60.0)))
        yield m


def _subject_of(e: dict[str, Any]) -> str | None:
    """A GLEIF entity as a subject: its Companies House entry when it is a UK company, otherwise its LEI."""
    if num := MN.ch_number(e):
        return "ch:" + num
    return "lei:" + e["lei"] if e.get("lei") else None


def _where(e: dict[str, Any]) -> str:
    return ", ".join(x for x in (e.get("jurisdiction"), f"LEI {e['lei']}" if e.get("lei") else "") if x)


async def _item_for(wd: Any, ch_number: str | None, lei: str | None) -> dict[str, Any] | None:
    """The one Wikidata item recorded with this company number or LEI, or None."""
    if wd is None:
        return None
    for prop, val in ((WN.CH_NUMBER, ch_number), (WN.LEI, lei)):
        if not val:
            continue
        try:
            ids = await wd.find(prop, val)
            if len(ids) == 1:
                ents = await wd.entities(ids)
                if ent := ents.get(ids[0]):
                    return ent
        except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
            log.info("subject: Wikidata item for %s not found: %s", val, exc)
    return None


async def _listings(wd: Any, markets: Any, ent: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    rows = WN.listings(ent)
    if not rows:
        return [], []
    found: list[dict[str, Any]] = []
    problems: list[str] = []
    try:
        names = await wd.labels(sorted({r["exchange"] for r in rows}))
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        log.info("subject: exchange names not read: %s", exc)
        names = {}
    prices = getattr(markets, "prices", None) if markets is not None else None
    quotes = 0
    asked_key = False
    for r in rows[:6]:
        ex = names.get(r["exchange"], r["exchange"])
        mic = MN.mic_of(ex)
        t = f" as {r['ticker']}" if r["ticker"] else ""
        if r["current"]:
            head = f"Listed on {ex}{t}"
            why = ("Since " + r["since"] + ". " if r["since"] else "") + "Recorded on Wikidata."
        else:
            head = f"Was listed on {ex}{t}"
            why = "Until " + (r["until"] or "a date not given") + ". Recorded on Wikidata."
        found.append(G.finding("wikidata", head, why, conf=WD_STATED))
        if not (r["current"] and r["ticker"] and mic) or quotes >= MAX_QUOTES:
            continue
        if prices is None:
            if not asked_key:
                found[-1]["text"] += " Add an Alpha Vantage or Twelve Data key in Settings to see its share price."
                asked_key = True
            continue
        quotes += 1
        try:
            q = await prices.quote(r["ticker"], mic)
        except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
            problems.append(f"The share price could not be read ({exc}).")
            continue
        if not q:
            found.append(G.finding("prices", "Share price: not available", "The price keys set up here do not cover this exchange "
                                   "(a free Twelve Data key covers US exchanges only; Alpha Vantage covers London).", under=head))  # fmt: skip
            continue
        found.append(G.finding("prices", f"Share price ({r['ticker']}): " + MN.quote_words(q),
                               f"Delayed, from {q['source']}" + (f", as at {q['at']}" if q.get("at") else "") + ". Not advice.",
                               conf=PRICE, under=head))  # fmt: skip
    for code in WN.isins(ent):
        found.append(G.finding("wikidata", "ISIN: " + code, "Its shares' international securities number, as Wikidata records it.", conf=WD_STATED))
    return found, problems


async def _group(markets: Any, rec: dict[str, Any], how: str) -> list[dict[str, Any]]:
    """Its LEI, the parents it reports and its subsidiaries."""
    gl = markets.gleif
    status = rec.get("registration") or ""
    head = f"LEI: {rec['lei']}" + (" (lapsed: not renewed)" if status == "LAPSED" else "")
    bits = [f"Registered with GLEIF since {rec['since']}" if rec.get("since") else "", f"entity {rec['status'].lower()}" if rec.get("status") else "",
            f"renewal due {rec['renewal']}" if rec.get("renewal") and status != "LAPSED" else "", how]  # fmt: skip
    found = [G.finding("gleif", head, "; ".join(b for b in bits if b) + ".", conf=GLEIF_REG,
                       url=f"https://search.gleif.org/#/record/{rec['lei']}")]  # fmt: skip
    try:
        direct = await gl.parent(rec["lei"], "direct")
        top = await gl.parent(rec["lei"], "ultimate")
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        log.info("subject: GLEIF parents not read: %s", exc)
        direct, top = {}, {}
    if direct:
        found.append(G.finding("gleif", "Parent company: " + direct["name"], "Its direct parent, as it reports to GLEIF (" + _where(direct) + ").",
                               conf=GLEIF_REL, subject=_subject_of(direct)))  # fmt: skip
    if top and top.get("lei") != direct.get("lei"):
        found.append(G.finding("gleif", "Ultimate parent: " + top["name"], "The top of its group, as it reports to GLEIF (" + _where(top) + ").",
                               conf=GLEIF_REL, subject=_subject_of(top)))  # fmt: skip
    if not direct and not top:
        found.append(G.finding("gleif", "Parent company: none reported", "It reports no parent to GLEIF (it may be the top of its group, "
                               "or have given a reason not to say).", conf=GLEIF_REG))  # fmt: skip
    try:
        kids, total = await gl.children(rec["lei"], 10)
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        log.info("subject: GLEIF subsidiaries not read: %s", exc)
        kids, total = [], 0
    if kids:
        h = f"Subsidiaries reported to GLEIF: {total}"
        found.append(G.finding("gleif", h, "Companies that name it as their direct parent" + (f"; the first {len(kids)} are listed." if total > len(kids) else "."),
                               conf=GLEIF_REL))  # fmt: skip
        for k in kids:
            found.append(G.finding("gleif", "Subsidiary: " + k["name"], _where(k), conf=GLEIF_REL, under=h, subject=_subject_of(k)))
    return found


async def company_markets(wd: Any, markets: Any, *, ent: dict[str, Any] | None = None, ch_number: str | None = None,
                          lei: str | None = None, link_item: bool = False) -> tuple[list[dict[str, Any]], list[str]]:  # fmt: skip
    """(findings, problems): its stock listings and price, its LEI and group. With link_item, the Wikidata item found by its
    number is offered as a subject too (for a company opened from Companies House)."""
    found: list[dict[str, Any]] = []
    problems: list[str] = []
    if ent is None and (ch_number or lei):
        ent = await _item_for(wd, ch_number, lei)
        if ent is not None and link_item:
            found.append(G.finding("wikidata", "On Wikidata: " + ent["label"], "The item recorded with its company number.", conf=WD_BY_ID,
                                   subject="wd:" + ent["id"]))  # fmt: skip
    if ent is not None and wd is not None:
        more, p = await _listings(wd, markets, ent)
        found += more
        problems += p
        lei = lei or WN.lei_of(ent)
        ch_number = ch_number or WN.ch_number(ent)
    if markets is None or getattr(markets, "gleif", None) is None:
        return found, problems
    rec: dict[str, Any] = {}
    how = ""
    try:
        if lei:
            rec, how = await markets.gleif.record(lei), "found by its LEI"
        if not rec and ch_number:
            rec, how = await markets.gleif.by_number(ch_number), "found by its company number"
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        problems.append(f"The Legal Entity Identifier register could not be read ({exc}).")
        return found, problems
    if rec:
        found += await _group(markets, rec, how)
    return found, problems


async def about_lei(wd: Any, markets: Any, lei: str) -> tuple[str, dict[str, Any], list[dict[str, Any]], list[str]]:
    """A legal entity known by its LEI (a parent or subsidiary abroad, say): GLEIF's record and group, and its Wikidata
    item and listings when Wikidata records the LEI."""
    if markets is None or getattr(markets, "gleif", None) is None:
        return lei, {}, [], ["The Legal Entity Identifier register is not set up here."]
    rec = await markets.gleif.record(lei)
    if not rec:
        return lei, {}, [], ["GLEIF has no entity with that LEI."]
    found = [G.finding("gleif", "Registered address: " + rec["address"], rec.get("jurisdiction") or "", conf=GLEIF_REG)] if rec.get("address") else []
    if num := MN.ch_number(rec):
        found.append(G.finding("gleif", f"Companies House number: {num}", "Registered in the UK under this number.", conf=GLEIF_REG, subject="ch:" + num))
    ent = await _item_for(wd, None, lei)
    if ent is not None:
        found.append(G.finding("wikidata", "On Wikidata: " + ent["label"], "The item recorded with this LEI.", conf=WD_BY_ID, subject="wd:" + ent["id"]))
    more, problems = await company_markets(wd, markets, ent=ent, lei=lei)
    return rec["name"], {"url": f"https://search.gleif.org/#/record/{lei}", "status": rec.get("status")}, found + more, problems
