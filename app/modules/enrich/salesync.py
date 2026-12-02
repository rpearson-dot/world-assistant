"""Fetching HM Land Registry's Price Paid Data (what properties sold for) without downloading it by hand.

The yearly files are public (Open Government Licence), need no key and sit on one host. A load fetches the last ten calendar
years, oldest first: a year already loaded is left alone, except this year and last, which are fetched again when the
copy is over 25 days old (a yearly file is brought up to date as sales are registered and corrected). Each file goes through
`sales.import_file` (batches of 5,000, each its own transaction, so one that stops halfway carries on when run again).

Only that one host is ever fetched, only over HTTPS, and a file larger than MAX_BYTES is refused.
"""

from __future__ import annotations

import asyncio
import logging
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import text

from app import jobs
from app.modules.enrich import sales as SL

log = logging.getLogger("wa.enrich")
HOST = "price-paid-data.publicdata.landregistry.gov.uk"
YEARS = 10
MAX_BYTES = 1_000_000_000
FILE_SECONDS = 1800  # the whole download of one file
STALE_DAYS = 25  # this year's and last year's file are fetched again after this long


class PricePaidError(Exception):
    pass


def url_for(year: int) -> str:
    return f"https://{HOST}/pp-{year}.csv"


def wanted(now: datetime | None = None, years: int = YEARS) -> list[int]:
    """The years to hold, oldest first."""
    y = (now or datetime.now(UTC)).year
    return list(range(y - years + 1, y + 1))


def due(year: int, loaded: dict[str, str], now: datetime | None = None) -> bool:
    """Does this year's file need fetching? Never loaded: yes. This year or last: when the copy is old. Older: no."""
    now = now or datetime.now(UTC)
    when = loaded.get(str(year))
    if not when:
        return True
    if year < now.year - 1:
        return False
    try:
        age = now - datetime.strptime(when, "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
    except ValueError:
        return True
    return age.days >= STALE_DAYS


async def download(url: str, dest: Path, *, transport: httpx.AsyncBaseTransport | None = None) -> int:
    """Stream one file to `dest`. Refuses any address but the Price Paid host over HTTPS, and a file that is too large."""
    u = urlparse(url)
    if u.scheme != "https" or u.hostname != HOST:
        raise PricePaidError("only the Land Registry's price paid host is fetched, over HTTPS")
    size = 0
    try:
        async with asyncio.timeout(FILE_SECONDS):
            async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, read=300.0), transport=transport, follow_redirects=False) as c, c.stream("GET", url) as r:
                if r.status_code == 404:
                    raise PricePaidError("the Land Registry has no such file (yet)")
                if r.status_code >= 400:
                    raise PricePaidError(f"the Land Registry answered {r.status_code}")
                with dest.open("wb") as f:
                    async for chunk in r.aiter_bytes(1 << 20):
                        size += len(chunk)
                        if size > MAX_BYTES:
                            raise PricePaidError("the file is larger than expected: not loaded")
                        f.write(chunk)
    except httpx.HTTPError as exc:
        raise PricePaidError(f"the Land Registry could not be reached ({type(exc).__name__})") from exc
    except TimeoutError as exc:
        raise PricePaidError("the download took too long") from exc
    return size


async def _years_loaded(engine: Any) -> dict[str, str]:
    state = await SL.loaded(engine)
    v = state.get("years")
    return {str(k): str(x) for k, x in v.items()} if isinstance(v, dict) else {}


async def _remember(engine: Any, year: int) -> None:
    async with engine.begin() as conn:
        state = await SL._state(conn)
        years = state.get("years") if isinstance(state.get("years"), dict) else {}
        years[str(year)] = time.strftime("%Y-%m-%d %H:%M", time.gmtime())
        state["years"] = years
        await SL._put(conn, state)


async def sync(
    engine: Any,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    now: datetime | None = None,
    years: list[int] | None = None,
) -> dict[str, Any]:
    """{year: {"loaded": ..., "added": n} | {"current": ...} | {"problem": words}}. One year failing does not stop the rest."""
    out: dict[str, Any] = {}
    async with engine.connect() as lock:  # a second fetch (the weekly job and the button) is refused while one runs
        got = (await lock.execute(text("SELECT pg_try_advisory_lock(hashtext('enrich_load:sales'))"))).scalar()
        if not got:
            return {"problem": "a price paid fetch is already running"}
        try:
            have = await _years_loaded(engine)
            for year in years or wanted(now):
                if not due(year, have, now):
                    out[str(year)] = {"current": f"pp-{year}.csv"}
                    continue
                try:
                    with tempfile.TemporaryDirectory() as d:
                        path = Path(d) / f"pp-{year}.csv"
                        await jobs.say(engine, f"{year}: downloading")
                        log.info("price paid %s: downloading", year)
                        size = await download(url_for(year), path, transport=transport)
                        log.info("price paid %s: downloaded %s MB", year, size // (1 << 20))
                        await jobs.say(engine, f"{year}: loading")
                        done = await SL.import_file(engine, path)
                    await _remember(engine, year)
                    out[str(year)] = {"loaded": f"pp-{year}.csv", "added": done["added"], "deleted": done["deleted"], "seconds": done["seconds"]}
                except (PricePaidError, ValueError, OSError) as exc:
                    log.warning("price paid %s: %s", year, exc or type(exc).__name__)
                    out[str(year)] = {"problem": str(exc) or type(exc).__name__}
        finally:
            await lock.execute(text("SELECT pg_advisory_unlock(hashtext('enrich_load:sales'))"))
    return out
