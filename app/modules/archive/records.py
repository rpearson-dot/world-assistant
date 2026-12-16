"""Records: what the household keeps from its post and email, filed in the archive (Paperless-ngx) and reviewed when its
time is up.

Every email, scanned letter and pasted file the inbox reads gets a "File" suggestion beside its events and things to do:
what it is (a bill, a statement, a policy), who it is from, its date, who it is for, and a review date worked out from
its kind. Nothing is filed until a person accepts it; the worker then puts it in the archive with those details. When a
record's review date comes, it is listed under "Due for review": keep it for good, keep it another year, or destroy it
(it is deleted from the archive and its trash, and the record says when and by whom). A record on hold is never offered
for destruction.

Review dates follow UK guidance (GOV.UK, HMRC):
    tax     records behind a Self Assessment return: 22 months after the end of the tax year (31 January, two years on);
            five years after the 31 January deadline for the self-employed and landlords (a setting)
    years   a fixed number of years from the document's date
    keep    kept for good (certificates, deeds, wills, pensions, mortgages, medical records): never offered for review
They are starting points: each can be changed before filing, and on the record afterwards.
"""

from __future__ import annotations

import json
import logging
import re
import time
from datetime import date, datetime
from typing import Any

from sqlalchemy import text

log = logging.getLogger("wa.inbox")

# kind: (label, rule, suggested for an email by itself)
TYPES: dict[str, tuple[str, str, bool]] = {
    "bill": ("Bill", "years:2", True),
    "statement": ("Statement", "tax", True),
    "payslip": ("Payslip or P60", "tax", True),
    "tax": ("Tax (HMRC)", "tax", True),
    "receipt": ("Receipt or invoice", "years:2", True),
    "policy": ("Policy or contract", "years:6", True),
    "vehicle": ("Vehicle (MOT, V5C, tax)", "years:3", True),
    "medical": ("Medical", "keep", True),
    "certificate": ("Certificate or legal", "keep", True),
    "pension": ("Pension or mortgage", "keep", True),
    "school": ("School", "years:1", False),
    "appointment": ("Appointment", "years:1", True),
    "letter": ("Letter", "years:1", False),
    "other": ("Other", "years:1", False),
}
SOURCES = {"post": "Post", "email": "Email", "pasted": "Pasted"}

# What a document is, from its words (the first match wins: the more specific kinds come first).
_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("tax", re.compile(r"\b(HMRC|HM Revenue|self[- ]assessment|tax code|tax return|tax year|P45|P11D|unique taxpayer)\b", re.IGNORECASE)),
    ("payslip", re.compile(r"\b(payslip|pay slip|pay advice|P60|net pay|gross pay)\b", re.IGNORECASE)),
    ("pension", re.compile(r"\b(pension|annuity|mortgage)\b", re.IGNORECASE)),
    ("certificate", re.compile(r"\b(certificate of|birth certificate|marriage certificate|deed|title deeds|land registry|last will|probate|power of attorney)\b", re.IGNORECASE)),
    ("medical", re.compile(r"\b(NHS|GP surgery|hospital|clinic|consultant|outpatient|prescription|dentist|optician|diagnosis|patient)\b", re.IGNORECASE)),
    ("vehicle", re.compile(r"\b(DVLA|V5C|MOT|vehicle tax|registration number|logbook)\b", re.IGNORECASE)),
    ("statement", re.compile(r"\b(statement|account summary|balance brought forward|closing balance|annual summary)\b", re.IGNORECASE)),
    ("policy", re.compile(r"\b(policy|insurance|renewal|contract|agreement|terms and conditions|schedule of cover|warranty)\b", re.IGNORECASE)),
    ("bill", re.compile(r"\b(bill|amount due|direct debit|council tax|meter reading|payment due|account number)\b", re.IGNORECASE)),
    ("receipt", re.compile(r"\b(receipt|invoice|order confirmation|order number|thank you for your order|VAT)\b", re.IGNORECASE)),
    ("appointment", re.compile(r"\b(appointment|booking confirmed|your visit)\b", re.IGNORECASE)),
    ("school", re.compile(r"\b(school|pupil|headteacher|term dates|year group|parents' evening|report card|academy)\b", re.IGNORECASE)),
]
_CATEGORY_TYPE = {"school": "school", "shopping": "receipt", "activities": "letter"}


def label(kind: str) -> str:
    return TYPES.get(kind, TYPES["other"])[0]


def classify(words: str, category: str | None = None) -> str:
    """The kind of document, from its text (rules; the model's answer is used first when there is one)."""
    head = (words or "")[:20_000]
    for kind, rx in _RULES:
        if rx.search(head):
            return kind
    return _CATEGORY_TYPE.get(category or "", "letter")


def tax_year_end(d: date) -> date:
    """5 April that ends the tax year a date falls in."""
    end = date(d.year, 4, 5)
    return end if d <= end else date(d.year + 1, 4, 5)


def review_on(kind: str, doc_date: date | None, today: date, self_employed: bool = False) -> date | None:
    """When a document of this kind comes up for review (None: kept for good)."""
    rule = TYPES.get(kind, TYPES["other"])[1]
    d = doc_date or today
    if rule == "keep":
        return None
    if rule == "tax":  # 2025/26 (ends 5 Apr 2026): 31 Jan 2028; self-employed: 31 Jan 2032
        end = tax_year_end(d)
        return date(end.year + (6 if self_employed else 2), 1, 31)
    return _plus_years(d, int(rule.split(":", 1)[1]))


def _plus_years(d: date, n: int) -> date:
    try:
        return d.replace(year=d.year + n)
    except ValueError:  # 29 February
        return d.replace(year=d.year + n, day=28)


def suggested(kind: str, source: str, has_dated: bool, words: str = "") -> bool:
    """Whether "File" is ticked by default: always for post; for email, the kinds worth keeping, school reports, and
    anything with a deadline or a decision in it."""
    if source == "post":
        return True
    if TYPES.get(kind, TYPES["other"])[2] or has_dated:
        return True
    return kind == "school" and bool(re.search(r"\breport\b", words or "", re.IGNORECASE))


def proposal_for(m: dict[str, Any], merged: dict[str, Any], today: date, self_employed: bool, force: bool = False) -> dict[str, Any] | None:
    """The "File" suggestion for one email, scan or pasted file, or None when nothing would be kept (an email that is
    only words, with no attachment, from a kind not worth keeping)."""
    doc = merged.get("document") or {}
    source = source_of(m)
    words = (m.get("body_text") or "") + "\n" + "\n".join(t for p in m.get("parts") or [] for t in (p.get("texts") or []))
    kind = doc.get("kind") if doc.get("kind") in TYPES else classify(words + " " + (m.get("orig_subject") or ""), m.get("category"))
    has_dated = any(a.get("due") for a in merged.get("actions", [])) or bool(merged.get("decisions"))
    want = suggested(kind, source, has_dated, words)
    if not want and not force and source == "email" and not m.get("parts"):
        return None
    d = _date(doc.get("date")) or _date(m.get("orig_date") or m.get("received_at") or m.get("collected_at"))
    corr = (doc.get("sender") or "").strip() or (m.get("orig_name") or "").strip() or _domain(m.get("orig_from") or "")
    title = (doc.get("title") or "").strip() or (m.get("orig_subject") or "").strip() or (label(kind) + (" from " + corr if corr else ""))
    rv = review_on(kind, d, today, self_employed)
    return {"title": title[:200], "type": kind, "correspondent": corr[:120] or None, "date": d.isoformat() if d else None,
            "reference": (doc.get("reference") or "")[:80] or None, "amount": (doc.get("amount") or "")[:40] or None,
            "review_on": rv.isoformat() if rv else None, "keep": rv is None, "hold": False, "source": source,
            "suggested": want, "pages": _pages(m)}  # fmt: skip


def checked(d: dict[str, Any]) -> dict[str, Any]:
    """A "File" suggestion as accepted (with any changes), made valid or refused."""
    from app.modules.inbox.extract import valid_date

    title = str(d.get("title") or "").strip()[:200]
    if not title:
        raise ValueError("give it a title")
    if d.get("type") not in TYPES:
        raise ValueError("choose what kind of document it is")
    if d.get("date") and not valid_date(d["date"]):
        raise ValueError("its date is not a date (YYYY-MM-DD)")
    keep = bool(d.get("keep"))
    rv = None if keep else valid_date(d.get("review_on"))
    if not keep and not rv:
        raise ValueError("give it a review date, or tick 'Keep for good'")
    return {**d, "title": title, "date": valid_date(d.get("date")), "review_on": rv, "keep": keep, "hold": bool(d.get("hold")),
            "correspondent": (str(d.get("correspondent") or "").strip()[:120] or None),
            "reference": (str(d.get("reference") or "").strip()[:80] or None),
            "source": d.get("source") if d.get("source") in SOURCES else "email"}  # fmt: skip


def source_of(m: dict[str, Any]) -> str:
    return {"scan": "post", "pasted": "pasted"}.get(m.get("mailbox") or "", "email")


def _pages(m: dict[str, Any]) -> int:
    return sum(int(p.get("pages") or 0) for p in m.get("parts") or []) if source_of(m) == "post" else 0


def _date(v: Any) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v or "")[:10])
    except ValueError:
        return None


def _today() -> date:
    from zoneinfo import ZoneInfo

    from app.config import get_settings

    return datetime.now(ZoneInfo(get_settings().local_tz)).date()


def _domain(a: str) -> str:
    host = a.rsplit("@", 1)[-1].lower() if "@" in a else ""
    parts = [p for p in host.split(".") if p not in ("www", "mail", "email", "co", "uk", "com", "org", "net", "gov", "ac", "sch")]
    return parts[-1].title() if parts else ""


# --- the records --------------------------------------------------------------------------------------------------------


async def queue(conn: Any, p: dict[str, Any], data: dict[str, Any], people: list[str], who: str | None, source: str) -> int:
    """A record waiting to be filed (the worker files it within the minute)."""
    return int((await conn.execute(text(
        "INSERT INTO record (message_id, proposal_id, source, title, doc_type, correspondent, doc_date, reference, people, "
        "review_on, hold, state, filed_by) VALUES (:m, :p, :s, :t, :k, :c, CAST(:d AS date), :r, CAST(:pp AS jsonb), "
        "CAST(:rv AS date), :h, 'queued', CAST(:w AS uuid)) RETURNING id"),
        {"m": p["message_id"], "p": p["id"], "s": source, "t": data["title"], "k": data["type"], "c": data.get("correspondent"),
         "d": data.get("date"), "r": data.get("reference"), "pp": json.dumps(people), "rv": None if data.get("keep") else data.get("review_on"),
         "h": bool(data.get("hold")), "w": who})).scalar())  # fmt: skip


async def listing(engine: Any, today: date, limit: int = 60) -> dict[str, Any]:
    """Records for the Inbox page: those due for review, the latest filed, and any that could not be filed."""
    async with engine.connect() as conn:
        due = [dict(r) for r in (await conn.execute(text(
            "SELECT * FROM record WHERE state = 'filed' AND NOT hold AND review_on IS NOT NULL AND review_on <= :t "
            "ORDER BY review_on, id LIMIT 200"), {"t": today})).mappings()]  # fmt: skip
        recent = [dict(r) for r in (await conn.execute(text(
            "SELECT * FROM record WHERE state <> 'destroyed' ORDER BY created_at DESC LIMIT :n"), {"n": limit})).mappings()]  # fmt: skip
        counts = {s: int(n) for s, n in await conn.execute(text("SELECT state, count(*) FROM record GROUP BY state"))}
    return {"due": due, "recent": recent, "counts": counts}


async def review(engine: Any, rid: int, action: str, who: str | None, until: str | None = None) -> dict[str, Any]:
    """keep (for good), extend (another year, or to `until`), hold / release, or destroy (deleted from the archive)."""
    async with engine.connect() as conn:
        r = (await conn.execute(text("SELECT * FROM record WHERE id = :i"), {"i": rid})).mappings().first()
    if r is None or r["state"] == "destroyed":
        raise LookupError("no such record")
    if action == "destroy":
        if r["hold"]:
            raise ValueError("this record is on hold: release it first")
        return await destroy(engine, dict(r), who)
    sets: dict[str, Any] = {}
    if action == "keep":
        sets["review_on"] = None
    elif action == "extend":
        today = _today()
        base = max(r["review_on"] or today, today)
        sets["review_on"] = _date(until) if until else _plus_years(base, 1)
    elif action in ("hold", "release"):
        sets["hold"] = action == "hold"
    else:
        raise ValueError("unknown action")
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE record SET " + ", ".join(f"{k} = :{k}" for k in sets) +  # nosec B608 - fixed column names
                                ", reviewed_at = now(), reviewed_by = CAST(:w AS uuid) WHERE id = :i"), {**sets, "w": who, "i": rid})
    try:
        from app.modules.archive import paperless

        if r["archive_ids"] and paperless.configured():
            fresh = {**dict(r), **sets}
            async with paperless.Client() as c:
                for aid in r["archive_ids"]:
                    await c.set_fields(int(aid), {"Review on": fresh["review_on"].isoformat() if fresh.get("review_on") else None,
                                                  "Legal hold": bool(fresh.get("hold"))})  # fmt: skip
    except Exception as exc:  # noqa: BLE001 - the record changed; the archive's copy of the date is updated next time
        log.warning("records: the archive's review date was not updated: %s", type(exc).__name__)
    return {"id": rid, **{k: (v.isoformat() if isinstance(v, date) else v) for k, v in sets.items()}}


async def destroy(engine: Any, r: dict[str, Any], who: str | None) -> dict[str, Any]:
    from app.modules.archive import paperless

    gone: list[int] = []
    if r["archive_ids"]:
        if not paperless.configured():
            raise ValueError("the archive is not set up here, so its copy cannot be destroyed")
        async with paperless.Client() as c:
            for aid in r["archive_ids"]:
                await c.destroy(int(aid))
                gone.append(int(aid))
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE record SET state = 'destroyed', destroyed_at = now(), destroyed_by = CAST(:w AS uuid) "
                                "WHERE id = :i"), {"i": r["id"], "w": who})  # fmt: skip
        if r["message_id"]:  # the scan or email it came from goes too
            await conn.execute(text("UPDATE inbox_message SET raw = NULL, body_text = NULL, parts = '[]'::jsonb WHERE id = :i"),
                               {"i": r["message_id"]})  # fmt: skip
    return {"id": r["id"], "destroyed": True, "archive": gone}



# --- filing (the worker) ------------------------------------------------------------------------------------------------

MAX_FILING_S = 240
LOCK = 0x5245434F  # "RECO": the advisory lock held while filing


def documents(source: str, raw: bytes, title: str) -> list[tuple[str, str, bytes]]:
    """What goes in the archive for one record: a scanned letter as one PDF; an email as itself (.eml) and each of its
    attachments as its own document (logos and tracking images left out); pasted files each as themselves, and the pasted
    text as an email when there was any."""
    from email import message_from_bytes
    from email.policy import default as default_policy

    from app.modules.inbox import unwrap
    from app.modules.scans import letters as scans

    stem = re.sub(r"[^\w\- ]", "", title)[:80].strip() or "document"
    if source == "post":
        return [(stem + ".pdf", "application/pdf", scans.pdf_of(scans.pages_of(raw)))]
    msg = message_from_bytes(raw, policy=default_policy)
    u = unwrap.unwrap(msg)
    out: list[tuple[str, str, bytes]] = []
    pasted_note = source == "pasted" and str(msg.get("From") or "").endswith("@inbox.invalid")
    words = (u.text or "").strip()
    if not pasted_note or (words and words != "(files dropped on the Inbox page)"):
        out.append((stem + ".eml", "message/rfc822", raw))
    for a in u.attachments[:15]:
        if a.ctype.startswith("image/") and len(a.data) < 20_000:
            continue
        out.append((a.name or "attachment", a.ctype or "application/octet-stream", a.data))
    return out


async def file_waiting(engine: Any, budget_s: float = MAX_FILING_S) -> dict[str, Any]:
    """Records accepted for filing, put in the archive: uploaded, waited for, then given their details."""
    from app.modules.archive import paperless

    if not paperless.configured():
        return {"skipped": "the archive is not set up"}
    start = time.monotonic()
    done, failed = 0, 0
    async with engine.connect() as conn:
        ids = [int(i) for (i,) in await conn.execute(text(
            "SELECT id FROM record WHERE state IN ('queued', 'uploading') ORDER BY id LIMIT 20"))]  # fmt: skip
    if not ids:
        return {"filed": 0}
    from app.people import everyone

    names = {p.id: p.name for p in await everyone(engine)}
    async with engine.connect() as lock:  # one filing run at a time (a slow archive can outlast the minute)
        if not (await lock.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK})).scalar():
            return {"skipped": "already filing"}
        try:
            async with paperless.Client() as c:
                for rid in ids:
                    if time.monotonic() - start > budget_s:
                        break
                    try:
                        await _file_one(engine, c, rid, names)
                        done += 1
                    except paperless.ArchiveError as exc:
                        failed += 1
                        async with engine.begin() as conn:
                            await conn.execute(text("UPDATE record SET error = :e WHERE id = :i"), {"e": str(exc)[:300], "i": rid})
        finally:
            await lock.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK})
            await lock.commit()
    return {"filed": done, "not_yet": failed}


async def _file_one(engine: Any, c: Any, rid: int, names: dict[str, str]) -> None:
    async with engine.connect() as conn:
        r = dict((await conn.execute(text("SELECT * FROM record WHERE id = :i"), {"i": rid})).mappings().first() or {})
        raw = (await conn.execute(text("SELECT raw FROM inbox_message WHERE id = :i"), {"i": r.get("message_id")})).scalar() if r.get("message_id") else None
    if not r:
        return
    pending: list[str] = [str(t) for t in r["tasks"] or []]
    ids: list[int] = [int(x) for x in r["archive_ids"] or []]
    if r["state"] == "uploading" and not pending and not ids:  # stopped between claiming and uploading: start again
        r["state"] = "queued"
    if r["state"] == "queued":
        if not raw:
            async with engine.begin() as conn:
                await conn.execute(text("UPDATE record SET state = 'failed', error = 'the email or scan is no longer kept' WHERE id = :i"), {"i": rid})
            return
        tags = [SOURCES.get(r["source"], "Email")] + [names[p] for p in r["people"] or [] if p in names]
        for name, ctype, data in documents(r["source"], bytes(raw), r["title"]):
            title = r["title"] if name.endswith((".pdf", ".eml")) and r["source"] != "pasted" else (r["title"] + ": " + name)[:120]
            pending.append(await c.upload(name, ctype, data, title, r["doc_date"].isoformat() if r["doc_date"] else None,
                                          r["correspondent"], label(r["doc_type"]), tags))  # fmt: skip
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE record SET state = 'uploading', tasks = CAST(:t AS jsonb), error = NULL WHERE id = :i"),
                               {"t": json.dumps(pending), "i": rid})  # fmt: skip
    dupes = 0
    for task in list(pending):
        doc, dup = await c.wait(task)
        dupes += dup
        if doc not in ids:
            ids.append(doc)
        pending.remove(task)
        async with engine.begin() as conn:
            await conn.execute(text("UPDATE record SET archive_ids = CAST(:a AS jsonb), tasks = CAST(:t AS jsonb) WHERE id = :i"),
                               {"a": json.dumps(ids), "t": json.dumps(pending), "i": rid})  # fmt: skip
    for doc in ids:
        await c.set_fields(doc, {"Review on": r["review_on"].isoformat() if r["review_on"] else None, "Legal hold": bool(r["hold"]),
                                 "Reference": r["reference"] or None, "World Assistant record": rid})  # fmt: skip
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE record SET state = 'filed', filed_at = now(), error = :e WHERE id = :i"),
                           {"e": "already in the archive" if dupes else None, "i": rid})  # fmt: skip
