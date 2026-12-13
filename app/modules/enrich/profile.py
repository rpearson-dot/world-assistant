"""Putting the sources together: a company's card, a business's "who is behind it", and a place's profile.

Every function takes the clients it may use (any of them may be None: that source is not set up) and returns plain
dicts with a `text` (a sentence or two), `sections` (what a page can expand: see herepart.py) and the data behind them.
A source that fails is named in `problems`; the rest still answer. Nothing here is a conclusion: a match says how sure
it is, and a change says when it was recorded.
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import urlencode

from app.confidence import from_match, rate
from app.modules.enrich import changes as C
from app.modules.enrich import match as M
from app.modules.enrich import records as RC
from app.modules.enrich import store as S
from app.modules.enrich.sources.charity import normalise as CN
from app.modules.enrich.sources.companieshouse.normalise import TROUBLED
from app.modules.enrich.sources.landregistry import pricepaid as PP
from app.modules.enrich.sources.landregistry import records as RR
from app.modules.enrich.sources.landregistry.normalise import title_words
from app.modules.enrich.sources.planit import client as PI
from app.modules.enrich.sources.planning import normalise as PN
from app.modules.enrich.sources.press import normalise as RN

log = logging.getLogger("wa.enrich")

CARD_TTL_S = 6 * 3600
PLANNING_TTL_S = 7 * 86400
APPS_KM, APPS_DAYS = 0.5, 365  # planning applications: this far, this long ago (PlanIt, asked at most weekly per point)
APPLICATIONS_S = 25.0  # PlanIt can be slow; it gets longer than the other sources
SOURCE_S = 10.0  # an outside source (planning, food hygiene) gets this long; the Land Registry part is shown without it
PRESS_TTL_S = 14 * 86400
PRESS_RETRY_S = 6 * 3600  # a press look-up that failed is not tried again for this long (GDELT allows few requests: retrying every run kept it refusing)
CHARITY_WORDS = ("trust", "church", "society", "foundation", "hospice", "association", "community", "charity", "fund", "scouts", "guides")
HONEST = "A match from names and postcodes: it can be wrong."


@dataclass
class Clients:
    """The sources that are set up; each None when its key is missing."""

    ch: Any = None
    cc: Any = None
    planning: Any = None
    planit: Any = None
    press: Any = None


def _now() -> date:
    return datetime.now(UTC).date()


async def _cached(engine: Any, key: str, ttl: float, fetch: Any) -> tuple[Any, bool]:
    """(answer, from_cache). A failed fetch falls back to a stale answer when there is one."""
    async with engine.connect() as conn:
        got = await S.cache_get(conn, key, ttl)
    if got is not None:
        return got, True
    body = await fetch()
    async with engine.begin() as conn:
        await S.cache_put(conn, key, body)
    return body, False


# --- a company ---------------------------------------------------------------------------------------------------
def card_of(profile: dict[str, Any], officers: list[dict[str, Any]], pscs: list[dict[str, Any]], charges: list[dict[str, Any]],
            changes: list[dict[str, Any]]) -> dict[str, Any]:  # fmt: skip
    """The register entry as a card: who controls it now, who runs it, and what has changed."""
    now_control = [p for p in pscs if not p.get("ceased")]
    gone = [p for p in pscs if p.get("ceased")]
    current = [o for o in officers if not o.get("resigned")]
    open_charges = [c for c in charges if not c.get("satisfied") and str(c.get("status") or "") != "fully-satisfied"]
    return {"number": profile.get("number"), "name": profile.get("name"), "status": profile.get("status"),
            "status_words": profile.get("status_words"), "troubled": profile.get("troubled"), "created": profile.get("created"),
            "address": profile.get("address"), "sic": profile.get("sic"), "url": profile.get("url"), "type": profile.get("type"),
            "in_control": now_control[:8], "no_longer_in_control": gone[:5], "officers": current[:8],
            "open_charges": len(open_charges), "changes": changes[:12], "headline": C.headline(changes),
            "previous_names": profile.get("previous_names")}  # fmt: skip


def card_words(c: dict[str, Any]) -> str:
    since = f", registered {c['created'][:4]}" if c.get("created") else ""
    out = [f"{c['name']} ({c.get('status_words') or c.get('status') or 'status unknown'}{since})."]
    if c.get("in_control"):
        out.append("In control: " + "; ".join(f"{p['name']} ({p['control'][0] if p.get('control') else 'control'})" for p in c["in_control"][:3]) + ".")
    if c.get("headline"):
        out.append(str(c["headline"]) + ".")
    if c.get("troubled"):
        out.append("It shows signs of insolvency.")
    return " ".join(out)


async def company_card(engine: Any, clients: Clients, number: str, *, force: bool = False, today: date | None = None) -> dict[str, Any]:
    """A company's card: read from Companies House (and kept), or from what was kept when it is not set up."""
    org_id = f"ch:{number}"
    today = today or _now()
    async with engine.connect() as conn:
        have = await S.org(conn, org_id)
        stored = await S.changes_for(conn, org_id) if have else []
        fresh = await S.cache_get(conn, f"card:{number}", CARD_TTL_S) if not force else None
    if fresh is not None:
        return {**fresh, "cached": True}
    if clients.ch is None:
        if have:
            f = have["facts"] if isinstance(have["facts"], dict) else {}
            return {**f.get("card", {}), "changes": stored[:12], "stale": True, "problems": ["Companies House is not set up: showing what was kept"]}
        return {"number": number, "problems": ["Companies House is not set up: add companies_house_api_key"]}
    ch = clients.ch
    profile, officers, pscs, filings, charges = await asyncio.gather(ch.profile(number), ch.officers(number), ch.pscs(number),
                                                                     ch.filings(number), ch.charges(number))  # fmt: skip
    if not profile.get("name"):
        return {"number": number, "problems": [f"Companies House has no company {number}"]}
    new = C.derive(org_id, profile, officers, pscs, filings, charges, today=today, previous_status=(have or {}).get("status"))
    card = card_of(profile, officers, pscs, charges, new)
    async with engine.begin() as conn:
        await S.upsert_org(conn, {"id": org_id, "source": "companieshouse", "ref": number, "name": profile["name"], "kind": profile.get("type"),
                                  "status": profile.get("status"), "address": profile.get("address"), "postcode": profile.get("postcode"),
                                  "facts": {"card": card}})  # fmt: skip
        await S.save_changes(conn, new)
        card["changes"] = (await S.changes_for(conn, org_id))[:12]
        await S.cache_put(conn, f"card:{number}", card)
    return card


REGISTER = rate([(4, "recorded on the public register")])
PRESS = rate([(1, "newspaper reporting, not a register")])
LAND = rate([(3, "a Land Registry record"), (-1, "matched to the premises by postcode, not by title")])
SALE = rate([(3, "a Land Registry record of the sale"), (-1, "placed by its postcode, which can cover several properties")])
LEASE = rate([(3, "a Land Registry record of the lease"), (-1, "placed by its postcode, which can cover several properties")])
COVENANT = rate([(3, "a Land Registry record that a covenant exists"), (-1, "placed by its postcode, which can cover several properties")])
SALES_M, SALES_YEARS = 150, 10
RECORDS_M = 120


def change_conf(ch: dict[str, Any]) -> dict[str, Any]:
    """A change the registers record is as sure as the register; the ownership signal is an inference from two of them."""
    if ch.get("kind") == "ownership_signal":
        return rate([(2, "a different party began and ceased control close together in the register"), (1, "read from filed entries, which can lag the event")], cap="medium")
    return REGISTER


BOTH = rate([(4, "recorded on the public register"), (1, "named twice: as an officer and as a person with significant control")])
TITLES = {"mr", "mrs", "ms", "miss", "mx", "dr", "sir", "dame", "lord", "lady", "prof", "professor", "rev", "the"}


def person_key(name: str) -> tuple[str, str]:
    """The same person however the register writes them: officers as "SURNAME, Forenames", people with significant
    control as "Mr Forenames Surname". (surname, first forename), lower case."""
    n = (name or "").strip()
    if "," in n:
        sur, fore = n.split(",", 1)
        words = [w for w in re.split(r"[\s.]+", fore.lower()) if w and w not in TITLES]
        return sur.strip().lower(), words[0] if words else ""
    words = [w for w in re.split(r"[\s.]+", n.lower()) if w and w not in TITLES]
    return (words[-1], words[0]) if len(words) > 1 else (words[0] if words else "", "")


def person_name(name: str) -> str:
    """ "SMITH, Jane Anne" as "Jane Anne Smith"; any other spelling as given."""
    if "," in (name or ""):
        sur, fore = name.split(",", 1)
        return f"{fore.strip()} {sur.strip().title()}".strip()
    return name


def people(c: dict[str, Any]) -> list[dict[str, Any]]:
    """Its officers and the people with significant control, each person once: what they hold, how they control it, the
    address the register gives, and whether both parts of the register name them."""
    out: dict[Any, dict[str, Any]] = {}
    for o in c.get("officers") or []:
        k = ("corp", o["name"].lower()) if o.get("corporate") else person_key(o["name"])
        p = out.setdefault(k, {"name": person_name(o["name"]), "roles": [], "control": None, "addresses": [], "officer": None})
        p["officer"] = p["officer"] or o.get("officer_id")
        p["roles"].append(f"{o.get('role') or 'officer'}" + (f" since {o['appointed']}" if o.get("appointed") else ""))
        if o.get("address"):
            p["addresses"].append(o["address"])
    for q, gone in [(q, False) for q in c.get("in_control") or []] + [(q, True) for q in c.get("no_longer_in_control") or []]:
        k = person_key(q["name"]) if q.get("person", True) else ("corp", q["name"].lower())
        if k not in out and not q.get("person", True):  # a company in control, written as the officers list writes it
            k = next((kk for kk in out if kk[0] == "corp" and kk[1] == q["name"].lower()), k)
        p = out.setdefault(k, {"name": q["name"], "roles": [], "control": None, "addresses": [], "officer": None})
        if gone:
            p["control"] = "no longer in control" + (f" (ceased {q['ceased_on']})" if q.get("ceased_on") else "")
        else:
            p["control"] = "controls it: " + ", ".join(q.get("control") or ["in control"]) + (f", since {q['notified']}" if q.get("notified") else "")
        if q.get("address"):
            p["addresses"].append(q["address"])
    return list(out.values())


def card_sections(c: dict[str, Any]) -> list[dict[str, Any]]:
    secs: list[dict[str, Any]] = []
    if c.get("address"):
        secs.append({"title": "Registered office: " + str(c["address"]), "text": "Its address on the Companies House register: where its "
                     "official post goes. The findings joined to the company \"near its registered office\" are about this place.", "items": [], "conf": REGISTER})  # fmt: skip
    folks = people(c)
    if folks:
        items = []
        for p in folks:
            parts = [*p["roles"], *([p["control"]] if p["control"] else [])]
            addr = list(dict.fromkeys(p["addresses"]))
            if addr:
                parts.append("address on the register: " + "; ".join(addr[:2]))
            items.append({"label": p["name"], "text": "; ".join(parts), "conf": BOTH if p["roles"] and p["control"] else REGISTER,
                          **({"subject": "officer:" + p["officer"]} if p.get("officer") else {})})  # fmt: skip
        secs.append({"title": "Directors, officers and who controls it", "text": "", "items": items, "conf": REGISTER})
    if c.get("changes"):
        secs.append({"title": "What changed lately", "text": "",
                     "items": [{"label": ch.get("happened_on") or "", "text": ch["summary"], "url": ch.get("url"), "conf": change_conf(ch)} for ch in c["changes"][:8]]})  # fmt: skip
    if c.get("url"):
        secs.append({"title": "The register entry", "text": f"{c.get('open_charges') or 0} loan(s) secured on its property not yet paid off.",
                     "items": [{"label": "Companies House", "text": "", "url": c["url"]}]})  # fmt: skip
    return secs


# --- a business: who is behind it ----------------------------------------------------------------------------------
def _charity_likely(name: str) -> bool:
    n = name.lower()
    return any(w in n for w in CHARITY_WORDS)


async def business_lookup(engine: Any, clients: Clients, name: str, postcode: str | None = None, lat: float | None = None,
                          lon: float | None = None, town: str | None = None, subject: tuple[str, str] | None = None,
                          with_press: bool = True) -> dict[str, Any]:  # fmt: skip
    """Who is behind a named place: the register entry that matches it, the owner of the premises, a charity entry, the press."""
    name = (name or "").strip()
    problems: list[str] = []
    out: dict[str, Any] = {"name": name, "postcode": M.pretty_pc(postcode), "honest": HONEST, "matches": [], "card": None, "charity": None,
                           "owners": [], "press": [], "problems": problems}  # fmt: skip
    if not name:
        return {**out, "text": "Give the business's name.", "sections": []}
    want = M.compact_pc(postcode)
    if clients.ch is not None:
        try:
            cands = await clients.ch.search(name)
            out["matches"] = M.best(name, postcode, [{**c, "postcode": c.get("postcode")} for c in cands])
        except Exception as exc:  # noqa: BLE001 - one source failing must not lose the rest
            log.warning("enrich: the Companies House search failed: %s", exc)
            problems.append(str(exc))
    else:
        problems.append("Companies House is not set up (companies_house_api_key)")
    top = next((m for m in out["matches"] if m["confidence"] in ("exact", "likely")), None)
    if top is not None:
        try:
            out["card"] = await company_card(engine, clients, top["number"])
            async with engine.begin() as conn:
                if subject:
                    await S.link(conn, f"ch:{top['number']}", subject[0], subject[1], "operates", top["confidence"])
        except Exception as exc:  # noqa: BLE001
            log.warning("enrich: the company card failed: %s", exc)
            problems.append(str(exc))
    if clients.cc is not None and top is None and (_charity_likely(name) or not out["matches"]):
        try:
            hits = M.best(name, None, await clients.cc.search(name), limit=1)
            if hits and hits[0]["confidence"] in ("possible", "likely", "exact") and hits[0].get("removed") is None:
                d = await clients.cc.details(hits[0]["number"], hits[0].get("suffix", 0))
                d["trustees"] = (await clients.cc.trustees(hits[0]["number"], hits[0].get("suffix", 0)))[:10]
                out["charity"] = {**d, "confidence": hits[0]["confidence"]}
        except Exception as exc:  # noqa: BLE001
            log.warning("enrich: the Charity Commission lookup failed: %s", exc)
            problems.append(str(exc))
    if want:
        async with engine.connect() as conn:
            out["owners"] = await S.titles_at(conn, want, 8)
    if with_press and clients.press is not None:
        out["press"], pp = await press_for(engine, clients, name, town or postcode)
        problems += pp
    out["sections"] = lookup_sections(out)
    out["text"] = lookup_words(out)
    return out


def lookup_words(o: dict[str, Any]) -> str:
    parts = []
    c = o.get("card")
    if c and c.get("name"):
        conf = next((m["confidence"] for m in o["matches"] if m["number"] == c.get("number")), None)
        parts.append(("Likely " if conf == "likely" else "") + card_words(c))
    elif o.get("charity"):
        ch = o["charity"]
        parts.append(f"{ch['name']} is a registered charity ({ch.get('status') or 'status unknown'})"
                     + (f", income £{ch['income']:,}" if ch.get("income") else "") + ".")  # fmt: skip
    elif o.get("matches"):
        parts.append(f"Possible register entry: {o['matches'][0]['name']} ({o['matches'][0]['confidence']} match).")
    else:
        parts.append("No register entry matches by name and postcode.")
    if o.get("owners"):
        own = o["owners"][0]["owners"]
        parts.append("The premises are held by " + (own[0]["name"] if own else "a company") + " (Land Registry).")
    if o.get("press"):
        parts.append(RN.words(o["press"]))
    return " ".join(parts)


def lookup_sections(o: dict[str, Any]) -> list[dict[str, Any]]:
    secs: list[dict[str, Any]] = []
    c = o.get("card")
    if c and c.get("name"):
        mc = next((m["confidence"] for m in o["matches"] if m["number"] == c.get("number")), "possible")
        secs.append({"title": f"Register entry: {c['name']}", "text": o["honest"] + " " + card_words(c), "items": [], "conf": from_match(mc)})
        secs += card_sections(c)
    ch = o.get("charity")
    if ch:
        secs.append({"title": f"Charity: {ch['name']}", "text": f"{ch.get('status') or ''}. Income £{(ch.get('income') or 0):,}, spending £{(ch.get('spending') or 0):,}."
                     + (" In administration." if ch.get("in_administration") else ""),
                     "items": [{"label": t["name"], "text": "trustee"} for t in ch.get("trustees") or []] + ([{"label": "Register entry", "text": "", "url": ch["url"]}] if ch.get("url") else [])})  # fmt: skip
    if o.get("owners"):
        secs.append({"title": "Who owns the premises (Land Registry)", "text": "Company-owned land only; land owned by people is not in the data.",
                     "items": [{"label": t.get("address") or t["title_no"], "text": title_words(t)} for t in o["owners"][:5]], "conf": LAND})  # fmt: skip
    if o.get("press"):
        secs.append({"title": "In the press", "text": RN.words(o["press"]),
                     "items": [{"label": p.get("outlet") or "press", "text": f"{p['title']}" + (f" ({p['published']})" if p.get("published") else ""), "url": p["url"]} for p in o["press"][:6]],
                     "conf": PRESS})  # fmt: skip
    for pr in o.get("problems") or []:
        secs.append({"title": "Not available", "text": pr, "items": []})
    return secs


# --- the press ------------------------------------------------------------------------------------------------------
async def press_for(engine: Any, clients: Clients, name: str, where: str | None) -> tuple[list[dict[str, Any]], list[str]]:
    """Newspaper mentions of a place: kept for 14 days, then asked again (so a withdrawn article goes)."""
    subject = M.subject_key(name, where)
    problems: list[str] = []
    async with engine.connect() as conn:
        fresh = await S.cache_get(conn, f"press:{subject}", PRESS_TTL_S)
        failed = await S.cache_get(conn, f"press-failed:{subject}", PRESS_RETRY_S)
        kept = await S.press_for(conn, subject)
    if fresh is not None or failed is not None:
        return kept, problems
    found: list[dict[str, Any]] = []
    town = None if M.compact_pc(where) else where
    for who, call in (("the Guardian", lambda: clients.press.guardian(name, town, subject)), ("GDELT", lambda: clients.press.gdelt(name, town, subject))):
        try:
            found += await call()
        except Exception as exc:  # noqa: BLE001
            log.warning("enrich: a source failed: %s", exc)
            problems.append(str(exc))
    seen: set[str] = set()
    keep = []
    for i in found:
        if i["url"] in seen or not RN.mentions_title(i, name):
            continue
        seen.add(i["url"])
        keep.append(i)
    if keep or not problems:  # a failed ask keeps what was there
        async with engine.begin() as conn:
            await S.press_replace(conn, subject, keep)
            await S.cache_put(conn, f"press:{subject}", {"n": len(keep)})
        kept = keep
    else:
        async with engine.begin() as conn:
            await S.cache_put(conn, f"press-failed:{subject}", {"problems": len(problems)})
    return kept, problems


# --- a place ------------------------------------------------------------------------------------------------------
async def nearby_businesses(lat: float, lon: float, miles: float = 0.3, limit: int = 6) -> list[dict[str, Any]]:
    """Food businesses near a point, from the food module when it is there (it is the only source of named premises)."""
    try:
        from app.modules.food.food import hygiene

        return list((await hygiene(lat, lon, miles, None, limit)).get("places") or [])
    except Exception:
        log.debug("no nearby businesses for enrichment", exc_info=True)
        return []


def lookup_path(b: dict[str, Any]) -> str:
    q = {"name": b.get("name") or "", "postcode": b.get("postcode") or "", "subject": f"business:{b['id']}" if b.get("id") else ""}
    if b.get("lat") is not None:
        q.update(lat=b["lat"], lon=b["lon"])
    return "/v1/enrich/lookup?" + urlencode({k: v for k, v in q.items() if v not in ("", None)})


async def place_profile(engine: Any, clients: Clients, lat: float, lon: float, postcode: str | None = None) -> dict[str, Any]:
    """A point's profile: what constrains it, who owns the company-owned land around it, what has changed nearby, and the
    businesses that can be looked into."""
    problems: list[str] = []
    out: dict[str, Any] = {"lat": lat, "lon": lon, "problems": problems, "constraints": [], "titles": [], "changes": [], "businesses": [], "sales": [], "sales_summary": {"n": 0}, "leases": [], "lease_n": 0, "covenants": [], "covenant_n": 0, "applications": []}
    async def constraints() -> None:
        if clients.planning is None:
            return
        try:
            got, _ = await asyncio.wait_for(
                _cached(engine, f"plan:{lat:.4f},{lon:.4f}", PLANNING_TTL_S, lambda: clients.planning.constraints(lat, lon)),
                SOURCE_S)
            out["constraints"] = got
        except TimeoutError:
            problems.append(f"planning.data.gov.uk did not answer within {SOURCE_S:.0f} seconds")
        except Exception as exc:  # noqa: BLE001
            log.warning("enrich: the planning constraints lookup failed: %s", exc)
            problems.append(str(exc))

    # the Land Registry files, each on its own connection so they are read side by side
    async def titles() -> None:
        async with engine.connect() as conn:
            out["titles"] = await S.titles_near(conn, lat, lon, 0.12, 8)
            out["changes"] = await S.changes_near(conn, lat, lon, 0.6, 180, 8)
            out["titles_loaded"] = await S.title_count(conn)

    async def sales() -> None:
        days = SALES_YEARS * 366
        async with engine.connect() as conn:
            out["sales"] = await S.sales_near(conn, lat, lon, SALES_M / 1000, days, 10)
            out["sales_summary"] = await S.sales_summary(conn, lat, lon, SALES_M / 1000, days)
            out["sales_loaded"] = await S.sale_count(conn)

    async def records() -> None:
        async with engine.connect() as conn:
            out["lease_n"], out["leases"] = await RC.leases_near(conn, lat, lon, RECORDS_M, 8)
            out["covenant_n"], out["covenants"] = await RC.covenants_near(conn, lat, lon, RECORDS_M, 8)
            held = await RC.counts(conn)
            out["leases_loaded"], out["covenants_loaded"] = held["enrich_lease"], held["enrich_covenant"]

    async def businesses() -> None:
        try:
            out["businesses"] = (await asyncio.wait_for(nearby_businesses(lat, lon), SOURCE_S))[:6]
        except TimeoutError:
            problems.append(f"the food hygiene register did not answer within {SOURCE_S:.0f} seconds")

    async def applications() -> None:
        if getattr(clients, "planit", None) is None:
            return
        try:
            got, _ = await asyncio.wait_for(
                _cached(engine, f"planit:{lat:.3f},{lon:.3f}", PLANNING_TTL_S, lambda: clients.planit.near(lat, lon, APPS_KM, APPS_DAYS)),
                APPLICATIONS_S)
            out["applications"] = got
        except TimeoutError:
            problems.append(f"PlanIt did not answer within {APPLICATIONS_S:.0f} seconds")
        except Exception as exc:  # noqa: BLE001
            log.warning("enrich: the planning applications lookup failed: %s", exc)
            problems.append(str(exc))

    await asyncio.gather(constraints(), titles(), sales(), records(), businesses(), applications())
    out["sections"] = place_sections(out)
    out["text"] = place_words(out)
    out["blank"] = not (out["sections"])
    return out


def place_words(o: dict[str, Any]) -> str:
    bits = []
    if o["constraints"]:
        bits.append(PN.constraint_words(o["constraints"]))
    if o.get("applications"):
        bits.append(PI.words(o["applications"], APPS_KM, APPS_DAYS))
    if o["titles"]:
        t = o["titles"][0]
        bits.append(f"Company-owned land here: {title_words(t)}.")
    if o.get("sales_summary", {}).get("n"):
        bits.append(PP.summary_words(o["sales_summary"], SALES_M, SALES_YEARS))
    if o.get("lease_n"):
        bits.append(RR.lease_summary(o["lease_n"], RECORDS_M))
    if o.get("covenant_n"):
        bits.append(RR.covenant_summary(o["covenant_n"], RECORDS_M))
    if o["changes"]:
        sig = next((c for c in o["changes"] if c["kind"] == "ownership_signal"), o["changes"][0])
        bits.append(f"Nearby: {sig.get('org_name')}: {sig['summary']}.")
    if o["businesses"]:
        bits.append(f"{len(o['businesses'])} businesses can be looked into.")
    return " ".join(bits) or "Nothing from the registers here yet."


def place_sections(o: dict[str, Any]) -> list[dict[str, Any]]:
    secs: list[dict[str, Any]] = []
    if o["constraints"]:
        secs.append({"title": "Planning constraints", "text": PN.constraint_words(o["constraints"]),
                     "items": [{"label": c["kind"], "text": (c.get("name") or "") + (f" (since {c['since']})" if c.get("since") else ""), "url": c.get("url")} for c in o["constraints"][:8]],
                     "conf": REGISTER})  # fmt: skip
    if o.get("applications"):
        councils = sorted({a["authority"] for a in o["applications"] if a.get("authority")})
        secs.append({"title": "Planning applications nearby", "text": PI.words(o["applications"], APPS_KM, APPS_DAYS)
                     + " Each links to the council's own planning page" + (f" ({', '.join(councils)})" if councils else "") + ". Gathered by PlanIt.",
                     "items": [PI.item(a) for a in o["applications"][:10]], "conf": REGISTER})  # fmt: skip
    if o["titles"]:
        secs.append({"title": "Company-owned land nearby (Land Registry)", "text": "Land owned by people is not in this data.",
                     "items": [{"label": t.get("address") or t["title_no"], "text": title_words(t),
                                "more": ("/v1/enrich/company/" + t["company_no"]) if t.get("company_no") else None} for t in o["titles"]], "conf": LAND})  # fmt: skip
    elif o.get("titles_loaded") == 0:
        secs.append({"title": "Company-owned land nearby", "text": "No Land Registry file has been loaded yet (see docs/enrich.md).", "items": []})
    if o.get("sales"):
        secs.append({"title": "What properties here sold for (Land Registry)",
                     "text": PP.summary_words(o["sales_summary"], SALES_M, SALES_YEARS) + " The newest are listed. The data records the property, not the people.",
                     "items": [{"label": t.get("address") or t.get("postcode") or t["tx_id"], "text": PP.sale_words(t)} for t in o["sales"]],
                     "conf": SALE})  # fmt: skip
    elif o.get("sales_loaded") == 0:
        secs.append({"title": "What properties here sold for", "text": "No Price Paid file has been loaded yet (see docs/enrich.md).", "items": []})
    if o.get("leases"):
        secs.append({"title": "Registered leases here (Land Registry)", "text": RR.lease_summary(o["lease_n"], RECORDS_M) + " The newest are listed. The data holds no names.",
                     "items": [{"label": t.get("address") or t["title_no"], "text": RR.lease_words(t)} for t in o["leases"]], "conf": LEASE})  # fmt: skip
    elif o.get("leases_loaded") == 0:
        secs.append({"title": "Registered leases here", "text": "No Registered Leases file has been loaded yet (see docs/enrich.md).", "items": []})
    if o.get("covenants"):
        secs.append({"title": "Restrictive covenants recorded here (Land Registry)", "text": RR.covenant_summary(o["covenant_n"], RECORDS_M),
                     "items": [{"label": t.get("address") or t["title_no"], "text": "a restrictive covenant is recorded on this title"} for t in o["covenants"]], "conf": COVENANT})  # fmt: skip
    elif o.get("covenants_loaded") == 0:
        secs.append({"title": "Restrictive covenants recorded here", "text": "No Restrictive Covenants file has been loaded yet (see docs/enrich.md).", "items": []})
    if o["changes"]:
        secs.append({"title": "Recent changes in organisations here", "text": "From the public registers, as recorded: a filing can come weeks after the event.",
                     "items": [{"label": c["happened_on"] or "", "text": f"{c.get('org_name')}: {c['summary']}", "more": "/v1/enrich/company/" + c["org_id"].split(":", 1)[1], "conf": change_conf(c)} for c in o["changes"]]})  # fmt: skip
    if o["businesses"]:
        secs.append({"title": "Who is behind the businesses nearby", "text": "Tap one to look it up in the registers and the press.", "graph_text": "Businesses the map shows nearby. Type one into Tell me about to see who is behind it, in the registers and the press.",
                     "items": [{"label": b.get("name") or "(unnamed)", "text": " · ".join(x for x in (b.get("type"), b.get("address")) if x), "more": lookup_path(b)} for b in o["businesses"]]})  # fmt: skip
    for p in o["problems"]:
        secs.append({"title": "Not available", "text": p, "items": []})
    return secs


def troubled(card: dict[str, Any]) -> bool:
    return bool(card.get("troubled") or card.get("status") in TROUBLED)


__all__ = ["CN", "Clients", "business_lookup", "company_card", "place_profile", "press_for"]
