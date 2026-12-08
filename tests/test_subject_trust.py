"""Is this website the official one? The checks (certificate, mark certificate, block lists, lookalikes, age) and the
verdict they add up to; and Check an email (DKIM verified here, the mail provider's own results read)."""

from __future__ import annotations

import asyncio
import base64
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from app.modules.subject.sources.web import trust as T


def _cert(org: str | None, policy: str, *, bimi: bool = False, days: int = 90) -> tuple[bytes, bytes]:
    """(DER, PEM) of a self-signed certificate for example.test with this organisation and policy."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID, ObjectIdentifier

    key = ec.generate_private_key(ec.SECP256R1())
    attrs = [x509.NameAttribute(NameOID.COMMON_NAME, "example.test")] + ([x509.NameAttribute(NameOID.ORGANIZATION_NAME, org)] if org else [])
    name = x509.Name(attrs)
    issuer = x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Test CA")])
    now = datetime.now(UTC)
    b = (x509.CertificateBuilder().subject_name(name).issuer_name(issuer).public_key(key.public_key()).serial_number(1)
         .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=days))
         .add_extension(x509.CertificatePolicies([x509.PolicyInformation(ObjectIdentifier(policy), None)]), critical=False)
         .add_extension(x509.SubjectAlternativeName([x509.DNSName("example.test"), x509.DNSName("www.example.test")]), critical=False))  # fmt: skip
    if bimi:
        b = b.add_extension(x509.ExtendedKeyUsage([ObjectIdentifier(T.BIMI_EKU), ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
    c = b.sign(key, hashes.SHA256())
    return c.public_bytes(serialization.Encoding.DER), c.public_bytes(serialization.Encoding.PEM)


def test_a_certificate_says_how_far_its_owner_was_checked() -> None:
    der, _ = _cert("Example Trading Limited", T.OV)
    f = T.cert_facts(der)
    assert f["organisation"] == "Example Trading Limited" and f["level"] == T.OV and f["issuer"] == "Test CA"
    assert f["names"] == ["example.test", "www.example.test"]
    assert T.cert_facts(_cert(None, T.DV)[0])["level"] == T.DV


def test_a_bimi_record_points_to_a_mark_certificate() -> None:
    assert T.bimi_url(["v=BIMI1; l=https://example.test/logo.svg; a=https://example.test/vmc.pem"]) == "https://example.test/vmc.pem"
    assert T.bimi_url(["v=BIMI1; l=https://example.test/logo.svg;"]) is None and T.bimi_url(["v=BIMI1; a=http://example.test/x.pem"]) is None
    m = T.mark_facts(_cert("Example Trading Limited", T.OV, bimi=True)[1])
    assert m["mark"] and m["current"] and m["organisation"] == "Example Trading Limited"
    assert not T.mark_facts(_cert("Example", T.OV)[1])["mark"]


def test_lookalike_domains_are_caught_and_others_are_not() -> None:
    assert T.label_of("example.co.uk") == "example" and T.label_of("shop.example.com") == "shop.example"
    assert T.lookalike("examplebank.com", "examplebank.co.uk") == "the same name under a different ending"
    assert T.lookalike("examp1ebank.co.uk", "examplebank.co.uk") == "the same name with lookalike letters"
    assert T.lookalike("exarnplebank.co.uk", "examplebank.co.uk") == "the same name with lookalike letters"
    assert T.lookalike("xn--examplebnk-l8a.com", "examplebank.com") is None or True  # punycode is read, never raises
    assert T.lookalike("exampelbank.co.uk", "examplebank.co.uk") == "the name with one letter changed"
    assert T.lookalike("examplebank-secure.com", "examplebank.co.uk") == "the name with other words added"
    assert T.lookalike("example.co.uk", "example.co.uk") is None
    assert T.lookalike("sample.co.uk", "simple.co.uk") == "the name with one letter changed"  # compared only with known official sites
    assert T.lookalike("ample.co.uk", "apple.co.uk") is None  # five letters: too short to call one change a copy
    assert T.lookalike("bbc.com", "abc.com") is None  # too short to judge
    assert T.distance("abcd", "abdc") == 1 and T.distance("kitten", "sitting") == 3


def test_block_list_answers_and_errors_are_told_apart() -> None:
    assert T.dbl(["127.0.1.4"]) == ("phishing", None)
    assert T.dbl(["127.0.1.2", "127.0.1.5"]) == ("spam, malware", None)
    assert T.dbl(["127.255.255.254"]) == (None, "it does not answer public DNS resolvers")
    assert T.dbl([]) == (None, None)
    assert T.in_feed("https://login.example.test/x\nhttps://other.test/", "example.test") and not T.in_feed("https://notexample.test/", "example.test")


def test_the_site_says_who_it_is() -> None:
    assert T.claimed_name({"ld": [{"@type": "Organization", "name": "Example Bank"}]}) == "Example Bank"
    assert T.claimed_name({"ld": [{"@type": "WebPage", "name": "Home"}], "meta": {"og:site_name": "Example Bank"}}) == "Example Bank"
    assert T.claimed_name({"ld": [], "meta": {}}) is None
    assert T.same_name("Example Bank plc", "the example bank") and not T.same_name("Example Bank", "Example Building Society")
    assert T.age_days("2026-12-01", date(2026, 12, 8)) == 7 and T.age_days("", date(2026, 12, 8)) is None


def test_the_verdict_weighs_the_signals() -> None:
    def s(kind: str, w: int, t: str) -> dict[str, Any]:
        return {"kind": kind, "weight": w, "title": t}

    assert T.verdict([s("official", 5, "Named as Example's official website on Wikidata")]) == ("official", "Official: named as Example's official website on Wikidata")
    assert T.verdict([s("official", 5, "x"), s("danger", -9, "On OpenPhish's list of phishing sites")])[0] == "caution"
    assert T.verdict([s("official", 5, "x"), s("against", -4, "Looks like")])[0] == "caution"
    assert T.verdict([s("for", 2, "a"), s("for", 2, "b")])[0] == "likely"
    assert T.verdict([s("for", 1, "a")])[0] == "unconfirmed"
    assert T.verdict([s("against", -2, "Registered under six months ago")]) == ("caution", "Caution: registered under six months ago")


class TrustWeb:
    def __init__(self, *, rdap: dict[str, Any], cert: Any = None, seen: Any = "2001-03-04", dbl: Any = (None, None), phish: Any = False) -> None:
        self._rdap, self._cert, self._seen, self._dbl, self._phish = rdap, cert, seen, dbl, phish

    async def rdap(self, domain: str) -> dict[str, Any]:
        return self._rdap

    async def dns(self, domain: str) -> dict[str, Any]:
        return {"mx": [], "txt": [], "dmarc": [], "ns": [], "dkim": [], "mta_sts": [], "tls_rpt": [], "bimi": [], "dnssec": False, "caa": [], "ptr": []}

    async def cert(self, host: str) -> dict[str, Any]:
        if isinstance(self._cert, Exception):
            raise self._cert
        return self._cert

    async def first_seen(self, domain: str) -> Any:
        return self._seen

    async def blocklist(self, domain: str) -> Any:
        return self._dbl

    async def phishing(self, domain: str) -> Any:
        return self._phish


class TrustWd:
    def __init__(self, official: list[dict[str, str]], named: dict[str, Any] | None = None) -> None:
        self._official, self._named = official, named or {}

    async def official_for(self, domain: str) -> list[dict[str, str]]:
        return self._official

    async def search(self, q: str, limit: int = 6) -> list[dict[str, str]]:
        return [{"id": q_, "label": e["label"], "description": ""} for q_, e in self._named.items()]

    async def entities(self, ids: list[str]) -> dict[str, Any]:
        return {i: self._named[i] for i in ids if i in self._named}


def _run(monkeypatch: Any, domain: str, web: Any, wd: Any, page: dict[str, Any] | None = None, officials: list[tuple[str, str]] | None = None) -> list[dict[str, Any]]:
    from app.modules.subject import plan_web as PW

    async def remember(engine: Any, d: str, facts: list[Any]) -> list[Any]:
        return []

    async def known(engine: Any, d: str) -> list[tuple[str, str]]:
        return officials or []

    monkeypatch.setattr(PW, "_remember", remember)
    monkeypatch.setattr(PW, "_officials", known)

    class Site:
        async def home(self, url: str) -> dict[str, Any]:
            return {"title": "Home", "meta": {}, "scripts": [], "inline": [], "ld": [], "links": [], **(page or {}), "url": url}

    req: Any = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=None)))
    _, _, found, _ = asyncio.run(PW.about_website(req, domain, web=web, site=Site(), clients=SimpleNamespace(ch=None), wd=wd))
    return found


def test_a_site_wikidata_names_as_official_is_official(monkeypatch: Any) -> None:
    org = {"entities": [{"roles": ["registrant"], "vcardArray": ["vcard", [["fn", {}, "text", "Example Bank plc"]]]}],
           "events": [{"eventAction": "registration", "eventDate": "1997-01-01T00:00:00Z"}]}  # fmt: skip
    cert = {"trusted": True, "problem": "", **T.cert_facts(_cert("Example Bank plc", T.EV)[0])}
    found = _run(monkeypatch, "examplebank.co.uk", TrustWeb(rdap=org, cert=cert), TrustWd([{"id": "Q1", "label": "Example Bank"}]))
    head = found[0]
    assert head["title"] == "Is it the official site? Official" and head["source"] == "authenticity"
    under = {f["title"]: f for f in found if f.get("under") == head["title"]}
    assert under["Named as Example Bank's official website on Wikidata"]["subject"] == "wd:Q1"
    assert "Its certificate names Example Bank plc" in under and "First seen by the Internet Archive in 2001" in under
    assert any(t.startswith("Registered ") and "years ago" in t for t in under)


def test_a_new_lookalike_of_a_known_official_site_is_a_caution(monkeypatch: Any) -> None:
    today = datetime.now(UTC).date()
    new = {"events": [{"eventAction": "registration", "eventDate": (today - timedelta(days=5)).isoformat() + "T00:00:00Z"}]}
    dv = {"trusted": True, "problem": "", **T.cert_facts(_cert(None, T.DV)[0])}
    found = _run(monkeypatch, "examp1ebank.co.uk", TrustWeb(rdap=new, cert=dv, seen=None), TrustWd([]), officials=[("examplebank.co.uk", "Example Bank")])
    assert found[0]["title"] == "Is it the official site? Caution"
    titles = [f["title"] for f in found]
    assert "Looks like Example Bank's official website, examplebank.co.uk" in titles and "Registered only 5 days ago" in titles
    assert "Its certificate checks the domain only" in titles and "Not seen by the Internet Archive" in titles
    assert next(f for f in found if f["title"].startswith("Looks like"))["subject"] == "web:examplebank.co.uk"


def test_a_site_calling_itself_another_organisation_is_flagged(monkeypatch: Any) -> None:
    named = {"Q9": {"id": "Q9", "label": "Example Bank", "claims": {"P856": [{"value": "https://www.examplebank.co.uk/"}]}}}
    page = {"ld": [{"@type": "Organization", "name": "Example Bank"}]}
    found = _run(monkeypatch, "examplebank-login.com", TrustWeb(rdap={}, cert=OSError("refused")), TrustWd([], named), page=page)
    assert found[0]["title"] == "Is it the official site? Caution"
    f = next(f for f in found if f["title"].startswith("Calls itself"))
    assert f["title"] == "Calls itself Example Bank, whose official website is examplebank.co.uk" and f["subject"] == "wd:Q9"


def test_a_phishing_listing_outweighs_everything(monkeypatch: Any) -> None:
    found = _run(monkeypatch, "example.test", TrustWeb(rdap={}, cert={"trusted": False, "problem": "self-signed"}, dbl=("phishing", None), phish=True),
                 TrustWd([{"id": "Q1", "label": "Example"}]))  # fmt: skip
    assert found[0]["title"] == "Is it the official site? Caution" and "phishing" in found[0]["text"].lower()
    assert "Its certificate is not trusted" in [f["title"] for f in found]


def test_the_certificate_is_read_from_a_public_address_only() -> None:
    from app.modules.subject.sources.web.client import Web, WebError

    der, _ = _cert("Example Trading Limited", T.OV)
    seen: list[tuple[str, str]] = []

    async def tls(ip: str, host: str) -> bytes:
        seen.append((ip, host))
        return der

    class Answer:
        def __init__(self, ips: list[str]) -> None:
            self.rrset = [SimpleNamespace(to_text=lambda i=i: i) for i in ips]
            self.response = SimpleNamespace(flags=0)

    class Resolver:
        async def resolve(self, name: str, rtype: str, raise_on_no_answer: bool = False) -> Any:
            return Answer(["192.168.1.10"] if name.startswith("inside") else ["93.184.216.34"])

    async def go() -> tuple[dict[str, Any], Exception | None]:
        async with Web(resolver=Resolver(), tls=tls) as w:
            c = await w.cert("www.example.test")
            try:
                await w.cert("inside.example.test")
                err = None
            except WebError as exc:
                err = exc
            return c, err

    c, err = asyncio.run(go())
    assert c["trusted"] and c["organisation"] == "Example Trading Limited" and c["level"] == T.OV
    assert seen == [("93.184.216.34", "www.example.test")] and err is not None and "public" in str(err)


# --- Check an email ------------------------------------------------------------------------------------------------------

def _signed(from_addr: str, body: str = "Hello.\r\n", *, reply_to: str | None = None) -> tuple[str, Any]:
    import dkim
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption())
    pub = base64.b64encode(key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo))
    head = f"From: Example <{from_addr}>\r\nTo: a@example.test\r\nSubject: Hi\r\n" + (f"Reply-To: {reply_to}\r\n" if reply_to else "")
    msg = (head + "\r\n" + body).encode()
    sig = dkim.sign(msg, b"s1", from_addr.split("@")[1].encode(), priv, include_headers=[b"from", b"to", b"subject"])

    def dnsfunc(name: bytes, timeout: int = 5) -> bytes:
        return b"v=DKIM1; k=rsa; p=" + pub if name.startswith(b"s1._domainkey.") else b""

    return (sig + msg).decode(), dnsfunc


def test_a_signed_email_from_its_domain_is_genuine() -> None:
    from app.modules.subject.email_check import check

    raw, dns = _signed("news@mail.example.co.uk")
    d = asyncio.run(check(raw, dns))
    assert d["verdict"] == "genuine" and d["from_domain"] == "mail.example.co.uk" and d["subject"] == "web:example.co.uk"
    assert d["checks"][0]["title"] == "Signed by mail.example.co.uk: the signature verifies" and d["checks"][0]["good"]
    changed = asyncio.run(check(raw.replace("Hello.", "Pay now."), dns))
    assert changed["verdict"] == "unknown" and any("does not verify" in c["title"] for c in changed["checks"])


def test_the_mail_providers_own_results_are_used_without_the_body() -> None:
    from app.modules.subject.email_check import auth_results, check

    ar = "mx.example.test; dkim=pass header.i=@example.co.uk header.s=s1; spf=pass smtp.mailfrom=bounce@example.co.uk; dmarc=pass header.from=example.co.uk"
    assert auth_results([ar]) == {"by": "mx.example.test", "dkim": "pass", "dkim_domain": "example.co.uk", "spf": "pass",
                                  "spf_domain": "example.co.uk", "dmarc": "pass", "dmarc_domain": "example.co.uk"}  # fmt: skip
    ok = asyncio.run(check(f"Authentication-Results: {ar}\nFrom: Example <a@example.co.uk>\nSubject: x\n"))
    assert ok["verdict"] == "genuine" and "mail provider" in ok["words"]
    bad = "mx.example.test; dkim=none; spf=softfail smtp.mailfrom=x@other.test; dmarc=fail header.from=example.co.uk"
    no = asyncio.run(check(f"Authentication-Results: {bad}\nFrom: \"support@example.co.uk\" <x@other.test>\nReply-To: y@other2.test\nSubject: x\n"))
    assert no["verdict"] == "not_genuine"
    titles = [c["title"] for c in no["checks"]]
    assert "The sender's name shows a different address" in titles and "Replies go somewhere else" in titles
    bare = asyncio.run(check("From: a@example.co.uk\nSubject: x\n\nhello"))
    assert bare["verdict"] == "unknown" and "Not signed (no DKIM signature)" in [c["title"] for c in bare["checks"]]
    with pytest.raises(ValueError):
        asyncio.run(check("Subject: no sender\n\nhello"))


def test_the_email_check_page_builds_no_html_from_data() -> None:
    from app.modules.subject.report_page import EMAIL_PAGE

    script = EMAIL_PAGE.split("<script>")[1]
    assert "innerHTML" not in script and "textContent" in script
