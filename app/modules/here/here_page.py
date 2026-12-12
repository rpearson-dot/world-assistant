"""The Here page: what World Assistant knows about wherever you are, from the browser's location or a postcode.

The page holds no data itself; it calls /v1/here. The browser only gives a location to a secure (https) page, so this
works at the Tailscale address, not the plain address on the home network; the page says so when that is why, and a
postcode can be given instead (always, and pointed to whenever the location cannot be had).
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant here</title>
<style>
/*BASE_CSS*/
.parts { display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); }
.parts .card { margin: 0; }
.parts h3 { margin: 0 0 4px; font-size: 15px; }
.parts .card.quiet { opacity: .7; }
.parts p.txt { white-space: pre-line; margin: 0; }
.parts .card.waiting p.txt { color: var(--dim); font-style: italic; }
.parts .st { font-size: 12px; font-weight: 600; } .st.refused { color: var(--bad); } .st.no_answer { color: var(--warn); }
.evs { list-style: none; padding: 0; margin: 0; } .evs li { padding: 2px 0; }
.bars { display: flex; align-items: flex-end; gap: 3px; height: 42px; margin: 6px 0 2px; } .bars i { flex: 1; background: var(--accent); border-radius: 2px 2px 0 0; }
.small { font-size: 13px; }
.parts .card.wide { grid-column: 1 / -1; }
.parts details.sec { margin: 6px 0; } .parts details.sec > summary { cursor: pointer; font-weight: 600; font-size: 13px; }
.parts .it { margin: 4px 0 6px 10px; } .parts .more { margin: 4px 0 0 6px; }
.area { font-size: 18px; font-weight: 600; margin: 4px 0; }
form.save, form.pc { display: flex; gap: 8px; flex-wrap: wrap; align-items: end; }
form.pc { margin-top: 10px; }
form.pc input { width: 14em; }
.w3w { margin: 0 0 4px; } .w3w a { color: var(--w3w); font-weight: 600; text-decoration: none; }
</style></head><body><main>
<!--NAV-->
<h1>Here</h1>
<form id="auth" class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button class="primary">Load</button></form>
<p id="msg" class="err"></p>

<div class="card">
<div class="row"><button id="go" type="button" class="primary">Use my location</button>
<button id="again" type="button" hidden>Look again</button></div>
<form id="pc" class="pc"><label>or a postcode or ///three.words <input id="pcode" maxlength="80" placeholder="KT17 1AA" autocomplete="postal-code"></label>
<button>Look up</button></form>
<p id="where" class="dim">Everything World Assistant knows about where you are now, without saving it as a place.</p>
<p id="area" class="area"></p>
<p id="atplace" class="dim" hidden></p>
<p id="w3w" class="w3w" hidden></p>
<p id="hmsg" class="err"></p>
</div>
<div id="parts" class="parts"></div>
<div class="card" id="savecard" hidden><h2>Keep this place</h2>
<form id="save" class="save"><label>Name <input id="pname" maxlength="80" required></label><button>Save as a place</button></form>
<p id="smsg" class="dim">Saved places get Home Assistant sensors, trips and the map too.</p></div>

<script>
const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg');
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
async function api(method, path, body) {
  const r = await fetch(path, { method, headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined });
  let d = null; try { d = await r.json(); } catch (e) {}
  if (!r.ok) { let m = d && d.detail; if (Array.isArray(m)) m = m.map(x => x.msg).join('; '); throw new Error(m || ('HTTP ' + r.status)); }
  return d;
}
let point = null;
function locate() {
  return new Promise((ok, no) => {
    if (!window.isSecureContext) return no(new Error('Browsers only share your location with a secure page: open World Assistant at its https (Tailscale) address.'));
    if (!navigator.geolocation) return no(new Error('This browser cannot share its location.'));
    navigator.geolocation.getCurrentPosition(p => ok(p.coords), e => no(new Error(e.code === 1
      ? 'Location is not allowed for this page: allow it in the browser\\'s site settings.' : 'Could not get a location (' + e.message + ').')),
      { enableHighAccuracy: true, timeout: 20000, maximumAge: 60000 });
  });
}
function crimeExtras(c, d) {  // each month's count as small bars, the police team's page, and the credit
  const top = Math.max(...d.trend.map(t => t.total), 1), bars = el('div', 'bars');
  for (const t of d.trend) { const b = el('i'); b.style.height = Math.max(2, Math.round(40 * t.total / top)) + 'px';
    b.title = new Date(t.month + '-01').toLocaleDateString('en-GB', { month: 'short', year: 'numeric' }) + ': ' + t.total; bars.append(b); }
  c.append(bars, el('div', 'dim small', 'Each month, ' + new Date(d.trend[0].month + '-01').toLocaleDateString('en-GB', { month: 'short', year: 'numeric' }) +
    ' to ' + new Date(d.month + '-01').toLocaleDateString('en-GB', { month: 'short', year: 'numeric' })));
  const t = d.neighbourhood;
  if (t && t.url) { const a = el('a', 'small', t.name + ' police team'); a.href = t.url; a.target = '_blank'; a.rel = 'noopener'; c.append(a); }
  c.append(el('div', 'dim small', d.attribution));
}
function head(d) {  // the point, its area, a saved place it is, its three words; then a card waiting for each part
  point = { lat: d.lat, lon: d.lon };
  const a = d.area;
  $('area').textContent = (d.place ? d.place.name + ' · ' : '') + (a ? a.postcode + (a.ward ? ', ' + a.ward : '') + (a.district ? ', ' + a.district : '') : d.lat + ', ' + d.lon);
  const pl = $('atplace'); pl.replaceChildren(); pl.hidden = !d.place;
  if (d.place) { pl.append(document.createTextNode('This is ' + d.place.name + ', one of your saved places: ')); const m = el('a', null, 'on the map'); m.href = '/map';
    const ps = el('a', null, 'Places'); ps.href = '/places'; pl.append(m, document.createTextNode(', '), ps, document.createTextNode('.')); }
  $('where').textContent = 'At ' + d.lat + ', ' + d.lon + '.';
  const w = d.what3words, wb = $('w3w'); wb.replaceChildren(); wb.hidden = !w;
  if (w && w.words) wb.append(Object.assign(el('a', null, '///' + w.words), { href: w.map, target: '_blank', rel: 'noopener noreferrer' }),
    el('span', 'dim', w.nearest ? ' near ' + w.nearest : ''));
  else if (w && w.error) wb.append(el('span', 'dim', 'what3words: ' + w.error));
  const box = $('parts'); box.replaceChildren(); CARDS = {};
  for (const p of d.parts || []) { const c = el('div', 'card waiting'); c.append(el('h3', null, p.title), el('p', 'txt', 'No data yet: waiting for an answer…')); box.append(c); CARDS[p.part] = c; }
  $('savecard').hidden = !!d.place; $('again').hidden = false;  // already saved: nothing to keep
}
function item(it) {  // one line of a section; with `more`, a button that fetches what is behind it only when asked
  const box = el('div', 'it'), line = el('div', 'small');
  if (it.url) { const a = el('a', null, it.label || it.url); a.href = it.url; a.target = '_blank'; a.rel = 'noopener noreferrer'; line.append(a); }
  else if (it.label) line.append(el('strong', null, it.label));
  if (it.text) line.append(el('span', 'dim', (it.label ? ' · ' : '') + it.text));
  if (it.conf) { const c = el('span', 'dim', ' [' + it.conf.level + ' confidence]'); c.title = (it.conf.reasons || []).join('; '); line.append(c); }
  box.append(line);
  if (it.more) {
    const b = el('button', 'small', 'Look into it'), slot = el('div', 'more'); b.type = 'button';
    b.onclick = async () => { b.disabled = true; b.textContent = 'Looking...';
      try { const d = await api('GET', it.more); b.remove(); slot.replaceChildren(); if (d.text) slot.append(el('p', 'small', d.text)); secs(slot, d.sections); }
      catch (e) { b.disabled = false; b.textContent = 'Look into it'; slot.replaceChildren(el('p', 'err small', e.message)); } };
    box.append(b, slot);
  }
  return box;
}
function secs(into, list) {  // a part's sections as things to open: a title and a sentence, then its items
  for (const s of list || []) {
    const d = el('details', 'sec'), sm = el('summary', null, s.title + (s.conf ? ' [' + s.conf.level + ' confidence]' : '')); if (s.conf) sm.title = (s.conf.reasons || []).join('; '); d.append(sm);
    if (s.text) d.append(el('p', 'dim small', s.text));
    for (const it of s.items || []) d.append(item(it));
    into.append(d);
  }
}
let CARDS = {}, OFF = [], FRESH = false;
const STATUS = { refused: 'Refused', no_answer: 'Did not respond', not_set_up: 'Not set up', error: 'Problem' };
const evAnchor = e => 'ev-' + String(e.source || '') + '-' + String(e.id || e.name || '').replace(/[^A-Za-z0-9_-]+/g, '-');
function part(p) {  // one part's answer into its card
  const c = CARDS[p.part]; if (!c) return;
  if (p.off || p.blank) { c.remove(); if (p.off) OFF.push(p.title); return; }
  c.className = 'card' + (p.ok ? '' : ' quiet'); c.replaceChildren(el('h3', null, p.title));
  if (!p.ok && STATUS[p.status]) c.append(el('div', 'st ' + p.status, STATUS[p.status]));
  if (p.part === 'events' && p.ok && (p.data.events || []).length) {  // each event a link to it on the Events page
    const ul = el('ul', 'evs');
    for (const e of p.data.events.slice(0, 5)) { const li = el('li'), a = el('a', null, e.name || '(unnamed)');
      a.href = '/events?lat=' + point.lat + '&lon=' + point.lon + '&radius_km=8&days=3#' + evAnchor(e);
      li.append(a, el('span', 'dim small', [e.venue ? ' at ' + e.venue : '', e.date ? ', ' + e.date : ''].join(''))); ul.append(li); }
    c.append(ul); if ((p.data.total || 0) > 5) c.append(el('div', 'dim small', 'and ' + (p.data.total - 5) + ' more'));
  } else if (p.ok && p.data && (p.data.sections || []).length) {  // a part a module adds: its sentence, then sections to open
    c.classList.add('wide'); c.append(el('p', 'txt', p.text)); secs(c, p.data.sections);
    if (p.data.attribution) c.append(el('div', 'dim small', p.data.attribution));
  } else c.append(el('p', 'txt' + (p.ok ? '' : ' dim'), p.text));
  if (p.part === 'crime' && p.ok && (p.data.trend || []).length > 1) crimeExtras(c, p.data);
  if (p.ok && p.as_of) c.append(asOf(p.as_of, async () => {  // kept from earlier: when, and a button to ask again
    const d = await api('GET', '/v1/here?lat=' + point.lat + '&lon=' + point.lon + '&parts=' + encodeURIComponent(p.part) + '&fresh=1');
    for (const q of d.parts || []) part(q); }));
}
function asOf(iso, again) {  // "as of 14:05 · Refresh"
  const t = new Date(iso), box = el('div', 'dim small asof'), b = el('button', 'link small', 'Refresh'); b.type = 'button';
  const same = t.toDateString() === new Date().toDateString();
  box.append(document.createTextNode('As of ' + t.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) +
    (same ? '' : ' ' + t.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })) + ' · '), b);
  b.onclick = async () => { b.disabled = true; b.textContent = 'Asking...';
    try { await again(); } catch (e) { b.disabled = false; b.textContent = 'Refresh'; box.append(el('span', 'err', ' ' + e.message)); } };
  return box;
}
async function streamLook(q) {  // the head, then each part as it answers (up to 45 seconds each)
  OFF = [];
  if (FRESH) { q += '&fresh=1'; FRESH = false; }  // "Ask again": every source fresh
  const r = await fetch('/v1/here/stream?' + q, { headers: { Authorization: 'Bearer ' + tok.value } });
  if (!r.ok) { let m = r.status; try { m = (await r.json()).detail || m; } catch (e) {} throw new Error(m); }
  const rd = r.body.getReader(), dec = new TextDecoder(); let buf = '';
  for (;;) {
    const { value, done } = await rd.read(); if (done) break;
    buf += dec.decode(value, { stream: true }); let i;
    while ((i = buf.indexOf('\\n')) >= 0) { const line = buf.slice(0, i); buf = buf.slice(i + 1); if (!line.trim()) continue;
      const m = JSON.parse(line); if (m.type === 'head') head(m); else if (m.type === 'part') part(m); }
  }
  for (const [k, c] of Object.entries(CARDS)) if (c.classList.contains('waiting')) {  // the stream ended without it
    c.className = 'card quiet'; c.replaceChildren(el('h3', null, c.querySelector('h3').textContent), el('div', 'st no_answer', 'Did not respond'), el('p', 'txt dim', 'No answer came back: ask again in a minute.')); }
  if (OFF.length) $('parts').append(el('p', 'dim', 'Switched off: ' + OFF.join(', ') + '.'));
}
let last = null;  // how the last look was asked: again repeats it
async function look() {
  last = look;
  $('hmsg').textContent = ''; $('go').disabled = true; $('where').textContent = 'Finding you...';
  let c;
  try { c = await locate(); }
  catch (e) {  // no location: say why, and offer the postcode
    $('hmsg').textContent = e.message + ' Enter a postcode instead.'; $('where').textContent = ''; $('go').disabled = false;
    $('pcode').focus(); return;
  }
  try {
    const p = { lat: Math.round(c.latitude * 1e5) / 1e5, lon: Math.round(c.longitude * 1e5) / 1e5 };
    try { sessionStorage.setItem('wa_here', JSON.stringify({ lat: p.lat.toFixed(5), lon: p.lon.toFixed(5), t: Date.now() })); } catch (e) {}  // other pages use this fix
    $('where').textContent = 'Asking every source about ' + p.lat + ', ' + p.lon + ' (accurate to ' + Math.round(c.accuracy) + ' m)...';
    await streamLook('lat=' + p.lat + '&lon=' + p.lon);
  } catch (e) { $('hmsg').textContent = e.message; $('where').textContent = ''; } finally { $('go').disabled = false; }
}
async function lookPostcode() {
  const pc = $('pcode').value.trim();
  if (!pc) { $('pcode').focus(); return; }
  last = lookPostcode;
  const bare = pc.split('///').join(''), words = bare.split('.').length === 3 && !/\\s/.test(bare);  // three words: what3words
  $('hmsg').textContent = ''; $('where').textContent = 'Asking every source about ' + (words ? pc : pc.toUpperCase()) + '...';
  try { await streamLook((words ? 'words=' : 'postcode=') + encodeURIComponent(pc)); }
  catch (e) { $('hmsg').textContent = e.message; $('where').textContent = ''; }
}
async function lookPoint(la, lo) {  // a point given in the address (a saved place opened from Places): the same look as for here
  last = () => lookPoint(la, lo);
  $('hmsg').textContent = ''; $('where').textContent = 'Asking every source about ' + la + ', ' + lo + '...';
  try { await streamLook('lat=' + la + '&lon=' + lo); } catch (e) { $('hmsg').textContent = e.message; $('where').textContent = ''; }
}
$('go').onclick = look; $('again').onclick = () => { FRESH = true; (last || look)(); };
$('pc').onsubmit = e => { e.preventDefault(); lookPostcode(); };
$('auth').onsubmit = e => { e.preventDefault(); try { sessionStorage.setItem('wa_token', tok.value); } catch (x) {} msg.textContent = '';
  const q = new URLSearchParams(location.search); if (q.get('lat') && q.get('lon')) lookPoint(Number(q.get('lat')), Number(q.get('lon'))); };
$('save').onsubmit = e => { e.preventDefault(); if (!point) return;
  api('POST', '/v1/here/save', { ...point, name: $('pname').value.trim() })
    .then(r => { $('smsg').textContent = 'Saved as ' + (r.name || $('pname').value) + '.'; $('pname').value = ''; })
    .catch(x => { $('smsg').textContent = x.message; }); };
// opened from a link with a position (/here?lat=&lon=): look there at once, once there is a token
(function () {
  const q = new URLSearchParams(location.search), la = Number(q.get('lat')), lo = Number(q.get('lon'));
  if (q.get('lat') && q.get('lon') && Number.isFinite(la) && Number.isFinite(lo) && tok.value) lookPoint(Math.round(la * 1e5) / 1e5, Math.round(lo * 1e5) / 1e5);
})();
</script></main></body></html>"""

page_router = APIRouter()


@page_router.get("/here", response_class=HTMLResponse, include_in_schema=False)
async def here_page(request: Request) -> str:
    """The page holds no data itself; it asks the browser for a location and calls /v1/here."""
    from app import feeds

    page = PAGE if not feeds.is_off("what3words_api_key") else PAGE.replace("or a postcode or ///three.words <input", "or a postcode <input")
    return themed(page, "here", request)
