"""Companies as legal entities and as listed shares.

GLEIF (api.gleif.org): the Legal Entity Identifier register. No key, free, CC0 data. A company is read by its LEI or by its
registration number with the register's country (never by name), with the parent it reports and its subsidiaries. Kept a day.

Share prices: Alpha Vantage (a free key: 25 requests a day, covers the London Stock Exchange as TICKER.LON) or Twelve Data (a
free key covers US exchanges only; paid plans cover more). A quote is kept 15 minutes, so a key goes a long way. Prices are
delayed and are shown as that, never as advice. Errors never carry the key."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Self

import httpx

from app.modules.subject.sources.markets import normalise as N

log = logging.getLogger(__name__)
UA = "world-assistant (self-hosted home assistant; https://github.com/rpearson-dot/world-assistant)"
GLEIF = "https://api.gleif.org/api/v1"
ALPHA = "https://www.alphavantage.co/query"
TWELVE = "https://api.twelvedata.com/quote"
DAY_S = 86400
QUOTE_S = 15 * 60
LEI = re.compile(r"^[A-Z0-9]{18}\d{2}$")


class MarketsError(Exception):
    pass


class _Base:
    NAME = "the service"

    def __init__(self, *, redis: Any = None, limiter: Any = None, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._redis, self._lim = redis, limiter
        self._c = httpx.AsyncClient(timeout=15.0, transport=transport, headers={"User-Agent": UA, "Accept": "application/json"})

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._c.aclose()

    async def _cached(self, key: str) -> Any:
        if self._redis is None:
            return None
        try:
            raw = await self._redis.get(key)
            return json.loads(raw) if raw else None
        except Exception as exc:  # noqa: BLE001 - no cache is no problem
            log.info("markets: cache not read: %s", exc)
            return None

    async def _keep(self, key: str, value: Any, ttl: int) -> None:
        if self._redis is None:
            return
        try:
            await self._redis.set(key, json.dumps(value), ex=ttl)
        except Exception as exc:  # noqa: BLE001 - no cache is no problem
            log.info("markets: cache not written: %s", exc)

    async def _get(self, url: str, params: dict[str, Any]) -> Any:
        if self._lim:
            await self._lim.acquire()
        try:
            r = await self._c.get(url, params=params)
        except httpx.HTTPError as exc:
            raise MarketsError(f"{self.NAME} could not be reached ({type(exc).__name__})") from exc
        if r.status_code == 404:
            return {}
        if r.status_code >= 400:
            raise MarketsError(f"{self.NAME} answered HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError as exc:
            raise MarketsError(f"{self.NAME} sent something that was not JSON") from exc


class Gleif(_Base):
    NAME = "GLEIF"

    async def _read(self, path: str, params: dict[str, Any] | None = None) -> Any:
        key = "wa:subject:gleif:" + path + "?" + "&".join(f"{k}={v}" for k, v in sorted((params or {}).items()))
        if (hit := await self._cached(key)) is not None:
            return hit
        d = await self._get(GLEIF + path, params or {})
        await self._keep(key, d or {}, DAY_S)
        return d or {}

    async def record(self, lei: str) -> dict[str, Any]:
        """The entity with this LEI ({} when there is none)."""
        if not LEI.match(lei):
            return {}
        return N.gleif_entity((await self._read("/lei-records/" + lei)).get("data") or {})

    async def by_number(self, number: str, country: str = "GB") -> dict[str, Any]:
        """The entity registered under this company number in this country ({} when it has no LEI)."""
        if not re.fullmatch(r"[A-Za-z0-9./ -]{1,30}", number) or not re.fullmatch(r"[A-Z]{2}", country):
            return {}
        d = await self._read("/lei-records", {"filter[entity.registeredAs]": number, "filter[entity.jurisdiction]": country,
                                              "page[size]": 2})  # fmt: skip
        rows = [N.gleif_entity(x) for x in d.get("data") or []]
        rows = [r for r in rows if r.get("lei")]
        return rows[0] if len(rows) == 1 else {}

    async def parent(self, lei: str, which: str = "direct") -> dict[str, Any]:
        """Its direct or ultimate parent, as it reports to GLEIF ({} when it reports none)."""
        if not LEI.match(lei) or which not in ("direct", "ultimate"):
            return {}
        return N.gleif_entity((await self._read(f"/lei-records/{lei}/{which}-parent")).get("data") or {})

    async def children(self, lei: str, size: int = 10) -> tuple[list[dict[str, Any]], int]:
        """(its direct subsidiaries, the first `size` of them; how many there are)."""
        if not LEI.match(lei):
            return [], 0
        d = await self._read(f"/lei-records/{lei}/direct-children", {"page[size]": size})
        total = int((((d.get("meta") or {}).get("pagination") or {}).get("total")) or 0)
        return [N.gleif_entity(x) for x in d.get("data") or []], total


class Prices(_Base):
    """A delayed quote from whichever price service has a key and covers the exchange."""

    NAME = "the price service"

    def __init__(self, *, alpha_key: str = "", twelve_key: str = "", **kw: Any) -> None:
        super().__init__(**kw)
        self._alpha, self._twelve = alpha_key, twelve_key

    @property
    def ready(self) -> bool:
        return bool(self._alpha or self._twelve)

    async def quote(self, ticker: str, mic: str) -> dict[str, Any]:
        """{price, change, change_pct, currency, at, source, symbol} or {} when no service with a key covers it."""
        if not re.fullmatch(r"[A-Za-z0-9.\-]{1,12}", ticker) or not re.fullmatch(r"[A-Z0-9]{4}", mic):
            return {}
        key = f"wa:subject:quote:{mic}:{ticker.upper()}"
        if (hit := await self._cached(key)) is not None:
            return hit  # type: ignore[no-any-return]
        order = ["twelve", "alpha"] if mic in N.US else ["alpha", "twelve"]
        problem = ""
        for who in order:
            try:
                q = await (self._from_twelve(ticker, mic) if who == "twelve" else self._from_alpha(ticker, mic))
            except MarketsError as exc:
                problem = str(exc)
                continue
            if q:
                await self._keep(key, q, QUOTE_S)
                return q
        if problem:
            raise MarketsError(problem)
        return {}

    async def _from_alpha(self, ticker: str, mic: str) -> dict[str, Any]:
        suffix = N.ALPHA_SUFFIX.get(mic)
        if not self._alpha or suffix is None:
            return {}
        self.NAME = "Alpha Vantage"
        d = await self._get(ALPHA, {"function": "GLOBAL_QUOTE", "symbol": ticker.upper() + suffix, "apikey": self._alpha})
        if isinstance(d, dict) and (d.get("Note") or d.get("Information")):
            raise MarketsError("Alpha Vantage's daily allowance is used up (25 a day on a free key)")
        return N.alpha_quote(d, mic)

    async def _from_twelve(self, ticker: str, mic: str) -> dict[str, Any]:
        if not self._twelve:
            return {}
        self.NAME = "Twelve Data"
        d = await self._get(TWELVE, {"symbol": ticker.upper(), "mic_code": mic, "apikey": self._twelve})
        if isinstance(d, dict) and d.get("status") == "error":
            code = int(d.get("code") or 0)
            if code == 429:
                raise MarketsError("Twelve Data's allowance is used up for now")
            return {}  # not on this key's plan (a free key covers US exchanges only), or not found
        return N.twelve_quote(d, mic)
