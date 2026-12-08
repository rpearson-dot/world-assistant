"""Check an email: did it really come from who it says? From a pasted message (its headers, or the whole message as "Show
original" or "View source" gives it).

Two kinds of proof. With the whole message, its DKIM signatures are checked here: the sender's public key is read from its
DNS and the signature tested against the headers and body as pasted. A signature that verifies, from the same organisation's
domain as the From address, shows the message came from that domain and was not changed. Without the body (or when pasting
changed it), the verdict of the reader's own mail provider is used: the Authentication-Results header it added on arrival
(DKIM, SPF and DMARC), which only that provider can write reliably. The checks never send anything: the message is read,
not kept."""

from __future__ import annotations

import asyncio
import logging
import re
from email import message_from_bytes
from email.policy import default as default_policy
from email.utils import getaddresses, parseaddr
from typing import Any

from app.modules.subject.sources.web.normalise import domain_of

log = logging.getLogger(__name__)
MAX_BYTES = 1_000_000
MAX_SIGS = 3
_RESULT = re.compile(r"\b(dkim|spf|dmarc|arc)\s*=\s*([a-z]+)([^;]*)", re.IGNORECASE)
_PROP = re.compile(r"\b(header\.d|header\.i|header\.from|smtp\.mailfrom|header\.s)\s*=\s*\"?([^\s;\"]+)", re.IGNORECASE)


def _bytes(raw: str) -> bytes:
    """The message as mail carries it: CRLF line ends, and a blank line after the headers when only headers were pasted."""
    text = raw.replace("\r\n", "\n").replace("\r", "\n").lstrip("\n")
    if "\n\n" not in text:
        text += "\n\n"
    return text.replace("\n", "\r\n").encode("utf-8", "surrogateescape")


def auth_results(values: list[str]) -> dict[str, Any]:
    """The receiving server's own results, from the first (topmost: the last added) Authentication-Results header:
    {by, dkim, dkim_domain, spf, spf_domain, dmarc, dmarc_domain}."""
    if not values:
        return {}
    v = " ".join(str(values[0]).split())
    out: dict[str, Any] = {"by": v.split(";", 1)[0].strip()[:80]}
    for kind, result, rest in _RESULT.findall(v):
        kind = kind.lower()
        if kind in out:  # the first result of each kind
            continue
        out[kind] = result.lower()
        props = {k.lower(): p.lower() for k, p in _PROP.findall(rest)}
        dom = props.get("header.d") or props.get("header.i") or props.get("header.from") or props.get("smtp.mailfrom") or ""
        out[kind + "_domain"] = dom.rsplit("@", 1)[-1]
    return out


def _org(domain: str) -> str:
    return domain_of(domain) or domain


def _verify(data: bytes, n: int, dnsfunc: Any = None) -> list[tuple[str, bool, str]]:
    """[(signing domain, verified, why not)] for the message's first n DKIM signatures (asks DNS for each key)."""
    import dkim

    out = []
    d = dkim.DKIM(data, timeout=5)
    sigs = [h for h in d.headers if h[0].lower() == b"dkim-signature"][:n]
    for i, (_, value) in enumerate(sigs):
        m = re.search(rb"\bd\s*=\s*([^;\s]+)", value)
        dom = m[1].decode("ascii", "replace").lower() if m else ""
        try:
            ok = bool(d.verify(idx=i, dnsfunc=dnsfunc) if dnsfunc else d.verify(idx=i))
            out.append((dom, ok, "" if ok else "the signature does not match the message as pasted"))
        except dkim.DKIMException as exc:
            out.append((dom, False, str(exc)[:120]))
    return out


async def check(raw: str, dnsfunc: Any = None) -> dict[str, Any]:
    """{verdict, words, from, from_domain, checks: [{title, text, good}], subject}. ValueError for something that is not an email."""
    data = _bytes(raw)
    if len(data) > MAX_BYTES:
        raise ValueError("That is too long to be one email (1 MB at most).")
    msg = message_from_bytes(data, policy=default_policy)
    name, addr = parseaddr(str(msg.get("From") or ""))
    if "@" not in addr:
        raise ValueError("No From address found: paste the whole message with its headers (\"Show original\" or \"View source\").")
    fdom = addr.rsplit("@", 1)[1].lower().strip(">")
    org = _org(fdom)
    checks: list[dict[str, Any]] = []

    def add(title: str, text: str, good: bool | None) -> None:
        checks.append({"title": title, "text": text, "good": good})

    # what the message itself shows
    if name and re.search(r"[\w.-]+@[\w-]+\.[\w.]+|(?:www\.)?[\w-]+\.(?:com|co\.uk|org|net|uk)\b", name, re.IGNORECASE):
        named = re.findall(r"[\w-]+\.(?:com|co\.uk|org\.uk|org|net|uk)\b", name.lower())
        if named and all(_org(x) != org for x in named):
            add("The sender's name shows a different address", f"It says {name!r} but the address is {addr}.", False)
    reply = [a for _, a in getaddresses([str(msg.get("Reply-To") or "")]) if "@" in a]
    if reply and all(_org(a.rsplit("@", 1)[1].lower()) != org for a in reply):
        add("Replies go somewhere else", f"Reply-To is {reply[0]}, not {org}.", False)

    # its signatures, checked here
    signed: list[tuple[str, bool, str]] = []
    if msg.get_all("DKIM-Signature"):
        try:
            signed = await asyncio.wait_for(asyncio.to_thread(_verify, data, MAX_SIGS, dnsfunc), 20.0)
        except Exception as exc:  # noqa: BLE001 - a check failing must not lose the others
            log.info("email check: DKIM not checked: %s", exc)
    has_body = bool(data.split(b"\r\n\r\n", 1)[1].strip())
    for dom, ok, why in signed:
        same = _org(dom) == org
        if ok:
            add(f"Signed by {dom}: the signature verifies", "Checked here against the key in its DNS." + ("" if same else f" But {dom} is not {org}."), same)
        elif has_body:
            add(f"Signed by {dom}: the signature does not verify", why.capitalize() + ". Copying and pasting can change a message too.", None)
    if not msg.get_all("DKIM-Signature"):
        add("Not signed (no DKIM signature)", "Most genuine mail from organisations is signed.", False)

    # the reader's own mail provider's results
    ar = auth_results([str(v) for v in msg.get_all("Authentication-Results") or []])
    for kind in ("dmarc", "dkim", "spf"):
        if kind in ar:
            res = ar[kind]
            dom = ar.get(kind + "_domain") or ""
            add(f"{kind.upper()}: {res}" + (f" ({dom})" if dom else ""), f"As your mail provider ({ar.get('by') or 'the receiving server'}) recorded it on arrival.",
                True if res == "pass" else False if res in ("fail", "softfail", "permerror") else None)  # fmt: skip

    verified = any(ok and _org(d) == org for d, ok, _ in signed)
    if verified:
        level, words = "genuine", f"Genuine: it was signed by {org} and has not been changed"
    elif ar.get("dmarc") == "pass" and _org(ar.get("dmarc_domain") or org) == org:
        level, words = "genuine", f"Genuine, as your mail provider found: it passed {org}'s DMARC check"
    elif ar.get("dmarc") == "fail" or (ar.get("dkim") in ("fail", "none") and ar.get("spf") in ("fail", "softfail")):
        level, words = "not_genuine", f"Not genuine: it failed the checks for {org}, so it probably did not come from there"
    elif not ar and not signed:
        level, words = "unknown", "Cannot tell: paste the whole message with its headers (\"Show original\" in Gmail, \"View source\" in Outlook)"
    else:
        level, words = "unknown", f"Not proven: nothing shows that {org} sent it"
    if level == "genuine" and any(c["good"] is False for c in checks):
        words += ", but see the warnings"
    return {"verdict": level, "words": words, "from": addr, "from_domain": fdom, "checks": checks, "subject": "web:" + org if domain_of(org) == org else None,
            "note": f"A genuine message from {org} only helps if {org} is who you think: Tell me about {org} says whether it is the official website."}  # fmt: skip
