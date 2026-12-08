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

<div class="card"><h2>Panels</h2>
  <p class="dim">Up to six, in this order. Each is an answer the assistant gives, so anything it can tell you without being asked
  more can be on the screen.</p>
  <div id="chosen" class="plist"></div>
  <div class="row"><select id="addsel"></select><button id="add" type="button">Add</button></div>
  <div class="row"><label>Heading <input id="heading" maxlength="40" placeholder="the day and date"></label>
    <label>Wake every <input id="refresh" type="number" min="5" max="240" style="width:5em"> minutes</label>
    <button id="save" class="primary" type="button">Save</button></div>
  <p id="smsg" class="dim"></p></div>

<div class="card howto"><h2>Point a screen at it</h2>
  <p><b>TRMNL</b> (or any screen using its "bring your own server" set-up): give it this server's address. It asks
  <code>/api/display</code>, which says where the picture is and how long to sleep. On the home network it needs no key;
  elsewhere, give it a client token (Settings, Clients) as its access token.</p>
  <p><b>Anything else</b> that shows a picture from a web address: <code>/v1/epaper/screen.png</code> (or <code>.bmp</code>),
  800 by 480, black and white. From the home network it needs no token.</p>
  <p><b>SwitchBot Weather Station</b> (7.5-inch, 800 by 480): only with open firmware on it, which is not published yet.
  When it is, it can use either of the above.</p></div>
<script>
const $ = id => document.getElementById(id), tok = $('t');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
let ST = null, PANELS = [];
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
async function api(method, path, body) {
  const r = await fetch(path, { method, headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined });
  let d = null; try { d = await r.json(); } catch (e) {}
  if (!r.ok) { let m = d && d.detail; if (Array.isArray(m)) m = m.map(x => x.msg).join('; '); throw new Error(m || ('HTTP ' + r.status)); }
  return d;
}
async function shot() {
  try {
    const r = await fetch('/v1/epaper/screen.png', { headers: { Authorization: 'Bearer ' + tok.value }, cache: 'no-store' });
    if (!r.ok) throw new Error('The picture: HTTP ' + r.status);
    const old = $('shot').src; $('shot').src = URL.createObjectURL(await r.blob()); if (old.startsWith('blob:')) URL.revokeObjectURL(old);
    $('when').textContent = 'Drawn at ' + new Date().toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) + '.';
  } catch (e) { $('msg').textContent = e.message; }
}
const titleOf = n => (PANELS.find(p => p.name === n) || { title: n }).title;
function showChosen() {
  const box = $('chosen'); box.replaceChildren();
  ST.panels.forEach((n, i) => {
    const row = el('div', 'prow'); row.append(el('span', null, titleOf(n)));
    const up = el('button', null, '↑'); up.type = 'button'; up.disabled = i === 0; up.title = 'Move up';
    up.onclick = () => { [ST.panels[i - 1], ST.panels[i]] = [ST.panels[i], ST.panels[i - 1]]; showChosen(); };
    const down = el('button', null, '↓'); down.type = 'button'; down.disabled = i === ST.panels.length - 1; down.title = 'Move down';
    down.onclick = () => { [ST.panels[i + 1], ST.panels[i]] = [ST.panels[i], ST.panels[i + 1]]; showChosen(); };
    const rm = el('button', null, 'Remove'); rm.type = 'button'; rm.onclick = () => { ST.panels.splice(i, 1); showChosen(); };
    row.append(up, down, rm); box.append(row);
  });
  const sel = $('addsel'); sel.replaceChildren();
  for (const p of PANELS) if (!ST.panels.includes(p.name)) { const o = el('option', null, p.title); o.value = p.name; sel.append(o); }
  $('add').disabled = ST.panels.length >= 6 || !sel.options.length;
}
async function load() {
  $('msg').textContent = ''; try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  try {
    [ST, PANELS] = await Promise.all([api('GET', '/v1/epaper/settings'), api('GET', '/v1/epaper/panels').then(d => d.panels)]);
    $('heading').value = ST.heading || ''; $('refresh').value = ST.refresh_min; showChosen(); shot();
  } catch (e) { $('msg').textContent = e.message; }
}
$('auth').onsubmit = e => { e.preventDefault(); load(); };
$('add').onclick = () => { const v = $('addsel').value; if (v && ST.panels.length < 6) { ST.panels.push(v); showChosen(); } };
$('again').onclick = shot;
$('save').onclick = async () => {
  $('smsg').textContent = 'Saving...';
  try { ST = await api('PUT', '/v1/epaper/settings', { panels: ST.panels, refresh_min: Number($('refresh').value) || 15, heading: $('heading').value });
    $('smsg').textContent = 'Saved.'; showChosen(); shot(); }
  catch (e) { $('smsg').textContent = e.message; }
};
load();
</script></main></body></html>"""

page_router = APIRouter()


@page_router.get("/epaper", response_class=HTMLResponse, include_in_schema=False)
async def epaper_page(request: Request) -> str:
    return themed(PAGE, "epaper", request)
