"""A website's public footprint as plain dicts. Pure: no network.

From DNS: who handles its email, how well its email is protected from being forged (SPF, DMARC, DKIM, MTA-STS, TLS
reporting, BIMI, DNSSEC), who runs its DNS, the services it has verified it uses (TXT records). From RDAP (the registry's
record, which replaced WHOIS): when it was registered, when it expires, through whom, and the registrant when that is an
organisation. From its home page: what it is built with, the analytics and tag ids it uses (shared ids tie sites to one
owner), and the social profiles it names. A registrant who may be a private person is never shown."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

# --- the domain itself ---------------------------------------------------------------------------------------------

_LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
# second-level registries where the name people register sits one level down (example.co.uk, not co.uk)
SECOND = {"co.uk", "org.uk", "me.uk", "ltd.uk", "plc.uk", "net.uk", "sch.uk", "ac.uk", "gov.uk", "nhs.uk", "police.uk",
          "mod.uk", "com.au", "net.au", "org.au", "co.nz", "org.nz", "co.za", "com.br", "co.jp", "co.in", "com.cn"}  # fmt: skip


def domain_of(text: str) -> str | None:
    """The registrable domain in some words, if they are a web address or a bare domain ("https://www.example.co.uk/menu"
    -> "example.co.uk"); None for anything else (an email address is not a website)."""
    t = text.strip().lower()
    if not t or " " in t or "@" in t:
        return None
    host = urlsplit(t if "://" in t else "http://" + t).hostname or ""
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        return None
    labels = host.rstrip(".").split(".")
    if len(labels) < 2 or not all(_LABEL.match(x) for x in labels) or labels[-1].isdigit() or not labels[-1].isalpha():
        return None
    keep = 3 if ".".join(labels[-2:]) in SECOND else 2
    return ".".join(labels[-keep:]) if len(labels) >= keep else None


# --- who provides what, from the names in its records ------------------------------------------------------------

MAIL = [  # (pattern in an MX host, provider)
    (r"\.mail\.protection\.outlook\.com$|\.outlook\.com$", "Microsoft 365"),
    (r"(^|\.)google\.com$|(^|\.)googlemail\.com$|\.smtp\.goog$", "Google Workspace"),
    (r"\.zoho\.(com|eu|in)$", "Zoho Mail"), (r"\.protonmail\.ch$|\.proton\.me$", "Proton Mail"),
    (r"\.mimecast\.com$", "Mimecast (filtering)"), (r"\.pphosted\.com$|\.ppe-hosted\.com$", "Proofpoint (filtering)"),
    (r"\.messagelabs\.com$", "Broadcom MessageLabs (filtering)"), (r"\.barracudanetworks\.com$", "Barracuda (filtering)"),
    (r"\.icloud\.com$", "iCloud Mail"), (r"\.yahoodns\.net$", "Yahoo"), (r"\.secureserver\.net$", "GoDaddy"),
    (r"\.ionos\.(co\.uk|com|de)$|\.1and1\.", "IONOS"), (r"\.mailgun\.org$", "Mailgun"), (r"\.fastmail\.com$", "Fastmail"),
    (r"\.titan\.email$", "Titan"), (r"\.123-reg\.co\.uk$", "123 Reg"), (r"\.krystal\.(uk|co\.uk)$", "Krystal"),
]  # fmt: skip
SENDERS = [  # (pattern in an SPF include, a service that sends its email)
    ("spf.protection.outlook.com", "Microsoft 365"), ("_spf.google.com", "Google Workspace"),
    ("servers.mcsv.net", "Mailchimp"), ("mailchimpapp", "Mailchimp"), ("sendgrid.net", "SendGrid"),
    ("mailgun.org", "Mailgun"), ("amazonses.com", "Amazon SES"), ("_spf.salesforce.com", "Salesforce"),
    ("hubspotemail", "HubSpot"), ("spf.mandrillapp.com", "Mailchimp Transactional"), ("zoho", "Zoho"),
    ("sparkpostmail", "SparkPost"), ("mailjet", "Mailjet"), ("_spf.createsend.com", "Campaign Monitor"),
    ("spf.brevo.com", "Brevo"), ("sendinblue", "Brevo"), ("shopify", "Shopify"), ("squarespace", "Squarespace"),
    ("zendesk", "Zendesk"), ("freshdesk", "Freshdesk"), ("intuit", "QuickBooks"), ("xero", "Xero"), ("mimecast", "Mimecast"),
]  # fmt: skip
DNSHOST = [
    (r"\.ns\.cloudflare\.com$", "Cloudflare"), (r"awsdns", "Amazon Route 53"), (r"\.azure-dns\.", "Microsoft Azure"),
    (r"\.googledomains\.com$|\.google\.com$", "Google"), (r"domaincontrol\.com$", "GoDaddy"), (r"\.ui-dns\.", "IONOS"),
    (r"\.123-reg\.co\.uk$", "123 Reg"), (r"\.hostinger\.", "Hostinger"), (r"\.dnsimple\.", "DNSimple"),
    (r"\.nsone\.net$", "NS1"), (r"\.dynect\.net$", "Dyn"), (r"\.ultradns\.", "UltraDNS"), (r"\.wixdns\.net$", "Wix"),
    (r"\.squarespacedns\.com$", "Squarespace"), (r"\.shopify\.com$", "Shopify"), (r"\.krystal\.(uk|co\.uk)$", "Krystal"),
    (r"\.fasthosts\.", "Fasthosts"), (r"\.namecheaphosting\.com$|registrar-servers\.com$", "Namecheap"),
    (r"\.heartinternet\.", "Heart Internet"), (r"\.tsohost\.", "TSO Host"), (r"\.livedns\.co\.uk$", "LCN"),
]  # fmt: skip
VERIFIED = [  # (TXT record prefix, service the domain has proved it uses)
    ("google-site-verification=", "Google (Search Console or Workspace)"), ("ms=", "Microsoft 365"),
    ("facebook-domain-verification=", "Meta (Facebook) business"), ("apple-domain-verification=", "Apple"),
    ("atlassian-domain-verification=", "Atlassian"), ("docusign=", "DocuSign"), ("adobe-idp-site-verification=", "Adobe"),
    ("stripe-verification=", "Stripe"), ("zoom_verify_", "Zoom"), ("slack-domain-verification=", "Slack"),
    ("hubspot-developer-verification=", "HubSpot"), ("pinterest-site-verification=", "Pinterest"),
    ("dropbox-domain-verification=", "Dropbox"), ("teamviewer-sso-verification=", "TeamViewer"),
    ("_globalsign-domain-verification=", "GlobalSign"), ("miro-verification=", "Miro"), ("canva-site-verification=", "Canva"),
    ("openai-domain-verification=", "OpenAI"), ("anthropic-domain-verification", "Anthropic"),
]  # fmt: skip
PLATFORM = [  # (pattern in a script address or the generator tag, what the site is built with)
    (r"wp-content|wp-includes|wordpress", "WordPress"), (r"cdn\.shopify\.com|shopify", "Shopify"),
    (r"static\.wixstatic\.com|wix\.com", "Wix"), (r"squarespace", "Squarespace"), (r"webflow", "Webflow"),
    (r"joomla", "Joomla"), (r"drupal", "Drupal"), (r"ghost", "Ghost"), (r"bigcommerce", "BigCommerce"),
    (r"woocommerce", "WooCommerce"), (r"magento|mage/", "Magento"), (r"godaddy|websites\.godaddy", "GoDaddy Website Builder"),
    (r"weebly", "Weebly"), (r"hubspot", "HubSpot"), (r"_next/static", "Next.js"), (r"gatsby", "Gatsby"),
]  # fmt: skip
TRACKERS = [  # (pattern in a script address, measuring or chat service)
    (r"googletagmanager\.com|google-analytics\.com", "Google Analytics / Tag Manager"), (r"connect\.facebook\.net", "Meta Pixel"),
    (r"hotjar", "Hotjar"), (r"clarity\.ms", "Microsoft Clarity"), (r"plausible\.io", "Plausible"), (r"matomo", "Matomo"),
    (r"intercom", "Intercom"), (r"tawk\.to", "Tawk.to"), (r"zdassets|zendesk", "Zendesk"), (r"cookiebot|cookielaw|onetrust", "a cookie consent manager"),
    (r"snap\.licdn\.com", "LinkedIn Insight"), (r"tiktok", "TikTok Pixel"), (r"stripe\.com", "Stripe"), (r"recaptcha", "Google reCAPTCHA"),
    (r"opentable", "OpenTable"), (r"resdiary", "ResDiary"), (r"sevenrooms", "SevenRooms"), (r"designmynight", "DesignMyNight"),
]  # fmt: skip
# ids that tie one site to another run by the same people: an analytics or tag id is set up per owner (account)
IDS = re.compile(r"\b(G-[A-Z0-9]{6,12}|GTM-[A-Z0-9]{5,8}|UA-\d{4,10}-\d{1,3}|AW-\d{6,12}|ca-pub-\d{10,20})\b")
FB_PIXEL = re.compile(r"fbq\(\s*['\"]init['\"]\s*,\s*['\"](\d{10,20})['\"]")
SOCIAL = re.compile(r"^https?://(?:www\.)?(facebook\.com|instagram\.com|x\.com|twitter\.com|linkedin\.com|youtube\.com|tiktok\.com|threads\.net|bsky\.app|pinterest\.[a-z.]+|tripadvisor\.[a-z.]+)/", re.IGNORECASE)


def _match(table: list[tuple[str, str]], text: str, regex: bool = True) -> str | None:
    t = text.lower().rstrip(".")
    for pat, name in table:
        if (re.search(pat, t) if regex else pat in t):
            return name
    return None


def provider(table: list[tuple[str, str]], hosts: list[str]) -> list[str]:
    out: list[str] = []
    for h in hosts:
        n = _match(table, h)
        if n and n not in out:
            out.append(n)
    return out


# --- email: how well it is protected from forgery --------------------------------------------------------------------


def _tags(record: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for part in record.split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip().lower()] = v.strip()
    return out


def spf(txts: list[str]) -> dict[str, Any]:
    """{present, record, all, lookups, senders, problems}: the SPF record (who may send email for the domain)."""
    recs = [t for t in txts if t.lower().startswith("v=spf1")]
    if not recs:
        return {"present": False, "problems": ["No SPF record: any server can claim to send its email."]}
    problems = ["More than one SPF record, which makes SPF fail."] if len(recs) > 1 else []
    r = recs[0]
    terms = r.split()[1:]
    lookups = sum(1 for x in terms if x.lstrip("+-~?").split(":")[0].split("=")[0] in ("include", "a", "mx", "ptr", "exists", "redirect"))
    if lookups > 10:
        problems.append(f"{lookups} DNS lookups: SPF allows 10, so it fails for some receivers.")
    last = next((x for x in reversed(terms) if x.lstrip("+-~?") == "all"), None)
    allq = {"-all": "fail", "~all": "softfail", "?all": "neutral", "+all": "pass", "all": "pass"}.get(last or "", "none")
    if allq == "pass":
        problems.append("Ends +all: every server in the world may send its email.")
    if allq in ("neutral", "none"):
        problems.append("Does not say what to do with other senders (no -all or ~all).")
    if any(x.lstrip("+-~?").startswith("ptr") for x in terms):
        problems.append("Uses ptr, which is deprecated.")
    senders: list[str] = []
    for x in terms:
        if x.lstrip("+-~?").startswith("include:"):
            n = _match(SENDERS, x.split(":", 1)[1], regex=False)
            if n and n not in senders:
                senders.append(n)
    return {"present": True, "record": r[:400], "all": allq, "lookups": lookups, "senders": senders, "problems": problems}


def dmarc(txts: list[str]) -> dict[str, Any]:
    """{present, policy, subdomains, pct, reports, problems}: the DMARC record (what a receiver should do with forged mail)."""
    recs = [t for t in txts if t.lower().replace(" ", "").startswith("v=dmarc1")]
    if not recs:
        return {"present": False, "policy": None, "problems": ["No DMARC record: forged email from this domain is not refused."]}
    t = _tags(recs[0])
    p = t.get("p", "").lower()
    sp = t.get("sp", "").lower() or p
    try:
        pct = int(t.get("pct", "100"))
    except ValueError:
        pct = 100
    problems = ["More than one DMARC record, which makes DMARC ignored."] if len(recs) > 1 else []
    if p not in ("none", "quarantine", "reject"):
        problems.append("No valid policy (p=), so DMARC is ignored.")
    elif p == "none":
        problems.append("Policy is none: forged email is reported, not stopped.")
    if p in ("quarantine", "reject") and sp == "none":
        problems.append("Subdomains (sp=none) are not protected.")
    if pct < 100 and p in ("quarantine", "reject"):
        problems.append(f"Applies to only {pct}% of failing email.")
    if not t.get("rua"):
        problems.append("Asks for no reports (rua), so the owner cannot see forgery attempts.")
    return {"present": True, "record": recs[0][:400], "policy": p or None, "subdomains": sp or None, "pct": pct,
            "reports": bool(t.get("rua")), "problems": problems}  # fmt: skip


def mail_grade(has_mx: bool, null_mx: bool, s: dict[str, Any], d: dict[str, Any], dkim: list[str], mta_sts: bool, tls_rpt: bool,
               dnssec: bool | None) -> tuple[str, str]:  # fmt: skip
    """(level, words): how well the domain's email is protected from being forged and read in transit, in one line."""
    if null_mx and d.get("policy") == "reject" and s.get("all") == "fail":
        return "good", "Sends no email and says so (null MX, SPF -all, DMARC reject): it cannot be forged convincingly."
    if not s.get("present") and not d.get("present"):
        return "poor", "No SPF and no DMARC: its email can be forged freely."
    strong = d.get("policy") in ("quarantine", "reject") and d.get("pct", 100) == 100 and s.get("all") in ("fail", "softfail")
    if strong and dkim and not s.get("problems"):
        extra = [w for w, on in (("MTA-STS", mta_sts), ("TLS reporting", tls_rpt), ("DNSSEC", dnssec)) if on]
        return "good", "Forged email is " + ("rejected" if d.get("policy") == "reject" else "quarantined") + \
            " (DMARC, SPF and DKIM in place)" + (", plus " + ", ".join(extra) if extra else "") + "."
    if strong:
        return "fair", "DMARC enforced, but " + ("no DKIM key found on the usual names" if not dkim else "SPF has problems") + "."
    if d.get("present"):
        return "fair", "DMARC is only monitoring (p=none): forged email still gets through."
    return "poor", "SPF but no DMARC: forged email is not refused."


DKIM_SELECTORS = ("selector1", "selector2", "google", "default", "k1", "k2", "s1", "s2", "dkim", "mail", "smtp", "mandrill",
                  "mxvault", "zoho", "protonmail", "fm1", "everlytickey1", "sig1", "hs1", "hs2", "krs", "mailjet")  # fmt: skip


# --- registration (RDAP) ------------------------------------------------------------------------------------------

COMPANY_WORDS = re.compile(r"\b(ltd|limited|plc|llp|lp|inc|incorporated|corp|corporation|company|co\.|gmbh|s\.?a\.?|b\.?v\.?|"
                           r"group|holdings|trust|council|university|college|school|church|society|association|club|"
                           r"foundation|charity|nhs|partnership|services|solutions|restaurants?|hotels?|bank|insurance|"
                           r"ministry|department|agency|authority|commission|federation|institute|network)\b", re.IGNORECASE)  # fmt: skip
REDACTED = re.compile(r"redacted|privacy|withheld|data protected|not disclosed|proxy|contact privacy|whoisguard|domains by proxy|"
                      r"identity protect|private", re.IGNORECASE)  # fmt: skip


def _vcard(ent: dict[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    arr = ent.get("vcardArray")
    if isinstance(arr, list) and len(arr) > 1 and isinstance(arr[1], list):
        for item in arr[1]:
            if isinstance(item, list) and len(item) >= 4 and item[0] == "adr":
                lbl = (item[1] or {}).get("label") if isinstance(item[1], dict) else None
                parts = item[3] if isinstance(item[3], list) else []
                flat = [str(x) for p in parts for x in (p if isinstance(p, list) else [p]) if x]
                out["adr"] = " ".join(str(lbl or ", ".join(flat)).split())
            elif isinstance(item, list) and len(item) >= 4 and item[0] in ("fn", "org", "kind"):
                v = item[3]
                out[item[0]] = (v[0] if isinstance(v, list) and v else v) if v else ""
    return {k: str(v) for k, v in out.items() if v}


def _entities(d: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for e in d.get("entities") or []:
        if isinstance(e, dict):
            out.append(e)
            out += _entities(e)
    return out


def organisation(name: str | None, kind: str | None = None) -> str | None:
    """The registrant's name when it is an organisation; None when it may be a person, is withheld, or is a privacy service."""
    n = " ".join(str(name or "").split())
    if not n or REDACTED.search(n) or (kind or "").lower() == "individual":
        return None
    return n[:120] if COMPANY_WORDS.search(n) or (kind or "").lower() == "org" else None


def rdap(d: dict[str, Any]) -> dict[str, Any]:
    """{registered, expires, changed, registrar, registrant, status, nameservers} from an RDAP domain answer."""
    ev = {str(e.get("eventAction")): str(e.get("eventDate") or "")[:10] for e in d.get("events") or [] if isinstance(e, dict)}
    registrar = registrant = address = person_name = person_address = None
    person = False
    for e in _entities(d):
        roles = [str(r) for r in e.get("roles") or []]
        v = _vcard(e)
        if "registrar" in roles and not registrar:
            registrar = v.get("fn") or v.get("org")
        if "registrant" in roles and not registrant:
            registrant = organisation(v.get("org") or v.get("fn"), v.get("kind"))
            if registrant:  # an organisation's address is recorded with it (it builds the picture of who is connected)
                address = (v.get("adr") or "")[:200] or None
                if address and REDACTED.search(address):
                    address = None
            elif v.get("fn") or v.get("org"):
                person = not REDACTED.search(v.get("org") or v.get("fn") or "")  # named, but may be a person
                if person:  # kept only for the caller to use when the website is a business they trade through
                    person_name = " ".join((v.get("fn") or v.get("org") or "").split())[:120]
                    adr = (v.get("adr") or "")[:200]
                    person_address = None if (not adr or REDACTED.search(adr)) else adr
    return {"registered": ev.get("registration"), "expires": ev.get("expiration"),
            "changed": ev.get("last changed"),
            "registrar": (registrar or "")[:120] or None, "registrant": registrant, "registrant_address": address,
            "registrant_private": person, "person_name": person_name, "person_address": person_address,
            "status": [str(s) for s in d.get("status") or []][:6],
            "nameservers": [str(n.get("ldhName", "")).lower() for n in d.get("nameservers") or [] if isinstance(n, dict)][:8]}  # fmt: skip


def rdap_base(bootstrap: dict[str, Any], domain: str) -> str | None:
    """The RDAP server for a domain from IANA's bootstrap file (the longest matching suffix)."""
    best, base = -1, None
    for svc in bootstrap.get("services") or []:
        if not (isinstance(svc, list) and len(svc) >= 2):
            continue
        for tld in svc[0]:
            t = str(tld).lower()
            if (domain == t or domain.endswith("." + t)) and len(t) > best and svc[1]:
                best, base = len(t), str(svc[1][0])
    return base if base is None or base.endswith("/") else base + "/"


# --- the home page --------------------------------------------------------------------------------------------------


TRADING = re.compile(r"(Organization|Corporation|LocalBusiness|Store|Restaurant|FoodEstablishment|Hotel|ProfessionalService|"
                     r"Product|Offer|Service)$")  # fmt: skip


def trades(p: dict[str, Any], pg: dict[str, Any]) -> bool:
    """Whether a home page is a business's: it describes itself as one (schema.org), sells through a shop platform, or takes
    bookings or payments."""
    types = [t for o in p.get("ld") or [] for t in (o.get("@type") if isinstance(o.get("@type"), list) else [o.get("@type")]) if isinstance(t, str)]
    shop = {"Shopify", "WooCommerce", "BigCommerce", "Magento"} & set(pg.get("platform") or [])
    sells = {"Stripe", "OpenTable", "ResDiary", "SevenRooms", "DesignMyNight"} & set(pg.get("services") or [])
    return any(TRADING.search(t) for t in types) or bool(shop) or bool(sells)


def page(p: dict[str, Any], domain: str) -> dict[str, Any]:
    """{title, platform, services, ids, social} from the home page as the site reader parsed it."""
    scripts = [str(s) for s in p.get("scripts") or []]
    hay = " ".join(scripts + [str((p.get("meta") or {}).get("generator") or "")])
    platform = provider(PLATFORM, [hay]) or []
    services = []
    for s in scripts:
        n = _match(TRACKERS, s)
        if n and n not in services:
            services.append(n)
    ids: list[str] = []
    for txt in scripts + [str(x) for x in p.get("inline") or []]:
        for m in IDS.findall(txt):
            if m not in ids:
                ids.append(m)
        for m in FB_PIXEL.findall(txt):
            if "fb:" + m not in ids:
                ids.append("fb:" + m)
    social: list[str] = []
    same = [u for o in p.get("ld") or [] for u in (o.get("sameAs") if isinstance(o.get("sameAs"), list) else [o.get("sameAs")]) if isinstance(u, str)]
    for u in same + [lk["url"] for lk in p.get("links") or []]:
        if SOCIAL.match(u) and domain not in u:
            key = u.split("?")[0].rstrip("/")
            if key not in social and len(urlsplit(key).path.strip("/")) > 1:
                social.append(key)
    return {"title": p.get("title") or None, "generator": (p.get("meta") or {}).get("generator"), "platform": platform,
            "services": services[:10], "ids": ids[:10], "social": social[:8]}  # fmt: skip


def id_words(i: str) -> str:
    if i.startswith("GTM-"):
        return "Google Tag Manager container " + i
    if i.startswith(("G-", "UA-")):
        return "Google Analytics property " + i
    if i.startswith("AW-"):
        return "Google Ads account " + i
    if i.startswith("ca-pub-"):
        return "Google AdSense publisher " + i
    if i.startswith("fb:"):
        return "Meta Pixel " + i[3:]
    return i
