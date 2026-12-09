"""Gathering what is known about one subject, from the modules that hold it. Every source fails soft: a source that is
down or not set up becomes a line in `problems`, never an error, so the rest of the answer still arrives.

Rules for people: a person is shown only if they have an English Wikipedia article, only from the allowlisted Wikidata
properties and Wikipedia's own first sentences, with credit. No chatter lookup and no register lookup by a person's name."""

from __future__ import annotations

import logging
import re
from typing import Any

from app.confidence import rate
from app.modules.subject import graph as G
from app.modules.subject import resolve as R
from app.modules.subject.sources.wikidata import normalise as WN

log = logging.getLogger(__name__)

# Here parts that say something about what is going on around a place, and are official
PARTS = {"bus_disruptions", "roads", "floods", "power", "events", "overflows", "air"}
OFFICIAL = rate([(4, "an official or public-register source")])


def conf_of(c: Any) -> dict[str, Any] | None:
    if isinstance(c, dict):
        return c
    return {"level": str(c), "score": 0, "reasons": []} if c in ("low", "medium", "high") else None


def subject_of(it: dict[str, Any]) -> str | None:
    """The subject an item is, when it can be told about in turn: a company from its register link, a business from its
    lookup link (name, postcode and position)."""
    from urllib.parse import parse_qs, urlsplit

    if it.get("subject"):
        return str(it["subject"])
    more = str(it.get("more") or "")
    if more.startswith("/v1/enrich/company/"):
        sid = "ch:" + more.rsplit("/", 1)[-1].upper()
        return sid if R.CH.match(sid) else None
    if more.startswith("/v1/enrich/lookup?"):
        q = {k: v[0] for k, v in parse_qs(urlsplit(more).query).items()}
        try:
            return R.biz_id(q.get("name", ""), q.get("postcode"), float(q["lat"]), float(q["lon"]))
        except (KeyError, ValueError):
            return None
    return None


def from_sections(
    source: str, sections: list[dict[str, Any]], *, per_section: int = 8
) -> list[dict[str, Any]]:
    """Enrich-style sections ({title, text, items, conf}) as findings: the section, then each of its items."""
    out: list[dict[str, Any]] = []
    for s in sections:
        if s.get("title") == "Not available":
            continue
        out.append(G.finding(source, s["title"], s.get("graph_text") or s.get("text") or "", conf=conf_of(s.get("conf"))))  # a section can word itself differently here: its own text may point at a card the graph does not have
        for it in (s.get("items") or [])[:per_section]:
            out.append(G.finding(source, f"{it.get('label') or ''}".strip() or s["title"], it.get("text") or "",
                                 conf=conf_of(it.get("conf")) or conf_of(s.get("conf")), url=it.get("url"), under=s["title"],
                                 subject=subject_of(it)))  # fmt: skip
    return out


async def about_point(
    request: Any, lat: float, lon: float, clients: Any
) -> tuple[list[dict[str, Any]], list[str]]:
    """What the place modules know about a point: who is behind it, chatter, and the official signals around it."""
    from app.modules.buzz.buzz import here_answer
    from app.modules.enrich import profile as P
    from app.modules.here.here import gather

    engine = request.app.state.engine
    found: list[dict[str, Any]] = []
    problems: list[str] = []
    try:
        o = await P.place_profile(engine, clients, lat, lon)
        found += from_sections("enrich", P.place_sections(o))
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        log.warning("subject: place profile failed: %s", exc)
        problems.append("Who is behind the place could not be read.")
    try:
        d = await here_answer(request, lat, lon, None)
        found.append(
            G.finding(
                "buzz",
                "Talk on Bluesky" + (": unusual" if d.get("unusual") else ""),
                str(d.get("text") or "")[:400],
                conf=conf_of(d.get("confidence")),
            )
        )
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        log.warning("subject: chatter failed: %s", exc)
        problems.append("Social chatter could not be read.")
    try:
        g = await gather(request, lat, lon, want=set(PARTS), deadline=8.0)
        for p in g.get("parts", []):
            if p.get("ok") and not p.get("blank") and p.get("text"):
                found.append(
                    G.finding(
                        "here:" + p["part"],
                        p.get("title") or p["part"],
                        str(p["text"]),
                        conf=OFFICIAL,
                    )
                )
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        log.warning("subject: here parts failed: %s", exc)
        problems.append("The official signals around the place could not be read.")
    return found, problems


NEAR_OFFICE = "near its registered office"


def _postcode_of(address: Any) -> str | None:
    m = re.search(r"\b([A-Z]{1,2}\d[A-Z\d]? ?\d[A-Z]{2})\b", str(address or "").upper())
    return m[1] if m else None


async def about_company(
    request: Any, number: str, clients: Any
) -> tuple[str, dict[str, Any], list[dict[str, Any]], list[str]]:
    from app.geo import local_postcode
    from app.modules.enrich import profile as P

    engine = request.app.state.engine
    if not clients.ch:
        return number, {}, [], ["Companies House is not set up."]
    card = await P.company_card(engine, clients, number)
    name = card.get("name") or number
    card = {**card, "postcode": card.get("postcode") or _postcode_of(card.get("address"))}
    found = from_sections("companies-house", P.card_sections(card))
    pc = card.get("postcode")
    if pc:
        try:
            at = await local_postcode(engine, pc)
            if at:
                more, problems = await about_point(request, at.lat, at.lon, clients)
                found += [  # the line to the company says how it relates: "near its registered office"
                    {**f, "rel": NEAR_OFFICE}
                    for f in more
                    if f["source"] in ("buzz",) or f["source"].startswith("here:")
                ]
                return (
                    name,
                    {
                        "url": card.get("url"),
                        "status": card.get("status"),
                        "created": card.get("created"),
                    },
                    found,
                    problems,
                )
        except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
            log.warning("subject: registered office lookup failed: %s", exc)
    return (
        name,
        {"url": card.get("url"), "status": card.get("status"), "created": card.get("created")},
        found,
        [],
    )


async def about_business(
    request: Any, lat: float, lon: float, name: str, postcode: str, clients: Any
) -> tuple[str, dict[str, Any], list[dict[str, Any]], list[str]]:
    """A business near a place (a food hygiene entry): who is behind it, as the Here page's lookup finds it from its name
    and postcode (its Companies House entry, who owns the premises, a charity entry, the press)."""
    from app.modules.enrich import profile as P

    d = await P.business_lookup(request.app.state.engine, clients, name, postcode or None, lat, lon, None)
    props = {"lat": lat, "lon": lon, **({"postcode": postcode} if postcode else {})}
    return name, props, from_sections("enrich", d.get("sections") or []), list(d.get("problems") or [])


OWNED = rate([(3, "a Land Registry record"), (1, "matched by its company number, not its name")])


OWNED_BY_NAME = rate([(3, "a Land Registry record"), (-1, "matched by its exact registered name: the file gives the owner no number")])


def formal_names(name: str) -> list[str]:
    """The exact names a body made by charter or statute may hold land under, upper case as the file writes them:
    "BANK OF ENGLAND", "THE BANK OF ENGLAND", "THE GOVERNOR AND COMPANY OF THE BANK OF ENGLAND"."""
    n = " ".join(name.upper().split()).removeprefix("THE ")
    return list(dict.fromkeys([n, "THE " + n, "THE GOVERNOR AND COMPANY OF THE " + n, "GOVERNOR AND COMPANY OF THE " + n])) if len(n) >= 4 else []


async def owned_property(engine: Any, number: str, limit: int = 15, name: str | None = None) -> list[dict[str, Any]]:
    """The land and buildings registered to this company number in HM Land Registry's company-ownership file (CCOD), when
    it has been loaded. Matched by number (the file writes some without their leading zeros). A body made by charter or
    statute (an RC number, or none) is often in the file with no number: then by its exact registered name, among the
    titles whose owner has no number only, never a company's."""
    from sqlalchemy import text

    from app.modules.enrich.sources.landregistry.normalise import title_words

    if engine is None:
        return []
    nums = list(dict.fromkeys([number, number.lstrip("0")] if number.isdigit() else [number]))
    try:
        async with engine.connect() as conn:
            total = int((await conn.execute(text("SELECT count(*) FROM enrich_title WHERE company_no = ANY(:n)"), {"n": nums})).scalar() or 0)
            rows = (await conn.execute(text("SELECT title_no, dataset, tenure, address, postcode, owners, company_no, price, added_on FROM enrich_title "
                                            "WHERE company_no = ANY(:n) ORDER BY address LIMIT :l"), {"n": nums, "l": limit})).mappings().all()  # fmt: skip
            loaded = bool((await conn.execute(text("SELECT EXISTS (SELECT 1 FROM enrich_title WHERE dataset = 'ccod')"))).scalar())
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        log.info("subject: owned property not read: %s", exc)
        return []
    how, conf = "Registered to its company number", OWNED
    if not total and name and (number.upper().startswith("RC") or not number):
        names = formal_names(name)
        try:
            async with engine.connect() as conn:
                total = int((await conn.execute(text("SELECT count(*) FROM enrich_title WHERE (company_no IS NULL OR company_no = '') "
                                                      "AND upper(owners->0->>'name') = ANY(:names)"), {"names": names})).scalar() or 0)
                rows = (await conn.execute(text("SELECT title_no, dataset, tenure, address, postcode, owners, company_no, price, added_on FROM enrich_title "
                                                "WHERE (company_no IS NULL OR company_no = '') AND upper(owners->0->>'name') = ANY(:names) "
                                                "ORDER BY address LIMIT :l"), {"names": names, "l": limit})).mappings().all()  # fmt: skip
        except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
            log.info("subject: owned property by name not read: %s", exc)
        how, conf = "Registered to its exact name (the file gives no number for it)", OWNED_BY_NAME
    if not loaded:
        return [G.finding("land-registry", "Property it owns: not known here", "HM Land Registry's company-ownership file (CCOD) is not loaded: "
                          "the Modules page loads it (Enrichment).")]  # fmt: skip
    if not total:
        return [G.finding("land-registry", "Property it owns: none found", "HM Land Registry's company-ownership file lists "
                          "no land or buildings under this company number" + (" or its exact name" if conf is OWNED_BY_NAME else "") + " (some bodies own property under another name or a subsidiary).", conf=OWNED)]  # fmt: skip
    head = f"Property it owns (Land Registry): {total:,} title{'s' if total != 1 else ''}"
    found = [G.finding("land-registry", head, how + " in HM Land Registry's company-ownership file"
                       + (f"; the first {len(rows)} by address." if total > len(rows) else "."), conf=conf)]  # fmt: skip
    for t in rows:
        t = dict(t)
        label = t.get("address") or t["title_no"]
        found.append(G.finding("land-registry", label, title_words(t).removeprefix(label + ": ") + f" (title {t['title_no']})", conf=conf, under=head))
    return found


APPOINTED = rate([(4, "recorded on the public register"), (1, "found by the register's own id for this officer, not by name")])


async def about_officer(officer: str, clients: Any) -> tuple[str, dict[str, Any], list[dict[str, Any]], list[str]]:
    """A company officer, reached from a company's list: the companies the register says they serve or served, and
    nothing else (no other source, no search by name), each a company to open in turn. Current appointments first."""
    if not clients.ch:
        return officer, {}, [], ["Companies House is not set up."]
    from app.modules.enrich.profile import person_name

    try:
        d = await clients.ch.appointments(officer)
    except Exception as exc:  # noqa: BLE001 - say so rather than fail
        return officer, {}, [], [f"Companies House could not be asked ({exc})."]
    name = person_name(d.get("name") or "") or "An officer"
    items = sorted(d.get("items") or [], key=lambda a: (bool(a.get("resigned")), str(a.get("company"))))
    if not items:
        return name, {}, [], ["The register lists no appointments for this officer."]
    now = [a for a in items if not a.get("resigned")]
    head = f"Companies they serve: {len(now)} now, {len(items) - len(now)} before"
    url = f"https://find-and-update.company-information.service.gov.uk/officers/{officer}/appointments"
    found = [G.finding("companies-house", head, "Every appointment on the Companies House register under this officer's id"
                       + (f" (the first {len(items)} of {d['total']})." if d.get("total", 0) > len(items) else "."), conf=APPOINTED, url=url)]  # fmt: skip
    for a in items:
        when = f"since {a['appointed']}" if not a.get("resigned") else f"{a.get('appointed') or '?'} to {a['resigned']}"
        status = f", {a['status'].replace('-', ' ')}" if a.get("status") and a["status"] != "active" else ""
        found.append(G.finding("companies-house", a["company"], f"{a.get('role') or 'officer'}, {when}{status}", conf=APPOINTED, under=head,
                               subject="ch:" + a["number"] if R.CH.match("ch:" + a["number"]) else None))  # fmt: skip
    return name, {"url": url}, found, []


async def register_of(request: Any, number: str, clients: Any) -> list[dict[str, Any]]:
    """An organisation found on Wikidata with a Companies House number: who runs it and who controls it, from the
    register (its current directors and officers, and its people with significant control), and the number itself as a
    connection to follow. Wikidata names few company leaders; the register names them all. Directors are listed as the
    register lists them, not followed as people: private individuals are not profiled."""
    sid = "ch:" + number
    if not R.CH.match(sid):
        return []
    out = [G.finding("wikidata", f"Companies House number: {number}", "Recorded on Wikidata; select it for the register entry.",
                     conf=rate([(3, "a statement on Wikidata")]), subject=sid)]  # fmt: skip
    if not clients.ch:
        return out
    try:
        _, _, found, _ = await about_company(request, number, clients)
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        log.info("subject: register entry not read: %s", exc)
        return out
    return out + [f for f in found if f.get("rel") != NEAR_OFFICE]


async def module_sections(request: Any, typ: str, val: Any, name: str, props: dict[str, Any]) -> list[dict[str, Any]]:
    """What other modules know about the subject (the subject.sections point: The Gazette's notices, say), each module's
    sections as findings with their items under them. A company is passed by its Companies House number, a place by
    its position."""
    from app.modules import registry

    about: dict[str, Any] = {"name": name}
    if typ == "ch":
        about["ch_number"] = val
    elif props.get("ch_number_seen"):
        about["ch_number"] = props["ch_number_seen"]
    if props.get("lat") is not None and props.get("lon") is not None and "ch_number" not in about:
        about.update(lat=props["lat"], lon=props["lon"], postcode=props.get("postcode"))
    if len(about) == 1:
        return []
    kind = "organisation" if "ch_number" in about else "place"
    out: list[dict[str, Any]] = []
    for module_id, fn in registry.provided("subject.sections"):
        try:
            out += from_sections(module_id, await fn(request, kind, about))
        except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
            log.info("subject: %s sections not read: %s", module_id, exc)
    return out


async def about_charity(
    number: str, clients: Any
) -> tuple[str, dict[str, Any], list[dict[str, Any]], list[str]]:
    if not clients.cc:
        return number, {}, [], ["The Charity Commission is not set up."]
    d = await clients.cc.details(number)
    name = d.get("name") or number
    reg = rate([(4, "the Charity Commission register")])
    found = []
    bits = [
        x
        for x in (
            d.get("status"),
            ("registered " + d["registered"]) if d.get("registered") else None,
            d.get("type"),
        )
        if x
    ]
    found.append(
        G.finding(
            "charity-commission", "Registered charity", ", ".join(bits), conf=reg, url=d.get("url")
        )
    )
    if d.get("income") is not None:
        found.append(
            G.finding(
                "charity-commission",
                "Latest accounts",
                f"Income {d['income']}, spending {d.get('spending')}, year end {d.get('year_end')}.",
                conf=reg,
                url=d.get("url"),
            )
        )
    if d.get("insolvent") or d.get("in_administration"):
        found.append(
            G.finding(
                "charity-commission",
                "Insolvency flag",
                "The register marks it insolvent or in administration.",
                conf=reg,
                url=d.get("url"),
            )
        )
    try:
        for t in (await clients.cc.trustees(number))[:6]:
            found.append(
                G.finding(
                    "charity-commission",
                    "Trustee: " + t["name"],
                    "A trustee is a public role on the register.",
                    conf=reg,
                )
            )
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        log.info("subject: trustees failed: %s", exc)
    return name, {"url": d.get("url"), "status": d.get("status")}, found, []


BRANCH = rate([(2, "an OpenStreetMap place with this name"), (-1, "matched by name, so it may be a different business")])


async def branches(name: str, near: tuple[float, float] | None = None) -> list[dict[str, Any]]:
    """Other places with the same name on OpenStreetMap: several of them suggest a chain. Each links to Here for that place.
    Findings, or nothing when the map has fewer than two or cannot be asked."""
    from app.geo import search_places

    def core(x: str) -> str:
        return " ".join(w for w in ("".join(c for c in y if c.isalnum()) for y in x.lower().split()) if w and w != "the")

    want = core(name)
    if not want:
        return []
    try:
        hits = await search_places(name, near=near, limit=10)
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        log.info("subject: branches failed: %s", exc)
        return []
    same = [h for h in hits if core(h.label.split(",")[0]) == want]  # "The Ivy, Canary Wharf" is The Ivy; "Ivy House" is not
    if len(same) < 2:
        return []
    shown = same[:10]
    title = f"OpenStreetMap shows {len(shown)}{'+' if len(hits) >= 10 else ''} places called {name}"
    found = [G.finding("openstreetmap", title, "It may be a chain. This is what the map holds, not a count of branches: the company's own list is better.", conf=BRANCH)]
    for h in shown:
        found.append(G.finding("openstreetmap", f"Location: {h.label}", h.kind or "place", conf=BRANCH, url=f"/here?lat={h.lat:.5f}&lon={h.lon:.5f}"))
    return found


WIKI_COUNT = rate([(3, "Wikipedia's infobox, written by its editors"), (-1, "can be out of date")])
OWN_SITE = rate([(3, "the company's own website"), (-1, "read from the page's markup, which may list only some")])
OWN_LINK = rate([(2, "a link on the company's own website")])


def infobox_finding(box: dict[str, Any] | None, url: str | None) -> dict[str, Any] | None:
    if not box:
        return None
    n = f"{box['count']:,}" + ("+" if box.get("plus") else "")
    return G.finding("wikipedia", f"Locations (Wikipedia infobox): {n}" + (f" ({box['year']})" if box.get("year") else ""), "As written in the article's infobox.", conf=WIKI_COUNT, url=url)


def site_findings(r: dict[str, Any]) -> list[dict[str, Any]]:
    """What a company's own website lists: its branches (the count, then each), its page of locations, and any menu or services links."""
    from urllib.parse import urlparse

    host = urlparse(r["url"]).hostname or "its website"
    out: list[dict[str, Any]] = []
    br = r.get("branches") or []
    if br:
        out.append(G.finding("website", f"Locations listed on {host}: {len(br)}", "From the company's own pages (structured data), as it lists them.", conf=OWN_SITE, url=r.get("locations_page") or r["url"]))
        for b in br[:15]:
            where = ", ".join(x for x in (b.get("locality"), b.get("postcode")) if x)
            link = f"/here?lat={b['lat']:.5f}&lon={b['lon']:.5f}" if b.get("lat") is not None else b.get("url")
            out.append(G.finding("website", f"Location: {b['name']}" + (f", {where}" if where else ""), b.get("street") or "", conf=OWN_SITE, url=link))
    elif r.get("locations_page"):
        out.append(G.finding("website", f"Locations page on {host}", "The site has a page of locations but it does not list them in a form that can be read here: open it.", conf=OWN_LINK, url=r["locations_page"]))
    else:
        out.append(G.finding("website", f"No list of locations found on {host}", "Its pages have no structured list of branches and no locations page was found.", url=r["url"]))
    for m in r.get("menus") or []:
        out.append(G.finding("website", f"Menu or services: {m['text']}", "A link on the company's own website.", conf=OWN_LINK, url=m["url"]))
    return out


async def parliament_of(parl: Any, mid: str) -> list[dict[str, Any]]:
    """A Member of either House from Parliament itself (by the id Wikidata gives): seat, party, posts, committees."""
    from app.modules.subject.sources.parliament import client as PC

    try:
        rows = PC.findings(mid, await parl.member(mid))
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        log.info("subject: parliament not read: %s", exc)
        return []
    official = rate([(5, "UK Parliament's own record"), (1, "matched by the id Wikidata gives")])
    return [G.finding("parliament", r["title"], r["text"], conf=official, url=r["url"] or None) for r in rows]


def official_web(ent: dict[str, Any]) -> str | None:
    """Its official website (Wikidata P856), the first one that is a web address."""
    return next((str(c["value"]) for c in ent["claims"].get("P856", []) if str(c["value"]).startswith(("http://", "https://"))), None)


async def about_item(
    wd: Any, qid: str, site: Any = None, parl: Any = None, media: Any = None, markets: Any = None
) -> tuple[str, str, dict[str, Any], list[dict[str, Any]], list[str]]:
    """A Wikidata item: (name, kind, props, findings, problems). A human with no English Wikipedia article gives kind 'private' and nothing."""
    ent = await wd.entity(qid)
    kind = WN.kind_of(ent)
    name = ent["label"]
    if kind == "private":
        return name, kind, {}, [], ["Nothing is shown about private individuals."]
    labels = await wd.labels(WN.qids_in(ent, kind) + [q for q in ent["instance_of"][:5] if re.fullmatch(r"Q\d+", str(q))])
    base = [(3, "a statement on Wikidata")] + (
        [(1, "has an English Wikipedia article")] if ent.get("article") else []
    )
    found: list[dict[str, Any]] = []
    url = None
    if ent.get("article"):
        try:
            s = await wd.summary(ent["article"])
            if s.get("text"):
                url = s.get("url")
                found.append(
                    G.finding(
                        "wikipedia",
                        "Summary",
                        s["text"] + " (Wikipedia)",
                        conf=rate([(4, "Wikipedia article")]),
                        url=url,
                    )
                )
        except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
            log.info("subject: summary failed: %s", exc)
    for f in WN.facts(ent, kind, labels):
        when = f["when"] + (" (as recorded on Wikidata)" if f["what"] == "held by" else "")
        found.append(G.finding("wikidata", f"{f['what']}: {f['value']}", when.strip(), conf=rate(base),
                               subject=("wd:" + f["qid"]) if f.get("qid") else None))  # fmt: skip
    if kind == "person" and parl is not None and (mid := WN.parliament_id(ent)):
        found += await parliament_of(parl, mid)
    media_problems: list[str] = []
    if kind in ("person", "organisation"):  # what they made, or what is about them: only what a record ties to them
        from app.modules.subject import plan_media as PM

        more, media_problems = await PM.works_of(wd, media, {**ent, "id": qid}, kind)
        found += more
    elif kind == "work":
        from app.modules.subject import plan_media as PM

        more, media_problems = await PM.work_extras(media, ent)
        found += more
    types = [labels.get(q, q) for q in ent["instance_of"][:5]]
    if kind == "organisation" and types:
        found.insert(0, G.finding("wikidata", "Is a: " + ", ".join(types), "", conf=rate(base)))
    if ent["description"]:
        found.insert(0, G.finding("wikidata", ent["description"][:90], "", conf=rate(base)))
    if web := official_web(ent):  # the website as a subject of its own (whoever's it is): who runs it, its email, what it shares
        from app.modules.subject.sources.web.normalise import domain_of

        if dom := domain_of(web):
            found = [f for f in found if not f["title"].lower().startswith("website: http")]  # said once, as this link
            found.append(G.finding("wikidata", "Website: " + dom, "Its official website, as Wikidata records it. Open it for who registered "
                                   "it, its email protection and whether it is the official site.", conf=rate(base), url=web, subject="web:" + dom))  # fmt: skip
    if kind == "organisation":
        if ent.get("article"):
            try:
                if f := infobox_finding(await wd.infobox(ent["article"]), url):
                    found.append(f)
            except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
                log.info("subject: infobox failed: %s", exc)
        web = official_web(ent)
        if web and site is not None:
            try:
                found += site_findings(await site.read(web))
            except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
                log.info("subject: website not read: %s", exc)
                found.append(G.finding("website", "The company's website could not be read", str(exc)[:200], url=web))
        found += await branches(name, ent.get("coords"))
        from app.modules.subject.plan_company import company_markets

        more, p = await company_markets(wd, markets, ent={**ent, "id": qid})  # listed? where? its LEI and group
        found += more
        media_problems += p
    props: dict[str, Any] = {"url": url} if url else {}
    if ent.get("coords"):
        props["lat"], props["lon"] = ent["coords"]
    if kind == "organisation" and (num := WN.ch_number(ent)):
        props["ch_number"] = num  # build() adds the register's directors and controllers (it has the clients)
    return name, kind, props, found, media_problems


async def build(request: Any, sid: str, *, clients: Any, wd: Any, site: Any = None, parl: Any = None, web: Any = None,
                media: Any = None, markets: Any = None) -> dict[str, Any]:  # fmt: skip
    """The whole answer for one subject id: {id, kind, name, text, findings, nodes, edges, problems}."""
    parsed = R.parse(sid)
    if parsed is None:
        raise ValueError("That is not a subject id I know.")
    typ, val = parsed
    problems: list[str] = []
    props: dict[str, Any] = {}
    if typ == "place":
        lat, lon, name = val
        kind = "place"
        found, problems = await about_point(request, lat, lon, clients)
        props = {"lat": lat, "lon": lon}
    elif typ == "ch":
        kind = "organisation"
        name, props, found, problems = await about_company(request, val, clients)
        found += await owned_property(getattr(request.app.state, "engine", None), val, name=name)
        from app.modules.subject.plan_company import company_markets

        more, p = await company_markets(wd, markets, ch_number=val, link_item=True)  # listed? where? its LEI and group
        found += more
        problems += p
    elif typ == "officer":
        kind = "person"
        name, props, found, problems = await about_officer(val, clients)
    elif typ == "lei":
        from app.modules.subject.plan_company import about_lei

        kind = "organisation"
        name, props, found, problems = await about_lei(wd, markets, val)
    elif typ == "cc":
        kind = "organisation"
        name, props, found, problems = await about_charity(val, clients)
    elif typ == "biz":
        kind = "organisation"
        name, props, found, problems = await about_business(request, *val, clients)
    elif typ in ("isbn", "ol", "tmdb"):
        from app.modules.subject import plan_media as PM

        kind = "work"
        if media is None:
            name, props, found, problems = str(val), {}, [], ["Books, films and TV are not set up here."]
        elif typ == "tmdb":
            name, props, found, problems = await PM.about_title(media, *val)
        else:
            name, props, found, problems = await PM.about_book(media, typ, val)
    elif typ == "web":
        from app.modules.subject.plan_web import about_website

        kind = "website"
        name, props, found, problems = await about_website(request, val, web=web, site=site, clients=clients, wd=wd)
    else:
        name, kind, props, found, problems = await about_item(wd, val, site, parl, media, markets)
        if kind == "organisation" and (num := props.pop("ch_number", None)):
            found += await register_of(request, num, clients)
            found += await owned_property(getattr(request.app.state, "engine", None), num, name=name)
            props["ch_number_seen"] = num
        if kind == "private":
            return {
                "id": sid,
                "kind": kind,
                "name": name,
                "text": problems[0],
                "findings": [],
                "nodes": [],
                "edges": [],
                "problems": problems,
            }
        if kind == "place" and props.get("lat") is not None:
            more, p2 = await about_point(request, props["lat"], props["lon"], clients)
            found += more
            problems += p2
    found += await module_sections(request, typ, val, name, props)
    props.pop("ch_number_seen", None)
    found = G.merge_same(found)  # the same thing from two sources is one finding, the stronger for it
    linked = await existing(sid, typ, val) if typ in ("ch", "cc") else None
    g = G.build(sid, kind, name, found, subject_props=props, linked=linked)
    return {
        "id": sid,
        "kind": kind,
        "name": name,
        "text": G.summary(name, kind, found, problems),
        "findings": found,
        **g,
        "problems": problems,
    }


async def existing(sid: str, typ: str, val: str) -> dict[str, Any] | None:
    """The part of the existing graph directly related to a company: it, and what is linked to it. None if the graph is off."""
    from app.modules.graph import explore

    try:
        r = await explore.read(
            "MATCH (o:Organisation {id: $id})-[r]-(n) RETURN o, r, n LIMIT 25",
            id=("ch:" if typ == "ch" else "cc:") + val,
        )
    except Exception as exc:  # noqa: BLE001 - a source failing must not lose the others
        log.info("subject: graph not read: %s", exc)
        return None
    nodes = r.get("nodes") or []
    org = next(
        (
            n
            for n in nodes
            if n.get("label") == "Organisation"
            and n.get("id") == ("ch:" if typ == "ch" else "cc:") + val
        ),
        None,
    )
    return {"nodes": nodes, "edges": r.get("edges") or [], "same": [org["key"]] if org else []}
