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


def chunks(secs: list[tuple[str, str]], names: list[str], ref: date) -> list[str]:
    """The text the model is given, in chunks; the email always, documents only where something worth reading is."""
    who = re.compile("|".join(re.escape(n) for n in names if n.strip()), re.IGNORECASE) if any(n.strip() for n in names) else None
    picked: list[str] = []
    for src, text in secs:
        for k in range(0, len(text), CHUNK):
            part = text[k : k + CHUNK]
            if src == "email" or SIGNALS.search(part) or D.dates(part, ref) or (who and who.search(part)):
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


def merge(found: dict[str, Any], cal: list[dict[str, Any]], linked: list[dict[str, Any]]) -> dict[str, Any]:
    """One list of each kind, with calendar-file events first and repeats (same what and date) once."""
    events = cal + [e for e in found.get("events", []) if e.get("date")]
    actions = list(found.get("actions", []))
    for a in linked:
        if not any(a["link"] == x.get("link") for x in actions):
            actions.append(a)
    return {"events": _uniq(events, ("what", "date")), "actions": _uniq(actions, ("what", "due")), "orders": found.get("orders", []),
            "info": found.get("info", "")}  # fmt: skip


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


def tidy(found: dict[str, Any]) -> dict[str, Any]:
    """Dates and times the model wrote, made valid or dropped (an event with no valid date is dropped)."""
    ev = []
    for e in found.get("events", []):
        d = valid_date(e.get("date"))
        if d:
            ev.append({**e, "date": d, "end_date": valid_date(e.get("end_date")), "start_time": valid_time(e.get("start_time")),
                       "end_time": valid_time(e.get("end_time"))})  # fmt: skip
    ac = [{**a, "due": valid_date(a.get("due"))} for a in found.get("actions", [])]
    od = [{**o, "delivery": valid_date(o.get("delivery"))} for o in found.get("orders", [])]
    return {**found, "events": ev, "actions": ac, "orders": od}


def people_for(who: list[str], text: str, aliases: dict[str, str]) -> list[str]:
    """Person ids an item is for, from the names it gives (and the aliases set on the Inbox page: a child's name, their class,
    year group or scout section)."""
    hits: list[str] = []
    hay = " ".join(who) + " " + text
    for alias, pid in aliases.items():
        if alias.strip() and re.search(r"(?<!\w)" + re.escape(alias.strip()) + r"(?!\w)", hay, re.IGNORECASE) and pid not in hits:
            hits.append(pid)
    return hits
