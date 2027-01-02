"""The e-paper screen page: the picture as the screen shows it, which panels it has, and how to point a screen at it.

The page holds no data itself; it calls /v1/epaper. The picture is fetched with the token and shown from memory, never
built into the page as HTML."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant e-paper screen</title>
<style>
/*BASE_CSS*/
.shot { width: 100%; max-width: 800px; aspect-ratio: 800 / 480; border: 1px solid var(--line); border-radius: 6px; background: var(--card); image-rendering: pixelated; }
.plist { display: grid; gap: 6px; }
.prow { display: grid; grid-template-columns: minmax(0, 1fr) auto auto auto; gap: 8px; align-items: center; padding: 6px 0; border-bottom: 1px solid var(--line); }
.prow:last-child { border-bottom: 0; }
.prow .s { color: var(--dim); font-size: .85em; }
.howto code { font-size: .9em; }
</style></head><body><main>
<!--NAV-->
<h1>E-paper screen</h1>
<form id="auth" class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button class="primary">Load</button></form>
<p id="msg" class="err"></p>

<div class="card"><h2>As the screen shows it</h2>
  <img id="shot" class="shot" alt="The e-paper screen now">
  <p class="dim small" id="when"></p>
  <button id="again" type="button">Draw it again</button></div>

<div class="card"><h2>Pages</h2>
  <p class="dim">Up to five pages, each with up to six panels in order. A button set to "next page" moves between them. Each
  panel is an answer the assistant gives, so anything it can tell you without being asked more can be on the screen.</p>
  <div class="row" id="pagetabs"></div>
  <div class="row"><label>Page name <input id="pname" maxlength="24"></label>
    <button id="addpage" type="button">Add a page</button><button id="rmpage" type="button">Remove this page</button></div>
  <div id="chosen" class="plist"></div>
  <div class="row"><select id="addsel"></select><button id="add" type="button">Add</button></div></div>

<div class="card"><h2>Buttons</h2>
  <p class="dim">What each of the screen's buttons does, pressed or held. Home Assistant runs a scene, script or button, or
  toggles a switch or light: give its entity, such as <code>scene.evening</code>.</p>
  <div id="btns" class="plist"></div></div>

<div class="card"><div class="row"><label>Heading <input id="heading" maxlength="40" placeholder="the day and date"></label>
    <label>Wake every <input id="refresh" type="number" min="5" max="240" style="width:5em"> minutes</label>
    <button id="save" class="primary" type="button">Save</button></div>
  <p id="smsg" class="dim"></p></div>

<div class="card"><h2>Screens</h2>
  <p class="dim">Each screen seen, with what its own sensors last said. Readings also go to Home Assistant as a device of
  their own when MQTT is set up.</p>
  <div id="devs" class="plist"></div></div>

<div class="card howto"><h2>Point a screen at it</h2>
  <p><b>TRMNL</b> (or any screen using its "bring your own server" set-up): give it this server's address. It asks
  <code>/api/display</code>, which says where the picture is and how long to sleep. On the home network it needs no key;
  elsewhere, give it a client token (Settings, Clients) as its access token.</p>
  <p><b>Anything else</b> that shows a picture from a web address: <code>/v1/epaper/screen.png</code> (or <code>.bmp</code>),
  800 by 480, black and white. From the home network it needs no token.</p>
  <p><b>A screen with sensors or buttons</b> sends them here: <code>POST /v1/epaper/report</code> with
  <code>temperature</code>, <code>humidity</code>, <code>outdoor_temperature</code>, <code>outdoor_humidity</code>,
  <code>battery_pct</code>; <code>POST /v1/epaper/button</code> with <code>button</code> (and <code>long</code>), which answers
  with the picture to show next.</p>
  <p><b>SwitchBot Weather Station</b> (7.5-inch, 800 by 480): only with open firmware on it, which is not published yet.
  When it is, it can use either of the above.</p></div>
<script>
const $ = id => document.getElementById(id), tok = $('t');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
let ST = null, PANELS = [], CUR = 0;
const ACTIONS = [['', 'Nothing'], ['previous_page', 'Previous page'], ['next_page', 'Next page'], ['first_page', 'First page'],
  ['refresh', 'Draw again'], ['ha', 'Run in Home Assistant']];
const BUTTONS = ['1', '2', '3', '4'];
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
async function api(method, path, body) {
  const r = await fetch(path, { method, headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined });
  let d = null; try { d = await r.json(); } catch (e) {}
  if (!r.ok) { let m = d && d.detail; if (Array.isArray(m)) m = m.map(x => x.msg).join('; '); throw new Error(m || WA.words(r.status)); }
  return d;
}
async function shot() {
  try {
    const r = await fetch('/v1/epaper/screen.png', { headers: { Authorization: 'Bearer ' + tok.value }, cache: 'no-store' });
    if (!r.ok) throw new Error('The picture: ' + WA.words(r.status));
    const old = $('shot').src; $('shot').src = URL.createObjectURL(await r.blob()); if (old.startsWith('blob:')) URL.revokeObjectURL(old);
    $('when').textContent = 'Drawn at ' + new Date().toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) + ' (the page the screen is on).';
  } catch (e) { $('msg').textContent = e.message; }
}
const titleOf = n => (PANELS.find(p => p.name === n) || { title: n }).title;
function showPages() {
  const tabs = $('pagetabs'); tabs.replaceChildren();
  ST.pages.forEach((p, i) => { const b = el('button', i === CUR ? 'primary' : null, p.name); b.type = 'button'; b.onclick = () => { CUR = i; showPages(); }; tabs.append(b); });
  const pg = ST.pages[CUR]; $('pname').value = pg.name;
  $('addpage').disabled = ST.pages.length >= 5; $('rmpage').disabled = ST.pages.length <= 1;
  const box = $('chosen'); box.replaceChildren();
  pg.panels.forEach((n, i) => {
    const row = el('div', 'prow'); row.append(el('span', null, titleOf(n)));
    const up = el('button', null, '↑'); up.type = 'button'; up.disabled = i === 0; up.title = 'Move up';
    up.onclick = () => { [pg.panels[i - 1], pg.panels[i]] = [pg.panels[i], pg.panels[i - 1]]; showPages(); };
    const down = el('button', null, '↓'); down.type = 'button'; down.disabled = i === pg.panels.length - 1; down.title = 'Move down';
    down.onclick = () => { [pg.panels[i + 1], pg.panels[i]] = [pg.panels[i], pg.panels[i + 1]]; showPages(); };
    const rm = el('button', null, 'Remove'); rm.type = 'button'; rm.onclick = () => { pg.panels.splice(i, 1); showPages(); };
    row.append(up, down, rm); box.append(row);
  });
  const sel = $('addsel'); sel.replaceChildren();
  for (const p of PANELS) if (!pg.panels.includes(p.name)) { const o = el('option', null, p.title); o.value = p.name; sel.append(o); }
  $('add').disabled = pg.panels.length >= 6 || !sel.options.length;
}
function actionPicker(key) {
  const cur = ST.buttons[key] || '', wrap = el('span', 'row');
  const sel = el('select'); for (const [v, t] of ACTIONS) { const o = el('option', null, t); o.value = v; sel.append(o); }
  const ent = el('input'); ent.placeholder = 'scene.evening'; ent.maxLength = 80; ent.style.width = '12em';
  sel.value = cur.startsWith('ha:') ? 'ha' : cur; ent.value = cur.startsWith('ha:') ? cur.slice(3) : ''; ent.hidden = sel.value !== 'ha';
  const set = () => { ent.hidden = sel.value !== 'ha'; const v = sel.value === 'ha' ? (ent.value.trim() ? 'ha:' + ent.value.trim() : '') : sel.value;
    if (v) ST.buttons[key] = v; else delete ST.buttons[key]; };
  sel.onchange = set; ent.oninput = set; wrap.append(sel, ent); return wrap;
}
function showButtons() {
  const box = $('btns'); box.replaceChildren();
  for (const b of BUTTONS) {
    const row = el('div', 'prow'); row.style.gridTemplateColumns = 'auto minmax(0,1fr) minmax(0,1fr)';
    const pressed = el('label', null, 'Pressed '), held = el('label', null, 'Held ');
    pressed.append(actionPicker(b)); held.append(actionPicker(b + ':long'));
    row.append(el('b', null, 'Button ' + b), pressed, held); box.append(row);
  }
}
async function showDevices() {
  try {
    const d = await api('GET', '/v1/epaper/devices'), box = $('devs'); box.replaceChildren();
    if (!d.devices.length) { box.append(el('p', 'dim', 'No screen has asked for a picture yet.')); return; }
    for (const s of d.devices) {
      const row = el('div', 'prow'); row.style.gridTemplateColumns = 'minmax(0,1fr)';
      const seen = s.seen ? new Date(s.seen).toLocaleString('en-GB', { dateStyle: 'short', timeStyle: 'short' }) : 'never';
      row.append(el('div', null, s.id + ': on "' + s.page_name + '", last seen ' + seen + (s.battery_v ? ', battery ' + Number(s.battery_v).toFixed(2) + ' V' : '')
        + (s.rssi ? ', signal ' + s.rssi + ' dBm' : '')), el('div', 's', s.words + (s.last_button ? ' Last button: ' + s.last_button + ' (' + s.last_action + ').' : '')));
      box.append(row);
    }
  } catch (e) { $('msg').textContent = e.message; }
}
async function load() {
  $('msg').textContent = ''; try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  try {
    [ST, PANELS] = await Promise.all([api('GET', '/v1/epaper/settings'), api('GET', '/v1/epaper/panels').then(d => d.panels)]);
    CUR = 0; $('heading').value = ST.heading || ''; $('refresh').value = ST.refresh_min; showPages(); showButtons(); showDevices(); shot();
  } catch (e) { $('msg').textContent = e.message; }
}
$('auth').onsubmit = e => { e.preventDefault(); load(); };
$('add').onclick = () => { const v = $('addsel').value, pg = ST.pages[CUR]; if (v && pg.panels.length < 6) { pg.panels.push(v); showPages(); } };
$('pname').oninput = () => { ST.pages[CUR].name = $('pname').value || 'Page'; };
$('pname').onchange = showPages;
$('addpage').onclick = () => { if (ST.pages.length < 5) { ST.pages.push({ name: 'Page ' + (ST.pages.length + 1), panels: [] }); CUR = ST.pages.length - 1; showPages(); } };
$('rmpage').onclick = () => { if (ST.pages.length > 1) { ST.pages.splice(CUR, 1); CUR = Math.max(0, CUR - 1); showPages(); } };
$('again').onclick = shot;
$('save').onclick = async () => {
  $('smsg').textContent = 'Saving...';
  try { ST = await api('PUT', '/v1/epaper/settings', { pages: ST.pages, buttons: ST.buttons, refresh_min: Number($('refresh').value) || 15, heading: $('heading').value });
    $('smsg').textContent = 'Saved.'; CUR = Math.min(CUR, ST.pages.length - 1); showPages(); showButtons(); shot(); }
  catch (e) { $('smsg').textContent = e.message; }
};
load();
</script></main></body></html>"""

page_router = APIRouter()


@page_router.get("/epaper", response_class=HTMLResponse, include_in_schema=False)
async def epaper_page(request: Request) -> str:
    return themed(PAGE, "epaper", request)
