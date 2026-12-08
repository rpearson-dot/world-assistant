"""Is this website the one it claims to be? The signals, read from what the website, its certificate and the public lists
say, and the verdict they add up to. Pure: no network.

No one signal settles it. Being named as an organisation's official website on Wikidata is the strongest; a certificate
that names a verified organisation, a registrant that matches a company exactly and a mark certificate for its logo in
inboxes (BIMI) count for it; being very new, looking like another organisation's official website, or being on a list of
phishing or malware sites count against it. Email protection (DKIM, SPF, DMARC) proves nothing here: a copycat domain can
have all of it."""

from __future__ import annotations

import re
import unicodedata
from datetime import UTC, date, datetime
from typing import Any

# Certificate policies (CA/Browser Forum): how far the issuer checked who it was issuing to
EV, OV, IV, DV = "2.23.140.1.1", "2.23.140.1.2.2", "2.23.140.1.2.3", "2.23.140.1.2.1"
LEVELS = {EV: "extended validation (the organisation checked in depth)", OV: "organisation validated",
          IV: "individual validated", DV: "domain validated only (no check of who runs it)"}  # fmt: skip
BIMI_EKU = "1.3.6.1.5.5.7.3.31"  # a mark certificate: a logo checked against a registered trademark (VMC) or prior use (CMC)

# Spamhaus Domain Block List answers (127.0.1.x): what the domain is listed for; 127.255.255.x are errors, not listings
DBL = {"127.0.1.2": "spam", "127.0.1.4": "phishing", "127.0.1.5": "malware", "127.0.1.6": "botnet control",
       "127.0.1.102": "abused legitimate site (spam)", "127.0.1.103": "abused legitimate site (redirector)",
       "127.0.1.104": "abused legitimate site (phishing)", "127.0.1.105": "abused legitimate site (malware)",
       "127.0.1.106": "abused legitimate site (botnet control)"}  # fmt: skip
DBL_ERRORS = {"127.255.255.252": "the query was malformed", "127.255.255.254": "it does not answer public DNS resolvers",
              "127.255.255.255": "too many queries"}  # fmt: skip

# letters that look alike: a lookalike domain swaps one for another ("paypa1", "rnicrosoft", Cyrillic "а")
_SAME = {"0": "o", "1": "l", "i": "l", "|": "l", "3": "e", "4": "a", "5": "s", "7": "t", "8": "b", "9": "g", "$": "s", "@": "a",
         "а": "a", "е": "e", "о": "o", "р": "p", "с": "c", "х": "x", "у": "y", "і": "l", "ј": "j", "ԁ": "d", "ɡ": "g", "ο": "o",
         "α": "a", "ν": "v", "ρ": "p", "τ": "t", "κ": "k"}  # fmt: skip
_PAIRS = (("rn", "m"), ("vv", "w"), ("cl", "d"), ("nn", "m"))


def label_of(domain: str) -> str:
    """The part of a registrable domain that people choose: 'example' in example.co.uk."""
    from app.modules.subject.sources.web.normalise import SECOND

    parts = domain.split(".")
    keep = 2 if ".".join(parts[-2:]) in SECOND else 1
    return ".".join(parts[:-keep]) or domain


def skeleton(s: str) -> str:
    """The shape of a name to the eye: lookalike letters made one, accents and hyphens dropped."""
    try:
        s = s.encode("ascii").decode("idna") if s.startswith("xn--") or ".xn--" in s else s
    except UnicodeError:
        pass
    s = "".join(_SAME.get(c, c) for c in s.lower())
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    for a, b in _PAIRS:
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]", "", s)


def distance(a: str, b: str) -> int:
    """Edits between two names, a swap of neighbours counting once (optimal string alignment)."""
    if a == b:
        return 0
    prev2: list[int] = []
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return prev[-1]


def lookalike(domain: str, official: str) -> str | None:
    """How `domain` imitates `official` (another organisation's official website), or None when it does not."""
    if domain == official:
        return None
    a, b = label_of(domain), label_of(official)
    if len(b) < 4:
        return None
    if a == b:
        return "the same name under a different ending"
    sa, sb = skeleton(a), skeleton(b)
    if sa == sb:
        return "the same name with lookalike letters"
    if len(sb) >= 6 and distance(sa, sb) == 1:
        return "the name with one letter changed"
    words = re.split(r"[-.]", a)
    if b in words and len(words) > 1:
        return "the name with other words added"
    return None


def cert_facts(der: bytes) -> dict[str, Any]:
    """{organisation, name, issuer, level, from, until, names} from a certificate (DER)."""
    from cryptography import x509
    from cryptography.x509.oid import ExtensionOID, NameOID

    c = x509.load_der_x509_certificate(der)

    def attr(n: x509.Name, oid: Any) -> str:
        v = n.get_attributes_for_oid(oid)
        return str(v[0].value) if v else ""

    policies: list[str] = []
    try:
        policies = [p.policy_identifier.dotted_string for p in c.extensions.get_extension_for_oid(ExtensionOID.CERTIFICATE_POLICIES).value]
    except x509.ExtensionNotFound:
        pass
    names: list[str] = []
    try:
        names = [str(n) for n in c.extensions.get_extension_for_oid(ExtensionOID.SUBJECT_ALTERNATIVE_NAME).value.get_values_for_type(x509.DNSName)]
    except x509.ExtensionNotFound:
        pass
    level = next((k for k in (EV, OV, IV, DV) if k in policies), "")
    return {"organisation": attr(c.subject, NameOID.ORGANIZATION_NAME), "name": attr(c.subject, NameOID.COMMON_NAME),
            "issuer": attr(c.issuer, NameOID.ORGANIZATION_NAME) or attr(c.issuer, NameOID.COMMON_NAME), "level": level,
            "from": c.not_valid_before_utc.date().isoformat(), "until": c.not_valid_after_utc.date().isoformat(), "names": names[:50]}  # fmt: skip


def mark_facts(pem: bytes, now: datetime | None = None) -> dict[str, Any]:
    """{mark, organisation, issuer, until, current} from a BIMI mark certificate (PEM, the first certificate is the mark's)."""
    from cryptography import x509
    from cryptography.x509.oid import ExtensionOID, NameOID

    certs = x509.load_pem_x509_certificates(pem)
    if not certs:
        return {}
    c = certs[0]
    try:
        ekus = [o.dotted_string for o in c.extensions.get_extension_for_oid(ExtensionOID.EXTENDED_KEY_USAGE).value]
    except x509.ExtensionNotFound:
        ekus = []
    now = now or datetime.now(UTC)
    org = c.subject.get_attributes_for_oid(NameOID.ORGANIZATION_NAME)
    iss = c.issuer.get_attributes_for_oid(NameOID.ORGANIZATION_NAME)
    return {"mark": BIMI_EKU in ekus, "organisation": str(org[0].value) if org else "", "issuer": str(iss[0].value) if iss else "",
            "until": c.not_valid_after_utc.date().isoformat(), "current": c.not_valid_before_utc <= now <= c.not_valid_after_utc}  # fmt: skip


def bimi_url(txts: list[str]) -> str | None:
    """The address of the mark certificate a BIMI record points to (its a= tag), if it gives one."""
    for t in txts:
        if t.lower().startswith("v=bimi1"):
            m = re.search(r"(?:^|;)\s*a=([^;\s]+)", t)
            if m and m[1].lower().startswith("https://"):
                return m[1]
    return None


def dbl(answers: list[str]) -> tuple[str | None, str | None]:
    """(what it is listed for, why the list could not say) from the Spamhaus DBL's answers."""
    for a in answers:
        if a in DBL_ERRORS:
            return None, DBL_ERRORS[a]
    listed = [DBL.get(a, "listed") for a in answers if a.startswith("127.0.1.")]
    return (", ".join(dict.fromkeys(listed)) if listed else None), None


def in_feed(feed: str, domain: str) -> bool:
    """Whether a list of phishing addresses (one a line) has one on this domain."""
    from urllib.parse import urlsplit

    for line in feed.splitlines():
        host = (urlsplit(line.strip()).hostname or "").lower()
        if host == domain or host.endswith("." + domain):
            return True
    return False


def claimed_name(home: dict[str, Any]) -> str | None:
    """The organisation the site says it is: its structured data's Organization name, or its og:site_name."""
    for o in home.get("ld") or []:
        t = o.get("@type")
        types = t if isinstance(t, list) else [t]
        if any(str(x) in ("Organization", "Corporation", "OnlineStore", "Bank", "BankOrCreditUnion", "GovernmentOrganization") for x in types):
            n = o.get("name")
            if isinstance(n, str) and 2 <= len(n.strip()) <= 80:
                return n.strip()
    n = (home.get("meta") or {}).get("og:site_name")
    return n.strip() if isinstance(n, str) and 2 <= len(n.strip()) <= 80 else None


def same_name(a: str, b: str) -> bool:
    def core(x: str) -> str:
        x = re.sub(r"[^a-z0-9 ]", " ", x.lower())
        x = re.sub(r"\b(the|ltd|limited|plc|inc|group|llc|uk)\b", " ", x)
        return " ".join(x.split())

    return bool(core(a)) and core(a) == core(b)


def age_days(registered: str | None, today: date | None = None) -> int | None:
    try:
        d = date.fromisoformat(str(registered)[:10])
    except ValueError:
        return None
    return ((today or datetime.now(UTC).date()) - d).days


VERDICTS = {"official": "Official", "likely": "Probably genuine", "unconfirmed": "Not confirmed", "caution": "Caution"}


def verdict(signals: list[dict[str, Any]]) -> tuple[str, str]:
    """(level, words) from the signals: [{weight, kind: official|danger|for|against, title}]. Danger outweighs everything;
    an official link (unless something counts heavily against it) makes it official; otherwise the weights add up."""
    def low(t: str) -> str:
        return t[:1].lower() + t[1:]

    if any(s["kind"] == "danger" for s in signals):
        return "caution", "Caution: " + low(next(s["title"] for s in signals if s["kind"] == "danger"))
    score = sum(int(s.get("weight") or 0) for s in signals)
    against = sum(int(s.get("weight") or 0) for s in signals if s["kind"] == "against")
    if any(s["kind"] == "official" for s in signals) and against > -3:
        return "official", "Official: " + low(next(s["title"] for s in signals if s["kind"] == "official"))
    if against <= -3 or score <= -2:
        return "caution", "Caution: " + low(min((s for s in signals if s["kind"] == "against"), key=lambda s: s["weight"])["title"])
    if score >= 4:
        return "likely", "Probably genuine: several signs tie it to who runs it"
    return "unconfirmed", "Not confirmed: nothing ties it firmly to an organisation, and nothing counts against it"
