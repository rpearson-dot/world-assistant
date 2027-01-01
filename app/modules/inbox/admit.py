"""Which emails are read: only those from a person allowed to email Home and life, proved to come from their address, or
proved to have been forwarded, or sent as a calendar invitation, by them.

The proof is the receiving server's own verdict. Gmail writes an Authentication-Results header on every message it
receives, above anything the sender wrote; the topmost one, written by mx.google.com, says whether the message's DKIM
signature verified and for which domain, and whether it passed DMARC. A message is admitted when that header says DKIM
passed for the From address's domain (or a domain it belongs to), or DMARC passed for it. Anything else, and anything
from an address no permitted person has, is quarantined: its sender, subject and date are kept, its body is never read.

Two more ways a permitted person's mail arrives, each proved the same way:

- **Forwarded automatically** (a rule in iCloud Mail or a filter in Gmail): the From line is the original sender's, but
  the envelope sender is the person's own address (Gmail writes it name+caf_=...@gmail.com), and the mailbox's server
  says SPF passed for it, which only that provider's servers, sending for that account, can do. The person must use one
  of the big mail providers (whose servers send only as the signed-in account), and the original must itself check out
  (DKIM or DMARC for its sender, or the forwarder's ARC seal passing), so a forged "Ocado" email stays out.
- **An Apple Calendar invitation** (noreply@email.apple.com, "X invited you to...", the shared address added as a
  guest): signed by Apple, its organiser is the person. It is noted, not offered as an event, unless the Inbox page says
  to offer them: it is already in the family's calendars.
"""

from __future__ import annotations

import re
from email.message import Message
from typing import Any

TRUSTED = ("mx.google.com",)
_RESULT = re.compile(r"\b(dkim|spf|dmarc)\s*=\s*([a-z]+)([^;]*)", re.IGNORECASE)
_PROP = re.compile(r"\b(header\.d|header\.i|header\.from|smtp\.mailfrom)\s*=\s*\"?([^\s;\"()]+)", re.IGNORECASE)
# Mail providers whose servers send only as the signed-in account: an SPF pass for one of their addresses as the
# envelope sender means that account sent (or forwarded) it
PROVIDERS = {"gmail.com", "googlemail.com", "icloud.com", "me.com", "mac.com", "outlook.com", "hotmail.com", "hotmail.co.uk",
             "live.com", "live.co.uk", "yahoo.com", "yahoo.co.uk", "proton.me", "protonmail.com"}  # fmt: skip
APPLE_INVITE = "an Apple Calendar invitation"


def verdict(msg: Message, trusted: tuple[str, ...] = TRUSTED) -> dict[str, Any]:
    """The receiving server's results from the topmost Authentication-Results header, when a trusted server wrote it:
    {by, dkim: [(result, domain)], dmarc: (result, domain)}; {} when there is no such header."""
    values = msg.get_all("Authentication-Results") or []
    if not values:
        return {}
    v = " ".join(str(values[0]).split())
    by = v.split(";", 1)[0].strip().lower()
    if by not in trusted:
        return {"by": by, "untrusted": True}
    out: dict[str, Any] = {"by": by, "dkim": [], "dmarc": None, "spf": None, "arc": None}
    for part in v.split(";")[1:]:
        m = _RESULT.match(part.strip())  # the result this part is about (not one quoted inside an arc=... comment)
        if not m:
            continue
        kind, result = m.group(1).lower(), m.group(2).lower()
        props = {k.lower(): p.lower() for k, p in _PROP.findall(m.group(3))}
        dom = (props.get("header.d") or props.get("header.i") or props.get("header.from") or "").rsplit("@", 1)[-1]
        if kind == "dkim":
            out["dkim"].append((result, dom))
        elif kind == "dmarc" and out["dmarc"] is None:
            out["dmarc"] = (result, dom)
        elif kind == "spf" and out["spf"] is None:
            out["spf"] = (result, props.get("smtp.mailfrom", ""))
    arc = re.search(r"(?:^|;)\s*arc\s*=\s*([a-z]+)", v, re.IGNORECASE)
    out["arc"] = arc.group(1).lower() if arc else None
    return out


def _belongs(signed: str, sender: str) -> bool:
    """A DKIM domain that is the sender's domain, or one the sender's domain is part of (mail.x.org signs for x.org)."""
    return bool(signed) and (sender == signed or sender.endswith("." + signed) or signed.endswith("." + sender))


def _authentic(v: dict[str, Any], dom: str) -> str | None:
    """Why the original checks out for its sender's domain, or None."""
    if any(r == "pass" and _belongs(d, dom) for r, d in v["dkim"]):
        return "DKIM passed"
    if v["dmarc"] and v["dmarc"][0] == "pass" and _belongs(v["dmarc"][1] or dom, dom):
        return "DMARC passed"
    return None


def forwarder(v: dict[str, Any]) -> str:
    """The account that sent it on, from the envelope sender SPF passed for: name+caf_=...@gmail.com -> name@gmail.com."""
    if not v.get("spf") or v["spf"][0] != "pass" or "@" not in (v["spf"][1] or ""):
        return ""
    local, _, dom = v["spf"][1].lower().rpartition("@")
    if dom not in PROVIDERS:
        return ""
    return local.split("+", 1)[0] + "@" + dom


_ORGANIZER = re.compile(r'^ORGANIZER((?:;[\w-]+=(?:"[^"\n]*"|[^";:,\n]*)(?:,(?:"[^"\n]*"|[^";:,\n]*))*)*):(?:mailto:)?(\S+)$', re.IGNORECASE | re.MULTILINE)
_EMAIL = re.compile(r';([\w-]+)=("[^"\n]*"|[^";:\n]*)')
_STAND_IN = ("imip.me.com", "imip.icloud.com")  # Apple's made-up addresses, which take the replies


def organiser(msg: Message) -> str:
    """The ORGANIZER address of a calendar invitation in the message, if there is one. Apple may put a stand-in address
    there (2_abc@imip.me.com) and the person's own in its EMAIL parameter. Parameters are read with their quotes, so a
    name someone chose ("x;EMAIL=you@...") is never taken for one."""
    for part in msg.walk():
        if part.get_content_type() in ("text/calendar", "application/ics"):
            try:
                body = part.get_content()
            except (LookupError, ValueError):
                continue
            if isinstance(body, bytes):
                body = body.decode("utf-8", "replace")
            unfolded = re.sub(r"\n[ \t]", "", str(body).replace("\r\n", "\n"))
            m = _ORGANIZER.search(unfolded)
            if m:
                addr = m.group(2).strip().lower()
                own = next((v.strip('"').strip().lower() for k, v in _EMAIL.findall(m.group(1)) if k.upper() == "EMAIL"), "")
                return own if own and ("@" not in addr or addr.rsplit("@", 1)[-1] in _STAND_IN) else addr
    return ""


def _on_behalf(msg: Message, dom: str, senders: dict[str, Any], trusted: tuple[str, ...]) -> tuple[Any | None, str]:
    """Not from a permitted address: forwarded automatically by one of them, or their Apple Calendar invitation?"""
    v = verdict(msg, trusted)
    if not v or v.get("untrusted"):
        return None, "not from an address allowed to email Home and life"
    fwd = forwarder(v)
    if fwd and senders.get(fwd) is not None:
        ok = _authentic(v, dom) or ("its forwarder's ARC seal passed" if v.get("arc") == "pass" else None)
        if ok:
            return senders[fwd], f"forwarded automatically by {fwd} ({ok} for {dom})"
        return None, f"forwarded by {fwd}, but the original's signature did not check out"
    if _belongs("apple.com", dom) and any(r == "pass" and _belongs(d, "apple.com") for r, d in v["dkim"]):
        org = organiser(msg)
        if org and senders.get(org) is not None:
            return senders[org], f"{APPLE_INVITE} from {org}"
        return None, (f"an Apple invitation organised by {org[:120]}, which is not an address of anyone allowed to email Home and life (add it on the People page)"
                      if org else "an Apple invitation that does not say who organised it")  # fmt: skip
    return None, "not from an address allowed to email Home and life"


def check(msg: Message, from_addr: str, senders: dict[str, Any], trusted: tuple[str, ...] = TRUSTED) -> tuple[Any | None, str]:
    """(the person it is from, or None, and why). `senders` is app.people.mail_senders: {address: Person}."""
    person = senders.get(from_addr.lower())
    dom = from_addr.rsplit("@", 1)[-1].lower()
    if person is None:
        return _on_behalf(msg, dom, senders, trusted)
    v = verdict(msg, trusted)
    if not v:
        return None, "no Authentication-Results header from the mailbox's own server"
    if v.get("untrusted"):
        return None, f"the topmost Authentication-Results header is from {v['by']}, not the mailbox's own server"
    ok = _authentic(v, dom)
    if ok:
        return person, ok
    return None, "its signature did not check out (DKIM and DMARC did not pass for " + dom + ")"
