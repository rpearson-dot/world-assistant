"""Wikidata and Wikipedia reads (no key; a descriptive User-Agent is asked for). Errors never carry more than the status."""

from __future__ import annotations

from typing import Any, Self

import httpx

from app.modules.subject.sources.wikidata import normalise as N

API = "https://www.wikidata.org/w/api.php"
ENTITY = "https://www.wikidata.org/wiki/Special:EntityData/{}.json"
WIKI_API = "https://en.wikipedia.org/w/api.php"
SUMMARY = "https://en.wikipedia.org/api/rest_v1/page/summary/{}"
UA = "world-assistant (self-hosted home assistant; https://github.com/rpearson-dot/world-assistant)"


class WikidataError(Exception):
    pass


class Wikidata:
    def __init__(
        self, *, limiter: Any = None, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._lim = limiter
        self._c = httpx.AsyncClient(
            timeout=20.0,
            transport=transport,
            headers={"User-Agent": UA, "Accept": "application/json"},
        )

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._c.aclose()

    async def _get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        if self._lim:
            await self._lim.acquire()
        try:
            r = await self._c.get(url, params=params)
        except httpx.HTTPError as exc:
            raise WikidataError(f"Wikidata could not be reached ({type(exc).__name__})") from exc
        if r.status_code == 404:
            return {}
        if r.status_code >= 400:
            raise WikidataError(f"Wikidata answered HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError as exc:
            raise WikidataError("Wikidata sent something that was not JSON") from exc

    async def search(self, q: str, limit: int = 6) -> list[dict[str, Any]]:
        d = await self._get(
            API,
            {
                "action": "wbsearchentities",
                "search": q,
                "language": "en",
                "uselang": "en",
                "format": "json",
                "limit": limit,
                "type": "item",
            },
        )
        return N.parse_search(d)

    async def entity(self, qid: str) -> dict[str, Any]:
        return N.parse_entity(await self._get(ENTITY.format(qid)), qid)

    async def labels(self, ids: list[str]) -> dict[str, str]:
        if not ids:
            return {}
        d = await self._get(
            API,
            {
                "action": "wbgetentities",
                "ids": "|".join(ids[:40]),
                "props": "labels",
                "languages": "en",
                "format": "json",
            },
        )
        return N.parse_labels(d)

    async def statements_naming(self, qid: str, props: list[str], limit: int = 40) -> dict[str, Any]:
        """The items with a statement naming `qid` under any of `props` (works they wrote, directed, developed, published,
        or that are about them): {QID: entity with labels, descriptions and claims}. Found by Wikidata's own index of
        statements, then read back, so only a real statement counts (the caller checks which)."""
        q = "haswbstatement:" + "|".join(f"{p}={qid}" for p in props)
        d = await self._get(API, {"action": "query", "list": "search", "srsearch": q, "srnamespace": 0, "srlimit": limit, "format": "json"})
        ids = [str(h.get("title")) for h in ((d or {}).get("query") or {}).get("search") or [] if str(h.get("title", "")).startswith("Q")]
        if not ids:
            return {}
        e = await self._get(API, {"action": "wbgetentities", "ids": "|".join(ids[:limit]), "props": "labels|descriptions|claims",
                                  "languages": "en", "format": "json"})  # fmt: skip
        return dict((e or {}).get("entities") or {})

    async def infobox(self, title: str) -> dict[str, Any] | None:
        """The number of locations in a Wikipedia article's infobox (only the article's lead section is read), or None."""
        d = await self._get(WIKI_API, {"action": "parse", "page": title, "prop": "wikitext", "section": 0, "redirects": 1, "format": "json", "formatversion": 2})
        text = ((d or {}).get("parse") or {}).get("wikitext")
        return N.parse_locations(text) if isinstance(text, str) else None

    async def summary(self, title: str) -> dict[str, str]:
        return N.parse_summary(await self._get(SUMMARY.format(title.replace(" ", "_"))))
