"""The Big events page (/bigevents): the fixture calendars read, what they hold, and the big venues around home. The
page holds no data and never builds HTML from it."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

page_router = APIRouter()

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant big events</title>
<style>
/*BASE_CSS*/
table.t { width: 100%; border-collapse: collapse; font-size: .9em; } table.t td, table.t th { padding: 5px 6px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }
.why { color: var(--dim); font-size: .85em; } .wrap { overflow-x: auto; }
</style></head><body><main>
<!--NAV-->
<h1>Big events and parking</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary" type="button">Load</button></div>
<p id="msg" class="err"></p>

<div class="card"><h2>Fixture calendars</h2>
  <p class="dim">Clubs, leagues and venues publish their fixtures as a calendar to subscribe to: look for "Add to calendar",
  "Sync fixtures" or "Subscribe" on their fixtures page, and copy its webcal:// or https:// address. Tick <b>Your team</b>
  for a club you follow: its games are mentioned wherever they are. Any other fixture is mentioned when it is at a big venue
  near you. Calendars are read once a day, early morning (or press Read them now).</p>
  <div class="wrap"><table class="t" id="feeds"></table></div>
  <div class="row"><button id="addfeed" type="button">Add a calendar</button><button id="savefeeds" type="button" class="primary">Save</button>
  <button id="readnow" type="button">Read them now</button></div>
  <p id="feedmsg" class="dim" aria-live="polite"></p></div>

<div class="card"><h2>Coming up</h2><div class="wrap"><table class="t" id="fix"></table></div></div>

<div class="card"><h2>Big venues around home</h2>
  <p class="dim">Stadiums, arenas and racecourses within 25 km, and anywhere else for 5,000 people or more, from OpenStreetMap
  (© OpenStreetMap contributors), checked weekly. A fixture is placed at a venue when its calendar names it.</p>
  <div class="wrap"><table class="t" id="venues"></table></div>
  <div class="row"><button id="venuesnow" type="button">Check again now</button></div><p id="venmsg" class="dim"></p></div>
<script>
const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
async function api(method, path, body) {
  const r = await fetch(path, { method, headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
  if (!r.ok) { let d = r.status; try { d = (await r.json()).detail; } catch (e) {} throw new Error(typeof d === 'string' ? d : JSON.stringify(d)); }
  return r.json();
}
function feedRow(f) {
  const tr = el('tr'), n = el('input'), u = el('input'), c = el('input'), lab = el('label'), x = el('button', 'Remove');
  n.value = f.name || ''; n.maxLength = 80; n.placeholder = 'Name'; n.setAttribute('aria-label', 'Name');
  u.value = f.url || ''; u.maxLength = 1000; u.size = 50; u.placeholder = 'webcal:// or https:// address'; u.setAttribute('aria-label', 'Calendar address');
  c.type = 'checkbox'; c.checked = !!f.follow; lab.append(c, ' Your team'); x.type = 'button'; x.onclick = () => tr.remove();
  const st = el('td', f.error ? 'could not be read: ' + f.error : f.at ? (f.fixtures || 0) + ' coming up, read ' + new Date(f.at).toLocaleString() : 'not read yet', 'why');
  [n, u, lab, x].forEach(i => { const td = el('td'); td.append(i); tr.append(td); }); tr.append(st); $('feeds').append(tr);
}
async function load() {
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  msg.textContent = '';
  try {
    const [f, x, v] = await Promise.all([api('GET', '/v1/bigevents/feeds'), api('GET', '/v1/bigevents/fixtures?days=21'), api('GET', '/v1/bigevents/venues')]);
    const ft = $('feeds'); ft.replaceChildren(); const h = el('tr'); ['Name', 'Address', '', '', 'Last read'].forEach(s => h.append(el('th', s))); ft.append(h);
    f.feeds.forEach(feedRow); if (!f.feeds.length) feedRow({});
    const xt = $('fix'); xt.replaceChildren(); const hx = el('tr'); ['When', 'What', 'Where', 'Calendar'].forEach(s => hx.append(el('th', s))); xt.append(hx);
    for (const e of x.fixtures) { const tr = el('tr'); [e.when, e.title, e.venue || e.location || '', e.calendar || ''].forEach(s => tr.append(el('td', s))); xt.append(tr); }
    if (!x.fixtures.length) xt.append(el('tr', 'Nothing in the next three weeks.', 'why'));
    const vt = $('venues'); vt.replaceChildren(); const hv = el('tr'); ['Venue', 'Kind', 'People', 'From home'].forEach(s => hv.append(el('th', s))); vt.append(hv);
    for (const e of v.venues) { const tr = el('tr'); [e.name, e.kind + (e.sport ? ' (' + e.sport.replace(/_/g, ' ') + ')' : ''), e.capacity ? e.capacity.toLocaleString() : '', e.km != null ? e.km + ' km' : ''].forEach(s => tr.append(el('td', s))); vt.append(tr); }
    $('venmsg').textContent = v.checked_at ? 'Checked ' + new Date(v.checked_at).toLocaleString() + '.' : 'Not checked yet: within the hour, or press Check again now.';
  } catch (e) { msg.textContent = e.message; }
}
$('addfeed').onclick = () => feedRow({});
$('savefeeds').onclick = async () => {
  const out = [];
  for (const tr of [...$('feeds').querySelectorAll('tr')].slice(1)) { const [n, u, c] = tr.querySelectorAll('input'); if (u && u.value.trim()) out.push({ name: n.value.trim() || 'Calendar', url: u.value.trim(), follow: c.checked }); }
  try { await api('PUT', '/v1/bigevents/feeds', out); $('feedmsg').textContent = 'Saved. Reading them…'; const r = await api('POST', '/v1/bigevents/refresh');
    $('feedmsg').textContent = 'Read ' + r.read + ': ' + r.fixtures + ' coming up.' + (Object.keys(r.failed).length ? ' Could not read ' + Object.keys(r.failed).join(', ') + '.' : ''); load(); }
  catch (e) { $('feedmsg').textContent = e.message; }
};
$('readnow').onclick = async () => { try { const r = await api('POST', '/v1/bigevents/refresh'); $('feedmsg').textContent = 'Read ' + r.read + ': ' + r.fixtures + ' coming up.'; load(); } catch (e) { $('feedmsg').textContent = e.message; } };
$('venuesnow').onclick = async () => { $('venmsg').textContent = 'Asking OpenStreetMap…'; try { const r = await api('POST', '/v1/bigevents/venues/refresh'); $('venmsg').textContent = r.venues + ' venues.'; load(); } catch (e) { $('venmsg').textContent = e.message; } };
$('go').onclick = load;
load();
</script></main></body></html>"""


@page_router.get("/bigevents", response_class=HTMLResponse, include_in_schema=False)
async def bigevents_page(request: Request) -> str:
    return themed(PAGE, "bigevents", request)
