"""From an email's text to proposals: events, things to do and orders, each with where it came from.

Calendar files become events as they are. Without a model, each line with a date is a candidate: a line that asks for
something by a date ("return the form by 9 January") is a thing to do, any other an event. With a model, its answer is used
for the text, and the calendar files and payment links are added to it. Long documents are cut into chunks and only the
chunks that mention a date, money, something to bring, a deadline, a reply or one of the household's names go to the model.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from app.modules.inbox import dates as D

CHUNK = 6000  # characters, roughly 1.5k tokens
MAX_CHUNKS = 8
SIGNALS = re.compile(r"£|\bbring\b|\bdeadline\b|\bby\s+(mon|tue|wed|thu|fri|sat|sun|\d)|\breply\b|\breturn\b|\bconsent\b|"
                     r"\bpay\b|\bbook\b|\bkit\b|\buniform\b|\bnon-uniform\b|\bclosed\b|\binset\b|\btrip\b|\bdelivery\b", re.IGNORECASE)  # fmt: skip
DUE = re.compile(r"\b(by|before|no later than|deadline|due|closes?|return(ed)?|reply|respond|pay|book|sign(ed)?)\b", re.IGNORECASE)
PAY_HOSTS = ("parentpay.com", "scopay.com", "schoolmoney.co.uk", "schoolgateway.com", "arbor-education.com", "arbor.sc", "classforkids.io")
FORM_HOSTS = ("forms.gle", "forms.office.com", "forms.microsoft.com", "docs.google.com")


def sections(body: str, docs: list[dict[str, Any]], pages: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """(source, text) for the email and each document page and fetched page."""
    out = [("email", body)] if body.strip() else []
    for d in docs:
        for i, p in enumerate(d.get("pages") or []):
            if p.strip():
                out.append((f"{d['name']} page {i + 1}" if len(d["pages"]) > 1 else d["name"], p))
    for p in pages:
        if p.get("text", "").strip():
            out.append((p["host"], p["text"]))
    return out


def chunks(secs: list[tuple[str, str]], names: list[str], ref: date, everything: bool = False) -> list[str]:
    """The text the model is given, in chunks; the email always, documents only where something worth reading is (a
    scanned letter is the document itself: all of it, with everything)."""
    who = re.compile("|".join(re.escape(n) for n in names if n.strip()), re.IGNORECASE) if any(n.strip() for n in names) else None
    picked: list[str] = []
    for src, text in secs:
        for k in range(0, len(text), CHUNK):
            part = text[k : k + CHUNK]
            if everything or src == "email" or SIGNALS.search(part) or D.dates(part, ref) or (who and who.search(part)):
                picked.append(f"[{src}]\n{part}")
    out, cur = [], ""
    for p in picked:
        if cur and len(cur) + len(p) > CHUNK:
            out.append(cur)
            cur = ""
        cur += ("\n\n" if cur else "") + p
    if cur:
        out.append(cur)
    return out[:MAX_CHUNKS]


def strip_quoted(body: str) -> str:
    """The text without quoted replies, signatures' tails and the usual footers."""
    lines = []
    for ln in body.split("\n"):
        s = ln.strip()
        if re.match(r"^On .{5,120} wrote:$", s) or s in ("-- ", "--"):
            break
        if s.startswith(">"):
            continue
        if re.match(r"^(sent from my (iphone|ipad|android)|get outlook for)", s, re.IGNORECASE):
            continue
        lines.append(ln)
    text = "\n".join(lines)
    text = re.split(r"\n\s*(This (e-?mail|message) (and any|is confidential|may contain)|Disclaimer:|DISCLAIMER)", text, maxsplit=1)[0]
    return text.strip()


def _short(s: str, n: int = 140) -> str:
    s = re.sub(r"\s+", " ", s).strip(" -•*:")
    return s if len(s) <= n else s[: n - 1].rsplit(" ", 1)[0] + "…"


def by_rules(secs: list[tuple[str, str]], sent: date) -> dict[str, list[dict[str, Any]]]:
    """Candidates from dates in the text, for when no model reads it."""
    events, actions = [], []
    for src, text in secs:
        for line in re.split(r"\n|(?<=[.!?])\s+(?=[A-Z])", text):
            found = D.dates(line, sent)
            if not found or len(line.strip()) < 8:
                continue
            ts = D.times(line)
            money = D.amounts(line)
            d = found[0].day
            what = _short(line)
            if DUE.search(line):
                actions.append({"what": what, "due": d.isoformat(), "who": [], "link": None, "cost": money[0] if money else None, "source": src})
            else:
                events.append({"what": what, "date": d.isoformat(), "end_date": found[1].day.isoformat() if len(found) > 1 and found[1].day > d else None,
                               "start_time": ts[0][1].strftime("%H:%M") if ts else None,
                               "end_time": ts[0][2].strftime("%H:%M") if ts and ts[0][2] else None,
                               "where": None, "who": [], "bring": None, "cost": money[0] if money else None, "source": src})  # fmt: skip
    return {"events": events[:15], "actions": actions[:15], "orders": []}


def from_calendar(docs_events: list[dict[str, Any]], tz: Any) -> list[dict[str, Any]]:
    out = []
    for e in docs_events:
        s, en = e.get("start"), e.get("end")
        if isinstance(s, str):
            s = datetime.fromisoformat(s) if "T" in s else date.fromisoformat(s)
        if isinstance(en, str):
            en = datetime.fromisoformat(en) if "T" in en else date.fromisoformat(en)
        if e.get("method") == "CANCEL" or (e.get("status") or "").upper() == "CANCELLED":
            continue
        if isinstance(s, datetime):
            s = s.astimezone(tz)
            en = en.astimezone(tz) if isinstance(en, datetime) else None
            out.append({"what": e.get("summary") or "Event", "date": s.date().isoformat(), "start_time": s.strftime("%H:%M"),
                        "end_date": en.date().isoformat() if en and en.date() != s.date() else None,
                        "end_time": en.strftime("%H:%M") if en else None, "where": e.get("location"), "who": [], "bring": None,
                        "cost": None, "source": "calendar file", "repeats": bool(e.get("rrule"))})  # fmt: skip
        elif isinstance(s, date):
            last = (en.toordinal() - 1) if isinstance(en, date) else s.toordinal()
            out.append({"what": e.get("summary") or "Event", "date": s.isoformat(),
                        "end_date": date.fromordinal(last).isoformat() if last > s.toordinal() else None, "start_time": None,
                        "end_time": None, "where": e.get("location"), "who": [], "bring": None, "cost": None, "source": "calendar file",
                        "repeats": bool(e.get("rrule"))})  # fmt: skip
    return out


def link_actions(links: list[dict[str, Any]], dues: list[str]) -> list[dict[str, Any]]:
    """A thing to do for each payment or form link (opened by a person, never by World Assistant)."""
    out = []
    for lk in links:
        if lk.get("how") != "open-yourself":
            continue
        host = lk.get("host") or ""
        due = dues[0] if dues else None
        if any(host == h or host.endswith("." + h) for h in PAY_HOSTS):
            out.append({"what": "Pay online (" + host + ")",
                        "due": due, "who": [], "link": lk["real"], "cost": None, "source": "a link in the email"})  # fmt: skip
        elif any(host == h or host.endswith("." + h) for h in FORM_HOSTS) and ("/forms" in lk["real"] or "forms." in host or host == "forms.gle"):
            out.append({"what": "Reply on the form", "due": due, "who": [], "link": lk["real"], "cost": None, "source": "a link in the email"})
    seen, uniq = set(), []
    for a in out:
        if a["link"] not in seen:
            seen.add(a["link"])
            uniq.append(a)
    return uniq[:4]


OPTIONAL = re.compile(r"\bopt[- ]?in\b|\bsign[- ]?up\b|register your interest|if you (would|'d) like|if you are (happy|able|willing)|"
                      r"\bvolunteer|would you like|\bwe need your help|\bplease consider|\bfundrais|\bdonat|\bsponsor|\bif you can help",
                      re.IGNORECASE)  # fmt: skip
OPTIONAL_ACTION = re.compile(r"opt[- ]?in|sign[- ]?up|complete (the|this) (short )?form|fill (in|out) the form|spread the word|"
                             r"let (us|them) know|tell (family|friends)|register (your )?interest|volunteer|donat", re.IGNORECASE)  # fmt: skip


def _sentence(text: str, start: int, end: int) -> str:
    a = max(text.rfind(".", 0, start), text.rfind("\n", 0, start)) + 1
    b = min([i for i in (text.find(".", end), text.find("\n", end)) if i >= 0] or [len(text)])
    return _short(text[a:b], 160)


def decisions_by_rules(text: str, subject: str, links_: list[dict[str, Any]], sent: date) -> list[dict[str, Any]]:
    """An optional request (opt in, sign up, volunteer, fundraise) with a link to answer on: one decision, with an option
    for each roughly dated part ("boards in early 2027", "a second campaign in July")."""
    if not OPTIONAL.search(text):
        return []
    answer = [lk for lk in links_ if lk.get("how") == "open-yourself" and not any(
        (lk.get("host") or "") == h or (lk.get("host") or "").endswith("." + h) for h in PAY_HOSTS)]
    if not answer:
        return []
    options = []
    for v in D.vague(text, sent):
        options.append({"choice": _sentence(text, v.start, v.end), "when": v.day.isoformat(), "then": _sentence(text, v.start, v.end)})
    for f in D.dates(text, sent):
        line = _sentence(text, f.start, f.end)
        if not DUE.search(line):
            options.append({"choice": line, "when": f.day.isoformat(), "then": line})
    deadline = next((f.day.isoformat() for f in D.dates(text, sent) if DUE.search(_sentence(text, f.start, f.end))), None)
    return [{"question": "Take part? " + (subject or "this request")[:200], "link": answer[0]["real"], "deadline": deadline,
             "options": _uniq(options, ("choice", "when"))[:6], "source": "email"}]  # fmt: skip


def merge(found: dict[str, Any], cal: list[dict[str, Any]], linked: list[dict[str, Any]],
          decided: list[dict[str, Any]] | None = None) -> dict[str, Any]:  # fmt: skip
    """One list of each kind, with calendar-file events first and repeats (same what and date) once. When the email is an
    optional request, it is one decision: the things to do that only belong to taking part (opt in, fill in the form,
    spread the word, or anything with the decision's link) are folded into it rather than suggested as jobs."""
    events = cal + [e for e in found.get("events", []) if e.get("date")]
    actions = list(found.get("actions", []))
    decisions = [d for d in (found.get("decisions") or []) if d.get("question")] or list(decided or [])
    for a in linked:
        if not any(a["link"] == x.get("link") for x in actions):
            actions.append(a)
    if decisions:
        dlinks = {d.get("link") for d in decisions if d.get("link")}
        for d in decisions:  # a decision without a link takes the one the email gives for answering
            if not d.get("link"):
                d["link"] = next((a.get("link") for a in actions if a.get("link")), None)
                dlinks.add(d["link"])
        actions = [a for a in actions if not (a.get("link") and a["link"] in dlinks) and not OPTIONAL_ACTION.search(a.get("what") or "")]
        whens = {o.get("when") for d in decisions for o in d.get("options") or [] if o.get("when")}
        events = [e for e in events if e.get("source") == "calendar file" or e.get("date") not in whens]  # those are its options
    return {"events": _uniq(events, ("what", "date")), "actions": _uniq(actions, ("what", "due")), "orders": found.get("orders", []),
            "decisions": decisions[:3], "info": found.get("info", "")}  # fmt: skip


def _uniq(items: list[dict[str, Any]], keys: tuple[str, str]) -> list[dict[str, Any]]:
    seen, out = set(), []
    for i in items:
        k = (str(i.get(keys[0]) or "").lower().strip(), str(i.get(keys[1]) or ""))
        if k not in seen and k[0]:
            seen.add(k)
            out.append(i)
    return out


def valid_date(v: Any) -> str | None:
    try:
        return date.fromisoformat(str(v)[:10]).isoformat() if v else None
    except ValueError:
        return None


def valid_time(v: Any) -> str | None:
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(v or "").strip())
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


# Not things to do: a bare "call/email us" line (contact_only: a sender's contact details), a bill's
# "would you like to switch tariff?" (Compare tariffs answers that), and choices that are only yes or no
_CONTACT_VERB = re.compile(r"(call|phone|ring|text|email|e-mail|contact|visit)", re.IGNORECASE)
_CONTACT_WORD = re.compile(r"(us|or|on|at|to|minicom|textphone|free|[0-9()+\-]+|[^\s@]+@[^\s@]+|(https?://)?[a-z0-9-]+\.[^\s]+)", re.IGNORECASE)


def contact_only(what: str) -> bool:
    """'Call 0800 000 0000 or minicom ...', 'Email hello@supplier.example': a sender's contact details, not a thing to do."""
    words = what.replace(",", " ").split()
    return len(words) > 1 and bool(_CONTACT_VERB.fullmatch(words[0])) and all(_CONTACT_WORD.fullmatch(w.rstrip(".;:")) for w in words[1:])


SWITCH_TARIFF = re.compile(r"\bswitch\b.*\b(tariff|supplier)s?\b", re.IGNORECASE)
YES_NO = re.compile(r"^\s*(yes|no|maybe|not sure|yes please|no thanks?)\W*$", re.IGNORECASE)
# A shop's small print written as a job, in any email that is not read as an order (orders.py)
SMALL_PRINT = re.compile(r"\bno (further )?action (is )?(required|needed|necessary)\b|\brefunds? (amount|within|may|will|takes?)\b|\bget (a |your )?refund\b|"
                         r"\breturn\b.*\b(faulty|unwanted|perishable|receipt|items?|products?|goods)\b.*\b(days|receipt|refund)\b|"
                         r"\bterms (and|&) conditions\b", re.IGNORECASE)  # fmt: skip
NOT_SHOPPING = re.compile(r"^\s*(review|check|return|contact|call|see|view|read|decide|confirm|collect|pay|visit|track|manage|change)\b", re.IGNORECASE)
PAY = re.compile(r"^(review and )?pay\b", re.IGNORECASE)


def _one_payment(actions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """A bill's "pay the bill", "pay the gas charges", "pay the electricity charges": one, the one due last (dates
    the model filled in are earlier)."""
    pays = [a for a in actions if PAY.match(str(a.get("what") or "").strip())]
    if len(pays) < 2:
        return actions
    keep = max(pays, key=lambda a: (a.get("due") or "", -len(str(a.get("what") or ""))))
    return [a for a in actions if a is keep or a not in pays]


def tidy(found: dict[str, Any]) -> dict[str, Any]:
    """Dates and times the model wrote, made valid or dropped (an event with no valid date is dropped); things to do and
    choices that are not (contact_only, SMALL_PRINT, SWITCH_TARIFF, YES_NO) dropped; a choice's link kept only if it is a web address."""
    ev = []
    for e in found.get("events", []):
        d = valid_date(e.get("date"))
        if d:
            ev.append({**e, "date": d, "end_date": valid_date(e.get("end_date")), "start_time": valid_time(e.get("start_time")),
                       "end_time": valid_time(e.get("end_time"))})  # fmt: skip
    ac = _one_payment([{**a, "due": valid_date(a.get("due"))} for a in found.get("actions", [])
                       if not contact_only(str(a.get("what") or "")) and not SMALL_PRINT.search(str(a.get("what") or ""))])  # fmt: skip
    od = [{**o, "delivery": valid_date(o.get("delivery")), "add_to_list": [x for x in o.get("add_to_list") or [] if not NOT_SHOPPING.match(str(x))]} for o in found.get("orders", [])]
    de = [{**d, "deadline": valid_date(d.get("deadline")),
           "link": d.get("link") if re.match(r"https?://[a-z0-9-]+\.", str(d.get("link") or ""), re.IGNORECASE) else None,
           "options": [{**o, "when": valid_date(o.get("when")) or _month(o.get("when"))} for o in d.get("options") or []
                       if not YES_NO.match(str(o.get("choice") or ""))]}
          for d in found.get("decisions", []) if not SWITCH_TARIFF.search(str(d.get("question") or ""))]  # fmt: skip
    return {**found, "events": ev, "actions": ac, "orders": od, "decisions": de}


def _month(v: Any) -> str | None:
    m = re.fullmatch(r"(\d{4})-(\d{2})", str(v or "").strip())
    return f"{m.group(1)}-{m.group(2)}-01" if m and 1 <= int(m.group(2)) <= 12 else None


def people_for(who: list[str], text: str, aliases: dict[str, str]) -> list[str]:
    """Person ids an item is for, from the names it gives (and the aliases set on the Inbox page: a child's name, their class,
    year group or scout section)."""
    hits: list[str] = []
    hay = " ".join(who) + " " + text
    for alias, pid in aliases.items():
        if alias.strip() and re.search(r"(?<!\w)" + re.escape(alias.strip()) + r"(?!\w)", hay, re.IGNORECASE) and pid not in hits:
            hits.append(pid)
    return hits
