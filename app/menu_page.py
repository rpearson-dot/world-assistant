"""Your menu (/menu): the optional pages each person adds to their own, and how pages look on this device.

GET and PUT /v1/me/menu: for the person asking, told by their Tailscale login (app/view.py)."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app import pagestyle, themes, view
from app.auth import require_token
from app.people import identify

router = APIRouter(prefix="/v1/me/menu", tags=["people"], dependencies=[Depends(require_token)])
page_router = APIRouter()


def _choices() -> list[tuple[str, str, str]]:
    """(page id, label, the tab it goes under) for each optional page this install has on."""
    pages, front, _ = pagestyle.installed_pages()
    tab = {g[0]: g[1] for g in pagestyle.GROUPS}
    label = {pid: name for pid, _p, name, *_ in pagestyle.PAGES}
    return [(pid, label[pid], tab[pagestyle.GROUP_OF[pid]]) for pid in pagestyle.EXTRAS if pid in pages and pid not in front]


@router.get("")
async def my_menu(request: Request) -> dict[str, Any]:
    """The optional pages and whether each is in your menu."""
    p = await identify(request)
    if p is None:
        return {"person": None, "pages": []}
    got = await view.saved_extras(request.app.state.engine, p.id)
    return {"person": p.name, "pages": [
        {"id": pid, "name": name, "tab": tab, "on": pid in got if got is not None else p.is_admin} for pid, name, tab in _choices()]}  # fmt: skip


class MenuIn(BaseModel):
    pages: list[str] = Field(..., max_length=40)


@router.put("")
async def set_my_menu(body: MenuIn, request: Request) -> dict[str, Any]:
    """Choose the optional pages in your menu."""
    p = await identify(request)
    if p is None:
        raise HTTPException(409, "World Assistant cannot tell who you are here: open it on its Tailscale address.")
    bad = [x for x in body.pages if x not in pagestyle.EXTRAS]
    if bad:
        raise HTTPException(422, f"not an optional page: {bad[0]}")
    await view.save_extras(request.app.state.engine, p.id, body.pages)
    return await my_menu(request)


rights_router = APIRouter(prefix="/v1/me/rights", tags=["people"], dependencies=[Depends(require_token)])


@rights_router.get("")
async def my_rights(request: Request) -> dict[str, Any]:
    """Who this request is taken to be from, whether it may change things, and whether a token said so."""
    p = await identify(request)
    client = getattr(request.state, "client", "")
    return {"person": p.name if p else None, "as": client, "may_change": getattr(request.state, "client_access", "") == "full",
            "token": client not in ("home network", "web app (tailnet)")}  # fmt: skip


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Your menu</title>
<style>
/*BASE_CSS*/
.pick { display: flex; align-items: center; gap: 12px; padding: 12px 0; border-top: 1px solid var(--line); font-weight: 600; }
.pick:first-child { border-top: 0; } .pick input { width: 22px; height: 22px; } .pick span { margin-left: auto; color: var(--dim); font-weight: 400; font-size: 13px; }
</style></head><body><main>
<!--NAV-->
<h1>Your menu</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary" type="button">Load</button></div>
<p id="msg" class="err" aria-live="polite"></p>
<div class="card"><h2>Pages to add</h2><div id="pages" class="dim">Loading…</div></div>
<div class="card"><h2>Look on this device</h2>
  <div class="row"><label>Style <select id="theme"></select></label> <label>Light or dark <select id="mode"></select></label></div></div>
<p><a href="/notifications">Notifications</a></p>
<script>
const $ = id => document.getElementById(id), tok = $('t');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
async function api(method, body) {
  const r = await fetch('/v1/me/menu', { method, headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) });
  const d = await r.json(); if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'HTTP ' + r.status); return d;
}
function show(d) {
  const box = $('pages'); box.replaceChildren(); box.className = '';
  if (!d.person) { box.textContent = 'World Assistant cannot tell who you are here. Open it on its Tailscale address to choose.'; return; }
  if (!d.pages.length) box.textContent = 'There is nothing to add on this install.';
  for (const p of d.pages) {
    const l = el('label', null, 'pick'), c = el('input'); c.type = 'checkbox'; c.checked = p.on; c.value = p.id;
    c.onchange = async () => { $('msg').textContent = ''; try { await api('PUT', { pages: [...box.querySelectorAll('input:checked')].map(x => x.value) }); location.reload(); } catch (e) { $('msg').textContent = e.message; } };
    l.append(c, p.name, el('span', 'under ' + p.tab)); box.append(l);
  }
}
async function load() { $('msg').textContent = ''; try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {} try { show(await api('GET')); } catch (e) { $('msg').textContent = e.message; } }
$('go').onclick = load; load();
const THEMES = /*THEMES*/, MODES = /*MODES*/, r = document.documentElement;
for (const t of THEMES) { const o = el('option', t.name); o.value = t.id; $('theme').append(o); }
for (const [id, name] of Object.entries(MODES)) { const o = el('option', name); o.value = id; $('mode').append(o); }
$('theme').value = r.dataset.theme; $('mode').value = r.dataset.mode;
$('theme').onchange = () => window.waTheme($('theme').value, null); $('mode').onchange = () => window.waTheme(null, $('mode').value);
</script></main></body></html>"""


SIGNIN = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sign in with a token</title>
<style>
/*BASE_CSS*/
</style></head><body><main>
<!--NAV-->
<h1>Sign in with a token</h1>
<div class="card"><p>You should not normally need this: open World Assistant on its Tailscale address and it knows who you are.
It is for when Tailscale is down.</p>
<form id="f" class="row"><label>Main token <input id="token" type="password" autocomplete="off" size="30"></label>
<button class="primary" type="submit">Sign in on this tab</button> <button id="out" type="button">Sign out</button></form>
<p id="msg" aria-live="polite"></p>
<p class="dim small">It is kept until you close the tab. The token is in <code>api_token.txt</code> in the secrets folder on the server.</p></div>
<script>
const $ = id => document.getElementById(id);
$('f').onsubmit = async e => {
  e.preventDefault(); const t = $('token').value.trim(); if (!t) { $('msg').textContent = 'Type the token first.'; return; }
  try {
    const r = await fetch('/v1/me/rights', { headers: { Authorization: 'Bearer ' + t } }), d = r.ok ? await r.json() : {};
    if (!d.token) { $('msg').textContent = 'That is not a token World Assistant knows.'; return; }
    sessionStorage.setItem('wa_token', t); location.href = '/settings';
  } catch (x) { $('msg').textContent = 'It did not work: ' + x.message; }
};
$('out').onclick = () => { try { sessionStorage.removeItem('wa_token'); } catch (e) {} $('msg').textContent = 'Signed out on this tab.'; };
</script></main></body></html>"""


@page_router.get("/signin", response_class=HTMLResponse, include_in_schema=False)
async def signin_page(request: Request) -> str:
    return pagestyle.themed(SIGNIN, "menu", request)


@page_router.get("/menu", response_class=HTMLResponse, include_in_schema=False)
async def menu_page(request: Request) -> str:
    page = PAGE.replace("/*THEMES*/", json.dumps([{"id": t["id"], "name": t["name"]} for t in themes.catalogue()])).replace("/*MODES*/", json.dumps(themes.MODES))  # fmt: skip
    return pagestyle.themed(page, "menu", request)
