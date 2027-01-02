"""What World Assistant did, and why: one plain line for each thing it changed in the house (a charge started, a room
warmed early, a valve moved), written where the command is sent.

`did` is for modules (docs/module-sdk.md). It is a note about something already done, so it never raises and never holds
anything up. Things it only considered, and settings that were changed, are not here: the first are on each module's page,
the second in Logs.
"""

from __future__ import annotations

import logging
from contextvars import ContextVar
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import text

from app import pagestyle
from app.auth import require_token

log = logging.getLogger("wa.actions")
KEEP_DAYS = 400
AGAIN_H = 1  # the same thing failing over and over is noted once in this time
ITSELF = "itself"
# Who asked for what is being done now: set for each API request (app/auth.py). Unset in the worker, where it is World
# Assistant's own doing.
asker: ContextVar[str | None] = ContextVar("wa_asker", default=None)

router = APIRouter(prefix="/v1/actions", tags=["system"], dependencies=[Depends(require_token)])
page_router = APIRouter()


async def did(engine: Any, module: str, what: str, why: str = "", *, who: str | None = None, ok: bool = True, detail: str = "") -> None:
    """Note something done. `what`: in the past tense, as you would say it ("Started charging the car"). `why`: the reason, or
    empty when someone simply asked. `who`: who asked, when it is known here and not the person using the page ("Home
    Assistant"); ITSELF when World Assistant decided. `ok` False: it tried and it did not work, with `detail` saying how."""
    by = who or asker.get() or ITSELF
    args = {"m": module, "w": what[:200], "y": why[:400], "b": None if by == ITSELF else by[:60], "ok": ok, "d": detail[:300] or None}
    try:
        async with engine.begin() as conn:
            if not ok and (await conn.execute(text(
                    "SELECT 1 FROM action_log WHERE module = :m AND what = :w AND NOT ok AND at > now() - make_interval(hours => :h) LIMIT 1"),
                    {"m": module, "w": args["w"], "h": AGAIN_H})).first():  # fmt: skip
                return
            await conn.execute(text(
                "INSERT INTO action_log (module, what, why, who, ok, detail) VALUES (:m, :w, :y, :b, :ok, :d)"), args)  # fmt: skip
            await conn.execute(text("DELETE FROM action_log WHERE at < now() - make_interval(days => :k)"), {"k": KEEP_DAYS})
    except Exception as exc:  # noqa: BLE001 - the thing is done whether or not it is noted
        log.warning("could not note what was done (%s): %s", what, exc)


@router.get("")
async def list_actions(
    request: Request,
    by_itself: bool = Query(False, description="only what World Assistant decided, not what someone asked for"),
    limit: int = Query(100, ge=1, le=300),
    before: str | None = Query(None, max_length=60, description="the `next` of the page before"),
) -> dict[str, Any]:
    """What World Assistant did in the house and why, newest first: what, why, who asked (null when it decided by itself) and
    whether it worked."""
    from app.modules import registry

    where, args = ["true"], {"n": limit + 1}
    if by_itself:
        where.append("who IS NULL")
    if before:
        try:
            at, i = before.split("|")
            args |= {"at": datetime.fromisoformat(at), "i": int(i)}  # type: ignore[dict-item]
        except ValueError as exc:
            raise HTTPException(422, "before: use the `next` of the page you have") from exc
        where.append("(at, id) < (:at, :i)")
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(
            f"SELECT id, at, module, what, why, who, ok, detail FROM action_log WHERE {' AND '.join(where)} ORDER BY at DESC, id DESC LIMIT :n"),  # nosec B608 - fixed words only
            args)).all()  # fmt: skip
    page = rows[:limit]
    out = []
    for r in page:
        m = registry.get(r.module)
        out.append({"at": r.at, "module": r.module, "name": m.name if m else r.module, "what": r.what, "why": r.why, "who": r.who, "ok": r.ok, "detail": r.detail})
    return {"actions": out, "next": f"{page[-1].at.isoformat()}|{page[-1].id}" if len(rows) > limit else None}


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Activity</title>
<style>
/*BASE_CSS*/
.act { display: grid; grid-template-columns: 52px 1fr; gap: 2px 12px; padding: 11px 0; border-top: 1px solid var(--line); }
.act:first-of-type { border-top: 0; } .act time { color: var(--dim); font-variant-numeric: tabular-nums; font-size: 14px; padding-top: 1px; }
.act p { margin: 2px 0 0; color: var(--dim); font-size: 14px; } .act .bad { color: var(--bad); }
.pick { display: flex; align-items: center; gap: 10px; min-height: 44px; } .pick input { width: 20px; height: 20px; }
</style></head><body><main>
<!--NAV-->
<h1>Activity</h1>
<p class="dim">What World Assistant did in the house, and why.</p>
<label class="pick"><input id="self" type="checkbox"> Only what it decided itself</label>
<p id="msg" class="err" aria-live="polite"></p>
<div id="days"></div>
<p id="none" class="dim" hidden></p>
<p><button id="more" type="button" hidden>Show more</button></p>
<script>
const $ = id => document.getElementById(id);
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
let next = null, paged = false, run = 0, day = '', card = null;
const token = () => { try { return sessionStorage.getItem('wa_token') || ''; } catch (e) { return ''; } };
function dayName(d) {
  const t = new Date(), y = new Date(); y.setDate(t.getDate() - 1);
  if (d.toDateString() === t.toDateString()) return 'Today'; if (d.toDateString() === y.toDateString()) return 'Yesterday';
  return d.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' });
}
function row(a) {
  const d = new Date(a.at), name = dayName(d);
  if (name !== day) { day = name; card = el('div', null, 'card'); card.append(el('h2', name)); $('days').append(card); }
  const r = el('div', null, 'act'), body = el('div'), t = el('time', d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })); t.dateTime = a.at;
  body.append(el('b', a.ok ? a.what : 'Did not work: ' + a.what, a.ok ? '' : 'bad'));
  const why = [a.why && a.why.charAt(0).toUpperCase() + a.why.slice(1), a.who && 'Asked by ' + a.who, !a.ok && a.detail].filter(Boolean).join('. ');
  if (why) body.append(el('p', why));
  r.append(t, body); card.append(r);
}
async function load(append) {
  const me = ++run, p = new URLSearchParams(); if ($('self').checked) p.set('by_itself', 'true'); if (append && next) p.set('before', next);
  try {
    const r = await fetch('/v1/actions?' + p, { headers: { Authorization: 'Bearer ' + token() } }), d = await r.json();
    if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : WA.words(r.status)); if (me !== run) return;
    $('msg').textContent = ''; paged = !!append; if (!append) { $('days').replaceChildren(); day = ''; }
    d.actions.forEach(row); next = d.next; $('more').hidden = !next;
    $('none').hidden = $('days').childElementCount > 0; $('none').textContent = 'Nothing yet. Each thing it does from now on is listed here.';
  } catch (e) { $('msg').textContent = e.message; }
}
$('self').onchange = () => load(false); $('more').onclick = () => load(true); load(false);
setInterval(() => { if (!document.hidden && !paged && scrollY < 80) load(false); }, 30000);
</script></main></body></html>"""


@page_router.get("/activity", response_class=HTMLResponse, include_in_schema=False)
async def activity_page(request: Request) -> str:
    return pagestyle.themed(PAGE, "activity", request)
