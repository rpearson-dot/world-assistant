"""Reading a website's public footprint: its DNS records (asked directly, no third party), its registration (RDAP, the
registry's own record that replaced WHOIS: IANA's bootstrap file says which registry; Nominet for .uk), its home page
(through the site reader: public addresses only, robots.txt obeyed), the certificate it presents (one TLS handshake, as any
browser makes), its logo's mark certificate (BIMI), when the Internet Archive first saw it, and whether it is on the
Spamhaus Domain Block List (asked through DNS) or OpenPhish's community list of phishing addresses. Each answer is kept for a
day or more; nothing is scanned or probed beyond what any visitor or mail server asks. Connections go to public addresses only."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import ssl
from collections.abc import Awaitable, Callable
from typing import Any, Self
from urllib.parse import urlsplit

import dns.asyncresolver
import dns.exception
import dns.flags
import dns.rdatatype
import dns.resolver
import dns.reversename
import httpx

from app.modules.subject.sources.web import normalise as N
from app.modules.subject.sources.web import trust as T

log = logging.getLogger(__name__)
BOOTSTRAP = "https://data.iana.org/rdap/dns.json"
WAYBACK = "https://web.archive.org/cdx/search/cdx"
OPENPHISH = "https://openphish.com/feed.txt"
DBL_ZONE = "dbl.spamhaus.org"
UA = "world-assistant (self-hosted home assistant; https://github.com/rpearson-dot/world-assistant)"
TTL_S = 86400


class WebError(Exception):
    pass


async def _handshake(ip: str, host: str) -> bytes:
    """The certificate (DER) a web server presents for `host`, checked as a browser checks it (SSLCertVerificationError if not)."""
    ctx = ssl.create_default_context()
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    _, writer = await asyncio.wait_for(asyncio.open_connection(ip, 443, ssl=ctx, server_hostname=host), 8.0)
    try:
        der = writer.get_extra_info("ssl_object").getpeercert(binary_form=True)
    finally:
        writer.close()
    return bytes(der or b"")


class Web:
    def __init__(self, *, redis: Any = None, limiter: Any = None, transport: httpx.AsyncBaseTransport | None = None,
                 resolver: Any = None, tls: Callable[[str, str], Awaitable[bytes]] | None = None) -> None:  # fmt: skip
        self._redis, self._lim = redis, limiter
        self._tls = tls or _handshake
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

    async def _public(self, host: str) -> list[str]:
        """The host's IPv4 addresses, all of them public, or WebError: a home server must never be made to reach its own network."""
        try:
            ips = [str(ipaddress.ip_address(host))]
        except ValueError:
            ips, _ = await self._q(host, "A")
        if not ips:
            raise WebError(f"{host} has no address")
        if not all(ipaddress.ip_address(i).is_global for i in ips):
            raise WebError(f"{host} is not at a public address")
        return ips

    async def cert(self, host: str) -> dict[str, Any]:
        """The certificate the site presents: {trusted, problem, organisation, issuer, level, from, until, names}."""
        key = "wa:subject:web:cert:" + host
        if (hit := await self._cached(key)) is not None:
            return hit  # type: ignore[no-any-return]
        ips = await self._public(host)
        try:
            der = await self._tls(ips[0], host)
            out = {"trusted": True, "problem": "", **T.cert_facts(der)}
        except ssl.SSLCertVerificationError as exc:
            out = {"trusted": False, "problem": str(exc.verify_message or exc.reason or "not trusted")}
        except (OSError, TimeoutError, ssl.SSLError) as exc:
            raise WebError(f"{host} did not offer a secure connection ({type(exc).__name__})") from exc
        await self._keep(key, out)
        return out

    async def mark(self, url: str) -> dict[str, Any]:
        """The BIMI mark certificate at this address: {mark, organisation, issuer, until, current}."""
        key = "wa:subject:web:mark:" + url[:200]
        if (hit := await self._cached(key)) is not None:
            return hit  # type: ignore[no-any-return]
        u = urlsplit(url)
        if u.scheme != "https" or not u.hostname or u.port not in (None, 443):
            raise WebError("the mark certificate is not at a plain https address")
        await self._public(u.hostname)
        if self._lim:
            await self._lim.acquire()
        try:
            async with self._c.stream("GET", url, follow_redirects=False) as r:
                if r.status_code != 200:
                    raise WebError(f"the mark certificate answered HTTP {r.status_code}")
                body = b""
                async for chunk in r.aiter_bytes():
                    body += chunk
                    if len(body) > 100_000:
                        break
        except httpx.HTTPError as exc:
            raise WebError(f"the mark certificate could not be read ({type(exc).__name__})") from exc
        try:
            out = T.mark_facts(body[:100_000])
        except ValueError as exc:
            raise WebError("the mark certificate could not be read") from exc
        await self._keep(key, out)
        return out

    async def first_seen(self, domain: str) -> str | None:
        """When the Internet Archive first saw the site (YYYY-MM-DD), or None."""
        key = "wa:subject:web:wayback:" + domain
        if (hit := await self._cached(key)) is not None:
            return hit.get("first")  # type: ignore[no-any-return]
        if self._lim:
            await self._lim.acquire()
        try:
            r = await self._c.get(WAYBACK, params={"url": domain, "output": "json", "limit": 1, "fl": "timestamp"})
        except httpx.HTTPError as exc:
            raise WebError(f"the Internet Archive could not be reached ({type(exc).__name__})") from exc
        if r.status_code >= 400:
            raise WebError(f"the Internet Archive answered HTTP {r.status_code}")
        try:
            rows = r.json()
        except ValueError:
            rows = []
        ts = str(rows[1][0]) if isinstance(rows, list) and len(rows) > 1 and rows[1] else ""
        first = f"{ts[:4]}-{ts[4:6]}-{ts[6:8]}" if len(ts) >= 8 and ts[:8].isdigit() else None
        await self._keep(key, {"first": first}, 7 * TTL_S)
        return first

    async def blocklist(self, domain: str) -> tuple[str | None, str | None]:
        """(what the Spamhaus Domain Block List has it listed for, why the list could not say)."""
        answers, _ = await self._q(f"{domain}.{DBL_ZONE}", "A")
        return T.dbl(answers)

    async def phishing(self, domain: str) -> bool:
        """Whether OpenPhish's community list has a phishing address on this domain (the list is kept for six hours)."""
        feed = await self._cached("wa:subject:web:openphish")
        if feed is None:
            if self._lim:
                await self._lim.acquire()
            try:
                r = await self._c.get(OPENPHISH, headers={"Accept": "text/plain"})
            except httpx.HTTPError as exc:
                raise WebError(f"OpenPhish could not be reached ({type(exc).__name__})") from exc
            if r.status_code >= 400:
                raise WebError(f"OpenPhish answered HTTP {r.status_code}")
            feed = r.text[:3_000_000]
            await self._keep("wa:subject:web:openphish", feed, 6 * 3600)
        return T.in_feed(str(feed), domain)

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
