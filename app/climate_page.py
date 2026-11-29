"""Climate (/climate, In the home → Climate): heating and cooling in one page. The Nest thermostat, the heat pump and
the air conditioning are sections that open and close (what is open is remembered), each showing its state in its title.
A section's page loads inside it the first time it is opened. Holds no data; it reads each part's API and never builds HTML
from anything but counts and the state each part reports."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

page_router = APIRouter()

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant climate</title>
<style>
/*BASE_CSS*/
details.sec { border: 1px solid var(--line); border-radius: 14px; margin: 10px 0; background: var(--card); }
details.sec > summary { cursor: pointer; padding: 14px 16px; display: flex; flex-wrap: wrap; gap: 4px 14px; align-items: baseline; list-style: none; }
details.sec > summary::-webkit-details-marker { display: none; }
details.sec > summary::before { content: "\\25B8"; color: var(--dim); }
details.sec[open] > summary::before { content: "\\25BE"; }
details.sec .t { font-weight: 650; font-size: 1.1em; } details.sec .now { font-weight: 650; } details.sec .now.on { color: var(--accent); }
details.sec .sub { color: var(--dim); font-size: .9em; flex: 1 1 12em; }
details.sec .body { padding: 0 12px 12px; } details.sec iframe { width: 100%; border: 0; min-height: 200px; display: block; }
details.sec a.own { font-size: .85em; margin-left: auto; }
</style></head><body><main>
<!--NAV-->
<h1>Climate</h1>
<p class="dim">Heating and cooling together. Open a section to use it; what you leave open is remembered.</p>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary" type="button">Load</button></div>
<p id="msg" class="err"></p>
<div id="secs"></div>
<script>
const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
async function get(path) {
  const r = await fetch(path, { headers: { Authorization: 'Bearer ' + tok.value } });
  if (r.status === 404) return { off: true };
  if (!r.ok) throw new Error(path + ': HTTP ' + r.status);
  return r.json();
}
const SECTIONS = [['nest', 'Heating', '/nest'], ['ecodan', 'Heat pump', '/ecodan'], ['aircon', 'Air conditioning', '/aircon']];
let opened = {};
try { opened = JSON.parse(localStorage.getItem('wa_climate_open') || '{}'); } catch (e) {}
const keep = () => { try { localStorage.setItem('wa_climate_open', JSON.stringify(opened)); } catch (e) {} };
const frames = {};
function section(id, title, path) {
  const d = el('details', null, 'sec'); d.id = 'sec-' + id;
  const s = el('summary'); s.append(el('span', title, 't'), el('span', '', 'now'), el('span', '', 'sub'));
  const own = el('a', 'Open on its own'); own.className = 'own'; own.href = path; own.onclick = e => e.stopPropagation();
  s.append(own); d.append(s);
  const body = el('div', null, 'body'); d.append(body);
  const open = () => { if (!frames[id]) { const f = el('iframe'); f.src = path + '?embed=1'; f.title = title; f.loading = 'lazy'; body.append(f); frames[id] = f; } };
  d.ontoggle = () => { opened[id] = d.open; keep(); if (d.open) open(); };
  if (opened[id]) { d.open = true; open(); }
  return d;
}
const say = (d, now, on, sub) => { const n = d.querySelector('.now'); n.textContent = now; n.className = 'now' + (on ? ' on' : ''); d.querySelector('.sub').textContent = sub || ''; };
addEventListener('message', e => {
  if (e.origin !== location.origin || !e.data || typeof e.data.wa_h !== 'number') return;
  for (const k in frames) if (frames[k].contentWindow === e.source) frames[k].style.height = Math.max(200, e.data.wa_h) + 'px';
});
async function load() {
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  msg.textContent = '';
  if (!$('secs').children.length) for (const [id, title, path] of SECTIONS) $('secs').append(section(id, title, path));
  const [nest, eco, ac] = await Promise.all([get('/v1/nest'), get('/v1/ecodan'), get('/v1/airstage')]);
  const n = $('sec-nest'), h = $('sec-ecodan'), a = $('sec-aircon');
  if (nest.off || nest.not_set_up) say(n, 'Set up', false, 'Nest thermostat');
  else { const t = (nest.thermostats || [])[0];
    if (!t) say(n, 'No reading', false, 'Nest thermostat');
    else say(n, t.hvac === 'HEATING' ? 'Heating now' : (t.ambient_c != null ? t.ambient_c.toFixed(1) + '°' : 'Idle'), t.hvac === 'HEATING',
      [t.name, t.ambient_c != null ? 'room ' + t.ambient_c.toFixed(1) + '°' : null, t.setpoint_c != null ? 'target ' + t.setpoint_c.toFixed(1) + '°' : null].filter(Boolean).join(' · ')); }
  if (eco.off || eco.not_set_up) say(h, 'Set up', false, 'Ecodan hot water');
  else { const u = (eco.units || [])[0];
    if (!u) say(h, 'No reading', false, 'Ecodan hot water');
    else say(h, u.tank_c != null ? 'Tank ' + u.tank_c.toFixed(1) + '°' : (u.offline ? 'Offline' : 'On'), !!u.forced_hot_water,
      [u.tank_target_c != null ? 'target ' + u.tank_target_c.toFixed(1) + '°' : null, u.forced_hot_water ? 'hot-water boost' : null, u.outdoor_c != null ? 'outside ' + u.outdoor_c.toFixed(0) + '°' : null].filter(Boolean).join(' · ')); }
  if (ac.off) say(a, 'Set up', false, 'Fujitsu Airstage');
  else { const units = ac.units || [], running = units.filter(u => u.state && u.state.power);
    say(a, units.length ? (running.length ? running.length + ' of ' + units.length + ' on' : 'All off') : 'No units', running.length > 0, units.map(u => u.name).join(', ')); }
}
$('go').onclick = () => load().catch(e => msg.textContent = e.message);
load().catch(e => msg.textContent = e.message);
setInterval(() => { if (!document.hidden) load().catch(() => {}); }, 60000);
</script></main></body></html>"""


@page_router.get("/climate", response_class=HTMLResponse, include_in_schema=False)
async def climate_page(request: Request) -> str:
    return themed(PAGE, "climate", request)
