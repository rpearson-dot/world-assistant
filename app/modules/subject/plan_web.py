"""A website as a subject: whether it is the official website of who it claims to be (a verdict with its reasons), who
registered it and when, who runs its email and DNS, how well its email is protected from forgery, what it is built with and
measured by, and the other websites it is tied to (the same organisation registrant or address, the same analytics or tag
id). Every source fails soft, as in plan.py.

An organisation registrant's name and address are recorded (web_fact) so sites run by the same people find each other;
a registrant who may be a private person is shown only as that, and nothing about them is kept."""

from __future__ import annotations

import asyncio
import logging
import re
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import text

from app.confidence import rate
from app.modules.subject import graph as G
from app.modules.subject.sources.web import normalise as N
from app.modules.subject.sources.web import trust as T

log = logging.getLogger(__name__)
REGISTRY = rate([(4, "the domain registry's own record (RDAP)")])
OWN_DNS = rate([(4, "the domain's own DNS records, read directly")])
NAMED_DNS = rate([(3, "the domain's own DNS records"), (-1, "the provider is told from its server names")])
HOME = rate([(3, "the website's own home page"), (-1, "read from what the page loads, which can change")])
SHARED = rate([(2, "the same id or registrant on both websites"), (-1, "agencies set sites up for many owners")])
CH_MATCH = rate([(3, "Companies House entry with exactly this name"), (-1, "matched by name")])
VERDICT = rate([(3, "adds up the checks listed under it"), (-1, "no single check proves a website genuine")])
CHECK = rate([(3, "read directly from the record named")])

_NORM = re.compile(r"[^a-z0-9]+")


def _norm(s: str) -> str:
    s = _NORM.sub(" ", s.lower())
    for a, b in ((" limited", " ltd"), (" public limited company", " plc")):
        s = s.replace(a, b)
    return " ".join(s.split())


async def _company(clients: Any, name: str) -> str | None:
    """The Companies House number of the one company with exactly this name, if there is one."""
    if not getattr(clients, "ch", None):
        return None
    try:
        rows = await clients.ch.search(name, 5)
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        log.info("subject: registrant not looked up: %s", exc)
        return None
    same = [r for r in rows if _norm(str(r.get("name") or "")) == _norm(name) and r.get("number")]
    return str(same[0]["number"]) if len(same) == 1 else None


async def _remember(engine: Any, domain: str, facts: list[tuple[str, str, str]]) -> list[dict[str, Any]]:
    """Record what this site shows ((kind, value, shown)) and return what other sites share with it."""
    if engine is None or not facts:
        return []
    try:
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM web_fact WHERE domain = :d"), {"d": domain})
            for kind, value, shown in facts:
                await conn.execute(text("INSERT INTO web_fact (domain, kind, value, shown) VALUES (:d, :k, :v, :s) "
                                        "ON CONFLICT (domain, kind, value) DO UPDATE SET shown = EXCLUDED.shown, seen_at = now()"),
                                   {"d": domain, "k": kind, "v": value, "s": shown})  # fmt: skip
            rows = (await conn.execute(text(
                "SELECT o.kind, o.shown, o.domain FROM web_fact me JOIN web_fact o ON o.kind = me.kind AND o.value = me.value "
                "AND o.domain <> me.domain WHERE me.domain = :d ORDER BY o.kind, o.shown, o.domain LIMIT 40"), {"d": domain})).all()  # fmt: skip
    except Exception as exc:  # noqa: BLE001 - no memory is no problem
        log.info("subject: website facts not kept: %s", exc)
        return []
    return [{"kind": k, "shown": s, "domain": d} for k, s, d in rows]


async def _officials(engine: Any, domain: str) -> list[tuple[str, str]]:
    """[(domain, organisation)]: the other websites seen here as an organisation's official one."""
    if engine is None:
        return []
    try:
        async with engine.connect() as conn:
            rows = (await conn.execute(text("SELECT DISTINCT domain, shown FROM web_fact WHERE kind = 'official' AND domain <> :d LIMIT 5000"),
                                       {"d": domain})).all()  # fmt: skip
    except Exception as exc:  # noqa: BLE001 - no memory is no problem
        log.info("subject: official websites not read: %s", exc)
        return []
    return [(str(d), str(s).removeprefix("owner ")) for d, s in rows]


async def _ask(src: Any, what: str, *args: Any) -> Any:
    """src.what(*args)'s answer, or the exception (a check failing, or a source without it, must not lose the others)."""
    try:
        return await getattr(src, what)(*args)
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        return exc


async def _quiet(coro: Any) -> Any:
    try:
        return await coro
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        return exc


async def _claimed(wd: Any, name: str) -> list[tuple[str, str, str]]:
    """[(organisation, its official domain, QID)] for Wikidata items with exactly the name the site gives itself."""
    if wd is None:
        return []
    hits = [h for h in await wd.search(name, 4) if T.same_name(h["label"], name)][:2]
    if not hits:
        return []
    ents = await wd.entities([h["id"] for h in hits])
    out = []
    for q, e in ents.items():
        for c in e["claims"].get("P856", []):
            if dom := N.domain_of(str(c.get("value") or "")):
                out.append((e["label"], dom, q))
    return out


def _sig(kind: str, weight: int, title: str, why: str = "", source: str = "authenticity", subject: str | None = None) -> dict[str, Any]:
    return {"kind": kind, "weight": weight, "title": title, "why": why, "source": source, "subject": subject}


async def authenticity(request: Any, domain: str, *, web: Any, wd: Any, home: dict[str, Any] | None, r: dict[str, Any],
                       number: str | None, d: dict[str, Any], official: list[dict[str, str]]) -> tuple[list[dict[str, Any]], list[str]]:  # fmt: skip
    """The verdict on whether this is who it claims to be, then each check under it."""
    sigs: list[dict[str, Any]] = []
    problems: list[str] = []
    for o in official:
        sigs.append(_sig("official", 5, f"Named as {o['label']}'s official website on Wikidata", "Wikidata's official website statement.",
                         "wikidata", "wd:" + o["id"]))  # fmt: skip
    if r.get("registrant") and number:
        sigs.append(_sig("for", 2, f"Registered to {r['registrant']}, a company on the register", "The registry's record and Companies House agree.",
                         "rdap", "ch:" + number))  # fmt: skip
    elif r.get("registrant"):
        sigs.append(_sig("for", 1, f"Registered to an organisation: {r['registrant']}", "The registry's record names it.", "rdap"))
    days = T.age_days(r.get("registered"))
    if days is not None:
        if days < 30:
            sigs.append(_sig("against", -3, f"Registered only {days} days ago", "Copycat sites are usually new.", "rdap"))
        elif days < 180:
            sigs.append(_sig("against", -2, f"Registered under six months ago ({r['registered']})", "Copycat sites are usually new.", "rdap"))
        elif days < 365:
            sigs.append(_sig("against", -1, f"Registered under a year ago ({r['registered']})", "", "rdap"))
        elif days >= 5 * 365:
            sigs.append(_sig("for", 1, f"Registered {days // 365} years ago", "Established sites are rarely copies.", "rdap"))
    host = (urlsplit(str((home or {}).get("url") or "")).hostname or domain).lower()
    if host != domain and not host.endswith("." + domain):
        host = domain
    bimi = T.bimi_url(d.get("bimi") or [])
    names = official[0]["label"] if official else r.get("registrant") or ""
    claimed = T.claimed_name(home or {}) if home else None
    cert, seen, dbl, phish, mark, claims = await asyncio.gather(
        _ask(web, "cert", host), _ask(web, "first_seen", domain), _ask(web, "blocklist", domain), _ask(web, "phishing", domain),
        _ask(web, "mark", bimi) if bimi else asyncio.sleep(0, None), _quiet(_claimed(wd, claimed)) if claimed and not official else asyncio.sleep(0, []))  # fmt: skip
    if isinstance(cert, dict):
        if not cert.get("trusted"):
            sigs.append(_sig("against", -3, "Its certificate is not trusted", str(cert.get("problem") or "")[:200], "tls"))
        elif cert.get("level") in (T.EV, T.OV) and cert.get("organisation"):
            same = bool(names) and T.same_name(cert["organisation"], names)
            sigs.append(_sig("for", 3 if same else 2, f"Its certificate names {cert['organisation']}",
                             f"{T.LEVELS[cert['level']].capitalize()}, issued by {cert.get('issuer') or 'a certificate authority'}"
                             + (", and the name matches." if same else "."), "tls"))  # fmt: skip
        else:
            sigs.append(_sig("info", 0, "Its certificate checks the domain only", f"{T.LEVELS.get(cert.get('level') or '', 'no validation level stated').capitalize()}, "
                             f"issued by {cert.get('issuer') or 'a certificate authority'}: it says nothing about who runs the site.", "tls"))  # fmt: skip
    elif isinstance(cert, Exception):
        problems.append(f"Its certificate could not be read ({cert}).")
    if isinstance(seen, str):
        yrs = (T.age_days(seen) or 0) // 365
        sigs.append(_sig("for" if yrs >= 5 else "info", 1 if yrs >= 5 else 0, f"First seen by the Internet Archive in {seen[:4]}",
                         f"Its earliest saved copy is from {seen}.", "wayback"))  # fmt: skip
    elif seen is None:
        sigs.append(_sig("info", 0, "Not seen by the Internet Archive", "It has no saved copy: new, or never linked to.", "wayback"))
    if isinstance(dbl, tuple):
        listed, why = dbl
        if listed and any(w in listed for w in ("phishing", "malware", "botnet")) and "abused" not in listed:
            sigs.append(_sig("danger", -9, f"Listed by Spamhaus for {listed}", "The Spamhaus Domain Block List.", "spamhaus"))
        elif listed and "abused" not in listed:
            sigs.append(_sig("against", -3, f"Listed by Spamhaus for {listed}", "The Spamhaus Domain Block List.", "spamhaus"))
        elif listed:
            sigs.append(_sig("against", -1, f"Listed by Spamhaus as an {listed}", "A genuine site that has been misused.", "spamhaus"))
        elif why:
            problems.append(f"The Spamhaus block list could not say ({why}).")
        else:
            sigs.append(_sig("info", 0, "Not on the Spamhaus Domain Block List", "", "spamhaus"))
    if phish is True:
        sigs.append(_sig("danger", -9, "On OpenPhish's list of phishing sites", "A phishing address on this domain was reported.", "openphish"))
    elif isinstance(phish, Exception):
        problems.append(f"OpenPhish's list could not be read ({phish}).")
    if isinstance(mark, dict) and mark.get("mark"):
        if mark.get("current"):
            sigs.append(_sig("for", 2, f"Its logo in inboxes is backed by a mark certificate for {mark.get('organisation') or 'its owner'}",
                             f"BIMI, issued by {mark.get('issuer') or 'a certificate authority'} after checking the logo's trademark or use.", "dns"))  # fmt: skip
        else:
            sigs.append(_sig("info", 0, "Its logo's mark certificate has expired", f"Valid until {mark.get('until')}.", "dns"))
    elif bimi and isinstance(mark, Exception):
        problems.append(f"Its logo's mark certificate could not be read ({mark}).")
    if not official:
        engine = getattr(request.app.state, "engine", None)
        for other, org in await _officials(engine, domain):
            if how := T.lookalike(domain, other):
                sigs.append(_sig("against", -4, f"Looks like {org}'s official website, {other}", f"It is {how}.", "web", "web:" + other))
                break
        for org, dom, q in claims if isinstance(claims, list) else []:
            if dom == domain:
                continue
            how = T.lookalike(domain, dom)
            if how or (days is not None and days < 365):
                sigs.append(_sig("against", -4, f"Calls itself {org}, whose official website is {dom}", f"Wikidata names {dom}" + (f"; this is {how}." if how else "."),
                                 "wikidata", "wd:" + q))  # fmt: skip
            else:
                sigs.append(_sig("info", 0, f"Calls itself {org}; an organisation of that name has the website {dom}",
                                 "It may be a different organisation with the same name.", "wikidata", "wd:" + q))  # fmt: skip
            break
    level, words = T.verdict(sigs)
    head = "Is it the official site? " + T.VERDICTS[level]
    found = [G.finding("authenticity", head, words + ". Email protection does not count here: a copycat domain can have it too.", conf=VERDICT)]
    for sg in sorted(sigs, key=lambda x: -abs(int(x["weight"]))):
        found.append(G.finding("authenticity", sg["title"], sg["why"], conf=CHECK if sg["weight"] else None, under=head, subject=sg["subject"]))
    return found, problems


async def about_website(request: Any, domain: str, *, web: Any, site: Any, clients: Any, wd: Any = None) -> tuple[str, dict[str, Any], list[dict[str, Any]], list[str]]:
    """(name, props, findings, problems) for a website."""
    found: list[dict[str, Any]] = []
    problems: list[str] = []
    facts: list[tuple[str, str, str]] = []
    props: dict[str, Any] = {"url": "https://" + domain}

    # --- the home page (first: whether it is a business decides what is kept about its registrant) ---
    business = False
    h: dict[str, Any] | None = None
    if site is not None:
        try:
            h = await site.home("https://" + domain + "/")
            pg = N.page(h, domain)
            business = N.trades(h, pg)
            props["url"] = h.get("url") or props["url"]
            if pg["title"]:
                found.append(G.finding("website", "Home page: " + pg["title"], "", conf=HOME, url=h.get("url")))
            if pg["platform"]:
                found.append(G.finding("website", "Built with: " + ", ".join(pg["platform"]), pg.get("generator") or "", conf=HOME))
            if pg["services"]:
                found.append(G.finding("website", "Uses: " + ", ".join(pg["services"]), "Loaded by its home page.", conf=HOME))
            for i in pg["ids"]:
                found.append(G.finding("website", N.id_words(i), "Set up per owner: another site with the same id is run by the same people or agency.",
                                       conf=HOME))  # fmt: skip
                facts.append(("id", i, N.id_words(i)))
            for u in pg["social"]:
                found.append(G.finding("website", "Profile: " + u.split("://", 1)[1][:80], "Linked from its home page.", conf=HOME, url=u))
        except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
            problems.append(f"Its home page could not be read ({exc}).")

    # --- registration ---
    try:
        r = N.rdap(await web.rdap(domain)) if web is not None else {}
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        problems.append(f"The registry's record could not be read ({exc}).")
        r = {}
    if r.get("registered") or r.get("registrar"):
        bits = [f"expires {r['expires']}" if r.get("expires") else "", f"last changed {r['changed']}" if r.get("changed") else "",
                f"through {r['registrar']}" if r.get("registrar") else ""]  # fmt: skip
        found.append(G.finding("rdap", "Registered " + (r.get("registered") or "(date not given)"), "; ".join(b for b in bits if b),
                               conf=REGISTRY))  # fmt: skip
        props["registered"] = r.get("registered")
    number: str | None = None
    if org := r.get("registrant"):
        number = await _company(clients, org)
        found.append(G.finding("rdap", "Registrant: " + org, r.get("registrant_address") or "", conf=REGISTRY,
                               subject=("ch:" + number) if number else None))  # fmt: skip
        if number:
            found.append(G.finding("companies-house", f"Companies House number: {number}", "The registrant's name matches this company exactly.",
                                   conf=CH_MATCH, subject="ch:" + number))  # fmt: skip
        facts.append(("registrant", _norm(org), "registrant " + org))
        if r.get("registrant_address"):
            facts.append(("address", _norm(r["registrant_address"]), "registrant address " + r["registrant_address"]))
    elif r.get("registrant_private") and business and r.get("person_name"):
        # a person who trades through this website (a sole trader): their name, and the address the registry publishes,
        # are the link between their business's sites, so they are kept for that
        found.append(G.finding("rdap", "Registrant (trading through this website): " + r["person_name"], r.get("person_address") or "",
                               conf=REGISTRY))  # fmt: skip
        facts.append(("registrant", _norm(r["person_name"]), "registrant " + r["person_name"]))
        if r.get("person_address"):
            facts.append(("address", _norm(r["person_address"]), "registrant address " + r["person_address"]))
    elif r.get("registrant_private"):
        found.append(G.finding("rdap", "Registrant: a private person (not shown)", "Not a business website, so nothing is kept about them.",
                               conf=REGISTRY))  # fmt: skip
    elif r:
        found.append(G.finding("rdap", "Registrant: withheld by the registry", "", conf=REGISTRY))

    # --- DNS: email, protection, DNS host, hosting, verified services ---
    try:
        d = await web.dns(domain) if web is not None else {}
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        problems.append(f"Its DNS could not be read ({exc}).")
        d = {}
    if d:
        mx_hosts = [m.split(" ", 1)[1] for m in d.get("mx") or [] if " " in m]
        null_mx = mx_hosts == [""] or mx_hosts == ["."] or any(m.strip() in ("0 .", "0") for m in d.get("mx") or [])
        mail = N.provider(N.MAIL, mx_hosts)
        if null_mx:
            found.append(G.finding("dns", "Email: none (it says it receives no email)", "", conf=OWN_DNS))
        elif mail:
            found.append(G.finding("dns", "Email: " + ", ".join(mail), "Mail servers: " + ", ".join(mx_hosts[:4]), conf=NAMED_DNS))
        elif mx_hosts:
            found.append(G.finding("dns", "Email: its own or a smaller provider's servers", ", ".join(mx_hosts[:4]), conf=OWN_DNS))
        else:
            found.append(G.finding("dns", "Email: no mail servers named", "", conf=OWN_DNS))
        s, m = N.spf(d.get("txt") or []), N.dmarc(d.get("dmarc") or [])
        level, words = N.mail_grade(bool(mx_hosts), null_mx, s, m, d.get("dkim") or [], bool(d.get("mta_sts")), bool(d.get("tls_rpt")),
                                    bool(d.get("dnssec")))  # fmt: skip
        head = f"Email protection: {level}"
        found.append(G.finding("dns", head, words, conf=OWN_DNS))
        lines = [
            ("DMARC: " + (f"p={m['policy']}" + (f", {m['pct']}%" if m.get("pct", 100) != 100 else "") if m.get("present") else "none"),
             "; ".join(m.get("problems") or []) or "Enforced."),
            ("SPF: " + (s.get("all") or "none") if s.get("present") else "SPF: none", "; ".join(s.get("problems") or []) or "In order."),
            ("DKIM: " + (", ".join(d.get("dkim") or []) or "none found on the usual names"),
             "Signs its email." if d.get("dkim") else "A key may exist under a name not tried."),
            ("MTA-STS: " + ("yes" if d.get("mta_sts") else "no"), "Mail to it must be sent encrypted." if d.get("mta_sts") else ""),
            ("TLS reporting: " + ("yes" if d.get("tls_rpt") else "no"), ""),
            ("BIMI (logo in inboxes): " + ("yes" if d.get("bimi") else "no"), ""),
            ("DNSSEC: " + ("signed" if d.get("dnssec") else "not signed"), ""),
        ]
        for title, why in lines:
            found.append(G.finding("dns", title, why, conf=OWN_DNS, under=head))
        if s.get("senders"):
            found.append(G.finding("dns", "Sends email through: " + ", ".join(s["senders"]), "Named in its SPF record.", conf=NAMED_DNS))
        if dnsh := N.provider(N.DNSHOST, d.get("ns") or []):
            found.append(G.finding("dns", "DNS run by: " + ", ".join(dnsh), ", ".join((d.get("ns") or [])[:4]), conf=NAMED_DNS))
        verified = [n for t in d.get("txt") or [] for p, n in N.VERIFIED if t.lower().startswith(p)]
        if verified:
            found.append(G.finding("dns", "Has verified it uses: " + ", ".join(dict.fromkeys(verified)), "Proof-of-ownership records in its DNS.",
                                   conf=OWN_DNS))  # fmt: skip
        if d.get("ptr"):
            found.append(G.finding("dns", "Hosted at: " + d["ptr"][0], "The reverse name of its web server's address.", conf=NAMED_DNS))
        for c in d.get("caa") or []:
            if " issue " in f" {c} ":
                found.append(G.finding("dns", "Certificates only from: " + c.split('"')[1] if '"' in c else c, "CAA record.", conf=OWN_DNS))
                break

    # --- is it the official website of who it claims to be? ---
    official: list[dict[str, str]] = []
    if wd is not None:
        try:
            official = await wd.official_for(domain) if hasattr(wd, "official_for") else []
        except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
            problems.append(f"Wikidata could not be asked whose website it is ({exc}).")
    facts += [("official", o["id"], "owner " + o["label"]) for o in official]
    if web is not None:
        verdict, p = await authenticity(request, domain, web=web, wd=wd, home=h, r=r, number=number if r.get("registrant") else None,
                                        d=d, official=official)  # fmt: skip
        found = verdict + found
        problems += p

    # --- what it shares with other websites ---
    for s in await _remember(getattr(request.app.state, "engine", None), domain, facts):
        found.append(G.finding("web", f"Shares {s['shown']} with {s['domain']}", "Also seen on that website.", conf=SHARED,
                               subject="web:" + s["domain"]))  # fmt: skip
    return domain, props, found, problems
