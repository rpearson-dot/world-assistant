"""How an email or scanned document was read, step by step, for the "How it was read" panel: how the text of each attachment
was got (its own text, or Tesseract OCR and how confident it was), whether a vision model read any page and why, and
which model (or the rules) read the whole for things to do and filing. Each step can be rated thumbs up or down, so the
methods and models can be compared over time (summary()).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

STAGES = {"text": "Getting the text", "vision": "Reading pictures", "reading": "Reading it"}
OWN_TEXT = {"pdf": "the PDF's own text", "docx": "the Word file's own text", "xlsx": "the spreadsheet's own text",
            "text": "the file's own text", "ics": "the calendar file", "page": "the web page's text",
            "linked pdf": "the linked PDF's own text"}  # fmt: skip


def _pct(v: Any) -> str:
    return f"{round(float(v))}%"


def steps(m: dict[str, Any]) -> list[dict[str, Any]]:
    """[{step, stage, method, label, detail, seconds?}] for one message (as stored: parts, model, extracted)."""
    out: list[dict[str, Any]] = []
    parts = m.get("parts") or []
    scanned = m.get("mailbox") == "scan"
    if not scanned and (m.get("body_text") or "").strip():
        out.append({"step": "text:body", "stage": "text", "method": "email-text", "label": "The email",
                    "detail": "its own text"})  # fmt: skip
    for n, p in enumerate(parts):
        name = p.get("name") or f"attachment {n + 1}"
        ocr = [q for q in p.get("quality") or [] if q.get("ocr")]
        if ocr or p.get("ocr_pages"):
            words = sum(int(q.get("words") or 0) for q in ocr)
            means = [float(q["mean"]) for q in ocr if q.get("words")]
            detail = f"{len(ocr) or len(p.get('ocr_pages') or [])} page{'s' if len(ocr) != 1 else ''}, {words} words"
            if means:
                detail += f", read with {_pct(sum(means) / len(means))} confidence on average"
            poor = [q for q in ocr if q.get("poor")]
            if poor:
                detail += "; hard to read: " + "; ".join(f"page {q.get('page')}: {q.get('why') or 'hard to read'}" for q in poor)
            out.append({"step": f"text:{n}", "stage": "text", "method": "tesseract", "label": name, "detail": "Tesseract OCR: " + detail})
        elif p.get("kind") in OWN_TEXT:
            out.append({"step": f"text:{n}", "stage": "text", "method": f"own-text:{p['kind']}", "label": name,
                        "detail": OWN_TEXT[p["kind"]]})  # fmt: skip
        elif p.get("kind"):
            out.append({"step": f"text:{n}", "stage": "text", "method": "none", "label": name,
                        "detail": "no text could be got" + (f" ({p['note']})" if p.get("note") else "")})  # fmt: skip
        for q in p.get("quality") or []:
            if q.get("vision"):
                out.append({"step": f"vision:{n}:{q.get('page')}", "stage": "vision", "method": str(q["vision"]),
                            "label": f"{name}, page {q.get('page')}",
                            "detail": f"read by {q['vision']} because it was hard to read ({q.get('why') or 'low confidence'}): "
                                      f"{int(q.get('vision_chars') or 0)} characters", "seconds": q.get("vision_seconds")})  # fmt: skip
            elif q.get("poor"):
                out.append({"step": f"vision:{n}:{q.get('page')}", "stage": "vision", "method": "none",
                            "label": f"{name}, page {q.get('page')}",
                            "detail": "hard to read, but no vision model read it" + (f" ({q['vision_error']})" if q.get("vision_error") else "")})  # fmt: skip
    if parts and not any(s["stage"] == "vision" for s in out) and any(p.get("quality") for p in parts):
        out.append({"step": "vision:none", "stage": "vision", "method": "not-needed", "label": "Pictures",
                    "detail": "not needed: every page read well enough"})  # fmt: skip
    r = (m.get("extracted") or {}).get("reading") or {}
    by = r.get("by") or m.get("model")
    if by:
        bits = ["the rules only (no model)" if by == "rules" else by]
        if r.get("chunks"):
            bits.append(f"{r['chunks']} part{'s' if r['chunks'] != 1 else ''}")
        if r.get("dropped"):
            bits.append(f"{r['dropped']} answer{'s' if r['dropped'] != 1 else ''} dropped as not fitting")
        if r.get("error"):
            bits.append(str(r["error"]))
        out.append({"step": "reading", "stage": "reading", "method": by, "label": "Reading it",
                    "detail": ", ".join(bits), "seconds": r.get("seconds")})  # fmt: skip
    return out


async def ratings(engine: Any, mid: int) -> dict[str, dict[str, Any]]:
    async with engine.connect() as conn:
        rows = await conn.execute(text("SELECT step, method, score, note FROM inbox_rating WHERE message_id = :m"), {"m": mid})
        return {f"{s}|{me}": {"score": sc, "note": n} for s, me, sc, n in rows}


async def rate(engine: Any, m: dict[str, Any], step: str, score: int | None, note: str | None, by: str | None) -> None:
    """A thumbs up (1) or down (-1) for one step of how a message was read; None takes the rating back."""
    found = next((s for s in steps(m) if s["step"] == step), None)
    if found is None:
        raise ValueError("no such step")
    async with engine.begin() as conn:
        await conn.execute(text("DELETE FROM inbox_rating WHERE message_id = :m AND step = :s AND method = :me"),
                           {"m": m["id"], "s": step, "me": found["method"]})  # fmt: skip
        if score is not None:
            await conn.execute(text(
                "INSERT INTO inbox_rating (message_id, step, stage, method, source, score, note, rated_by) "
                "VALUES (:m, :s, :st, :me, :so, :sc, :n, :b)"),
                {"m": m["id"], "s": step, "st": found["stage"], "me": found["method"],
                 "so": "scan" if m.get("mailbox") == "scan" else "email", "sc": score, "n": (note or "").strip()[:500] or None,
                 "b": by})  # fmt: skip


async def summary(engine: Any) -> list[dict[str, Any]]:
    """Per stage and method: thumbs up, thumbs down, and the latest notes."""
    async with engine.connect() as conn:
        rows = (await conn.execute(text(
            "SELECT stage, method, count(*) FILTER (WHERE score = 1) AS up, count(*) FILTER (WHERE score = -1) AS down, "
            "(array_remove(array_agg(note ORDER BY rated_at DESC), NULL))[1:3] AS notes "
            "FROM inbox_rating GROUP BY stage, method ORDER BY stage, count(*) DESC"))).mappings()  # fmt: skip
        return [{**dict(r), "stage_label": STAGES.get(r["stage"], r["stage"]), "notes": list(r["notes"] or [])} for r in rows]
