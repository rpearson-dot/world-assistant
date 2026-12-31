"""Home (/home): what needs you, then today and tomorrow (GET /v1/home, app/home_today.py), then one line on the house. The
page holds no data itself."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

page_router = APIRouter()

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant: Home</title>
<style>
/*BASE_CSS*/
.lines { list-style: none; margin: 0; padding: 0; }
.lines > li { border-top: 1px solid var(--line); } .lines > li:first-child { border-top: 0; }
.lines .l { display: flex; gap: 10px; align-items: baseline; padding: 10px 0; color: var(--ink); text-decoration: none; }
.lines .t { color: var(--dim); font-variant-numeric: tabular-nums; } .lines .w { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.lines .n { display: block; color: var(--dim); font-size: 13px; }
.lines a.l::after { content: '\203A'; color: var(--dim); }
.day { display: flex; justify-content: space-between; gap: 4px 12px; flex-wrap: wrap; align-items: baseline; }
.day h2 { margin: 0; }
</style></head><body><main>
<!--NAV-->
<h1 id="hello">Home</h1>
<form id="auth" class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button class="primary">Load</button></form>
<p id="msg" class="err"></p>
<div class="card" id="needcard" hidden><h2>Needs you</h2><ul class="lines" id="need"></ul></div>
<div id="days"></div>
<div class="card" id="housecard" hidden><h2>The house</h2><ul class="lines" id="house"></ul></div>
<p id="missing" class="dim"></p>
<p id="eplink" class="dim" hidden><a href="/epaper">E-paper screen</a>: what a screen on the wall shows, and how to point one here.</p>
<script>
const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
async function get(path) {
  const r = await fetch(path, { headers: { Authorization: 'Bearer ' + tok.value } });
  if (r.status === 404) return { off: true };
  if (!r.ok) throw new Error('HTTP ' + r.status);
  return r.json();
}
function line(x) {  // a link only to a page of our own, or a web address
  const li = el('li'), safe = /^(\/(?!\/)|https?:\/\/)/.test(x.link || ''), a = el(safe ? 'a' : 'div', null, 'l'), w = el('span', x.what, 'w');
  if (safe) { a.href = x.link; if (x.link[0] !== '/') { a.target = '_blank'; a.rel = 'noopener noreferrer'; } }
  if (x.time) a.append(el('span', x.time, 't'));
  if (x.note) w.append(el('span', x.note, 'n'));
  a.append(w); li.append(a); return li;
}
const dayName = (iso, i) => (i === 0 ? 'Today' : i === 1 ? 'Tomorrow' : '') + ', ' + new Date(iso + 'T12:00:00').toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' });
function draw(d) {
  $('hello').textContent = d.name ? 'Hello, ' + d.name : 'Home';
  $('needcard').hidden = !d.need.length;
  $('need').replaceChildren(...d.need.map(line));
  if (d.more) $('need').append(line({ what: 'and ' + d.more + ' more', link: '/household' }));
  $('days').replaceChildren(...d.days.map((x, i) => {
    const c = el('div', null, 'card'), h = el('div', null, 'day'), ul = el('ul', null, 'lines');
    h.append(el('h2', dayName(x.date, i))); if (x.weather) h.append(el('span', x.weather, 'dim'));
    ul.append(...x.items.map(line)); c.append(h, x.items.length ? ul : el('p', 'Nothing planned.', 'dim')); return c; }));
  $('missing').textContent = d.missing.length ? 'Could not be read just now: ' + d.missing.join(', ') + '.' : '';
}
async function house() {  // one line for heating and air conditioning, one for the car, from whichever are on
  const off = () => ({ off: true }), ask = (m, p) => WA.has(m) ? get(p).catch(off) : off();
  const [nest, eco, ac, ch] = await Promise.all([ask('nest', '/v1/nest'), ask('ecodan', '/v1/ecodan'), ask('airstage', '/v1/airstage'), ask('ocpp', '/v1/ocpp')]);
  const rows = [], bits = [], t = (nest.thermostats || [])[0], u = (eco.units || [])[0], units = ac.units || [], running = units.filter(x => x.state && x.state.power).length;
  if (t && t.ambient_c != null) bits.push('home ' + t.ambient_c.toFixed(1) + '\u00b0');
  if (t && t.hvac === 'HEATING') bits.push('heating now');
  if (u && u.tank_c != null) bits.push('hot water ' + u.tank_c.toFixed(0) + '\u00b0' + (u.forced_hot_water ? ' (boost)' : ''));
  if (units.length) bits.push(running ? running + ' of ' + units.length + ' air conditioners on' : 'air conditioning off');
  if (bits.length) rows.push({ what: bits.join(' \u00b7 '), link: '/rooms' });
  for (const c of ch.chargers || []) if (c.state) rows.push({ what: 'Car charger: ' + c.state.word.toLowerCase(), note: c.state.why, link: '/charger' });
  $('housecard').hidden = !rows.length; $('house').replaceChildren(...rows.map(line));
}
async function load() {
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  msg.textContent = '';
  try { draw(await get('/v1/home')); } catch (e) { msg.textContent = 'Home could not be read: ' + e.message; }
  house().catch(() => {});
}
$('auth').onsubmit = e => { e.preventDefault(); load(); };
load();
// a phone keeps the page open for days: read it again when it is looked at after a while
let at = Date.now(); document.addEventListener('visibilitychange', () => { if (!document.hidden && Date.now() - at > 300000) { at = Date.now(); load(); } });
if (WA.admin && WA.has('epaper')) $('eplink').hidden = false;
</script></main></body></html>"""


@page_router.get("/home", response_class=HTMLResponse, include_in_schema=False)
async def home_page(request: Request) -> str:
    return themed(PAGE, "home", request)
