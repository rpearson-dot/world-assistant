"""The Gazette's notice search feed (https://www.thegazette.co.uk/all-notices/notice/data.json): the official public
record's notices, Open Government Licence v3.0, no key.

Only the search feed is read. The Gazette's robots.txt disallows the per-notice data files to automated tools, and its
fair use policy asks for an identifiable User-Agent, at most 5 requests every 10 seconds, a crawl-delay of 10 seconds
(robots.txt), crawling only between 21:00 and 07:00, and respect for 429 with Retry-After. So: one request every 10
seconds across every World Assistant process (a Redis slot), the nightly sync at night, and at most one request when a
person asks about something.

Only company and place notices are kept. The licence does not cover personal data, and notices about people (personal
insolvency, deceased estates, partnerships, which name the partners, and Trustee Act notices) are dropped as they are
read. The submitter's name the feed carries (`f:name`, `f:familyName`) is never kept.
"""

from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import time
from datetime import datetime
from typing import Any

import httpx

from app.version import VERSION

log = logging.getLogger("wa.gazette")
BASE = "https://www.thegazette.co.uk"
FEED = BASE + "/all-notices/notice/data.json"
UA = f"WorldAssistant/{VERSION} (self-hosted home assistant; https://github.com/rpearson-dot/world-assistant)"
SLOT = "wa:gazette:slot"  # held for GAP_S after each request, by whichever process sent it
GAP_S = 10.0  # robots.txt Crawl-delay: 10
WAIT_KEY = "wa:gazette:retry_after"  # set from a 429's Retry-After: nothing is sent until then

# notice categories (the first two digits of a notice code)
PLACE = {15: "Transport", 16: "Planning", 18: "Environment", 19: "Water", 21: "Energy"}
COMPANY = {24: "Corporate insolvency", 26: "Companies", 28: "Societies"}
PEOPLE_CODES = {2604}  # Notices under the Trustee Act 1925: about people who have died


class GazetteError(Exception):
    pass


def category_of(code: int) -> int:
    return code // 100


def allowed(code: int) -> bool:
    """A company or place notice; never one about a person."""
    return code not in PEOPLE_CODES and category_of(code) in PLACE | COMPANY


def kind_of(code: int) -> str:
    return "place" if category_of(code) in PLACE else "company"


def _pairs(items: list[tuple[str, Any]]) -> dict[str, Any]:
    """JSON object hook: a key said twice (an entry's "geo:Point" can be) keeps every value, as a list."""
    out: dict[str, Any] = {}
    for k, v in items:
        if k == "geo:Point" and k in out:
            out[k] = (out[k] if isinstance(out[k], list) else [out[k]]) + [v]
        else:
            out[k] = v
    return out


def excerpt(content: Any, limit: int = 220) -> str:
    text = re.sub(r"<[^>]+>", " ", str(content or ""))
    text = " ".join(html.unescape(text).split())
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def _points(e: dict[str, Any]) -> list[tuple[float, float]]:
    raw = e.get("geo:Point")
    out = []
    for p in raw if isinstance(raw, list) else [raw] if raw else []:
        try:
            out.append((float(p["geo:lat"]), float(p["geo:long"])))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def parse(body: str) -> tuple[int, list[dict[str, Any]]]:
    """(total, notices) from a feed page: only allowed notices, each {id, code, category, title, published, excerpt,
    url, lat, lon, kind}. Never the submitter's name."""
    try:
        d = json.loads(body, object_pairs_hook=_pairs)
    except ValueError as exc:
        raise GazetteError("The Gazette sent something that is not JSON") from exc
    entries = d.get("entry") or []
    if isinstance(entries, dict):
        entries = [entries]
    out = []
    for e in entries:
        try:
            code = int(str(e.get("f:notice-code") or "0"))
        except ValueError:
            continue
        nid = str(e.get("id") or "").rsplit("/", 1)[-1]
        if not nid or not allowed(code):
            continue
        cat = e.get("category") or {}
        pts = _points(e)
        out.append({"id": nid, "code": code, "category": str((cat.get("@term") if isinstance(cat, dict) else cat) or ""),
                    "title": str(e.get("title") or "")[:200], "published": str(e.get("published") or "")[:19] or None,
                    "excerpt": excerpt(e.get("content")), "url": f"{BASE}/notice/{nid}", "kind": kind_of(code),
                    "lat": pts[0][0] if pts else None, "lon": pts[0][1] if pts else None})  # fmt: skip
    try:
        total = int(str(d.get("f:total") or len(out)))
    except ValueError:
        total = len(out)
    return total, out


def night(now: datetime) -> bool:
    """Inside the fair use policy's crawling hours, 21:00 to 07:00 UK time (`now` in UK time)."""
    return now.hour >= 21 or now.hour < 7


async def _take_slot(redis: Any) -> None:
    """Wait for the shared 10-second slot (and any Retry-After), then hold it. Without Redis, this process waits alone."""
    if redis is None:
        await asyncio.sleep(0)
        return
    while True:
        until = await redis.get(WAIT_KEY)
        if until and float(until) > time.time():
            await asyncio.sleep(min(60.0, float(until) - time.time()))
            continue
        if await redis.set(SLOT, "1", px=int(GAP_S * 1000), nx=True):
            return
        ttl = await redis.pttl(SLOT)
        await asyncio.sleep(max(0.2, (ttl or 1000) / 1000))


async def search(redis: Any, params: dict[str, Any], client: httpx.AsyncClient | None = None) -> tuple[int, list[dict[str, Any]]]:
    """One page of the feed for these parameters (categorycode, text, location-postcode-1, location-distance-1,
    start-publish-date, results-page-size, sort-by...). Raises GazetteError."""
    await _take_slot(redis)
    own = client is None
    client = client or httpx.AsyncClient(timeout=30.0, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        r = await client.get(FEED, params={"sort-by": "latest-date", **params})
    except httpx.HTTPError as exc:
        raise GazetteError(f"The Gazette did not answer ({type(exc).__name__})") from exc
    finally:
        if own:
            await client.aclose()
    if r.status_code == 429:
        wait = float(r.headers.get("Retry-After") or 600) if str(r.headers.get("Retry-After") or "").isdigit() else 600.0
        if redis is not None:
            await redis.set(WAIT_KEY, str(time.time() + wait), ex=int(wait) + 5)
        raise GazetteError(f"The Gazette asked World Assistant to wait {int(wait)} seconds (too many requests)")
    if r.status_code >= 400:
        raise GazetteError(f"The Gazette answered HTTP {r.status_code}")
    return parse(r.text)
