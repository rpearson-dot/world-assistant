"""Bluesky post search.

With a handle and an app password (Settings, Bluesky: create one at bsky.app/settings/app-passwords; it can read and
post nothing the main password could not, and can be revoked on its own) the search runs on bsky.social with a session.
Without them it tries the public host, which has refused search at times, and says so when it does. The session token is
kept in Redis for 90 minutes so the poll job does not log in every time (Bluesky allows about 300 logins a day).
Errors never carry the password or a token.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from typing import Any, Self

import httpx

from app.modules.buzz.sources.bluesky.normalise import parse_posts, parse_profiles

AUTHED = "https://bsky.social"
PUBLIC = "https://api.bsky.app"
SESSION_KEY = "buzz:bsky:session"
SESSION_TTL_S = 90 * 60
LIMIT = 200  # requests
WINDOW_S = 300.0

log = logging.getLogger("wa.buzz")


class BlueskyError(Exception):
    pass


class Bluesky:
    def __init__(self, handle: str = "", app_password: str = "", *, redis: Any = None, limiter: Any = None,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:  # fmt: skip
        self._handle, self._pw = handle.strip().lstrip("@"), app_password.strip()
        self._redis, self._limiter = redis, limiter
        self._token: str | None = None
        self._c = httpx.AsyncClient(timeout=25.0, transport=transport, headers={"Accept": "application/json", "User-Agent": "world-assistant"})

    @property
    def signed_in_by_config(self) -> bool:
        return bool(self._handle and self._pw)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._c.aclose()

    async def _login(self) -> str:
        if self._redis is not None:
            try:
                got = await self._redis.get(SESSION_KEY)
                if got:
                    return str(json.loads(got)["t"])
            except Exception:  # noqa: BLE001 - a cache that is down must not stop the search
                log.debug("session cache unavailable")
        try:
            r = await self._c.post(f"{AUTHED}/xrpc/com.atproto.server.createSession", json={"identifier": self._handle, "password": self._pw})
        except httpx.HTTPError as exc:
            raise BlueskyError(f"Bluesky could not be reached to sign in ({type(exc).__name__})") from exc
        if r.status_code in (400, 401):
            raise BlueskyError("Bluesky refused the handle and app password: check them (an app password, not your main one)")
        if r.status_code >= 400:
            raise BlueskyError(f"Bluesky sign-in answered HTTP {r.status_code}")
        token = str((r.json() or {}).get("accessJwt") or "")
        if not token:
            raise BlueskyError("Bluesky sign-in did not return a session")
        if self._redis is not None:
            try:
                await self._redis.set(SESSION_KEY, json.dumps({"t": token}), ex=SESSION_TTL_S)
            except Exception:  # noqa: BLE001 - a cache that is down must not stop the search
                log.debug("session cache unavailable")
        return token

    async def _forget(self) -> None:
        self._token = None
        if self._redis is not None:
            try:
                await self._redis.delete(SESSION_KEY)
            except Exception:  # noqa: BLE001 - a cache that is down must not stop the search
                log.debug("session cache unavailable")

    async def search(self, q: str, since: datetime, limit: int = 100, until: datetime | None = None) -> list[dict[str, Any]]:
        """Newest posts matching q since a time: one page (Bluesky does not allow paging without signing in, and one is enough)."""
        params = {"q": q, "sort": "latest", "limit": min(max(limit, 1), 100), "since": since.strftime("%Y-%m-%dT%H:%M:%SZ")}
        if until is not None:
            params["until"] = until.strftime("%Y-%m-%dT%H:%M:%SZ")
        for attempt in (0, 1):
            headers: dict[str, str] = {}
            base = PUBLIC
            if self.signed_in_by_config:
                self._token = self._token or await self._login()
                headers["Authorization"] = f"Bearer {self._token}"
                base = AUTHED
            if self._limiter:
                await self._limiter.acquire()
            try:
                r = await self._c.get(f"{base}/xrpc/app.bsky.feed.searchPosts", params=params, headers=headers)
            except httpx.HTTPError as exc:
                raise BlueskyError(f"Bluesky could not be reached ({type(exc).__name__})") from exc
            if r.status_code in (400, 401) and self.signed_in_by_config and attempt == 0:
                body = r.text[:200]
                if "Expired" in body or "Invalid" in body or r.status_code == 401:
                    await self._forget()
                    continue
            if r.status_code == 403 and not self.signed_in_by_config:
                raise BlueskyError("Bluesky search needs a login: add bluesky_handle and bluesky_app_password in Settings")
            if r.status_code == 429:
                raise BlueskyError("Bluesky is limiting requests; it will try again at the next poll")
            if r.status_code >= 400:
                raise BlueskyError(f"Bluesky search answered HTTP {r.status_code}")
            try:
                return parse_posts(r.json())
            except ValueError as exc:
                raise BlueskyError("Bluesky sent something that was not JSON") from exc
        raise BlueskyError("Bluesky search failed after signing in again")

    async def profiles(self, dids: list[str]) -> list[dict[str, Any]]:
        """How established up to 25 accounts are (age, whether anything is filled in). Nothing else is read or kept."""
        if not dids:
            return []
        headers: dict[str, str] = {}
        base = PUBLIC
        if self.signed_in_by_config:
            self._token = self._token or await self._login()
            headers["Authorization"] = f"Bearer {self._token}"
            base = AUTHED
        if self._limiter:
            await self._limiter.acquire()
        try:
            r = await self._c.get(f"{base}/xrpc/app.bsky.actor.getProfiles", params=[("actors", d) for d in dids[:25]], headers=headers)
        except httpx.HTTPError as exc:
            raise BlueskyError(f"Bluesky could not be reached ({type(exc).__name__})") from exc
        if r.status_code >= 400:
            raise BlueskyError(f"Bluesky account lookup answered HTTP {r.status_code}")
        try:
            return parse_profiles(r.json())
        except ValueError as exc:
            raise BlueskyError("Bluesky sent something that was not JSON") from exc
