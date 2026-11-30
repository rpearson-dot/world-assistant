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

from app.modules.buzz import spike as SP
from app.modules.buzz import store as S
from app.modules.buzz import tone as T
from app.modules.buzz.sources.bluesky.client import BlueskyError
from app.modules.buzz.sources.bluesky.normalise import link

log = logging.getLogger("wa.buzz")

WINDOW_H = 3  # how far back a poll reads
FLAG_QUIET_H = 3  # one flag per area in this long
MAX_LINKS = 5
HONEST = (
    "This is a rough count of posts on Bluesky that name the area, not a report of anything. Bluesky is a small share of "
    "local talk, an area's name can also be a surname or another place, and a spike can be a joke, a film or an old story."
)

_TRIM = re.compile(r"\s+(london boro(ugh)?|borough|district|city|county|council|co|\(b\)|\(d\))$|^(city of|royal borough of|london borough of)\s+", re.IGNORECASE)


def clean_name(raw: str) -> str:
    """'Epsom and Ewell District' -> 'Epsom and Ewell'. Repeated, since a name can carry a prefix and a suffix."""
    n = raw.strip()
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


def slot_counts(posts: list[dict[str, Any]], name: str, now: datetime, truncated: bool) -> tuple[dict[datetime, dict[str, int]], list[dict[str, Any]]]:
    """Posts naming the area, in 15-minute slots, and the incident posts of the last hour (their kinds and links).

    When the page was full the oldest slot is only partly read, so it is left out rather than counted low."""
    mine = [p for p in posts if T.mentions(p["text"], name)]
    cut = SP.slot_of(min((p["at"] for p in posts), default=now)) + timedelta(minutes=SP.SLOT_MIN) if truncated and posts else None
    out: dict[datetime, dict[str, int]] = {}
    hot: list[dict[str, Any]] = []
    hour_ago = now - timedelta(minutes=SP.SLOT_MIN * SP.RECENT_SLOTS)
    for p in mine:
        s = SP.slot_of(p["at"])
        if cut and s < cut:
            continue
        c = out.setdefault(s, {"n": 0, "incident": 0, "positive": 0, "negative": 0})
        c["n"] += 1
        kinds = T.incident_terms(p["text"])
        if kinds:
            c["incident"] += 1
            if p["at"] >= hour_ago:
                hot.append({"kinds": kinds, "uri": p["uri"]})
        else:  # a post about an incident is not unhappy for being about one
            t = T.tone(p["text"])
            if t == "positive":
                c["positive"] += 1
            elif t == "negative":
                c["negative"] += 1
    return out, hot


async def poll_area(engine: Any, bsky: Any, a: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    """Read one area, keep the counts, raise a flag if the last hour is unusual. Returns what was found."""
    now = now or datetime.now(UTC)
    try:
        posts = await bsky.search(f'"{a["name"]}"', now - timedelta(hours=WINDOW_H), 100)
    except BlueskyError as exc:
        async with engine.begin() as conn:
            await S.mark_polled(conn, a["key"], str(exc))
        return {"area": a["name"], "problem": str(exc)}
    slots, hot = slot_counts(posts, a["name"], now, truncated=len(posts) >= 100)
    flagged = None
    async with engine.begin() as conn:
        await S.save_slots(conn, a["key"], slots)
        await S.mark_polled(conn, a["key"], None)
        counts = {s: c["incident"] for s, c in (await S.slots(conn, a["key"], now)).items()}
        verdict = SP.assess(counts, now)
        if verdict["flagged"] and not await S.recent_flag(conn, a["key"], FLAG_QUIET_H):
            terms = [k for k, _ in Counter(k for h in hot for k in h["kinds"]).most_common(4)]
            links = [x for x in (link(h["uri"]) for h in hot) if x][:MAX_LINKS]
            fid = hashlib.sha1(f"{a['key']}|{now:%Y%m%d%H}|{now.hour // FLAG_QUIET_H}".encode(), usedforsecurity=False).hexdigest()[:20]
            await S.add_flag(conn, fid, a["key"], int(verdict["recent"]), float(verdict["usual"]), terms, links)
            flagged = {"terms": terms, "recent": verdict["recent"]}
    return {"area": a["name"], "posts": len(posts), "about_area": sum(c["n"] for c in slots.values()), "flagged": flagged}


async def read(engine: Any, key: str, now: datetime | None = None) -> dict[str, Any]:
    """What is kept for an area: the verdict on the last hour, how the posts read over a day, and the latest flag."""
    now = now or datetime.now(UTC)
    async with engine.connect() as conn:
        a = await S.area(conn, key)
        kept = await S.slots(conn, key, now)
        flag = await S.recent_flag(conn, key, 6)
    inc = {s: c["incident"] for s, c in kept.items()}
    verdict = SP.assess(inc, now)
    day = [c for s, c in kept.items() if s > now - timedelta(hours=24)]
    pos, neg = sum(c["positive"] for c in day), sum(c["negative"] for c in day)
    total = sum(c["n"] for c in day)
    mood = SP.share(pos, neg, total - pos - neg)
    return {"area": a, "verdict": verdict, "mood": mood, "posts_24h": total, "flag": flag}


def words(name: str, d: dict[str, Any]) -> str:
    a, v, m = d["area"], d["verdict"], d["mood"]
    if a and a.get("problem") and not d["posts_24h"]:
        return f"Social chatter for {name} is not available: {a['problem']}."
    if not d["posts_24h"] and not (a and a.get("polled_at")):
        return f"Watching {name} on Bluesky from now; nothing read yet."
    bits: list[str] = []
    if v["level"] == "unusual":
        what = ", ".join((d["flag"] or {}).get("terms") or []) or "an incident"
        bits.append(f"Unusual chatter about {what} in {name}: {v['recent']} posts in the last hour against about {v['usual']:g} usually. Unverified.")
    else:
        bits.append(f"Nothing unusual in what Bluesky is saying about {name}" + (" (still learning what is usual)." if v["learning"] else "."))
    if m["positive"] is None:
        bits.append(f"Too few posts ({m['n']} in a day) to say how people feel about it.")
    else:
        bits.append(f"Of {m['n']} posts in a day, about {m['positive']}% read glad and {m['negative']}% unhappy.")
    return " ".join(bits)


def sections(name: str, d: dict[str, Any]) -> list[dict[str, Any]]:
    v, out = d["verdict"], []
    if v["level"] == "unusual":
        items = [{"label": f"Post {i + 1}", "text": "Opens on Bluesky", "url": u} for i, u in enumerate((d["flag"] or {}).get("links") or [])]
        out.append({"title": "Possible incident", "text": f"{v['recent']} posts naming {name} about {', '.join((d['flag'] or {}).get('terms') or ['an incident'])} "
                                                           f"in the last hour; about {v['usual']:g} an hour is usual.", "items": items})
    out.append({"title": "How to read this", "text": HONEST, "items": []})
    return out
