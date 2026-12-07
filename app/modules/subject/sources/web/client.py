"""Reading a website's public footprint: its DNS records (asked directly, no third party), its registration (RDAP, the
registry's own record that replaced WHOIS: IANA's bootstrap file says which registry; Nominet for .uk) and its home page
(through the site reader: public addresses only, robots.txt obeyed). Each answer is kept for a day; nothing is scanned or
probed beyond what any visitor or mail server asks."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Self

import dns.asyncresolver
import dns.exception
import dns.flags
import dns.rdatatype
import dns.resolver
import dns.reversename
import httpx

from app.modules.subject.sources.web import normalise as N

log = logging.getLogger(__name__)
BOOTSTRAP = "https://data.iana.org/rdap/dns.json"
UA = "world-assistant (self-hosted home assistant; https://github.com/rpearson-dot/world-assistant)"
TTL_S = 86400


class WebError(Exception):
    pass


class Web:
    def __init__(self, *, redis: Any = None, limiter: Any = None, transport: httpx.AsyncBaseTransport | None = None,
                 resolver: Any = None) -> None:  # fmt: skip
        self._redis, self._lim = redis, limiter
        self._c = httpx.AsyncClient(timeout=15.0, transport=transport, follow_redirects=True,
                                    headers={"User-Agent": UA, "Accept": "application/rdap+json, application/json"})  # fmt: skip
        if resolver is None:
            resolver = dns.asyncresolver.Resolver()
            resolver.lifetime = 6.0
            resolver.use_edns(0, dns.flags.DO, 1232)  # ask for DNSSEC, so the AD flag says whether answers were validated
        self._dns = resolver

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
            log.info("web: cache not read: %s", exc)
            return None

    async def _keep(self, key: str, value: Any, ttl: int = TTL_S) -> None:
        if self._redis is None:
            return
        try:
            await self._redis.set(key, json.dumps(value), ex=ttl)
        except Exception as exc:  # noqa: BLE001 - no cache is no problem
            log.info("web: cache not written: %s", exc)

    async def _q(self, name: str, rtype: str) -> tuple[list[str], bool]:
        """(answers as text, validated by DNSSEC) for one DNS question; ([], False) when there is no such record."""
        try:
            ans = await self._dns.resolve(name, rtype, raise_on_no_answer=False)
        except (dns.resolver.NXDOMAIN, dns.resolver.NoNameservers, dns.exception.Timeout, dns.resolver.NoAnswer):
            return [], False
        except dns.exception.DNSException as exc:
            log.info("web: %s %s not answered: %s", name, rtype, exc)
            return [], False
        rrset = ans.rrset
        if rrset is None:
            return [], bool(ans.response.flags & dns.flags.AD)
        out = []
        for r in rrset:
            if rtype == "TXT":
                out.append(b"".join(r.strings).decode("utf-8", "replace"))
            elif rtype == "MX":
                out.append(f"{r.preference} {str(r.exchange).rstrip('.').lower()}")
            else:
                out.append(r.to_text().rstrip(".").lower())
        return out, bool(ans.response.flags & dns.flags.AD)

    async def dns(self, domain: str) -> dict[str, Any]:
        """The records that say who handles its email, how its email is protected, who runs its DNS, and where it is hosted."""
        key = "wa:subject:web:dns:" + domain
        if (hit := await self._cached(key)) is not None:
            return hit  # type: ignore[no-any-return]
        names = {"mx": (domain, "MX"), "txt": (domain, "TXT"), "ns": (domain, "NS"), "a": (domain, "A"), "aaaa": (domain, "AAAA"),
                 "www": ("www." + domain, "A"), "caa": (domain, "CAA"), "dmarc": ("_dmarc." + domain, "TXT"),
                 "mta_sts": ("_mta-sts." + domain, "TXT"), "tls_rpt": ("_smtp._tls." + domain, "TXT"),
                 "bimi": ("default._bimi." + domain, "TXT"), "ds": (domain, "DS")}  # fmt: skip
        got = await asyncio.gather(*(self._q(n, t) for n, t in names.values()))
        out: dict[str, Any] = {k: v[0] for k, v in zip(names, got, strict=True)}
        out["dnssec"] = bool(out["ds"])  # a DS record at the registry: the domain is signed
        sels = await asyncio.gather(*(self._q(f"{s}._domainkey.{domain}", "TXT") for s in N.DKIM_SELECTORS))
        out["dkim"] = [s for s, (txt, _) in zip(N.DKIM_SELECTORS, sels, strict=True) if any("p=" in t for t in txt)]
        ip = (out["a"] or out["www"] or [None])[0]
        out["ptr"] = []
        if ip:
            try:
                rev = dns.reversename.from_address(ip)
                out["ptr"], _ = await self._q(str(rev), "PTR")
            except Exception as exc:  # noqa: BLE001 - no reverse name is common
                log.info("web: no reverse name for %s: %s", ip, exc)
        await self._keep(key, out)
        return out

    async def rdap(self, domain: str) -> dict[str, Any]:
        """The registry's RDAP record for the domain ({} when the registry has none or does not offer RDAP)."""
        key = "wa:subject:web:rdap:" + domain
        if (hit := await self._cached(key)) is not None:
            return hit  # type: ignore[no-any-return]
        boot = await self._cached("wa:subject:web:rdap-bootstrap")
        if boot is None:
            boot = await self._get(BOOTSTRAP)
            await self._keep("wa:subject:web:rdap-bootstrap", boot, 7 * TTL_S)
        base = N.rdap_base(boot or {}, domain)
        if not base:
            return {}
        d = await self._get(base + "domain/" + domain)
        await self._keep(key, d or {})
        return d or {}

    async def _get(self, url: str) -> Any:
        if self._lim:
            await self._lim.acquire()
        try:
            r = await self._c.get(url)
        except httpx.HTTPError as exc:
            raise WebError(f"{url.split('/')[2]} could not be reached ({type(exc).__name__})") from exc
        if r.status_code == 404:
            return {}
        if r.status_code >= 400:
            raise WebError(f"{url.split('/')[2]} answered HTTP {r.status_code}")
        try:
            return r.json()
        except ValueError as exc:
            raise WebError("the registry sent something that was not JSON") from exc
