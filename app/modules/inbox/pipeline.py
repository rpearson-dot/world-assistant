"""The shared inbox's steps: collect, admit, unwrap, sort, read the attachments and safe links, extract, propose.

    collect  (inbox_collect, every 15 minutes): new messages from the mailbox. Each is admitted or quarantined (admit.py);
             an admitted one is unwrapped, sorted, its attachments and trusted links read, and its sender told by ntfy
             that it arrived. With no model chosen it is proposed from at once; otherwise it waits for the reader.
    read     (inbox_read, every 5 minutes): one waiting email at a time through the chosen model, then proposed from.
    propose  what was found becomes proposals on the Inbox page: an event (sent as a calendar invitation when accepted),
             a thing to do (on Home and life when accepted), an order (items to the shopping list when accepted). A later
             email that moves an accepted event's date proposes the change. Senders switched to act by themselves have
             their events and things to do accepted without asking.
    daily    (inbox_daily): raw emails past the retention time forgotten (what was found is kept), quarantined ones
             forgotten after 30 days, and admins told once a day if any were quarantined. On Sundays each person is sent
             their week ahead.
"""

from __future__ import annotations

import json
import logging
import re
import time
from datetime import UTC, date, datetime, timedelta
from email import message_from_bytes
from email.policy import default as default_policy
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app.config import get_settings
from app.modules.inbox import (
    admit,
    docs,
    extract,
    invite,
    kinds,
    links,
    llm,
    mailbox,
    orders,
    sort,
    unwrap,
)

log = logging.getLogger("wa.inbox")
SETTINGS_KEY = "inbox.settings"
STATE_KEY = "inbox.state"
MAILBOX_KEY = "inbox_app_password"
FEED = "inbox_ical_url"
AUTO_KINDS = ("event", "action")
DEFAULTS: dict[str, Any] = {
    "enabled": False, "address": "", "imap_host": "imap.gmail.com", "smtp_host": "smtp.gmail.com", "folder": "INBOX",
    "retention_days": 30, "link_sites": [], "aliases": {}, "invite_self": True, "default_invitees": [],
    "auto": {c: False for c in sort.CATEGORIES}, "assistant": False, "digest": True,
    "ai": {"kind": "none", "url": "", "model": "", "threads": 6, "hosted": False, "hosted_ok": False,
           # Reading pictures: pages Tesseract read badly, or that are mostly pictures, are looked at by a vision model
           "vision": {"kind": "none", "url": "", "model": "", "hosted": False, "hosted_ok": False, "pages": 4}},
    "self_employed": False,
    "apple_invites": "note",  # an Apple Calendar invitation from one of the household: noted (it is in their calendar), or offered as an event
}  # fmt: skip
MAX_TRIES = 3
READ_BUDGET_S = 240


def tz() -> ZoneInfo:
    return ZoneInfo(get_settings().local_tz)


async def _get(conn: Any, key: str) -> dict[str, Any]:
    v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": key})).scalar()
    v = json.loads(v) if isinstance(v, str) else v
    return dict(v or {})


async def _put(conn: Any, key: str, value: dict[str, Any]) -> None:
    await conn.execute(text("INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
                            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
                       {"k": key, "v": json.dumps(value)})  # fmt: skip


async def settings(engine: Any) -> dict[str, Any]:
    async with engine.connect() as conn:
        v = await _get(conn, SETTINGS_KEY)
    out = {**DEFAULTS, **v}
    out["auto"] = {**DEFAULTS["auto"], **(v.get("auto") or {})}
    out["ai"] = {**DEFAULTS["ai"], **(v.get("ai") or {})}
    out["ai"]["vision"] = {**DEFAULTS["ai"]["vision"], **((v.get("ai") or {}).get("vision") or {})}
    cfg = get_settings()
    if "ai" not in v and cfg.ollama_url:  # nothing chosen yet, and the bundled Ollama runs: use it
        out["ai"] = {**out["ai"], "kind": "ollama", "model": cfg.ollama_model or llm.DEFAULT_MODEL["ollama"]}
    return out


async def save_settings(engine: Any, st: dict[str, Any]) -> None:
    async with engine.begin() as conn:
        await _put(conn, SETTINGS_KEY, st)


def key_value(name: str) -> str:
    from app.config import read_secret

    try:
        return (read_secret(name) or "").strip()
    except Exception:  # noqa: BLE001 - not set
        return ""


# --- collect ----------------------------------------------------------------------------------------------------------


async def collect(engine: Any, fetched: dict[str, Any] | None = None, reader: Any = None) -> dict[str, Any]:
    """New messages from the mailbox, admitted or quarantined. `fetched` and `reader` are for tests."""
    from app.people import mail_senders

    st = await settings(engine)
    if fetched is None:
        if not st["enabled"]:
            return {"skipped": "the shared inbox is switched off (the Inbox's settings)"}
        pw = key_value(MAILBOX_KEY)
        if not st["address"] or not pw:
            return {"skipped": "set the shared address and its app password in the Inbox's settings"}
        async with engine.connect() as conn:
            state = await _get(conn, STATE_KEY)
        last = (state.get("last") or {}).get(st["folder"])
        fetched = await mailbox.fetch(st, pw, tuple(last) if last else None)
    senders = await mail_senders(engine)
    counts = {"admitted": 0, "quarantined": 0}
    top = 0
    for uid, raw, received in fetched["messages"]:
        top = max(top, uid)
        try:
            _, status = await _take(engine, st, fetched["uidvalidity"], uid, raw, received, senders, reader)
        except Exception as exc:
            log.warning("inbox: message %s could not be taken: %s", uid, exc, exc_info=True)
            continue
        if status:
            counts["admitted" if status != "quarantined" else "quarantined"] += 1
    if top:
        async with engine.begin() as conn:
            state = await _get(conn, STATE_KEY)
            was = (state.get("last") or {}).get(st["folder"])
            if was and was[0] == fetched["uidvalidity"]:
                top = max(top, int(was[1]))
            state.setdefault("last", {})[st["folder"]] = [fetched["uidvalidity"], top]
            await _put(conn, STATE_KEY, state)
    return {**counts, "more": bool(fetched.get("more"))}


async def _take(engine: Any, st: dict[str, Any], uv: int, uid: int, raw: bytes, received: datetime | None,
                senders: dict[str, Any], reader: Any) -> tuple[int | None, str | None]:  # fmt: skip
    async with engine.connect() as conn:
        seen = (await conn.execute(text("SELECT 1 FROM inbox_message WHERE mailbox = :m AND uidvalidity = :v AND uid = :u"),
                                   {"m": st["folder"], "v": uv, "u": uid})).first()  # fmt: skip
    if seen:
        return None, None
    if not raw:
        return await _store(engine, st, uv, uid, received, {"status": "quarantined", "why": "too large to read", "from_addr": "", "subject": ""}), "quarantined"
    msg = message_from_bytes(raw, policy=default_policy)
    frm, _ = unwrap.address(str(msg.get("From") or ""))
    subject = str(msg.get("Subject") or "")[:300]
    person, why = admit.check(msg, frm, senders)
    if person is None:
        mid = await _store(engine, st, uv, uid, received, {"status": "quarantined", "why": why, "from_addr": frm, "subject": subject})
        return mid, "quarantined"
    return await _ingest(engine, st, st["folder"], uv, uid, received, msg, raw, frm, subject, person.id, why, reader, receipt=True)


async def _ingest(engine: Any, st: dict[str, Any], mailbox: str, uv: int, uid: int, received: datetime | None, msg: Any,
                  raw: bytes, frm: str, subject: str, person_id: str | None, why: str, reader: Any,
                  receipt: bool, kind: str | None = None) -> tuple[int, str]:  # fmt: skip
    """An admitted (or pasted) email: unwrapped, sorted, its attachments and trusted links read, stored, then read. What
    it is (post, a recipe, to archive) is said by a word of the sender's (kinds.py) or `kind`; a recipe is handed to the
    Recipes page, not read as post."""
    u = unwrap.unwrap(msg)
    said, subject = kinds.of_email(msg, subject, u.note)
    kind = kind if kind in kinds.KINDS else said
    if u.date is not None and u.date.tzinfo is None:  # a forwarded "Date:" line as the mail app wrote it: the household's time
        u.date = u.date.replace(tzinfo=tz())
    if u.from_addr.endswith("@inbox.invalid"):  # pasted text with no sender in it
        u.from_addr, u.from_name, u.subject = "", "", "" if u.subject == "Pasted" else u.subject
    rules = await _rules(engine)
    cat, cat_why = sort.category(u.from_addr, rules)
    via = str(msg.get("X-WA-Via") or "")
    if cat == "unsorted" and via:  # sent for them by a service we know (Arbor for a school, say)
        cat, cat_why = sort.category(via, rules)
        cat_why += " (it was sent through " + via.rsplit("@", 1)[-1] + ")"
    parts = [docs.read(a.name, a.ctype, a.data, tz()) for a in u.attachments[:15]]
    found = [links.sort(x, u.from_addr, st["link_sites"]) for x in links.found(u.text, u.html_links)]
    pages = await _read_links(found, reader)
    looking = any(d.view()["hard"] for d in parts) and llm.vision_cfg(st["ai"])["kind"] != "none"
    row = {"status": "looking" if looking else "queued" if st["ai"]["kind"] != "none" else "reading", "why": why + "; " + cat_why, "from_addr": frm,
           "subject": subject, "person_id": person_id, "orig_from": u.from_addr, "orig_name": u.from_name,
           "orig_date": u.date, "orig_subject": u.subject[:300], "note": u.note[:2000], "category": cat,
           "body_text": extract.strip_quoted(u.text)[:100_000],
           "parts": [_part(p) for p in parts] + pages, "links": found, "raw": raw, "kind": kind}  # fmt: skip
    mid = await _store(engine, st, uv, uid, received, row, mailbox=mailbox)
    if kind == "recipe":
        await hand_on(engine, mid, "recipes", skip_reading=True)
    if receipt:
        then = {"recipe": "It will be on the Recipes page in a few minutes.",
                "archive": "Reading it now, to file and keep."}.get(kind, "Reading it now.")  # fmt: skip
        await _tell(engine, f"inbox:got:{mid}", "Got it", f"Got it{'' if kind == 'post' else ', ' + kinds.LABEL[kind]}: '{u.subject or subject}'"
                    + (f" (from {u.from_name or u.from_addr})" if u.forwarded else "") + ". " + then, person_id)
    if kind == "recipe":
        return mid, "read"
    if row["status"] == "reading":
        await read_one(engine, mid)
    return mid, row["status"]


PASTED = "pasted"
MAX_PASTE = 5_000_000
_HEAD = re.compile(r"^(Received|Return-Path|Delivered-To|Message-ID|MIME-Version|Content-Type|DKIM-Signature|X-[\w-]+):", re.IGNORECASE | re.MULTILINE)


MAX_FILES = 10
MAX_FILES_BYTES = 30_000_000


def pasted_message(text_: str, raw: bytes | None = None, files: list[tuple[str, str, bytes]] | None = None) -> tuple[Any, bytes]:
    """A pasted email as a message: a whole .eml (or raw source with its headers) is read as it is; anything else (the
    text copied from a mail app, perhaps with its From/Sent/Subject lines) becomes the body of a note, and unwrapping
    finds the original inside it."""
    from email.message import EmailMessage

    if files:  # files dropped (a letter's PDF, a photo of one): attachments of a note holding any pasted text
        m0 = EmailMessage()
        m0["Subject"] = "Pasted"
        m0["From"] = "pasted@inbox.invalid"
        m0.set_content(text_ or "(files dropped on the Inbox page)")
        for name, ctype, data in files:
            main, _, sub = (ctype or "application/octet-stream").partition("/")
            m0.add_attachment(data, maintype=main or "application", subtype=sub or "octet-stream", filename=name[:200] or "file")
        return m0, bytes(m0)
    if raw is None:
        raw = text_.replace("\r\n", "\n").replace("\n", "\r\n").encode("utf-8")
    head = raw[:20_000].decode("utf-8", errors="replace")
    first_block = head.split("\r\n\r\n", 1)[0] if "\r\n\r\n" in head else head.split("\n\n", 1)[0]
    if _HEAD.search(first_block) and re.search(r"^From:", first_block, re.IGNORECASE | re.MULTILINE):
        return message_from_bytes(raw, policy=default_policy), raw
    body = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
    m = EmailMessage()
    got = unwrap.copied_head(body)
    if got:  # copied from a mail app's reading pane: subject, sender (and who sent it for them), maybe a date
        head, body = got
        m["Subject"] = head["subject"].replace("\n", " ")
        m["From"] = f'"{head["name"]}" <{head["address"]}>' if head["name"] else head["address"]
        if head.get("via"):
            m["X-WA-Via"] = head["via"]
        d = unwrap.when(head["date"]) if head["date"] else None
        if d is not None:
            from email.utils import format_datetime

            m["Date"] = format_datetime(d if d.tzinfo else d.replace(tzinfo=tz()))
    else:
        m["Subject"] = "Pasted"
        m["From"] = "pasted@inbox.invalid"
    m.set_content(body)
    return m, bytes(m)


async def paste(engine: Any, person_id: str | None, text_: str = "", raw: bytes | None = None, reader: Any = None,
                files: list[tuple[str, str, bytes]] | None = None, kind: str | None = None) -> dict[str, Any]:
    """An email pasted (or an .eml dropped) on the Inbox page by a signed-in person: read like a forwarded one. The
    person pasting it vouches for it, so there is no signature to check."""
    st = await settings(engine)
    if raw is None and not text_.strip() and not files:
        raise ValueError("nothing was pasted")
    if len(raw or text_.encode("utf-8")) > MAX_PASTE:
        raise ValueError("that is too large to read (5 MB at most)")
    if files and (len(files) > MAX_FILES or sum(len(f[2]) for f in files) > MAX_FILES_BYTES):
        raise ValueError(f"too many or too large files ({MAX_FILES} files and 30 MB at most)")
    msg, raw_b = pasted_message(text_, raw, files)
    frm, _ = unwrap.address(str(msg.get("From") or ""))
    async with engine.connect() as conn:
        uid = int((await conn.execute(text("SELECT coalesce(max(uid), 0) + 1 FROM inbox_message WHERE mailbox = :m"),
                                      {"m": PASTED})).scalar())  # fmt: skip
    mid, status = await _ingest(engine, st, PASTED, 0, uid, datetime.now(UTC), msg, raw_b, frm,
                                str(msg.get("Subject") or "")[:300], person_id, "pasted on the Inbox page", reader, receipt=False,
                                kind=kind)  # fmt: skip
    return {"id": mid, "status": status}


async def approve(engine: Any, mid: int, person_id: str | None, raw: bytes | None = None, reader: Any = None) -> dict[str, Any]:
    """Read an email that was set aside, because someone in the household vouches for it (as if they had pasted it): it
    is fetched from the mailbox again (`raw` is for tests) and counts as theirs. No receipt is sent."""
    st = await settings(engine)
    async with engine.connect() as conn:
        q = (await conn.execute(text("SELECT id, mailbox, uidvalidity, uid, received_at, why FROM inbox_message "
                                     "WHERE id = :i AND status = 'quarantined'"), {"i": mid})).mappings().first()  # fmt: skip
    if q is None:
        raise LookupError("no such email set aside")
    if raw is None:
        pw = key_value(MAILBOX_KEY)
        if not st["address"] or not pw:
            raise ValueError("set the shared address and its app password in the Inbox's settings")
        try:
            raw = await mailbox.fetch_one({**st, "folder": q["mailbox"]}, pw, int(q["uidvalidity"]), int(q["uid"]))
        except mailbox.MailError as exc:
            raise ValueError(str(exc)) from exc
    msg = message_from_bytes(raw, policy=default_policy)
    frm, _ = unwrap.address(str(msg.get("From") or ""))
    async with engine.begin() as conn:  # the set-aside row makes way for the email itself (same mailbox, UID)
        await conn.execute(text("DELETE FROM inbox_message WHERE id = :i AND status = 'quarantined'"), {"i": mid})
    new, status = await _ingest(engine, st, q["mailbox"], int(q["uidvalidity"]), int(q["uid"]), q["received_at"], msg, raw, frm,
                                str(msg.get("Subject") or "")[:300], person_id, "read by hand, vouched for on the Inbox page", reader,
                                receipt=False)  # fmt: skip
    return {"id": new, "status": status}


async def remove(engine: Any, mid: int) -> dict[str, Any]:
    """Forget an email and its undecided suggestions. Anything already accepted from it stays (the event in people's
    calendars, the job on Home and life): the email's row is kept, emptied, so those still point somewhere."""
    async with engine.begin() as conn:
        found = (await conn.execute(text("SELECT 1 FROM inbox_message WHERE id = :i"), {"i": mid})).first()
        if not found:
            raise LookupError("no such email")
        await conn.execute(text("DELETE FROM inbox_proposal WHERE message_id = :i AND state IN ('proposed', 'ignored')"), {"i": mid})
        kept = (await conn.execute(text("SELECT count(*) FROM inbox_proposal WHERE message_id = :i"), {"i": mid})).scalar()
        if kept:
            await conn.execute(text("UPDATE inbox_message SET status = 'removed', raw = NULL, body_text = NULL, "
                                    "parts = '[]'::jsonb, links = '[]'::jsonb, note = NULL WHERE id = :i"), {"i": mid})  # fmt: skip
        else:
            await conn.execute(text("DELETE FROM inbox_message WHERE id = :i"), {"i": mid})
    return {"removed": True, "kept_accepted": int(kept or 0)}


async def add_all(engine: Any, mid: int, who: str | None) -> dict[str, Any]:
    """Accept every suggestion still waiting from one email, as suggested. Returns what was done (orders' shopping is
    added by the api, which can reach the shopping list)."""
    async with engine.connect() as conn:
        ids = [(int(i), k) for i, k in await conn.execute(text(
            "SELECT id, kind FROM inbox_proposal WHERE message_id = :m AND state = 'proposed' ORDER BY id"), {"m": mid})]  # fmt: skip
    done, failed = [], []
    for pid, kind in ids:
        try:
            if kind == "order" and ((await proposal(engine, pid)) or {}).get("data", {}).get("offer_calendar"):
                r = await order_calendar(engine, pid, who)
                done.append({"id": r["event"], "kind": "event", "sent": r["sent"]})
                if not r["stays"]:
                    continue
            r = await accept(engine, pid, who)
            done.append({"id": pid, "kind": kind, **({"sent": r["sent"]} if "sent" in r else {})})
        except (ValueError, LookupError) as exc:
            failed.append({"id": pid, "kind": kind, "why": str(exc)})
    return {"added": done, "not_added": failed}


def _part(d: docs.Doc) -> dict[str, Any]:
    ev = [{**e, "start": e["start"].isoformat(), "end": e["end"].isoformat() if e.get("end") else None} for e in d.events]
    return {**d.view(), "texts": d.pages, "events_list": ev}


async def _read_links(found: list[dict[str, Any]], reader: Any) -> list[dict[str, Any]]:
    to_read = [f for f in found if f["how"] == "read"][: links.MAX_FETCH]
    if not to_read:
        return []
    own = reader is None
    reader = reader or links.Reader()
    out = []
    try:
        for f in to_read:
            try:
                ctype, body, final = await reader.get(f["real"])
            except links.FetchError as exc:
                f["read"] = str(exc)
                continue
            if "pdf" in ctype or body[:5] == b"%PDF-":
                d = docs.pdf(final.rsplit("/", 1)[-1] or "linked.pdf", body)
                out.append({**_part(d), "kind": "linked pdf", "host": f["host"], "url": final})
            elif "html" in ctype or "text/plain" in ctype:
                t, _ = unwrap.html_text(body.decode("utf-8", errors="replace")) if "html" in ctype else (body.decode("utf-8", errors="replace"), [])
                out.append({"name": f["host"], "kind": "page", "host": f["host"], "url": final, "texts": [t[: docs.MAX_TEXT]], "pages": 1})
            f["read"] = "read"
    finally:
        if own:
            await reader.aclose()
    return out


async def _store(engine: Any, st: dict[str, Any], uv: int, uid: int, received: datetime | None, row: dict[str, Any],
                 mailbox: str | None = None) -> int:
    cols = {"mailbox": mailbox or st["folder"], "uidvalidity": uv, "uid": uid, "received_at": received, **row}
    for k in ("parts", "links"):
        if k in cols:
            cols[k] = json.dumps(cols[k], default=str)
    names = list(cols)
    vals = ", ".join(f"CAST(:{n} AS jsonb)" if n in ("parts", "links") else f":{n}" for n in names)
    async with engine.begin() as conn:
        return int((await conn.execute(text(
            f"INSERT INTO inbox_message ({', '.join(names)}) VALUES ({vals}) RETURNING id"), cols)).scalar())  # nosec B608 - fixed column names


async def _rules(engine: Any) -> dict[str, str]:
    async with engine.connect() as conn:
        return {m: c for m, c in await conn.execute(text("SELECT match, category FROM inbox_rule"))}


async def _tell(engine: Any, key: str, title: str, body: str, person: str | None) -> None:
    from app import notify
    from app.notify_jobs import page_link

    try:
        await notify.send(engine, "inbox", key, title, body, tags=["email"], person=person, click=page_link("/inbox"))
    except Exception:
        log.warning("inbox: a notification was not sent", exc_info=True)


# --- read -------------------------------------------------------------------------------------------------------------


async def read_waiting(engine: Any, budget_s: float = READ_BUDGET_S) -> dict[str, Any]:
    """Emails waiting for the model, oldest first, until the time is used."""
    start = datetime.now(UTC)
    done = 0
    await reread_orders(engine)
    async with engine.connect() as conn:
        waiting = (await conn.execute(text("SELECT count(*) FROM inbox_message WHERE status = 'queued'"))).scalar()
    if waiting:
        await model_watch(engine)  # the model's digest checked before it reads anything
    while (datetime.now(UTC) - start).total_seconds() < budget_s:
        async with engine.connect() as conn:
            mid = (await conn.execute(text("SELECT id FROM inbox_message WHERE status = 'queued' ORDER BY collected_at LIMIT 1"))).scalar()
        if mid is None:
            break
        await read_one(engine, int(mid))
        done += 1
    return {"read": done}


async def read_one(engine: Any, mid: int, client: Any = None) -> dict[str, Any]:
    st = await settings(engine)
    async with engine.connect() as conn:
        m = (await conn.execute(text("SELECT * FROM inbox_message WHERE id = :i"), {"i": mid})).mappings().first()
    if m is None:
        return {}
    m = dict(m)
    sent = (m["orig_date"] or m["received_at"] or m["collected_at"]).astimezone(tz())
    parts = m["parts"] or []
    scanned = m.get("mailbox") == "scan"
    # a scan's own body is only the scanner's note ("1 page scanned at the printer"): not part of the letter
    secs = extract.sections("" if scanned else (m["body_text"] or ""),
                            [{"name": p["name"], "pages": p.get("texts") or []} for p in parts if p.get("texts")], [])  # fmt: skip
    cal_events = [e for p in parts for e in p.get("events_list") or []]
    cal = extract.from_calendar(cal_events, tz())
    links_, ai = m["links"] or [], st["ai"]
    if cal_events and apple_sent(m):  # an Apple Calendar invitation is its event: the rest is Accept/Decline buttons and small print
        secs, links_, ai = [], [], {**ai, "kind": "none"}
    dues = sorted({a for _, t in secs for a in [f.day.isoformat() for f in extract.D.dates(t, sent.date()) if extract.DUE.search(t)]})
    linked = extract.link_actions(links_, dues)
    if not scanned and m.get("kind") != "archive" and orders.is_order(m["category"], m["orig_from"] or "", m["orig_subject"] or m["subject"] or "",
                                                                       m["body_text"] or ""):  # fmt: skip
        return await _read_order(engine, st, m, "\n".join(t for _, t in secs), sent, client)
    use = (m["extracted"] or {}).get("use") or {}
    if use.get("text") and ai["kind"] != "none":  # read again with another of Ollama's models (the How it was read panel)
        ai = {**ai, "kind": "ollama", "url": llm.ollama_at(ai), "model": use["text"]}
    attempts = (m["extracted"] or {}).get("attempts") or []
    used, error = "rules", None
    tries = int((m["extracted"] or {}).get("tries") or 0)
    t0, chunks = time.monotonic(), 0
    if ai["kind"] != "none":
        names = list(st["aliases"])
        try:
            got: dict[str, Any] = {"events": [], "actions": [], "orders": [], "decisions": [], "info": "", "dropped": 0}
            for c in extract.chunks(secs, names, sent.date(), everything=scanned):
                a = await llm.ask(ai, key_value(llm.KEY), c, sent.strftime("%Y-%m-%d (%A)"), client=client,
                                  source="scan" if scanned else "email")  # fmt: skip
                chunks += 1
                for k in ("events", "actions", "orders", "decisions"):
                    got[k] += a[k]
                got["info"] = got["info"] or a["info"]
                if a.get("document") and not got.get("document"):
                    got["document"] = a["document"]
                got["dropped"] += a.get("dropped", 0)
            found = extract.tidy(got)
            used = ai["kind"] + ":" + (ai.get("model") or llm.DEFAULT_MODEL.get(ai["kind"], ""))
        except llm.LLMError as exc:
            error = str(exc)
            if tries + 1 < MAX_TRIES:
                async with engine.begin() as conn:
                    await conn.execute(text("UPDATE inbox_message SET error = :e, extracted = CAST(:x AS jsonb) WHERE id = :i"),
                                       {"e": error, "x": json.dumps({"tries": tries + 1, "use": use, "attempts": attempts}), "i": mid})  # fmt: skip
                return {"waiting": error}
            found = extract.by_rules(secs, sent.date())
            error = f"read by rules only: the model failed {MAX_TRIES} times ({error})"
    else:
        found = extract.by_rules(secs, sent.date())
    rule_decisions = []
    if not any(a.get("due") for a in found.get("actions", [])):  # an optional request, not a letter with things to do
        rule_decisions = extract.decisions_by_rules("\n".join(t for _, t in secs), m["orig_subject"] or m["subject"] or "",
                                                    links_, sent.date())  # fmt: skip
    merged = extract.merge(found, cal, linked, rule_decisions)
    if found.get("document"):
        merged["document"] = {**found["document"], "date": extract.valid_date(found["document"].get("date"))}
    n = await propose(engine, st, m, merged)
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE inbox_message SET status = 'read', read_at = now(), model = :mo, error = :e, "
                                "extracted = CAST(:x AS jsonb) WHERE id = :i"),
                           {"mo": used, "e": error, "x": json.dumps({"info": merged.get("info", ""), "tries": tries, "counts": n,
                                                                    "document": merged.get("document") or {},
                                                                    "reading": {"by": used, "seconds": round(time.monotonic() - t0, 1),
                                                                                "chunks": chunks, "dropped": int(found.get("dropped") or 0),
                                                                                "error": error, "vision": use.get("vision") or None},
                                                                    "attempts": attempts}, default=str), "i": mid})  # fmt: skip
    total = sum(n.values())
    titles = await _titles(engine, mid)
    await _tell(engine, f"inbox:read:{mid}", "To review" if total else "Read",
                (f"{total} thing{'s' if total != 1 else ''} to review from '{m['orig_subject'] or m['subject']}': " + "; ".join(titles[:4]) + "."
                 if total else f"Read '{m['orig_subject'] or m['subject']}': nothing to add."), m["person_id"] and str(m["person_id"]))  # fmt: skip
    return {"proposals": n, "model": used, "error": error}


async def _read_order(engine: Any, st: dict[str, Any], m: dict[str, Any], body: str, sent: datetime, client: Any) -> dict[str, Any]:
    """A shop's email about an order: one card for the order (orders.py), not a school letter's events and jobs."""
    x, ai, mid = m["extracted"] or {}, st["ai"], m["id"]
    use, t0, used, error, asked = x.get("use") or {}, time.monotonic(), "rules", None, 0
    if use.get("text"):
        ai = {**ai, "kind": "ollama", "url": llm.ollama_at(ai), "model": use["text"]}
    o = orders.read(m["orig_from"] or "", m["orig_name"] or "", m["orig_subject"] or m["subject"] or "", body, sent.date())
    if ai["kind"] != "none" and orders.wants_model(o, body):
        try:
            got = await llm.answer(ai, key_value(llm.KEY), orders.SYSTEM, f"The email was sent on {sent:%Y-%m-%d (%A)}.\n\n<email>\n{body[:16_000]}\n</email>",
                                   orders.SCHEMA, "shop_order", client=client)  # fmt: skip
            o, asked = orders.add_model(o, got, body, sent.date()), 1
            used = ai["kind"] + ":" + (ai.get("model") or llm.DEFAULT_MODEL.get(ai["kind"], ""))
        except llm.LLMError as exc:  # the rules' reading stands: what they could not read is said on the card
            error = f"read by rules only: {exc}"
    o["sent"] = sent.isoformat()
    counts = {"event": 0, "action": 0, "order": 0, "decision": 0, "file": 0}
    jobs = orders.jobs(o["shop"], body, sent.date())
    async with engine.begin() as conn:
        counts["order"] = int(await _order_card(conn, m, o))
        for a in jobs:
            await conn.execute(text("INSERT INTO inbox_proposal (message_id, kind, data, source) VALUES (:m, 'action', CAST(:d AS jsonb), 'email')"),
                               {"m": mid, "d": json.dumps(a)})  # fmt: skip
        counts["action"] = len(jobs)
        await conn.execute(text("UPDATE inbox_message SET status = 'read', read_at = now(), model = :mo, error = :e, "
                                "extracted = CAST(:x AS jsonb) WHERE id = :i"),
                           {"mo": used, "e": error, "i": mid, "x": json.dumps({
                               "info": orders.info(o), "tries": 0, "counts": counts, "order": o,
                               "document": {"kind": "receipt", "sender": o["shop"], "reference": o["ref"], "amount": o["total"]},
                               "reading": {"by": used, "seconds": round(time.monotonic() - t0, 1), "chunks": asked, "dropped": 0, "error": error,
                                           "vision": use.get("vision") or None},
                               "attempts": x.get("attempts") or []}, default=str)})  # fmt: skip
    if any(counts.values()):
        titles = await _titles(engine, mid)
        await _tell(engine, f"inbox:read:{mid}", "Your order", "; ".join(titles[:4]) + ".", m["person_id"] and str(m["person_id"]))
    else:
        await _tell(engine, f"inbox:read:{mid}", "Read", f"{orders.info(o)} Nothing to do.", m["person_id"] and str(m["person_id"]))
    return {"proposals": counts, "model": used, "error": error}


async def _order_card(conn: Any, m: dict[str, Any], o: dict[str, Any]) -> bool:
    """The card for an order, in place of the one an earlier email gave. None when there is nothing to raise: no swaps,
    nothing missing, and a slot that has been, is in the calendar already or was turned down."""
    prior: list[dict[str, Any]] = []
    if o["order_key"]:
        await conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": "inbox:" + o["order_key"]})
        prior = [dict(r) for r in (await conn.execute(text(
            "SELECT id, message_id, kind, state, data FROM inbox_proposal WHERE data->>'order_key' = :k AND kind IN ('order', 'event') ORDER BY id"),
            {"k": o["order_key"]})).mappings()]  # fmt: skip
    cards = sorted((p for p in prior if p["kind"] == "order" and p["message_id"] != m["id"]), key=lambda p: p["data"].get("sent") or "")
    if cards and (cards[-1]["data"].get("sent") or "") > o["sent"]:
        return False  # an earlier email read late: the card already says what came after it
    if cards and not o["cancelled"]:
        last = cards[-1]["data"]
        if not o["start_time"]:
            o.update({k: last.get(k) for k in ("date", "start_time", "end_time")})
        o.update({k: o[k] or last.get(k) for k in ("where", "n_items", "total")})
        if cards[-1]["state"] == "proposed" and not (o["substitutions"] or o["missing"]):  # still to be seen
            o.update({k: last.get(k) for k in ("substitutions", "missing", "unread")})
    booked = next((p for p in reversed(prior) if p["kind"] == "event" and p["state"] == "accepted"), None)
    at = ("date", "start_time", "end_time")
    same = bool(booked) and all((booked or {})["data"].get(k) == o.get(k) for k in at)
    o["calendar"] = {"id": booked["id"], "was": orders.when(booked["data"]), "same": same} if booked else None
    decided = [p["data"] for p in cards if p["state"] in ("accepted", "ignored")]
    slot_new = not o["cancelled"] and not orders.over(o, datetime.now(tz()), tz()) and not same and not any(all(d.get(k) == o.get(k) for k in at) for d in decided)
    said = bool(o["substitutions"] or o["missing"] or o["unread"])
    told = any(all((d.get(k) or []) == (o.get(k) or []) for k in ("substitutions", "missing")) and bool(d.get("unread")) == bool(o["unread"]) for d in decided)
    o["offer_calendar"] = slot_new
    o["what"], o["add_to_list"] = orders.title(o), []
    await conn.execute(text("UPDATE inbox_proposal SET state = 'replaced', decided_at = now() WHERE id = ANY(:i) AND state = 'proposed'"),
                       {"i": [p["id"] for p in cards]})  # fmt: skip
    if not (slot_new or (said and not told and not o["cancelled"]) or (o["cancelled"] and booked)):
        return False
    await conn.execute(text("INSERT INTO inbox_proposal (message_id, kind, data, source) VALUES (:m, 'order', CAST(:d AS jsonb), 'email')"),
                       {"m": m["id"], "d": json.dumps(o, default=str)})  # fmt: skip
    return True


async def order_calendar(engine: Any, pid: int, who: str | None, people: list[str] | None = None) -> dict[str, Any]:
    """An order's slot put in the calendar as an invitation; if an earlier slot is there, that entry is moved. The card
    stays while it has substitutions or missing items to look at."""
    async with engine.begin() as conn:
        p = (await conn.execute(text("SELECT * FROM inbox_proposal WHERE id = :i AND kind = 'order' FOR UPDATE"), {"i": pid})).mappings().first()
        if p is None:
            raise LookupError("no such order")
        o = dict(p["data"])
        if p["state"] != "proposed":
            raise ValueError("already " + p["state"])
        if not o.get("offer_calendar") or not extract.valid_date(o.get("date")):
            raise ValueError("there is no slot to add, or it is in the calendar already")
        stays = bool(o.get("substitutions") or o.get("missing") or o.get("unread"))
        old = (o.get("calendar") or {}).get("id")
        eid = int((await conn.execute(text(
            "INSERT INTO inbox_proposal (message_id, kind, data, people, source, replaces) VALUES (:m, 'event', CAST(:d AS jsonb), CAST(:p AS jsonb), 'email', :r) "
            "RETURNING id"), {"m": p["message_id"], "d": json.dumps(orders.event(o)), "p": json.dumps(people or []), "r": old})).scalar())  # fmt: skip
        o.update({"offer_calendar": False, "calendar": {"id": eid, "was": orders.when(o), "same": True}})
        await conn.execute(text("UPDATE inbox_proposal SET data = CAST(:d AS jsonb), state = :s, decided_at = CASE WHEN :s = 'proposed' THEN NULL ELSE now() END, "
                                "decided_by = CASE WHEN :s = 'proposed' THEN NULL ELSE CAST(:w AS uuid) END WHERE id = :i"),
                           {"d": json.dumps(o, default=str), "s": "proposed" if stays else "accepted", "w": who, "i": pid})  # fmt: skip
    return {**await accept(engine, eid, who, people=people or []), "event": eid, "stays": stays}


async def ignore_all(engine: Any, mid: int, who: str | None) -> int:
    """Every suggestion still waiting from one email, ignored."""
    async with engine.begin() as conn:
        r = await conn.execute(text("UPDATE inbox_proposal SET state = 'ignored', decided_at = now(), decided_by = CAST(:w AS uuid) "
                                    "WHERE message_id = :m AND state = 'proposed'"), {"m": mid, "w": who})  # fmt: skip
    return int(r.rowcount or 0)


ORDERS_KEY = "inbox.orders_reread.2"


async def reread_orders(engine: Any) -> int:
    """Once, after the update to 0.170.0 (and once before, at 0.166.0, which missed some forwards): shops' order emails with suggestions nobody has answered are read again, so the jobs made
    from their small print go. What was accepted or ignored stays."""
    async with engine.connect() as conn:
        if await _get(conn, ORDERS_KEY):
            return 0
        rows = [dict(r) for r in (await conn.execute(text(
            "SELECT id, category, orig_from, orig_subject, subject, body_text FROM inbox_message m WHERE status = 'read' AND mailbox <> 'scan' "
            "AND handed_to IS NULL AND coalesce(kind, 'post') = 'post' AND body_text IS NOT NULL "
            "AND EXISTS (SELECT 1 FROM inbox_proposal p WHERE p.message_id = m.id AND p.state = 'proposed') ORDER BY id"))).mappings()]  # fmt: skip
    n = 0
    for r in rows:
        if orders.is_order(r["category"], r["orig_from"] or "", r["orig_subject"] or r["subject"] or "", r["body_text"]):
            await retry(engine, int(r["id"]))
            n += 1
    async with engine.begin() as conn:
        await _put(conn, ORDERS_KEY, {"done": datetime.now(UTC).isoformat(), "emails": n})
    return n


async def _titles(engine: Any, mid: int) -> list[str]:
    async with engine.connect() as conn:
        rows = await conn.execute(text("SELECT kind, data FROM inbox_proposal WHERE message_id = :m AND state = 'proposed' ORDER BY id"), {"m": mid})
        out = []
        for kind, data in rows:
            when = data.get("date") or data.get("due")
            if kind == "file":
                out.append("file: " + (data.get("title") or "the document"))
                continue
            label = data.get("what") or (("decide: " + data["question"]) if data.get("question") else "order from " + (data.get("shop") or "a shop"))
            out.append(label + (f" ({when})" if when else ""))
        return out


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) >= 3}


def similar(a: str, b: str) -> float:
    x, y = _words(a), _words(b)
    return len(x & y) / len(x | y) if x and y else 0.0


def apple_sent(m: dict[str, Any]) -> bool:
    """Sent by Apple itself (its calendar invitations come from noreply@email.apple.com)."""
    dom = (m.get("orig_from") or m.get("from_addr") or "").rsplit("@", 1)[-1].lower()
    return dom == "apple.com" or dom.endswith(".apple.com")


def noted_invite(m: dict[str, Any], st: dict[str, Any]) -> bool:
    """An Apple Calendar invitation from one of the household, and the Inbox page says to note them, not offer events."""
    return (m.get("why") or "").startswith(admit.APPLE_INVITE) and st.get("apple_invites", "note") != "offer"


async def propose(engine: Any, st: dict[str, Any], m: dict[str, Any], merged: dict[str, Any]) -> dict[str, int]:
    """Proposals for one email; senders switched to act by themselves have their events and things to do accepted."""
    alltext = (m["body_text"] or "") + " " + (m["orig_subject"] or "")
    counts = {"event": 0, "action": 0, "order": 0, "decision": 0, "file": 0}
    auto = bool(st["auto"].get(m["category"] or "unsorted"))
    async with engine.connect() as conn:
        earlier = [dict(r) for r in (await conn.execute(text(
            "SELECT id, data, state, decided_at FROM inbox_proposal WHERE kind = 'decision' AND state IN ('accepted', 'ignored') "
            "AND decided_at > now() - interval '400 days'"))).mappings()]  # fmt: skip
        accepted = [dict(r) for r in (await conn.execute(text(
            "SELECT p.id, p.data FROM inbox_proposal p JOIN inbox_message e ON e.id = p.message_id "
            "WHERE p.kind = 'event' AND p.state = 'accepted' AND p.created_at > now() - interval '180 days' "
            "AND coalesce(e.category, '') = coalesce(:c, '')"), {"c": m["category"]})).mappings()]  # fmt: skip
    new_ids: list[tuple[int, str]] = []
    archive = m.get("kind") == "archive"  # only filed, and kept for good: no events, things to do or orders from it
    if noted_invite(m, st):
        merged = {**merged, "events": []}  # already in the household's calendars: noted, not offered
    async with engine.begin() as conn:
        for kind, items in () if archive else (("event", merged["events"]), ("action", merged["actions"]), ("order", merged["orders"]),
                                               ("decision", merged.get("decisions") or [])):  # fmt: skip
            for it in items[:20]:
                if kind == "decision":  # what was decided before about something like it ("you said yes in December")
                    prior = max(earlier, key=lambda e: similar(e["data"].get("question", ""), it["question"]), default=None)
                    if prior and similar(prior["data"].get("question", ""), it["question"]) >= 0.35:
                        it = {**it, "earlier": {"id": prior["id"], "decision": prior["data"].get("decision"),
                                                "chosen": prior["data"].get("chosen") or [], "on": prior["decided_at"].isoformat()}}  # fmt: skip
                people = extract.people_for(it.get("who") or [], (it.get("what") or it.get("question") or "") + " " + alltext if not it.get("who") else it.get("what", ""), st["aliases"])
                replaces = None
                if kind == "event":
                    for old in accepted:
                        if similar(old["data"].get("what", ""), it["what"]) >= 0.6 and old["data"].get("date") != it["date"]:
                            replaces = old["id"]
                            it = {**it, "change_of": old["data"].get("date")}
                            break
                pid = (await conn.execute(text(
                    "INSERT INTO inbox_proposal (message_id, kind, data, people, source, replaces) "
                    "VALUES (:m, :k, CAST(:d AS jsonb), CAST(:p AS jsonb), :s, :r) RETURNING id"),
                    {"m": m["id"], "k": kind, "d": json.dumps(it, default=str), "p": json.dumps(people), "s": it.get("source"),
                     "r": replaces})).scalar()  # fmt: skip
                counts[kind] += 1
                new_ids.append((int(pid), kind))
        f = await _file_proposal(conn, st, m, merged, alltext, only_suggested=not archive, keep=archive)
        if f:
            counts["file"] += 1
    if auto:
        for pid, kind in new_ids:
            if kind in AUTO_KINDS:
                try:
                    await accept(engine, pid, None, via="auto")
                except Exception:
                    log.warning("inbox: proposal %s was not accepted by itself", pid, exc_info=True)
    return counts


async def _file_proposal(conn: Any, st: dict[str, Any], m: dict[str, Any], merged: dict[str, Any], alltext: str,
                         only_suggested: bool, keep: bool = False) -> int | None:  # fmt: skip
    """The "File" suggestion for a message, when the archive is set up (and, unless asked for, only for what is worth
    keeping). None if there is one already."""
    from app.modules.archive import paperless, records
    from app.modules.gate import is_enabled

    if not paperless.configured() or not await is_enabled("archive", conn.engine):
        return None
    f = records.proposal_for(m, merged, datetime.now(tz()).date(), bool(st.get("self_employed")), force=not only_suggested)
    if f is None or (only_suggested and not f["suggested"]):
        return None
    if keep:  # sent to archive: kept for good, with no review date
        f = {**f, "keep": True, "review_on": None, "suggested": True}
    had = (await conn.execute(text("SELECT 1 FROM inbox_proposal WHERE message_id = :m AND kind = 'file' AND state IN ('proposed', 'accepted')"),
                              {"m": m["id"]})).first()  # fmt: skip
    if had:
        return None
    people = extract.people_for([], alltext, st["aliases"])
    return int((await conn.execute(text(
        "INSERT INTO inbox_proposal (message_id, kind, data, people, source) VALUES (:m, 'file', CAST(:d AS jsonb), CAST(:p AS jsonb), :s) RETURNING id"),
        {"m": m["id"], "d": json.dumps(f, default=str), "p": json.dumps(people), "s": records.SOURCES[f["source"]].lower()})).scalar())  # fmt: skip


async def file_suggestion(engine: Any, mid: int) -> dict[str, Any]:
    """A "File" suggestion for one email asked for on the Inbox page (one not suggested by itself)."""
    from app.modules.archive import paperless

    if not paperless.configured():
        raise ValueError("the archive is not set up: run scripts/setup.sh and add Paperless-ngx")
    st = await settings(engine)
    async with engine.connect() as conn:
        m = (await conn.execute(text("SELECT * FROM inbox_message WHERE id = :i AND status NOT IN ('quarantined', 'removed')"), {"i": mid})).mappings().first()
    if m is None:
        raise LookupError("no such email")
    m = dict(m)
    if not m["raw"]:
        raise ValueError("it is no longer kept, so it cannot be filed")
    merged = {"document": (m["extracted"] or {}).get("document") or {}, "actions": [], "decisions": []}
    async with engine.begin() as conn:
        pid = await _file_proposal(conn, st, m, merged, (m["body_text"] or "") + " " + (m["orig_subject"] or ""), only_suggested=False)
    if pid is None:
        raise ValueError("it is being filed already")
    return {"id": pid}


# --- accepting --------------------------------------------------------------------------------------------------------


async def proposal(engine: Any, pid: int) -> dict[str, Any] | None:
    async with engine.connect() as conn:
        r = (await conn.execute(text("SELECT * FROM inbox_proposal WHERE id = :i"), {"i": pid})).mappings().first()
    return dict(r) if r else None


async def accept(engine: Any, pid: int, who: str | None, via: str = "person", data: dict[str, Any] | None = None,
                 people: list[str] | None = None) -> dict[str, Any]:  # fmt: skip
    """Accept a proposal (with any changes): an event is sent as an invitation (a change of date updates the event it
    replaces), a thing to do joins Home and life. An order's items go to the shopping list in the api (it needs KitchenOwl)."""
    p = await proposal(engine, pid)
    if p is None:
        raise LookupError("no such proposal")
    if p["state"] not in ("proposed",):
        raise ValueError("already " + p["state"])
    if p["kind"] == "decision":
        raise ValueError("a decision is answered with 'We're taking part' or 'Not for us'")
    d = {**p["data"], **(data or {})}
    ppl = people if people is not None else list(p["people"] or [])
    out: dict[str, Any] = {"kind": p["kind"]}
    if p["kind"] == "file":
        from app.modules.archive import records

        if via == "auto":
            raise ValueError("filing always asks")
        d = records.checked(d)
    uid, seq = p["event_uid"], p["sequence"]
    if p["kind"] == "event":
        if not extract.valid_date(d.get("date")):
            raise ValueError("the event needs a date")
        st = await settings(engine)
        if p["replaces"]:
            old = await proposal(engine, int(p["replaces"]))
            if old and old["event_uid"]:
                uid, seq = old["event_uid"], int(old["sequence"]) + 1
        uid = uid or invite.uid_for(pid, st["address"] or "inbox")
        out["sent"] = await send_invite(engine, st, "REQUEST", uid, seq, d, ppl, pid)
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE inbox_proposal SET state = 'accepted', data = CAST(:d AS jsonb), people = CAST(:p AS jsonb), "
                                "decided_at = now(), decided_by = CAST(:w AS uuid), via = :v, event_uid = :u, sequence = :s WHERE id = :i"),
                           {"d": json.dumps(d, default=str), "p": json.dumps(ppl), "w": who, "v": via, "u": uid, "s": seq, "i": pid})  # fmt: skip
        if p["kind"] == "event" and p["replaces"]:
            await conn.execute(text("UPDATE inbox_proposal SET state = 'replaced' WHERE id = :i"), {"i": p["replaces"]})
        if p["kind"] == "file":
            out["record"] = await records.queue(conn, p, d, ppl, who, d["source"])
    return out


async def decide(engine: Any, pid: int, who: str | None, take_part: bool, chosen: list[int] | None = None,
                 note: str = "") -> dict[str, Any]:  # fmt: skip
    """Answer an optional request. Yes, with the options agreed to: each that has a date becomes a reminder on Home and
    life for that time ("the boards go up early 2027"), so World Assistant only reminds about what was agreed. No: it
    is filed, and a later email about the same thing shows that you said no."""
    p = await proposal(engine, pid)
    if p is None or p["kind"] != "decision":
        raise LookupError("no such decision")
    if p["state"] != "proposed":
        raise ValueError("already decided")
    d = dict(p["data"])
    opts = d.get("options") or []
    picked = sorted({i for i in (chosen if chosen is not None else range(len(opts))) if 0 <= i < len(opts)}) if take_part else []
    d.update({"decision": "yes" if take_part else "no", "chosen": picked, "note": note[:300]})
    follow: list[int] = []
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE inbox_proposal SET state = :s, data = CAST(:d AS jsonb), decided_at = now(), "
                                "decided_by = CAST(:w AS uuid), via = 'person' WHERE id = :i"),
                           {"s": "accepted" if take_part else "ignored", "d": json.dumps(d, default=str), "w": who, "i": pid})  # fmt: skip
        for i in picked:
            o = opts[i]
            when = extract.valid_date(o.get("when"))
            if not when:
                continue
            act = {"what": (o.get("then") or o.get("choice") or "")[:200], "due": when, "link": d.get("link"),
                   "source": "you agreed to take part: " + d.get("question", "")[:120], "from_decision": pid,
                   "tentative": True}  # fmt: skip
            nid = (await conn.execute(text(
                "INSERT INTO inbox_proposal (message_id, kind, data, people, state, source, via, decided_at, decided_by) "
                "VALUES (:m, 'action', CAST(:d AS jsonb), CAST(:p AS jsonb), 'accepted', :s, 'decision', now(), CAST(:w AS uuid)) RETURNING id"),
                {"m": p["message_id"], "d": json.dumps(act), "p": json.dumps(p["people"] or []), "s": act["source"], "w": who})).scalar()  # fmt: skip
            follow.append(int(nid))
    return {"decision": d["decision"], "chosen": picked, "reminders": follow}


async def hand_on(engine: Any, mid: int, to: str | None, who: str | None = None, skip_reading: bool = False) -> None:
    """A message handed on to another module (a scan marked as a recipe: "recipes"): its open suggestions are set aside,
    it leaves the Scans tab, and its pages are kept while it is there; with skip_reading the model does not read it as
    post (it was scanned as a recipe). to=None hands it back, to be read as post if it never was."""
    async with engine.begin() as conn:
        if skip_reading and to:
            await conn.execute(text("UPDATE inbox_message SET status = 'read', read_at = now() "
                                    "WHERE id = :i AND status IN ('queued', 'looking') AND extracted IS NULL"), {"i": mid})  # fmt: skip
        if not to:
            await conn.execute(text("UPDATE inbox_message SET status = 'queued', read_at = NULL WHERE id = :i AND handed_to IS NOT NULL "
                                    "AND status = 'read' AND extracted IS NULL AND raw IS NOT NULL"), {"i": mid})  # fmt: skip
        r = await conn.execute(text("UPDATE inbox_message SET handed_to = :t, kind = CASE WHEN :t = 'recipes' THEN 'recipe' "
                                    "WHEN kind = 'recipe' THEN 'post' ELSE kind END WHERE id = :i AND status NOT IN ('quarantined', 'removed')"),
                               {"t": to, "i": mid})  # fmt: skip
        if not r.rowcount:
            raise LookupError("no such document")
        if to:
            await conn.execute(text("UPDATE inbox_proposal SET state = 'ignored', decided_at = now(), decided_by = CAST(:w AS uuid) "
                                    "WHERE message_id = :i AND state = 'proposed'"), {"i": mid, "w": who})  # fmt: skip


async def ignore(engine: Any, pid: int, who: str | None) -> None:
    async with engine.begin() as conn:
        r = await conn.execute(text("UPDATE inbox_proposal SET state = 'ignored', decided_at = now(), decided_by = CAST(:w AS uuid) "
                                    "WHERE id = :i AND state = 'proposed'"), {"i": pid, "w": who})  # fmt: skip
    if not r.rowcount:
        raise ValueError("not a proposal waiting to be decided")


async def cancel(engine: Any, pid: int, who: str | None) -> dict[str, Any]:
    """Take back an accepted event (the invitation is cancelled) or thing to do."""
    p = await proposal(engine, pid)
    if p is None or p["state"] != "accepted":
        raise ValueError("only something accepted can be taken back")
    out: dict[str, Any] = {}
    if p["kind"] == "event" and p["event_uid"]:
        st = await settings(engine)
        out["sent"] = await send_invite(engine, st, "CANCEL", p["event_uid"], int(p["sequence"]) + 1, p["data"], list(p["people"] or []), pid)
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE inbox_proposal SET state = 'cancelled', sequence = sequence + 1, decided_at = now(), "
                                "decided_by = CAST(:w AS uuid) WHERE id = :i"), {"i": pid, "w": who})  # fmt: skip
    return out


async def invitees(engine: Any, st: dict[str, Any], people: list[str]) -> list[str]:
    from app.people import addresses_of

    ids = people or list(st.get("default_invitees") or [])
    out: list[str] = []
    for pid in ids:
        for a in await addresses_of(engine, pid):
            if a not in out:
                out.append(a)
    if st.get("invite_self") and st.get("address") and st["address"].lower() not in out:
        out.append(st["address"].lower())
    return out


async def send_invite(engine: Any, st: dict[str, Any], method: str, uid: str, seq: int, ev: dict[str, Any], people: list[str],
                      pid: int | None) -> dict[str, Any]:  # fmt: skip
    """Send (or cancel) an invitation, only ever to people's own addresses (and the shared address), and log it."""
    from app.notify_jobs import page_link

    to = await invitees(engine, st, people)
    pw = key_value(MAILBOX_KEY)
    ok, err = False, None
    if not to:
        err = "nobody to invite: choose who it is for, or set who gets invitations in the Inbox's settings"
    elif not st.get("address") or not pw:
        err = "set the shared address and its app password in the Inbox's settings"
    else:
        desc = invite.description(ev, page_link("/inbox"))
        cal = invite.calendar(method, uid, seq, ev, st["address"], to, tz(), desc)
        try:
            await mailbox.send(st, pw, invite.message(method, cal, ev, st["address"], to, tz(), desc))
            ok = True
        except mailbox.MailError as exc:
            err = str(exc)
    async with engine.begin() as conn:
        await conn.execute(text("INSERT INTO inbox_sent (proposal_id, method, event_uid, sequence, recipients, ok, error) "
                                "VALUES (:p, :m, :u, :s, CAST(:r AS jsonb), :ok, :e)"),
                           {"p": pid, "m": method, "u": uid, "s": seq, "r": json.dumps(to), "ok": ok, "e": err})  # fmt: skip
    return {"ok": ok, "to": to, "error": err}


# --- for Home and life ------------------------------------------------------------------------------------------------


async def household_due(engine: Any) -> list[dict[str, Any]]:
    """For Home and life (the household.due point): accepted things to do, as jobs; reminders from what you agreed to
    take part in; and decisions still open that have a reply-by date. A thing to do with no date is due a week after it
    was accepted, never the same day."""
    today = datetime.now(tz()).date()
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT p.id, p.kind, p.state, p.data, p.decided_at, p.created_at FROM inbox_proposal p "
            "WHERE ((p.kind = 'action' AND p.state = 'accepted') OR (p.kind = 'decision' AND p.state = 'proposed')) "
            "AND coalesce(p.decided_at, p.created_at) > now() - interval '400 days'"))).all()  # fmt: skip
    out = []
    for pid, kind, _state, data, decided, _created in rows:
        if kind == "decision":
            due = extract.valid_date(data.get("deadline"))
            if not due:
                continue
            title, lead = "Decide: " + data.get("question", "")[:190], 3
        else:
            due = extract.valid_date(data.get("due")) or (decided.astimezone(tz()).date() + timedelta(days=7)).isoformat()
            title, lead = data.get("what", "")[:200], (14 if data.get("tentative") else 3)
        if date.fromisoformat(due) < today - timedelta(days=30):
            continue
        out.append({"key": f"{'d' if kind == 'decision' else 'p'}{pid}", "title": title, "area": "family", "due": due,
                    "lead_days": lead, "link": data.get("link") or "/inbox"})  # fmt: skip
    return out


async def coming_up(engine: Any, days: int = 7, person: str | None = None) -> list[dict[str, Any]]:
    """Accepted events and things to do in the next `days`, for one person (with the household's) or everyone."""
    today = datetime.now(tz()).date()
    end = today + timedelta(days=days)
    async with engine.connect() as conn:
        rows = [dict(r) for r in (await conn.execute(text(
            "SELECT id, kind, data, people FROM inbox_proposal WHERE state = 'accepted' AND kind IN ('event', 'action')"))).mappings()]  # fmt: skip
    out = []
    for r in rows:
        d = r["data"].get("date") if r["kind"] == "event" else r["data"].get("due")
        if not extract.valid_date(d) or not today <= date.fromisoformat(d) <= end:
            continue
        if person and r["people"] and person not in r["people"]:
            continue
        out.append({"id": r["id"], "kind": r["kind"], "when": d, "time": r["data"].get("start_time"), "what": r["data"].get("what"),
                    "where": r["data"].get("where"), "bring": r["data"].get("bring"), "people": r["people"]})  # fmt: skip
    return sorted(out, key=lambda x: (x["when"], x["time"] or ""))


# --- the model's fingerprint ------------------------------------------------------------------------------------------

MODEL_KEY = "inbox.model"


async def model_watch(engine: Any, client: Any = None) -> dict[str, Any] | None:
    """Record the Ollama model's digest; if the same model's digest changes, tell the admins (it should only change
    when someone fetches it again on purpose)."""
    from app.people import everyone

    st = await settings(engine)
    try:
        got = await llm.ollama_model(st["ai"], client)
    except Exception:  # noqa: BLE001 - Ollama not answering: nothing to record
        return None
    if not got or not got.get("digest"):
        return got
    now = datetime.now(UTC).isoformat()
    async with engine.begin() as conn:
        seen = await _get(conn, MODEL_KEY)
        changed = seen.get("name") == got["name"] and seen.get("digest") and seen["digest"] != got["digest"]
        rec = {**got, "first_seen": seen.get("first_seen") if seen.get("digest") == got["digest"] else now,
               "checked": now, "previous": seen.get("digest") if changed else seen.get("previous"),
               "changed_at": now if changed else seen.get("changed_at")}  # fmt: skip
        await _put(conn, MODEL_KEY, rec)
    if changed:
        log.warning("inbox: the model %s changed: %s -> %s", got["name"], seen["digest"], got["digest"])
        for p in await everyone(engine):
            if p.is_admin:
                await _tell(engine, f"inbox:model:{got['digest'][:16]}:{p.id}", "Model changed",
                            f"The shared inbox's model {got['name']} has changed (it was {seen['digest'][:12]}, it is now "
                            f"{got['digest'][:12]}). If nobody fetched it again on purpose, look at the Inbox page.", p.id)  # fmt: skip
    return rec


async def model_seen(engine: Any) -> dict[str, Any]:
    async with engine.connect() as conn:
        return await _get(conn, MODEL_KEY)


# --- daily ------------------------------------------------------------------------------------------------------------


async def daily(engine: Any, now: datetime | None = None) -> dict[str, Any]:
    from app.people import everyone

    now = (now or datetime.now(UTC)).astimezone(tz())
    st = await settings(engine)
    async with engine.begin() as conn:
        # A scanned letter (the paper may be gone), or anything still waiting to be filed, is kept until it is filed or
        # its "File" suggestion is turned down; one handed on (a recipe) while it is there.
        a = await conn.execute(text("UPDATE inbox_message SET raw = NULL, body_text = NULL, parts = '[]'::jsonb "
                                    "WHERE status <> 'quarantined' AND raw IS NOT NULL AND handed_to IS NULL "
                                    "AND collected_at < now() - make_interval(days => :d) "
                                    "AND NOT EXISTS (SELECT 1 FROM inbox_proposal p WHERE p.message_id = inbox_message.id AND p.kind = 'file' "
                                    "AND p.state = 'proposed') "
                                    "AND NOT EXISTS (SELECT 1 FROM record r WHERE r.message_id = inbox_message.id AND r.state IN ('queued', 'uploading'))"),
                               {"d": int(st["retention_days"])})  # fmt: skip
        unfiled = (await conn.execute(text(
            "SELECT count(*) FROM inbox_proposal p JOIN inbox_message m ON m.id = p.message_id WHERE p.kind = 'file' "
            "AND p.state = 'proposed' AND m.mailbox = 'scan' AND p.created_at < now() - interval '7 days'"))).scalar()  # fmt: skip
        due = (await conn.execute(text("SELECT count(*) FROM record WHERE state = 'filed' AND NOT hold AND review_on <= :t"),
                                  {"t": now.date()})).scalar()  # fmt: skip
        b = await conn.execute(text("DELETE FROM inbox_message WHERE status = 'quarantined' AND collected_at < now() - interval '30 days'"))
        q = (await conn.execute(text("SELECT count(*) FROM inbox_message WHERE status = 'quarantined' AND collected_at > now() - interval '1 day'"))).scalar()
    out: dict[str, Any] = {"forgotten": a.rowcount, "quarantine_removed": b.rowcount, "quarantined_today": int(q or 0),
                           "scans_unfiled": int(unfiled or 0), "records_due": int(due or 0)}  # fmt: skip
    if unfiled and now.weekday() in (0, 3):  # twice a week, not every day
        await _tell(engine, f"inbox:unfiled:{now.date()}", "Post to file",
                    f"{unfiled} scanned document{'s have' if unfiled != 1 else ' has'} waited more than a week to be filed. "
                    "See To review on the Inbox page.", None)  # fmt: skip
    if due and now.day == 1:  # once a month
        for p in await everyone(engine):
            if p.is_admin:
                await _tell(engine, f"inbox:review:{now.date()}:{p.id}", "Records to review",
                            f"{due} record{'s are' if due != 1 else ' is'} due for review: keep, keep longer or destroy each, under "
                            "Records on the Inbox page.", p.id)  # fmt: skip
    watched = await model_watch(engine)
    if watched:
        out["model"] = {"name": watched.get("name"), "digest": (watched.get("digest") or "")[:12]}
    if q:
        for p in await everyone(engine):
            if p.is_admin:
                await _tell(engine, f"inbox:quarantine:{now.date()}:{p.id}", "Set aside",
                            f"{q} email{'s' if q != 1 else ''} to the shared inbox came from someone not allowed to send to it and "
                            "were set aside unread. See the Inbox page.", p.id)  # fmt: skip
    if st["digest"] and now.weekday() == 6:
        out["digests"] = await digest(engine, now)
    return out


async def digest(engine: Any, now: datetime) -> int:
    from app.people import everyone

    sent = 0
    for p in await everyone(engine):
        items = await coming_up(engine, 7, p.id)
        if not items:
            continue
        lines = [f"{date.fromisoformat(i['when']).strftime('%a %-d')}: {i['what']}" + (f" {i['time']}" if i.get("time") else "")
                 + (" (to do)" if i["kind"] == "action" else "") for i in items[:12]]  # fmt: skip
        await _tell(engine, f"inbox:week:{now.date()}:{p.id}", "Your week ahead", "\n".join(lines), p.id)
        sent += 1
    return sent


# --- attachments, for the page ----------------------------------------------------------------------------------------


# --- reading pictures --------------------------------------------------------------------------------------------------
LOOK_BUDGET_S = 1500
LOOK_LOCK = 0x4C4F4F4B  # "LOOK"


def page_image(raw: bytes, n: int, page: int, dpi: int = 150, max_side: int = 1800) -> bytes | None:
    """One page of an attachment as a PNG: a PDF's page drawn, or a picture made no larger than max_side."""
    import io

    from PIL import Image

    got = attachment(raw, n)
    if got is None:
        return None
    name, ctype, data = got
    kind = docs.kind_of(name, ctype)
    if kind == "pdf":
        return docs.render_page(data, page, dpi)
    if kind != "image" or page != 1:
        return None
    with Image.open(io.BytesIO(data)) as im:
        im = im.convert("RGB")
        im.thumbnail((max_side, max_side))
        out = io.BytesIO()
        im.save(out, "PNG")
    return out.getvalue()


def every_page(parts: list[dict[str, Any]]) -> list[tuple[int, dict[str, Any]]]:
    """(attachment number, page quality) for every page read by OCR or covered by pictures, hard to read or not."""
    return [(i, q) for i, p in enumerate(parts) for q in p.get("quality") or []]


def attempt_of(m: dict[str, Any]) -> dict[str, Any] | None:
    """What one reading found, kept when it is read again (so readings by different models can be compared)."""
    x = m.get("extracted") or {}
    r = x.get("reading") or {}
    if not r and (x.get("use") is not None or "info" not in x):  # not read since it was last sent to be read again
        return None
    vis = sorted({str(q["vision"]) for p in m.get("parts") or [] for q in p.get("quality") or [] if q.get("vision")})
    return {"by": r.get("by") or m.get("model"), "vision": ", ".join(vis) or None, "seconds": r.get("seconds"),
            "at": str(m.get("read_at") or ""), "info": x.get("info") or "", "document": x.get("document") or {},
            "counts": x.get("counts") or {}, "error": r.get("error") or m.get("error")}  # fmt: skip


async def retry(engine: Any, mid: int, text_model: str = "", vision_model: str = "", all_pages: bool = False) -> dict[str, Any]:
    """Read an email or scanned document again, with other models if given: what it found before is kept to compare, and its undecided
    suggestions are replaced. With a vision model its pages are read by that first (every page, or only the hard ones)."""
    async with engine.begin() as conn:
        m = (await conn.execute(text("SELECT id, raw IS NOT NULL AS kept, model, read_at, error, extracted, parts, status FROM inbox_message "
                                     "WHERE id = :i AND status NOT IN ('quarantined', 'removed') AND body_text IS NOT NULL FOR UPDATE"),
                                {"i": mid})).mappings().first()  # fmt: skip
        if m is None:
            raise LookupError("not an email or document that can be read again (it may no longer be kept)")
        if m["status"] in ("reading", "looking"):
            raise ValueError("it is already being read")
        if vision_model and not m["kept"]:
            raise ValueError("its pages are no longer kept, so pictures cannot be read again")
        m = dict(m)
        attempts = list((m["extracted"] or {}).get("attempts") or [])
        a = attempt_of(m)
        if a:
            attempts = [*attempts, a][-10:]
        use = {"text": text_model, "vision": vision_model, "all_pages": bool(all_pages and vision_model)}
        await conn.execute(text("UPDATE inbox_message SET status = :s, error = NULL, extracted = CAST(:x AS jsonb) WHERE id = :i"),
                           {"s": "looking" if vision_model else "queued", "x": json.dumps({"use": use, "attempts": attempts}, default=str),
                            "i": mid})  # fmt: skip
        await conn.execute(text("DELETE FROM inbox_proposal WHERE message_id = :i AND state = 'proposed'"), {"i": mid})
    return {"queued": True, "looking": bool(vision_model), "attempts": len(attempts)}


async def set_kind(engine: Any, mid: int, kind: str, who: str | None = None) -> dict[str, Any]:
    """"What is this?" answered again: a recipe is handed to the Recipes page (its suggestions set aside); post or
    something to archive is read again for that (its undecided suggestions replaced), coming back from the Recipes page
    if it was there."""
    if kind not in kinds.KINDS:
        raise ValueError("post, recipe or archive")
    async with engine.begin() as conn:
        m = (await conn.execute(text("SELECT kind, handed_to FROM inbox_message WHERE id = :i AND status NOT IN ('quarantined', 'removed')"),
                                {"i": mid})).mappings().first()  # fmt: skip
        if m is None:
            raise LookupError("no such email or document")
        await conn.execute(text("UPDATE inbox_message SET kind = :k WHERE id = :i"), {"k": kind, "i": mid})
    if kind == "recipe":
        await hand_on(engine, mid, "recipes", who)
        return {"kind": kind, "handed_to": "recipes"}
    if m["handed_to"]:
        await hand_on(engine, mid, None, who)
    try:
        await retry(engine, mid)
    except ValueError:  # being read now: it reads as the new kind
        pass
    if (await settings(engine))["ai"]["kind"] == "none":
        await read_one(engine, mid)
    return {"kind": kind, "handed_to": None}


def hard_pages(parts: list[dict[str, Any]]) -> list[tuple[int, dict[str, Any]]]:
    """(attachment number, page quality) for every page that was hard to read."""
    return [(i, q) for i, p in enumerate(parts) for q in p.get("quality") or [] if q.get("poor")]


async def look(engine: Any, mid: int, client: Any = None) -> dict[str, Any]:
    """A message's hard-to-read pages through the vision model: what it reads replaces Tesseract's text for that page.
    Then the message is read as usual (queued for the text model, or read straight away by the rules)."""
    st = await settings(engine)
    v = llm.vision_cfg(st["ai"])
    async with engine.connect() as conn:
        m = (await conn.execute(text("SELECT id, raw, parts FROM inbox_message WHERE id = :i"), {"i": mid})).mappings().first()
    if m is None:
        return {}
    parts = list(m["parts"] or [])
    async with engine.connect() as conn:
        use = ((await conn.execute(text("SELECT extracted FROM inbox_message WHERE id = :i"), {"i": mid})).scalar() or {}).get("use") or {}
    if use.get("vision"):  # read again with another vision model (the How it was read panel)
        v = {**v, "kind": "ollama", "url": llm.ollama_at(st["ai"]), "model": use["vision"]}
    done, failed = 0, 0
    if m["raw"] and v["kind"] != "none":
        name = v.get("model") or llm.VISION_DEFAULT.get(v["kind"], "")
        pages = every_page(parts) if use.get("all_pages") else hard_pages(parts)
        for i, q in pages[: int(v.get("pages") or 4) if not use.get("vision") else 12]:
            try:
                png = page_image(bytes(m["raw"]), i, int(q["page"]))
                if png is None:
                    raise llm.LLMError("the page could not be drawn")
                tv = time.monotonic()
                words = await llm.transcribe(v, key_value(llm.KEY), png, client=client)
                q["vision_seconds"] = round(time.monotonic() - tv, 1)
            except llm.LLMError as exc:
                q["vision_error"] = str(exc)[:200]
                failed += 1
                continue
            texts = parts[i].get("texts") or []
            if words and 0 < int(q["page"]) <= len(texts):
                q["ocr_text"] = texts[int(q["page"]) - 1][:20_000]
                texts[int(q["page"]) - 1] = words
                parts[i]["texts"] = texts
            q["vision"], q["vision_chars"] = name, len(words)
            q.pop("vision_error", None)
            done += 1
    nxt = "queued" if st["ai"]["kind"] != "none" or use.get("text") else "reading"
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE inbox_message SET parts = CAST(:p AS jsonb), status = :s WHERE id = :i"),
                           {"p": json.dumps(parts, default=str), "s": nxt, "i": mid})  # fmt: skip
    if nxt == "reading":
        await read_one(engine, mid)
    return {"looked": done, "failed": failed}


async def look_waiting(engine: Any, budget_s: float = LOOK_BUDGET_S) -> dict[str, Any]:
    """Messages waiting for the vision model, oldest first, one run at a time (a page can take minutes on a CPU)."""
    start = datetime.now(UTC)
    done = 0
    async with engine.connect() as lock:
        if not (await lock.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOOK_LOCK})).scalar():
            return {"skipped": "already looking"}
        try:
            while (datetime.now(UTC) - start).total_seconds() < budget_s:
                async with engine.connect() as conn:
                    mid = (await conn.execute(text("SELECT id FROM inbox_message WHERE status = 'looking' ORDER BY collected_at LIMIT 1"))).scalar()
                if mid is None:
                    break
                await look(engine, int(mid))
                done += 1
        finally:
            await lock.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOOK_LOCK})
            await lock.commit()
    return {"looked_at": done}


async def look_again(engine: Any, mid: int) -> dict[str, Any]:
    """Its hard pages to the vision model (again): the Inbox page's "Read the pictures"."""
    st = await settings(engine)
    if llm.vision_cfg(st["ai"])["kind"] == "none":
        raise ValueError("choose a vision model first (the Inbox's settings, Reading pictures)")
    async with engine.begin() as conn:
        m = (await conn.execute(text("SELECT raw IS NOT NULL AS kept, parts FROM inbox_message WHERE id = :i AND status NOT IN ('quarantined', 'removed')"),
                                {"i": mid})).mappings().first()  # fmt: skip
        if m is None:
            raise LookupError("no such email")
        if not m["kept"]:
            raise ValueError("it is no longer kept")
        if not hard_pages(list(m["parts"] or [])):
            raise ValueError("every page of it was read clearly")
        await conn.execute(text("DELETE FROM inbox_proposal WHERE message_id = :i AND state = 'proposed'"), {"i": mid})
        await conn.execute(text("UPDATE inbox_message SET status = 'looking' WHERE id = :i"), {"i": mid})
    return {"id": mid, "status": "looking"}


def attachment(raw: bytes, n: int) -> tuple[str, str, bytes] | None:
    """The n-th attachment of a stored email (as unwrapped): (name, type, bytes)."""
    msg = message_from_bytes(raw, policy=default_policy)
    u = unwrap.unwrap(msg)
    if not 0 <= n < len(u.attachments):
        return None
    a = u.attachments[n]
    return a.name, a.ctype, a.data
