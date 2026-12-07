"""Books, films, TV and music for Tell me about: Open Library (books; no key, CC0 data), TMDB (films and TV; a free
non-commercial key, credited to TMDB) and MusicBrainz (recordings; no key, one request a second, a User-Agent with a
contact). Every answer is kept for a day.

A person's or company's works are only ever read by the identifier Wikidata gives for them on these services (their Open
Library author id, TMDB person id, MusicBrainz artist id), never by searching their name: someone who shares the name is
never given another's work. Searching by words happens only when the user types a title, to offer works to choose from."""

from __future__ import annotations

import json
import logging
import re
from typing import Any, Self

import httpx

log = logging.getLogger(__name__)
UA = "world-assistant/1 (self-hosted home assistant; https://github.com/rpearson-dot/world-assistant)"
TTL_S = 86400
OL = "https://openlibrary.org"
TMDB = "https://api.themoviedb.org/3"
MB = "https://musicbrainz.org/ws/2"


class MediaError(Exception):
    pass


class _Base:
    NAME = "the service"

    def __init__(self, *, redis: Any = None, limiter: Any = None, transport: httpx.AsyncBaseTransport | None = None,
                 headers: dict[str, str] | None = None) -> None:  # fmt: skip
        self._redis, self._lim = redis, limiter
        self._c = httpx.AsyncClient(timeout=15.0, transport=transport, follow_redirects=True,
                                    headers={"User-Agent": UA, "Accept": "application/json", **(headers or {})})  # fmt: skip

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._c.aclose()

    async def _get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        key = "wa:subject:media:" + re.sub(r"[^A-Za-z0-9:/._=&?-]", "", url + "?" + "&".join(f"{k}={v}" for k, v in sorted((params or {}).items())))[:300]
        if self._redis is not None:
            try:
                raw = await self._redis.get(key)
                if raw:
                    return json.loads(raw)
            except Exception as exc:  # noqa: BLE001 - no cache is no problem
                log.info("media: cache not read: %s", exc)
        if self._lim:
            await self._lim.acquire()
        try:
            r = await self._c.get(url, params=params)
        except httpx.HTTPError as exc:
            raise MediaError(f"{self.NAME} could not be reached ({type(exc).__name__})") from exc
        if r.status_code == 404:
            return {}
        if r.status_code in (401, 403):
            raise MediaError(f"{self.NAME} refused the key (HTTP {r.status_code})")
        if r.status_code >= 400:
            raise MediaError(f"{self.NAME} answered HTTP {r.status_code}")
        try:
            d = r.json()
        except ValueError as exc:
            raise MediaError(f"{self.NAME} sent something that was not JSON") from exc
        if self._redis is not None:
            try:
                await self._redis.set(key, json.dumps(d), ex=TTL_S)
            except Exception as exc:  # noqa: BLE001 - no cache is no problem
                log.info("media: cache not written: %s", exc)
        return d


class OpenLibrary(_Base):
    NAME = "Open Library"

    async def author_works(self, olid: str, limit: int = 20) -> dict[str, Any]:
        return await self._get(f"{OL}/authors/{olid}/works.json", {"limit": limit})  # type: ignore[no-any-return]

    async def work(self, olid: str) -> dict[str, Any]:
        return await self._get(f"{OL}/works/{olid}.json")  # type: ignore[no-any-return]

    async def author(self, olid: str) -> dict[str, Any]:
        return await self._get(f"{OL}/authors/{olid}.json")  # type: ignore[no-any-return]

    async def isbn(self, isbn: str) -> dict[str, Any]:
        return await self._get(f"{OL}/isbn/{isbn}.json")  # type: ignore[no-any-return]

    async def search(self, q: str, limit: int = 3) -> dict[str, Any]:
        return await self._get(f"{OL}/search.json", {"q": q, "limit": limit, "fields": "key,title,author_name,first_publish_year"})  # type: ignore[no-any-return]


class Tmdb(_Base):
    NAME = "TMDB"

    def __init__(self, key: str, **kw: Any) -> None:
        # a v4 read access token is long and goes in the header; a v3 key is short and goes in the query
        self._v3 = key if len(key) < 60 else None
        super().__init__(headers=None if self._v3 else {"Authorization": "Bearer " + key}, **kw)

    async def _t(self, path: str, params: dict[str, Any] | None = None) -> Any:
        p = dict(params or {}, language="en-GB")
        if self._v3:
            p["api_key"] = self._v3
        d = await self._get(TMDB + path, p)
        return d

    async def person_credits(self, pid: str) -> dict[str, Any]:
        return await self._t(f"/person/{pid}/combined_credits")  # type: ignore[no-any-return]

    async def title(self, kind: str, tid: str) -> dict[str, Any]:
        return await self._t(f"/{kind}/{tid}", {"append_to_response": "credits,external_ids"})  # type: ignore[no-any-return]

    async def person_ids(self, pid: str) -> dict[str, Any]:
        return await self._t(f"/person/{pid}/external_ids")  # type: ignore[no-any-return]

    async def search(self, q: str) -> dict[str, Any]:
        return await self._t("/search/multi", {"query": q, "include_adult": "false"})  # type: ignore[no-any-return]


class MusicBrainz(_Base):
    NAME = "MusicBrainz"

    async def release_groups(self, mbid: str, limit: int = 25) -> dict[str, Any]:
        return await self._get(f"{MB}/release-group", {"artist": mbid, "fmt": "json", "limit": limit, "type": "album|ep"})  # type: ignore[no-any-return]
