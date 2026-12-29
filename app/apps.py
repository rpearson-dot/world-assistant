"""Your other apps (/apps): one tile for each web app that runs beside World Assistant, and who sees it.

Where they come from: the core's own (Pocket ID, ntfy, Home Assistant), each switched-on module that has one (the `apps`
extension point), and any an administrator adds with a name and an address. Changes are kept in app_setting "apps": what was
added, and what was changed about the others.

These are links. Opening one signs nobody in, no token is passed to it, and leaving a tile out does not close the app to
someone who knows its address.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import re
import secrets
import time
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy import text

from app import pagestyle
from app.auth import require_token
from app.config import get_settings
from app.people import Person, everyone, identify

log = logging.getLogger("wa.apps")
KEY = "apps"
MAX = 60
CACHE_S = 30.0
_any: dict[str, tuple[float, bool]] = {}

router = APIRouter(prefix="/v1/apps", tags=["system"], dependencies=[Depends(require_token)])
page_router = APIRouter()

Who = Literal["everyone", "admins"] | Annotated[list[str], Field(max_length=40)]


def clean_url(raw: str) -> str:
    """An address a browser may be sent to, or ValueError with why not. One typed without http:// or https:// gets
    https, or http when it is a home address (those rarely have a certificate)."""
    url = raw.strip()
    if url and "://" not in url and not re.match(r"^[a-z]+:(?!\d)", url, re.IGNORECASE):
        url = "https://" + url
        try:
            url = "http" + url[5:] if home_only(url) else url
        except ValueError:
            pass
    try:
        u = urlsplit(url)
        host, _ = u.hostname, u.port
    except ValueError as exc:
        raise ValueError("that is not a web address") from exc
    if u.scheme not in ("http", "https") or not host or re.search(r"[\s<>\"'\\]", url):
        raise ValueError("that is not a web address: it starts with https:// or http://")
    if u.username or u.password:
        raise ValueError("leave the user name and password out of the address: everyone who sees the app could read them")
    return url


def home_only(url: str) -> bool:
    """Whether an address works only at home: a private address, or a name with no domain or a home one. Tailscale's own
    addresses work anywhere the device is on Tailscale."""
    host = (urlsplit(url).hostname or "").lower()
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return "." not in host or host.endswith((".local", ".lan", ".home", ".internal", ".home.arpa", ".localdomain"))
    return ip.is_private and ip not in ipaddress.ip_network("100.64.0.0/10")


async def _core(engine: Any) -> list[dict[str, Any]]:
    from app.ha_discover import ha_api
    from app.people import oidc

    out: list[dict[str, Any]] = []
    async with engine.connect() as conn:
        issuer = (await oidc.settings(conn))["issuer"]
    if issuer:
        out.append({"id": "pocketid", "name": "Pocket ID", "about": "Your passkeys and sign-in", "url": issuer, "who": "everyone"})
    if ntfy := get_settings().ntfy_public_url:
        out.append({"id": "ntfy", "name": "ntfy", "about": "Notifications", "url": ntfy, "who": "everyone"})
    if ha := await ha_api(engine):
        out.append({"id": "homeassistant", "name": "Home Assistant", "about": "The house's devices and dashboards", "url": ha[0], "who": "admins"})
    return out


async def known(engine: Any) -> list[dict[str, Any]]:
    """The apps World Assistant knows of by itself. One that cannot be asked about is left out, not a reason to fail."""
    from app.modules import gate, registry

    out: list[dict[str, Any]] = []
    on = await gate.enabled(engine)
    for name, fn in (("core", _core), *registry.provided("apps")):
        if name != "core" and name not in on:
            continue
        try:
            for a in await fn(engine):
                out.append({"about": "", "who": "admins", **a, "url": clean_url(a["url"])})
        except Exception as exc:  # noqa: BLE001
            log.info("apps: %s could not say what it has: %s", name, exc)
    return out


async def _saved(conn: Any) -> dict[str, Any]:
    v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": KEY})).scalar()
    v = json.loads(v) if isinstance(v, str) else (v or {})
    return {"added": list(v.get("added") or []), "changed": dict(v.get("changed") or {})}


def merge(found: list[dict[str, Any]], saved: dict[str, Any]) -> list[dict[str, Any]]:
    """What is known, with what was changed about it, and what was added; by name. Pure."""
    out = [{**a, **saved["changed"].get(a["id"], {}), "added": False} for a in found]
    out += [{"about": "", **a, "added": True} for a in saved["added"]]
    return sorted(({"hidden": False, **a, "home_only": home_only(a["url"])} for a in out), key=lambda a: a["name"].lower())


def sees(app: dict[str, Any], person: Person | None) -> bool:
    """Whether someone who may not edit the list sees an app. Pure."""
    if app["hidden"]:
        return False
    return app["who"] == "everyone" or (isinstance(app["who"], list) and person is not None and person.id in app["who"])


async def _all(engine: Any) -> list[dict[str, Any]]:
    async with engine.connect() as conn:
        saved = await _saved(conn)
    return merge(await known(engine), saved)


async def any_for(engine: Any, person: Person | None) -> bool:
    """Whether the Apps page has anything on it for this person (for the menu; kept briefly)."""
    key = person.id if person else ""
    hit = _any.get(key)
    if hit is None or time.monotonic() - hit[0] > CACHE_S:
        hit = (time.monotonic(), any(sees(a, person) for a in await _all(engine)))
        _any[key] = hit
    return hit[1]


async def _editor(request: Request) -> bool:
    """An administrator, or whoever may change everything where nobody can be told apart (and the main token)."""
    p = await identify(request)
    return getattr(request.state, "client_access", "") == "full" and (p is None or p.is_admin)


@router.get("")
async def list_apps(request: Request) -> dict[str, Any]:
    """Your other apps: the ones you may see. Whoever may change the list sees them all, with who each is for."""
    engine = request.app.state.engine
    apps = await _all(engine)
    if await _editor(request):
        return {"may_edit": True, "apps": apps, "people": [{"id": p.id, "name": p.name} for p in await everyone(engine)]}
    p = await identify(request)
    return {"may_edit": False, "people": [], "apps": [{k: a[k] for k in ("id", "name", "about", "url", "home_only")} for a in apps if sees(a, p)]}


class AppIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=40)
    url: str = Field(..., min_length=3, max_length=500, description="its address, as you would type it in a browser")
    who: Who = Field("everyone", description="everyone, admins, or the ids of the people who see it")


async def _change(request: Request, app_id: str | None, body: AppIn | None, hidden: bool | None = None) -> dict[str, Any]:
    if not await _editor(request):
        raise HTTPException(403, "only an administrator changes the apps")
    engine = request.app.state.engine
    new: dict[str, Any] = {}
    if body is not None:
        try:
            new = {"name": body.name.strip(), "url": clean_url(body.url), "who": body.who}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if not new["name"]:
            raise HTTPException(422, "give it a name")
        if isinstance(body.who, list) and set(body.who) - {p.id for p in await everyone(engine)}:
            raise HTTPException(422, "that is nobody in People")
    found = {a["id"]: a for a in await known(engine)} if app_id else {}
    async with engine.begin() as conn:
        await conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('wa.apps'))"))  # two people saving at once lose nothing
        saved = await _saved(conn)
        mine = next((a for a in saved["added"] if a["id"] == app_id), None)
        if app_id is None:
            if len(saved["added"]) >= MAX:
                raise HTTPException(409, f"that is {MAX} apps already: remove one first")
            saved["added"].append({"id": "x" + secrets.token_hex(5), **new})
        elif mine is not None and hidden:
            saved["added"].remove(mine)
        elif mine is not None:
            mine.update(new)
        elif app_id in found:
            keep = {k: v for k, v in new.items() if v != found[app_id][k]}  # only what differs, so a new address still arrives
            was = {} if body is not None else {k: v for k, v in saved["changed"].get(app_id, {}).items() if k != "hidden"}
            saved["changed"][app_id] = {**was, **keep, **({"hidden": True} if hidden else {})}
        else:
            raise HTTPException(404, "no such app")
        await conn.execute(text(
            "INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"), {"k": KEY, "v": json.dumps(saved)})  # fmt: skip
    _any.clear()
    return await list_apps(request)


@router.post("", status_code=201)
async def add_app(body: AppIn, request: Request) -> dict[str, Any]:
    """Add an app: a name, its address, and who sees it."""
    return await _change(request, None, body)


@router.put("/{app_id}")
async def change_app(app_id: str, body: AppIn, request: Request) -> dict[str, Any]:
    """Change an app's name, address or who sees it. Changing a hidden one shows it again."""
    return await _change(request, app_id, body)


@router.delete("/{app_id}")
async def remove_app(app_id: str, request: Request) -> dict[str, Any]:
    """Take an app off the list. One you added is gone; one World Assistant knows of by itself is hidden, and can come back."""
    return await _change(request, app_id, None, hidden=True)


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Apps</title>
<style>
/*BASE_CSS*/
.top { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; }
.tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 12px; margin: 14px 0; }
.tile { display: flex; flex-direction: column; margin: 0; }
.tile > a { display: flex; flex-direction: column; gap: 4px; text-decoration: none; color: var(--ink); flex: 1; }
.pic { width: 44px; height: 44px; border-radius: 10px; display: grid; place-items: center; font-size: 20px; font-weight: 700; background: var(--accent); color: var(--on-accent); margin-bottom: 6px; overflow: hidden; }
.pic.has { background: none; } .pic img { width: 100%; height: 100%; object-fit: contain; }
.tile .dim { overflow-wrap: anywhere; } .tile .acts { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; } .tile .acts button { min-height: 40px; padding: 6px 9px; flex: 1; }
.off { opacity: .6; }
#form label { display: grid; gap: 4px; margin-bottom: 12px; font-weight: 600; } #form input[type=text], #form select { width: 100%; box-sizing: border-box; min-height: 44px; }
#form .picks label { display: flex; align-items: center; gap: 10px; font-weight: 400; margin: 0; padding: 8px 0; } #form .picks input { width: 20px; height: 20px; }
</style></head><body><main>
<!--NAV-->
<div class="top"><h1>Apps</h1><span><button id="add" class="primary" type="button" hidden>Add an app</button> <button id="edit" type="button" hidden aria-pressed="false">Edit</button></span></div>
<p id="msg" class="err" aria-live="polite"></p>
<form id="form" class="card" hidden>
  <h2 id="ftitle">Add an app</h2>
  <label>Address <input id="url" type="text" inputmode="url" autocapitalize="none" autocomplete="off" spellcheck="false" placeholder="Paste it from your browser" maxlength="500"></label>
  <label>Name <input id="name" type="text" maxlength="40" autocomplete="off"></label>
  <label>Who sees it <select id="who"><option value="everyone">Everyone</option><option value="admins">Administrators only</option><option value="some">Some people</option></select></label>
  <div id="picks" class="picks" hidden></div>
  <p><button class="primary" type="submit">Save</button> <button id="cancel" type="button">Cancel</button></p>
</form>
<div id="tiles" class="tiles"></div>
<p id="none" class="dim" hidden></p>
<p class="dim small">Each app opens in its own window and has its own sign-in.</p>
<script>
const $ = id => document.getElementById(id);
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
let data = { apps: [], people: [] }, editing = false, current = null, named = false;
const token = () => { try { return sessionStorage.getItem('wa_token') || ''; } catch (e) { return ''; } };
async function api(method, path, body) {
  const r = await fetch('/v1/apps' + (path || ''), { method, headers: { Authorization: 'Bearer ' + token(), 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'Check the address and the name.');
  return d;
}
function whoWords(a) {
  if (a.who === 'everyone') return 'Everyone'; if (a.who === 'admins') return 'Administrators';
  return data.people.filter(p => a.who.includes(p.id)).map(p => p.name).join(', ') || 'Nobody';
}
function picture(a) {
  const box = el('span', (a.name[0] || '?').toUpperCase(), 'pic'); box.setAttribute('aria-hidden', 'true');
  let src; try { const u = new URL(a.url); if (u.protocol === location.protocol || u.protocol === 'https:') src = u.origin + '/favicon.ico'; } catch (e) {}
  if (src) { const i = new Image(); i.alt = ''; i.referrerPolicy = 'no-referrer'; i.onload = () => { if (i.naturalWidth > 1) { box.replaceChildren(i); box.classList.add('has'); } }; i.src = src; }
  return box;
}
function render() {
  const box = $('tiles'), list = data.apps.filter(a => editing || !a.hidden); box.replaceChildren();
  for (const a of list) {
    const t = el('div', null, 'card tile' + (a.hidden ? ' off' : '')), l = el('a'); l.href = a.url; l.target = '_blank'; l.rel = 'noopener noreferrer';
    l.append(picture(a), el('b', a.name)); if (a.about) l.append(el('span', a.about, 'dim'));
    if (a.home_only) l.append(el('span', 'At home only', 'dim'));
    if (editing) l.append(el('span', a.hidden ? 'Hidden' : 'Seen by: ' + whoWords(a), 'dim'));
    t.append(l);
    if (editing) {
      const acts = el('div', null, 'acts'), c = el('button', a.hidden ? 'Show' : 'Change'), r = el('button', a.added ? 'Remove' : 'Hide'); c.type = r.type = 'button';
      c.setAttribute('aria-label', c.textContent + ' ' + a.name); r.setAttribute('aria-label', r.textContent + ' ' + a.name);
      c.onclick = () => a.hidden ? run(() => api('PUT', '/' + a.id, { name: a.name, url: a.url, who: a.who })) : open(a);
      let sure = false; r.onclick = () => { if (a.added && !sure) { sure = true; r.textContent = 'Really?'; return; } run(() => api('DELETE', '/' + a.id)); };
      acts.append(c); if (!a.hidden) acts.append(r); t.append(acts);
    }
    box.append(t);
  }
  $('none').hidden = list.length > 0; $('none').textContent = data.may_edit ? 'No apps yet. Add the first one.' : 'There are no apps for you here yet.';
  $('add').hidden = $('edit').hidden = !data.may_edit; $('edit').textContent = editing ? 'Done' : 'Edit'; $('edit').setAttribute('aria-pressed', editing);
}
async function run(fn) { $('msg').textContent = ''; try { data = await fn(); render(); return true; } catch (e) { $('msg').textContent = e.message; return false; } }
function suggest(raw) {  // revision.example.ts.net -> Revision; a bare number says nothing
  try { const h = new URL(/:\\/\\//.test(raw) ? raw : 'https://' + raw).hostname; if (/^[\\d.]+$|:/.test(h)) return '';
    const first = h.replace(/^www\\./, '').split('.')[0].replace(/[-_]+/g, ' '); return first.charAt(0).toUpperCase() + first.slice(1); } catch (e) { return ''; }
}
function open(a) {
  current = a; named = !!a; $('form').hidden = false; $('ftitle').textContent = a ? 'Change ' + a.name : 'Add an app';
  $('url').value = a ? a.url : ''; $('name').value = a ? a.name : ''; $('who').value = a ? (Array.isArray(a.who) ? 'some' : a.who) : 'everyone';
  $('picks').replaceChildren(...data.people.map(p => { const l = el('label'), c = el('input'); c.type = 'checkbox'; c.value = p.id; c.checked = !!a && Array.isArray(a.who) && a.who.includes(p.id); l.append(c, p.name); return l; }));
  $('picks').hidden = $('who').value !== 'some'; $('form').scrollIntoView({ block: 'nearest' }); $('url').focus();
}
$('url').oninput = () => { if (!named) $('name').value = suggest($('url').value.trim()); };
$('name').oninput = () => { named = !!$('name').value; };
$('who').onchange = () => { $('picks').hidden = $('who').value !== 'some'; };
$('add').onclick = () => open(null); $('cancel').onclick = () => { $('form').hidden = true; };
$('edit').onclick = () => { editing = !editing; $('form').hidden = true; render(); };
$('form').onsubmit = async e => {
  e.preventDefault(); const some = [...$('picks').querySelectorAll('input:checked')].map(c => c.value);
  if (!$('url').value.trim() || !$('name').value.trim()) { $('msg').textContent = 'It needs an address and a name.'; return; }
  if ($('who').value === 'some' && !some.length) { $('msg').textContent = 'Tick who sees it.'; return; }
  const body = { name: $('name').value, url: $('url').value, who: $('who').value === 'some' ? some : $('who').value };
  if (await run(() => current ? api('PUT', '/' + current.id, body) : api('POST', '', body))) $('form').hidden = true;
};
run(() => api('GET'));
</script></main></body></html>"""


@page_router.get("/apps", response_class=HTMLResponse, include_in_schema=False)
async def apps_page(request: Request) -> str:
    return pagestyle.themed(PAGE, "apps", request)
