"""UK Parliament's Members API (no key; Open Parliament Licence v3.0): a Member of either House, by Parliament's own id.

Only ever asked for a member whose Wikidata item gives their parliament.uk member ID (P10428): never searched by a
person's name. What is read is their public role: house, seat, party, government and opposition posts, committees.
Contact details, addresses and the register of interests are not read."""

from __future__ import annotations

from typing import Any, Self

import httpx

BASE = "https://members-api.parliament.uk/api/Members/{}"
PAGE = "https://members.parliament.uk/member/{}/career"
UA = "world-assistant (self-hosted home assistant; https://github.com/rpearson-dot/world-assistant)"
CREDIT = "UK Parliament (Open Parliament Licence)"


class ParliamentError(Exception):
    pass


class Parliament:
    def __init__(self, *, limiter: Any = None, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._lim = limiter
        self._c = httpx.AsyncClient(timeout=15.0, transport=transport, headers={"User-Agent": UA, "Accept": "application/json"})

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._c.aclose()

    async def _get(self, url: str) -> Any:
        if self._lim:
            await self._lim.acquire()
        try:
            r = await self._c.get(url)
        except httpx.HTTPError as exc:
            raise ParliamentError(f"UK Parliament could not be reached ({type(exc).__name__})") from exc
        if r.status_code == 404:
            return {}
        if r.status_code >= 400:
            raise ParliamentError(f"UK Parliament answered HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError as exc:
            raise ParliamentError("UK Parliament sent something that was not JSON") from exc

    async def member(self, mid: str) -> dict[str, Any]:
        """{member, biography}: the Members API's own `value` of each (empty when there is no such member)."""
        if not str(mid).isdigit():
            raise ParliamentError("not a parliament.uk member ID")
        m = (await self._get(BASE.format(mid)) or {}).get("value") or {}
        bio = (await self._get(BASE.format(mid) + "/Biography") or {}).get("value") or {} if m else {}
        return {"member": m, "biography": bio}


def _year(d: Any) -> str:
    return str(d or "")[:10]


def _current(items: Any) -> list[dict[str, Any]]:
    return [i for i in (items or []) if isinstance(i, dict) and not i.get("endDate")]


def findings(mid: str, data: dict[str, Any]) -> list[dict[str, str]]:
    """[{title, text, url}] of a member's public role, current first, as the page and the summary show them. Only the first
    carries the member's page (the same page on each would make them one finding)."""
    m, bio = data.get("member") or {}, data.get("biography") or {}
    if not m:
        return []
    url = PAGE.format(mid)
    out: list[dict[str, str]] = []
    hm = m.get("latestHouseMembership") or {}
    status = hm.get("membershipStatus") or {}
    active = bool(status.get("statusIsActive"))
    commons = hm.get("house") == 1
    seat = str(hm.get("membershipFrom") or "")
    since = _year(hm.get("membershipStartDate"))
    if commons and seat:
        what = ("Member of Parliament for " if active else "Was Member of Parliament for ") + seat
    else:
        what = "Member of the House of Lords" if active else "Was a Member of the House of Lords"
    when = (f"since {since}" if since else "") if active else "–".join(x for x in (since, _year(hm.get("membershipEndDate"))) if x)
    if status.get("statusDescription") and status.get("statusDescription") != "Current Member":
        when = (when + "; " if when else "") + str(status["statusDescription"]).lower()
    out.append({"title": what, "text": when, "url": url})
    party = (m.get("latestParty") or {}).get("name")
    if party:
        out.append({"title": f"party: {party}", "text": "", "url": ""})
    for key, name in (("governmentPosts", "government post"), ("oppositionPosts", "opposition post"), ("otherPosts", "post")):
        for p in _current(bio.get(key))[:4]:
            out.append({"title": f"{name}: {p.get('name')}", "text": f"since {_year(p.get('startDate'))}" if p.get("startDate") else "", "url": ""})
    for c in _current(bio.get("committeeMemberships"))[:6]:
        out.append({"title": f"committee: {c.get('name')}", "text": f"since {_year(c.get('startDate'))}" if c.get("startDate") else "", "url": ""})
    return out
