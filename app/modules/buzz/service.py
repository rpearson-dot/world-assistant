"""Reading an area: poll Bluesky for its name, count and keep what is found, and say what it adds up to.

Only counts are kept. A post is read, counted (about the area, about an incident, glad, unhappy) and dropped, except that
the links of a handful of posts behind a flag are kept for two weeks so a flag can be checked by eye.
"""

from __future__ import annotations

import hashlib
import logging
import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.confidence import at_least
from app.modules.buzz import similar as SM
from app.modules.buzz import spike as SP
from app.modules.buzz import store as S
from app.modules.buzz import tone as T
from app.modules.buzz import trust
from app.modules.buzz.sources.bluesky.client import BlueskyError
from app.modules.buzz.sources.bluesky.normalise import link
from app.modules.buzz.sources.news import normalise as N
from app.modules.buzz.sources.news.client import NewsError

log = logging.getLogger("wa.buzz")

WINDOW_H = 3  # how far back a poll reads
FLAG_QUIET_H = 3  # one flag per area in this long
MAX_LINKS = 5
HONEST = (
    "This is a rough count of posts on Bluesky that name the area, not a report of anything. Bluesky is a small share of "
    "local talk, an area's name can also be a surname or another place, and a spike can be a joke, a film or an old story."
)

_TRIM = re.compile(r" (london boro(ugh)?|borough|district|city|county|council|co|\(b\)|\(d\))$|^(city of|royal borough of|london borough of) ", re.IGNORECASE)


def clean_name(raw: str) -> str:
    """'Epsom and Ewell District' -> 'Epsom and Ewell'. Repeated, since a name can carry a prefix and a suffix."""
    n = " ".join(raw.split())[:120]  # one space between words, so the pattern cannot backtrack over long runs
    for _ in range(3):
        m = _TRIM.sub("", n).strip()
        if m == n:
            break
        n = m
    return n


def key_of(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


async def find_area(engine: Any, lat: float, lon: float) -> str | None:
    """The council area a point is in, from Boundary-Line (district first, then county). None when it is not loaded."""
    try:
        async with engine.connect() as conn:
            row = (await conn.execute(
                text("SELECT name FROM boundary WHERE kind IN ('district', 'county') "
                     "AND ST_Intersects(geom, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)) "
                     "ORDER BY (kind = 'district') DESC LIMIT 1"), {"lat": lat, "lon": lon})).first()  # fmt: skip
    except DBAPIError:
        return None
    return clean_name(str(row[0])) if row and row[0] else None


def slot_counts(posts: list[dict[str, Any]], name: str, now: datetime, truncated: bool, drop_oldest: bool = True) -> tuple[dict[datetime, dict[str, int]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Posts naming the area, in 15-minute slots (posts, incident posts, different accounts, glad, unhappy, repeated wording), the
    incident posts of the last hour, and all the posts that named the area.

    When the page was full the oldest slot is only partly read, so it is left out rather than counted low."""
    mine = [{**p, "kinds": T.incident_terms(p["text"])} for p in posts if T.mentions(p["text"], name)]
    cut = None
    if truncated and posts and drop_oldest:
        cut = SP.slot_of(min(p["at"] for p in posts)) + timedelta(minutes=SP.SLOT_MIN)
    in_cluster: set[int] = {i for c in SM.clusters(mine) if len(c["accounts"]) >= 2 for i in c["posts"]}
    acc: dict[datetime, set[str]] = {}
    iacc: dict[datetime, set[str]] = {}
    out: dict[datetime, dict[str, int]] = {}
    hot: list[dict[str, Any]] = []
    hour_ago = now - timedelta(minutes=SP.SLOT_MIN * SP.RECENT_SLOTS)
    for i, p in enumerate(mine):
        s = SP.slot_of(p["at"])
        if cut and s < cut:
            continue
        c = out.setdefault(s, {"n": 0, "incident": 0, "positive": 0, "negative": 0, "accounts": 0, "incident_accounts": 0, "repeated": 0})
        c["n"] += 1
        acc.setdefault(s, set()).add(p["by"])
        if i in in_cluster:
            c["repeated"] += 1
        if p["kinds"]:
            c["incident"] += 1
            iacc.setdefault(s, set()).add(p["by"])
            if p["at"] >= hour_ago:
                hot.append(p)
        else:  # a post about an incident is not unhappy for being about one
            t = T.tone(p["text"])
            if t == "positive":
                c["positive"] += 1
            elif t == "negative":
                c["negative"] += 1
    for s, c in out.items():
        c["accounts"], c["incident_accounts"] = len(acc.get(s, ())), len(iacc.get(s, ()))
    return out, hot, mine


def spike_counts(kept: dict[datetime, dict[str, int]]) -> dict[datetime, int]:
    """What the unusual-hour test counts: different accounts talking about an incident, so one account posting ten times is one."""
    return {s: (c.get("incident_accounts") or (c["incident"] if not c.get("accounts") else 0)) for s, c in kept.items()}


BACKFILL_DAYS = 28


async def backfill_step(engine: Any, bsky: Any, a: dict[str, Any], now: datetime, pages: int = 6) -> dict[str, Any]:
    """Read a few more pages of an area's history, working backwards from now, and say where it has got to. Each page starts on a
    slot boundary so a slot is never counted half. Returns {done, until}; a refusal leaves it for the next poll."""
    if a.get("backfilled_at"):
        return {"done": True}
    goal = a.get("backfill_goal") or now - timedelta(days=BACKFILL_DAYS)
    until = a.get("backfill_until") or now
    done = False
    for _ in range(pages):
        if until <= goal:
            done = True
            break
        try:
            posts = await bsky.search(f'"{a["name"]}"', goal, 100, until=until)
        except BlueskyError:
            break
        full = len(posts) >= 100
        one_slot = len({SP.slot_of(p["at"]) for p in posts}) <= 1
        slots, _hot, _mine = slot_counts(posts, a["name"], now, truncated=full, drop_oldest=not one_slot)
        async with engine.begin() as conn:
            await S.save_slots(conn, a["key"], slots)
        if not full or not posts:
            until, done = goal, True
            break
        until = SP.slot_of(min(p["at"] for p in posts))
    async with engine.begin() as conn:
        await S.set_backfill(conn, a["key"], goal, until, done)
    return {"done": done, "until": until}


async def _news(news: Any, name: str, now: datetime) -> dict[str, int] | None:
    """News pieces naming the area in the last three hours, and how many are about an incident; None when it could not be asked."""
    if news is None:
        return None
    items: list[dict[str, Any]] = []
    ok = False
    for coro in (news.gdelt(name), news.guardian(name, now - timedelta(hours=6))):
        try:
            items += await coro
            ok = True
        except NewsError as exc:
            log.info("news check for %s: %s", name, exc)
    return N.summary(items, now - timedelta(hours=3)) if ok else None


async def _alert(engine: Any, a: dict[str, Any], fid: str, verdict: dict[str, Any], conf: dict[str, Any], terms: list[str], accounts: int, now: datetime) -> None:
    """Write what an alert would be to the log, and send it if this area has alerts on (or a trip to it is under way) and the
    confidence is at least medium. At most two a day per area. Alerts say 'unverified' and never claim an incident."""
    from app import notify

    would = at_least(conf, "medium")
    trip = bool(a.get("arrive_by") and a["arrive_by"] > now)
    sent, why = False, "shadow: this area's alerts are not switched on"
    if not would:
        why = "confidence too low to alert"
    elif a.get("notify") or trip:
        async with engine.connect() as conn:
            n_today = await S.sent_today(conn, a["key"], now)
        if n_today >= 2:
            why = "two alerts already sent for this area in the last day"
        else:
            kinds = ", ".join(terms) or "an incident"
            body = (f"{a['name']}: unusual talk of {kinds} on Bluesky ({accounts} accounts in the last hour, confidence {conf['level']}). "
                    f"Unverified: {conf['reasons'][0] if conf['reasons'] else ''}")  # fmt: skip
            r = await notify.send(engine, "chatter", f"chatter:{fid}", f"Unusual chatter in {a['name']}", body, tags=["warning"], now=now)
            sent, why = bool(r.get("sent")), "sent" if r.get("sent") else str(r.get("why") or "not sent")
    async with engine.begin() as conn:
        await S.add_alert(conn, fid, a["key"], int(verdict["recent"]), float(verdict["usual"]), conf["level"], conf["reasons"], terms, would, sent, why, now)


async def _ready(engine: Any, a: dict[str, Any]) -> None:
    from app import notify

    r = await notify.send(engine, "chatter", f"chatter-ready:{a['key']}", f"Watching {a['name']}",
                          f"Social chatter for {a['name']} has read {BACKFILL_DAYS} days of history and is now watching for unusual talk. "
                          "Alerts stay off until you switch them on for this area.")  # fmt: skip
    if r.get("sent") or r.get("why") in ("switched off", "sent before"):
        async with engine.begin() as conn:
            await S.set_ready_sent(conn, a["key"])


async def poll_area(engine: Any, bsky: Any, a: dict[str, Any], now: datetime | None = None, news: Any = None, backfill_pages: int = 6) -> dict[str, Any]:
    """Read one area, keep the counts, raise a flag if the last hour is unusual (with a confidence), and log or send an alert.
    Also reads some more of the area's history until it has four weeks. Returns what was found."""
    now = now or datetime.now(UTC)
    try:
        posts = await bsky.search(f'"{a["name"]}"', now - timedelta(hours=WINDOW_H), 100)
    except BlueskyError as exc:
        async with engine.begin() as conn:
            await S.mark_polled(conn, a["key"], str(exc))
        return {"area": a["name"], "problem": str(exc)}
    slots, hot, mine = slot_counts(posts, a["name"], now, truncated=len(posts) >= 100)
    flagged = None
    async with engine.begin() as conn:
        await S.save_slots(conn, a["key"], slots)
        await S.mark_polled(conn, a["key"], None)
        kept = await S.slots(conn, a["key"], now)
        verdict = SP.assess(spike_counts(kept), now)
        quiet = not await S.recent_flag(conn, a["key"], FLAG_QUIET_H, now) if verdict["flagged"] else False
    if verdict["flagged"] and quiet:
        flagged = await _raise_flag(engine, bsky, news, a, now, verdict, hot, mine)
    bf = await backfill_step(engine, bsky, a, now, backfill_pages)
    if bf.get("done") and not a.get("ready_sent"):
        await _ready(engine, {**a, "ready_sent": False})
    return {"area": a["name"], "posts": len(posts), "about_area": sum(c["n"] for c in slots.values()), "flagged": flagged,
            "backfill": "done" if bf.get("done") else "reading"}  # fmt: skip


async def _raise_flag(engine: Any, bsky: Any, news: Any, a: dict[str, Any], now: datetime, verdict: dict[str, Any], hot: list[dict[str, Any]],
                      mine: list[dict[str, Any]]) -> dict[str, Any]:  # fmt: skip
    terms = [k for k, _ in Counter(k for h in hot for k in h["kinds"]).most_common(4)]
    links = [x for x in (link(h["uri"]) for h in hot) if x][:MAX_LINKS]
    accounts = len({h["by"] for h in hot})
    incident_posts = [p for p in mine if p["kinds"]]
    cl = SM.clusters(incident_posts)
    top = cl[0] if cl else None
    signs = None
    if top and len(top["accounts"]) >= 4 and bsky is not None and hasattr(bsky, "profiles"):
        try:
            signs = SM.account_signs(await bsky.profiles(sorted(top["accounts"])[:25]), now)
        except BlueskyError:
            signs = None
    lab = SM.label(top, signs)
    in_hot = {id(h) for h in hot}
    repeated_hot = sum(1 for c in cl if len(c["accounts"]) >= 2 for i in c["posts"] if id(incident_posts[i]) in in_hot)
    share = repeated_hot / len(hot) if hot else 0.0
    nws = await _news(news, a["name"], now)
    conf = trust.flag_confidence(accounts=accounts, history_hours=float(verdict["hours_of_history"]), learning=bool(verdict["learning"]), name=a["name"],
                                 repeated_share=share, label=lab.get("level"), news=nws)  # fmt: skip
    signals = {"accounts": accounts, "label": lab, "repeated_share": round(share, 2), "news": nws, "phrases": SM.phrases(mine, skip=a["name"]),
               "basis": verdict.get("basis")}  # fmt: skip
    fid = hashlib.sha1(f"{a['key']}|{now:%Y%m%d%H}|{now.hour // FLAG_QUIET_H}".encode(), usedforsecurity=False).hexdigest()[:20]
    async with engine.begin() as conn:
        await S.add_flag(conn, fid, a["key"], int(verdict["recent"]), float(verdict["usual"]), terms, links, conf, signals, now)
    await _alert(engine, a, fid, verdict, conf, terms, accounts, now)
    return {"terms": terms, "recent": verdict["recent"], "confidence": conf["level"]}


async def read(engine: Any, key: str, now: datetime | None = None) -> dict[str, Any]:
    """What is kept for an area: the verdict on the last hour, how the posts read over a day, and the latest flag."""
    now = now or datetime.now(UTC)
    async with engine.connect() as conn:
        a = await S.area(conn, key)
        kept = await S.slots(conn, key, now)
        flag = await S.recent_flag(conn, key, 6, now)
    verdict = SP.assess(spike_counts(kept), now)
    day = [c for s, c in kept.items() if s > now - timedelta(hours=24)]
    pos, neg = sum(c["positive"] for c in day), sum(c["negative"] for c in day)
    total = sum(c["n"] for c in day)
    mood = SP.share(pos, neg, total - pos - neg)
    return {"area": a, "verdict": verdict, "mood": mood, "posts_24h": total, "flag": flag}


def _conf_words(c: dict[str, Any] | None) -> str:
    return f" Confidence {c['level']}." if c else ""


def words(name: str, d: dict[str, Any]) -> str:
    a, v, m = d["area"], d["verdict"], d["mood"]
    if a and a.get("problem") and not d["posts_24h"]:
        return f"Social chatter for {name} is not available: {a['problem']}."
    if not d["posts_24h"] and not (a and a.get("polled_at")):
        return f"Watching {name} on Bluesky from now; nothing read yet."
    bits: list[str] = []
    f = d["flag"] or {}
    if v["level"] == "unusual":
        what = ", ".join(f.get("terms") or []) or "an incident"
        sig = f.get("signals") or {}
        n = sig.get("accounts") or v["recent"]
        bits.append(f"Unusual chatter about {what} in {name}: {n} accounts posting in the last hour against about {v['usual']:g} posts usually. "
                    f"Unverified.{_conf_words(d.get('confidence') or f.get('confidence'))}")  # fmt: skip
        lab = SM.describe(sig.get("label") or {})
        if lab:
            bits.append(lab[0].upper() + lab[1:] + ".")
    else:
        learn = " (still learning what is usual)" if v["learning"] else ""
        bits.append(f"Nothing unusual in what Bluesky is saying about {name}{learn}.")
    if m["positive"] is None:
        bits.append(f"Too few posts ({m['n']} in a day) to say how people feel about it.")
    else:
        bits.append(f"Of {m['n']} posts in a day, about {m['positive']}% read glad and {m['negative']}% unhappy.")
    if a and not a.get("backfilled_at"):
        bits.append("Still reading its history, so 'usual' is rough for now.")
    return " ".join(bits)


def sections(name: str, d: dict[str, Any]) -> list[dict[str, Any]]:
    v, out = d["verdict"], []
    f = d["flag"] or {}
    sig = f.get("signals") or {}
    conf = d.get("confidence") or f.get("confidence")
    if v["level"] == "unusual":
        items = [{"label": f"Post {i + 1}", "text": "Opens on Bluesky", "url": u} for i, u in enumerate(f.get("links") or [])]
        out.append({"title": "Possible incident", "text": f"{sig.get('accounts') or v['recent']} accounts naming {name} about {', '.join(f.get('terms') or ['an incident'])} "
                                                           f"in the last hour; about {v['usual']:g} posts an hour is usual ({v.get('basis')}).", "items": items})  # fmt: skip
        if conf:
            out.append({"title": f"Confidence: {conf['level']}", "text": "Why:", "items": [{"label": "", "text": r} for r in conf["reasons"]]})
        lab = (sig.get("label") or {}).get("level")
        if lab or sig.get("phrases"):
            its = [{"label": "", "text": SM.describe(sig["label"])}] if lab else []
            its += [{"label": "Repeated phrase", "text": f"'{ph['phrase']}' from {ph['accounts']} accounts"} for ph in sig.get("phrases") or []]
            out.append({"title": "Repeated wording", "text": "Seen in the posts behind this. It says how they were posted, not who is behind them or whether they are true.", "items": its})
        if d.get("official"):
            out.append({"title": "Also reported officially", "text": "Transport, roads, flood or power sources near here:", "items": [{"label": o["title"], "text": o["text"]} for o in d["official"]]})
        elif sig.get("news") is not None:
            nws = sig["news"]
            out.append({"title": "News coverage", "text": f"{nws['n']} news pieces naming {name} in the last three hours, {nws['incident']} about an incident. News can lag."})
    out.append({"title": "How to read this", "text": HONEST, "items": []})
    return out
