"""The Settings page: a setup wizard, what is working, the modules and their keys (including 3rd party modules), updates, backups and the system's own status.

It replaces the old Status page (/status now redirects here). The page holds no data; everything comes from
/v1/setup, /v1/settings/keys, /v1/places, /v1/backups, /v1/auto-deploy and /v1/status.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import themes
from app.modules.page import MODULES_CSS, MODULES_HTML, MODULES_JS
from app.pagestyle import themed

page_router = APIRouter(include_in_schema=False)

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Settings</title>
<style>
/*BASE_CSS*/
  .syslinks { display: grid; grid-template-columns: repeat(auto-fill, minmax(210px, 1fr)); gap: 0 16px; }
  .syslinks a { display: block; padding: 10px 0; text-decoration: none; color: var(--ink); } .syslinks span { display: block; color: var(--dim); font-size: 13px; }
  .seg { display: flex; gap: 4px; background: var(--chip); border-radius: 12px; padding: 4px; margin-bottom: 14px; overflow-x: auto; }
  .seg button { flex: 1 0 auto; border: 0; background: none; border-radius: 9px; padding: 7px 12px; font-weight: 600; color: var(--dim); }
  .seg button.on { background: var(--card); color: var(--ink); box-shadow: 0 1px 2px var(--shadow); }
  .sum { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; }
  .sum .big { font-size: 28px; font-weight: 750; } .sum .meter { flex: 1 1 160px; height: 10px; }
  .item { display: grid; grid-template-columns: 1fr auto; gap: 2px 12px; padding: 10px 0; border-bottom: 1px solid var(--line); }
  .item:last-child { border-bottom: 0; } .item .name { font-weight: 650; } .item .badge { white-space: nowrap; align-self: start; }
  .item .what, .item .more, .item .acts, .item .flow { grid-column: 1 / -1; }
  .item .flow { font-size: 13px; color: var(--dim); } .item .flow summary { cursor: pointer; } .item .flow div { margin: 2px 0 0 14px; }
  .item .flow .ctl { color: var(--ink); }
  .item .acts { display: flex; gap: 8px; margin-top: 6px; } .item .acts .btn, .item .acts button { padding: 6px 14px; font-size: 14px; }
  .item .acts .btn { border: 1px solid var(--line); border-radius: var(--pill, 999px); text-decoration: none; color: var(--ink); } .item .what { color: var(--dim); font-size: 13px; } .item .more { font-size: 14px; }
  .group { font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: .05em; color: var(--dim); margin: 14px 0 0; }
  .wiz { border-color: var(--accent); } .steps { display: flex; gap: 6px; margin-bottom: 12px; }
  .steps span { flex: 1; height: 4px; border-radius: 2px; background: var(--line); } .steps span.done { background: var(--accent); }
  .wiz h2 { font-size: 20px; text-transform: none; letter-spacing: 0; color: var(--ink); margin-bottom: 6px; }
  .wiz .nav { display: flex; justify-content: space-between; gap: 8px; margin-top: 16px; }
  details.bundle { padding: 10px 0; border-top: 1px solid var(--line, #8884); } details.bundle summary { cursor: pointer; } details.bundle summary input { width: 20px; height: 20px; vertical-align: middle; } details.bundle label.row { padding: 6px 0 6px 20px; }
  .keycard { border: 1px solid var(--line); border-radius: 12px; padding: 12px; margin: 10px 0; }
  .keycard .top { display: flex; justify-content: space-between; gap: 8px; align-items: start; }
  .keycard .field { display: flex; gap: 6px; margin-top: 8px; flex-wrap: wrap; }
  .keycard .field input { flex: 1 1 200px; min-width: 0; } .keycard label { font-size: 13px; color: var(--dim); font-weight: 600; }
  label.switch { display: flex; gap: 10px; align-items: flex-start; font-weight: 400; cursor: pointer; }
  label.switch input { width: 40px; height: 22px; appearance: none; -webkit-appearance: none; border-radius: 999px; background: var(--line);
    position: relative; padding: 0; flex: none; margin-top: 2px; transition: background .15s; }
  label.switch input::after { content: ""; position: absolute; top: 2px; left: 2px; width: 18px; height: 18px; border-radius: 50%;
    background: var(--knob); box-shadow: 0 1px 2px var(--shadow); transition: left .15s; }
  label.switch input:checked { background: var(--good); } label.switch input:checked::after { left: 20px; }
  .note { background: var(--warn-bg); color: var(--warn); border-radius: 10px; padding: 10px 12px; font-size: 14px; }
  .themes { display: grid; gap: 10px; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); }
  .theme { text-align: left; display: grid; gap: 6px; padding: 12px; border-radius: var(--radius); }
  .theme.on { border: 2px solid var(--accent); padding: 11px; }
  .theme .sw { display: flex; gap: 4px; } .theme .sw i { width: 18px; height: 18px; border-radius: 50%; border: 1px solid var(--line); }
  .theme .about { font-size: 13px; color: var(--dim); font-weight: 400; }
  ol.steps { list-style: none; padding: 0; margin: 0; }
  ol.steps li { padding: 3px 0; }
  ol.steps .mark { display: inline-block; width: 1.4em; text-align: center; }
  ol.steps li.done .mark { color: var(--good); }
  ol.steps li.failed { color: var(--bad); font-weight: 600; }
  ol.steps li.running { font-weight: 600; }
  ol.steps li.pending, ol.steps li.skipped { opacity: .6; }
  pre.notes { white-space: pre-wrap; margin: 0 0 10px; font: inherit; }
/*MODULES_CSS*/
</style></head><body><main>
<!--NAV-->
<h1>Settings</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary">Load</button></div>
<p id="msg" class="err"></p>

<section id="wizard" class="card wiz" hidden></section>

<div class="seg" role="tablist">
  <button data-tab="modules" class="on" role="tab">Modules</button><button data-tab="system" role="tab">System</button><button data-tab="setup" role="tab">Setup</button>
</div>

<section data-pane="system" hidden>
  <div class="card syslinks">
    <a href="/people"><b>People and access</b><span>Who uses it, roles and sign-in</span></a>
    <a href="/ha"><b>Home Assistant</b><span>What is sent, and its dashboards</span></a>
    <a href="/notifications"><b>Notifications</b><span>What is sent to phones</span></a>
    <a href="/places"><b>Places</b><span>Home and the other places you watch</span></a>
    <a href="/apps"><b>Apps</b><span>Your other apps, and who sees each</span></a>
    <a href="#updates"><b>Updates</b><span>Update now, or every night</span></a>
    <a href="#backups"><b>Backups</b><span>Back up, restore, off-site copies</span></a>
    <a href="#look"><b>Look</b><span>Colours, for this device or all</span></a>
  </div>
</section>

<section data-pane="setup" hidden>
  <div class="card"><div class="sum"><span class="big" id="sumn">-</span>
    <div><b>working</b><div class="dim" id="sumtext">Loading...</div></div>
    <div class="meter"><span id="sumbar" style="width:0"></span></div>
    <button id="wizgo" class="primary" type="button">Run the setup wizard</button></div></div>
  <div class="card" id="checklist"></div>
</section>

<!--MODULES_PANE-->

<section data-pane="system" id="p-updates" hidden>
  <div class="card"><h2>Update now</h2>
    <p class="dim">Installs the newest signed release straight away, the same way as the nightly update: a backup first,
    then the new version starts beside the running one, is checked, tried on a share of requests, and takes over,
    with the old one ready to take them back. Everything keeps answering throughout. It starts within a minute and
    takes <span id="uptakes">about 15 minutes</span>.</p>
    <div class="row"><button id="up" class="primary" type="button">Update now</button>
    <button id="upcheck" type="button">Check for updates</button>
    <button id="upcancel" type="button" hidden>Cancel</button></div>
    <p id="upmsg" class="dim" aria-live="polite"></p>
    <div id="upavail"></div></div>
  <div class="card"><h2>Automatic updates</h2>
    <p class="dim">When on, the updater checks every night at the time below for a newer signed release and puts it in
    place the same way as Update now, then brings the database, cache and other containers to their newest images
    (only those with a newer one restart, briefly). It can only apply what has been released.</p>
    <label class="row" style="font-weight:600"><input id="au" type="checkbox" style="width:auto"> Update this server automatically</label>
    <div class="row"><label>Every night at <input id="auat" type="time" style="width:auto"></label>
      <label class="row"><input id="auwait" type="checkbox" style="width:auto"> Wait while the car is charging</label>
      <button id="ausave" type="button">Save</button></div>
    <p class="dim">A restart while the car charges can make Home Assistant's charging plan stop and start the charge, so
    the nightly update waits while the charger says it is charging, trying again every 10 minutes for three hours.
    Pick a time outside your cheap charging hours if you can.</p>
    <p id="aumsg" class="dim"></p></div>
  <div class="card" id="upcard"><h2 id="uptitle"></h2>
    <ol id="upsteps" class="steps"></ol></div>
</section>

<section data-pane="system" id="p-backups" hidden>
  <div class="card"><h2>Backups</h2>
    <p class="dim">Your places, trips, vehicles, boards and bus history. Fuel prices and road events refill by themselves
    and are not included. Download a copy and keep it somewhere other than this server.</p>
    <div class="row"><button id="bk" class="primary" type="button">Back up now</button>
    <span id="bkmsg" class="dim"></span></div>
    <p class="dim">Restore puts a backup's data back: it first saves a copy of the data as it is now, stops the worker,
    replaces the backed-up tables, and starts everything again. Only backups made by this version's database layout can be
    restored here. Delete removes a backup from the server for good.</p>
    <div class="scroll"><table id="bklist"></table></div>
    <p class="dim small">Held on: 🖥️ this server · ☁️ OneDrive · 💻 the PC (as of each copy's last run).</p></div>
  <div class="card"><h2>Off-site</h2>
    <p class="dim">Encrypted, versioned copies of World Assistant's backups and the archive (Paperless-ngx): to OneDrive every
    night, and to the PC whenever it is on (docs/backup.md). Keep the backup password (offsite_restic_password in the secrets
    folder) somewhere other than this server: without it the copies cannot be read.</p>
    <div id="offsite" class="dim">Not set up: run scripts/setup.sh and answer yes to "Off-site backup".</div></div>
</section>

<section data-pane="system" id="p-look" hidden>
  <div class="card"><h2>Look</h2>
    <p class="dim">The colours and style of every page. A device follows the server's default until you choose here for it;
    each phone or computer then keeps its own.</p>
    <div class="seg" id="modes" role="radiogroup" aria-label="Light or dark"></div>
    <div class="themes" id="themes"></div>
    <p id="lookwho" class="dim"></p>
    <div class="row"><button id="lookdefault" type="button">Make this the default for every device</button>
    <button id="lookfollow" type="button">Follow the server's default on this device</button></div>
    <p id="lookmsg" class="dim"></p></div>
</section>



<section data-pane="system" hidden>
  <div class="card"><h2>System</h2><p id="sys" class="dim"></p>
    <p class="dim">API reference: <a href="/docs">/docs</a>. For AI assistants: <code>/mcp</code>. Home Assistant: <a href="/ha">/ha</a>.</p>
    <div class="row"><button id="copy" type="button">Copy status</button><button id="refresh" type="button">Refresh</button></div></div>
  <div class="card"><h2>Health</h2><div id="hlist" class="dim">Checking…</div>
    <p id="hmore" class="dim small"></p></div>
  <div class="card"><h2>Clients</h2>
    <p class="dim small">One token for each thing that calls World Assistant from outside your home network (Home Assistant,
    Shortcuts, an AI assistant, a script), with only the access it needs. Revoke one and the others carry on. The main
    token still works for everything.</p>
    <table id="clist" class="small"></table>
    <div class="row"><label>Name <input id="cname" placeholder="e.g. Home Assistant" maxlength="60"></label>
      <label>Access <select id="caccess"><option value="read">Read only</option><option value="assistant">Read and ask the assistant</option><option value="full">Everything</option></select></label>
      <label>Only these paths <input id="cpaths" placeholder="optional, e.g. /v1/ocpp, /v1/energy"></label>
      <button id="cadd" type="button" class="primary">Make a token</button></div>
    <p id="cmsg" class="dim"></p><pre id="ctok" hidden></pre></div>
  <p class="dim small"><a href="/logs?module=changes&amp;level=info">Changes made and tokens refused</a> are in Logs.</p>
  <details class="card"><summary>Raw status</summary><pre id="out">Loading...</pre></details>
</section>

<script>
const $ = id => document.getElementById(id), tok = $('t');
// The keys panel is moved into the Secrets row of the module list, which is redrawn: keep hold of it, never look it up
const MSEC = $('msecrets'), $k = id => MSEC.querySelector('#' + id);
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
const hdr = (json) => Object.assign({ Authorization: 'Bearer ' + tok.value }, json ? { 'Content-Type': 'application/json' } : {});
async function api(path, opts) {
  const r = await fetch(path, Object.assign({ headers: hdr(opts && opts.body) }, opts || {}));
  if (!r.ok) { let d = WA.words(r.status); try { d = (await r.json()).detail || d; } catch (e) {} throw new Error(WA.said(d, r.status)); }
  return r.status === 204 ? null : r.json();
}
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const STATE = { ready: ['good', 'Working'], limited: ['warn', 'Works, better with a key'], waiting: ['warn', 'Starting'],
  off: ['', 'Off'], missing: ['warn', 'Not set up'], failing: ['bad', 'Failing'] };
const LABELS = { nh_subscription_key: 'Primary key', nh_subscription_key_secondary: 'Secondary key (optional)',
  fuel_finder_client_id: 'Client ID', fuel_finder_client_secret: 'Client secret', skiddle_api_key: 'Skiddle API key',
  ticketmaster_api_key: 'Ticketmaster consumer key', datathistle_token: 'Data Thistle access token', datathistle_refresh_token: 'Data Thistle refresh token', what3words_api_key: 'what3words API key', tfl_app_key: 'App key', nr_access_token: 'Consumer key',
  bods_api_key: 'API key', pollen_api_key: 'API key', octopus_api_key: 'API key', octopus_account: 'Account number (A-1234ABCD)', pihole_app_password: 'Pi-hole app password',
  photoprism_url: 'Address, with its port, e.g. 192.168.1.10:2342', photoprism_token: 'App password',
  // as DVSA's MOT History email names them
  dvsa_mot_client_id: 'Client ID', dvsa_mot_client_secret: 'Client Secret', dvsa_mot_api_key: 'API Key',
  dvsa_mot_scope_url: 'ScopeURL (optional)', dvsa_mot_token_url: 'TokenURL', dvla_api_key: 'DVLA API key (tax)' };
let setup = null, keys = null;

function ago(iso) {
  if (!iso) return '';
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  return m < 1 ? 'just now' : m < 120 ? m + ' min ago' : m < 2880 ? Math.round(m / 60) + ' h ago' : Math.round(m / 1440) + ' days ago';
}
function badge(state) { const [c, w] = STATE[state] || ['', state]; return el('span', 'badge ' + c, w); }
function details(x) {
  const bits = [];
  if (x.state === 'failing' && x.error) bits.push(x.error);
  else if (x.last_ok) bits.push('Updated ' + ago(x.last_ok));
  if (x.note) bits.push(x.note);
  return bits.map(b => /[.!?]$/.test(b) ? b : b + '.').join(' ');
}
function item(x) {
  const d = el('div', 'item');
  d.append(el('div', 'name', x.name), badge(x.state), el('div', 'what', x.unlocks));
  const more = el('div', 'more', details(x));
  if (x.link && !x.link.startsWith('/') && ['missing', 'limited', 'off'].includes(x.state) && x.enabled !== false) {
    const a = el('a', null, ' Get a key'); a.href = x.link; a.target = '_blank'; a.rel = 'noopener'; more.append(a);
  }
  if (x.keys && x.keys.length && x.state !== 'ready') {
    const b = el('button', 'link', 'Add the key here'); b.type = 'button'; b.onclick = () => tab('modules'); more.append(' ', b);
  }
  d.append(more);
  if (x.flow && (x.flow.inputs.length || x.flow.outputs.length || x.flow.controls.length)) {
    const fd = el('details', 'flow'), sm = el('summary', null, { source: 'Source', processor: 'Processor', output: 'Output' }[x.flow.role] || 'What it does with data');
    fd.append(sm);
    for (const [label, list] of [['Reads', x.flow.inputs], ['Gives', x.flow.outputs], ['Controls', x.flow.controls]]) {
      if (!list.length) continue;
      const p = el('div', label === 'Controls' ? 'ctl' : null); p.append(el('b', null, label + ': '), document.createTextNode(list.join('; '))); fd.append(p);
    }
    d.append(fd);
  }
  if (x.module) {
    const acts = el('div', 'acts');
    if (x.enabled && x.page) { const a = el('a', 'btn', 'Set up'); a.href = x.page; acts.append(a); }
    else if (x.enabled && x.keys && x.keys.length) { const k = el('button', null, 'Set up'); k.type = 'button'; k.onclick = () => tab('modules'); acts.append(k); }
    const b = el('button', x.enabled ? '' : 'primary', x.enabled ? 'Turn off' : 'Turn on'); b.type = 'button';
    if (x.enabled && x.needed_by && x.needed_by.length) { b.disabled = true; b.title = 'Needed by ' + x.needed_by.join(', '); }
    b.onclick = async () => {
      b.disabled = true;
      try { await api('/v1/modules/' + x.id + (x.enabled ? '/disable' : '/enable'), { method: 'POST' }); setup = await api('/v1/setup'); renderSetup(); }
      catch (e) { b.disabled = false; more.append(el('div', 'err', e.message)); }
    };
    acts.append(b); d.append(acts);
  }
  return d;
}
const housecard = el('div', 'item');
async function house() {
  const box = housecard; box.replaceChildren();
  let d; try { d = await api('/v1/house'); } catch (e) { return; }
  const todo = d.settings.filter(s => !s.answered).length;
  box.append(el('div', 'name', 'About the house'), el('div', 'what', todo ? todo + ' question' + (todo > 1 ? 's' : '') + ' to answer, so modules can fit your house.' : 'Answered.'));
  for (const s of d.settings) {
    const row = el('div', 'more'), lab = el('label', null, s.label + ' ');
    let inp;
    if (s.kind === 'bool') { inp = el('input'); inp.type = 'checkbox'; inp.checked = !!s.value; }
    else if (s.kind === 'choice') { inp = el('select'); for (const c of s.choices) { const o = el('option', null, c); o.value = c; inp.append(o); } inp.value = s.value; }
    else { inp = el('input'); inp.value = s.value || ''; }
    inp.onchange = async () => { try { await api('/v1/house/' + s.key, { method: 'PUT', body: JSON.stringify({ value: s.kind === 'bool' ? inp.checked : inp.value }) }); await house(); } catch (e) { row.append(el('div', 'err', e.message)); } };
    lab.append(inp); row.append(lab, el('div', 'dim small', s.help)); box.append(row);
  }
}
function renderSetup() {
  house();
  const all = [...setup.you, ...setup.keys, ...setup.free], n = all.filter(x => x.state === 'ready' || x.state === 'limited').length;
  $('sumn').textContent = n + ' / ' + all.length;
  $('sumbar').style.width = Math.round(100 * n / all.length) + '%';
  $('sumtext').textContent = setup.local ? 'You are on the home network, so no token is needed here.' : 'Signed in with the token.';
  const c = $('checklist'); c.replaceChildren();
  const todo = all.filter(x => x.state === 'missing' || x.state === 'failing' || x.state === 'waiting').length;
  $('sumtext').textContent += todo ? ' ' + todo + ' to finish.' : ' Everything switched on is working.';
  // You first, then each category in its curated order: what a module is for, not whether it needs a key
  c.append(el('div', 'group', 'You and the core'), ...setup.you.map(item), housecard);
  const mods = [...setup.keys, ...setup.free];
  // Once what a working install needs is ready, the optional data sources fold away (open it to see them)
  const fold = setup.required_ready ? el('details', 'optional') : c;
  if (setup.required_ready) { fold.append(el('summary', null, 'Optional data sources (' + mods.length + '): each adds something, none is needed')); c.append(fold); }
  for (const [cat, title] of Object.entries(setup.categories || AREAS)) {
    const list = mods.filter(x => (x.category || 'data') === cat).sort((a, b) => a.name.localeCompare(b.name));
    if (list.length) fold.append(el('div', 'group', title), ...list.map(item));
  }
}
function keyField(name, onsaved) {
  const k = (keys.keys.find(x => x.name === name) || {}), wrap = el('div');
  const lab = el('label', null, (LABELS[name] || name) + (k.set ? ' (set' + (k.source === 'settings' ? ' here' : ' in the ' + k.source) + ')' : ''));
  const f = el('div', 'field'), inp = el('input'); inp.type = 'password'; inp.autocomplete = 'off'; inp.placeholder = k.set ? 'Paste a new key to replace it' : 'Paste the key';
  inp.disabled = !keys.writable;
  const save = el('button', 'primary', 'Save'); save.type = 'button'; save.disabled = !keys.writable;
  const st = el('span', 'dim');
  save.onclick = async () => {
    if (!inp.value.trim()) return;
    try { await api('/v1/settings/keys/' + name, { method: 'PUT', body: JSON.stringify({ value: inp.value }) });
      inp.value = ''; st.textContent = 'Saved.'; await refreshKeys(); if (onsaved) onsaved(); }
    catch (e) { st.textContent = e.message; }
  };
  f.append(inp, save);
  if (k.source === 'settings') {
    const del = el('button', null, 'Forget'); del.type = 'button';
    del.onclick = async () => { try { await api('/v1/settings/keys/' + name, { method: 'DELETE' }); await refreshKeys(); if (onsaved) onsaved(); }
      catch (e) { st.textContent = e.message; } };
    f.append(del);
  }
  f.append(st); wrap.append(lab, f); return wrap;
}
function keyCard(src, onsaved) {
  const c = el('div', 'keycard'), top = el('div', 'top'), left = el('div');
  left.append(el('div', 'name', src.name), el('div', 'dim', src.unlocks));
  top.append(left, badge(src.state)); c.append(top);
  if (src.note) c.append(el('div', 'dim', src.note));
  if (src.link) { const a = el('a', null, 'Get a key'); a.href = src.link; a.target = '_blank'; a.rel = 'noopener'; c.append(a); }
  for (const name of src.keys) c.append(keyField(name, onsaved));
  return c;
}
async function refreshKeys() {
  [keys, setup] = await Promise.all([api('/v1/settings/keys'), api('/v1/setup')]);
  $k('kwarn').hidden = keys.writable; $k('kwarn').textContent = keys.writable ? '' :
    'Keys cannot be saved from here yet: ' + keys.reason + '. You can still put them in the secrets folder on the server (scripts/setup.sh).';
  const outside = keys.keys.filter(k => ['settings', 'file', 'env'].includes(k.source));
  $k('tovault').hidden = keys.backend !== 'vault' || !outside.length;
  $k('tvtext').textContent = outside.length + ' key(s) are kept outside the vault (' + outside.map(k => k.name).join(', ')
    + '). This copies them into it and forgets the copies saved on this page; secret files on the server are left for you to delete.';
  renderSetup(); modLoad();
}
$k('tvgo').onclick = async () => {
  const t = $k('tvtoken').value.trim(); if (!t) return;
  $k('tvmsg').textContent = 'Copying...';
  try { const r = await api('/v1/settings/keys/to-vault', { method: 'POST', body: JSON.stringify({ token: t }) });
    $k('tvtoken').value = ''; $k('tvmsg').textContent = r.message + '.'; await refreshKeys(); }
  catch (e) { $k('tvmsg').textContent = e.message; }
};
function renderAll() { renderSetup(); if (!$('wizard').hidden) wizard(wizStep); }

// --- the wizard -------------------------------------------------------------------------------------
let wizStep = 0;
const STEPS = 6;
const AREAS = {};  // the groups come from the api (app/modules/model.py GROUPS)
let wizPick = null;  // saves the ticks of the "what for" step; true when something changed
// The bundles (app/bundles.py) as tick boxes, each opening to its modules. Returns a function that saves the choice. Only
// what is shown here can change: a module that is on and not shown stays on.
function bundlePicker(box, d) {
  const by = Object.fromEntries(d.modules.map(m => [m.id, m])), want = new Set(d.modules.filter(m => m.enabled && !m.core).map(m => m.id));
  const before = new Set(want), shown = [];
  // ticking a bundle leaves out what does not cover your home (TfL outside London); its own box still switches it on
  const fits = id => !by[id].regional || by[id].suggested;
  for (const b of d.bundles || []) {
    const det = el('details', 'bundle'), sum = el('summary'), top = el('input'), boxes = [];
    top.type = 'checkbox'; top.setAttribute('aria-label', b.name);
    const sync = () => { const n = b.modules.filter(id => want.has(id)).length, f = b.modules.filter(fits);
      top.checked = n > 0 && f.every(id => want.has(id)); top.indeterminate = n > 0 && !top.checked; for (const [id, cb] of boxes) cb.checked = want.has(id); };
    top.onclick = ev => ev.stopPropagation();
    top.onchange = () => { for (const id of b.modules) { if (!top.checked) want.delete(id); else if (fits(id)) want.add(id); } shown.forEach(f => f()); };
    sum.append(top, el('b', null, ' ' + b.name), el('span', 'dim', ': ' + b.about)); det.append(sum);
    for (const id of b.modules) {
      const m = by[id], lab = el('label', 'row'), cb = el('input'); cb.type = 'checkbox'; boxes.push([id, cb]);
      cb.onchange = () => { if (cb.checked) want.add(id); else want.delete(id); sync(); };
      const extra = (m.suggested ? ' (covers your home)' : m.regional ? ' (does not cover your home)' : '') + (m.keys.length && !m.key_optional ? ' (needs a key)' : '');
      lab.append(cb, el('span', null, ' ' + m.name + ': ' + m.unlocks + extra)); det.append(lab);
    }
    shown.push(sync); sync(); box.append(det);
  }
  return async () => {
    if (want.size === before.size && [...want].every(id => before.has(id))) return false;
    // "Everything except" stays that way, so modules added by later versions come on as before
    const off = d.modules.filter(m => !m.core && m.available !== false && !want.has(m.id)).map(m => m.id);
    const body = d.mode === 'all' ? { mode: 'all', off } : { mode: 'only', on: [...want], off };
    await api('/v1/modules', { method: 'PUT', body: JSON.stringify(body) }); return true;
  };
}
function wizard(step) {
  wizStep = step; wizPick = null;
  const w = $('wizard'); w.hidden = false; w.replaceChildren();
  const dots = el('div', 'steps'); for (let i = 0; i < STEPS; i++) dots.append(el('span', i <= step ? 'done' : ''));
  w.append(dots);
  const nav = el('div', 'nav'), back = el('button', null, 'Back'), next = el('button', 'primary', step === STEPS - 1 ? 'Finish' : 'Next');
  back.type = next.type = 'button'; back.disabled = step === 0;
  back.onclick = () => wizard(step - 1);
  next.onclick = async () => {
    if (step === STEPS - 1) return wizDone();
    if (step === 2 && wizPick) {  // what was ticked is kept by moving on; nothing changed = nothing saved
      next.disabled = true;
      try { if (await wizPick()) { setup = await api('/v1/setup'); renderSetup(); } }
      catch (e) { next.disabled = false; w.append(el('p', 'err', e.message)); return; }
    }
    wizard(step + 1);
  };
  const skip = el('button', 'link', 'Close'); skip.type = 'button'; skip.onclick = wizDone;
  if (step === 0) {
    w.append(el('h2', null, 'Set up World Assistant'),
      el('p', null, 'A few minutes: where home is, what you want it for, and any keys that needs. Only home is required, and an MQTT broker if you use Home Assistant, a car module (OVMS) or an ocpp2mqtt charger.'));
  } else if (step === 1) {
    const home = setup.you.find(x => x.id === 'home');
    w.append(el('h2', null, 'Where is home?'), el('p', 'dim', 'Fuel, events, pollen and the map start from here. Only this server knows it.'));
    if (home.state === 'ready') w.append(el('p', 'ok', 'Home is set. You can change it on the Places page.'));
    const f = el('div', 'field row'), pc = el('input'); pc.placeholder = 'Postcode, e.g. KT4 7AA'; pc.autocomplete = 'postal-code';
    const save = el('button', 'primary', home.state === 'ready' ? 'Change home' : 'Save home'); save.type = 'button';
    const st = el('span', 'dim');
    save.onclick = async () => {
      try { await api('/v1/places/home', { method: 'PUT', body: JSON.stringify({ name: 'Home', kind: 'home', postcode: pc.value.trim() }) });
        st.textContent = 'Saved.'; setup = await api('/v1/setup'); renderSetup(); }
      catch (e) { st.textContent = e.message; }
    };
    f.append(pc, save, st); w.append(f);
  } else if (step === 2) {
    w.append(el('h2', null, 'What do you want it for?'),
      el('p', 'dim', 'Tick what you want; open one to choose its parts. Everything else stays switched off and can be added any time under Modules.'));
    const box = el('div'); w.append(box);
    api('/v1/modules').then(d => { wizPick = bundlePicker(box, d); }).catch(e => box.append(el('p', 'note', e.message)));
  } else if (step === 3) {
    const ha = setup.you.find(x => x.id === 'ha');
    w.append(el('h2', null, 'Home Assistant and the MQTT broker'), badge(ha.state));
    const lab = el('label', 'row'), cb = el('input'); cb.type = 'checkbox'; lab.append(cb, el('span', null, ' I use Home Assistant'));
    api('/v1/house').then(d => { cb.checked = !!(d.settings.find(s => s.key === 'home_assistant') || {}).value; }).catch(() => {});
    cb.onchange = async () => { try { await api('/v1/house/home_assistant', { method: 'PUT', body: JSON.stringify({ value: cb.checked }) }); setup = await api('/v1/setup'); renderSetup(); wizard(3); } catch (e) { lab.append(el('span', 'err', ' ' + e.message)); } };
    w.append(lab, el('p', null, details(ha) || 'Publishing sensors to Home Assistant.'));
    const row = el('p'), set = el('button', ha.state === 'missing' ? 'primary' : null, 'Set the MQTT broker'); set.type = 'button';
    set.onclick = () => { wizDone(); location.href = '/settings#modules'; }; row.append(set); w.append(row);
    if ((ha.needed_for || []).includes('Home Assistant')) {
      const a = el('a', null, 'Open the Home Assistant setup page'); a.href = '/ha';
      w.append(el('p', 'dim', 'It gives you the packages, the secrets.yaml lines and the dashboards for this version.'), a);
    }
  } else if (step === 4) {
    w.append(el('h2', null, 'Free keys'), el('p', 'dim', 'Each one unlocks something. Open "Get a key", sign up, paste it here and Save. Skip any you do not want.'));
    if (!keys.writable) w.append(el('p', 'note', 'Keys cannot be saved from the browser on this server yet (' + keys.reason + '). Use scripts/setup.sh on the server instead.'));
    const mine = setup.keys.filter(k => k.enabled);
    if (!mine.length) w.append(el('p', 'ok', 'Nothing you chose needs a key.'));
    w.append(...mine.map(s => keyCard(s, renderAll)));
  } else {
    const all = [...setup.you, ...setup.keys, ...setup.free], n = all.filter(x => x.state === 'ready' || x.state === 'limited').length;
    w.append(el('h2', null, 'All set'), el('p', null, n + ' of ' + all.length + ' things are working. Some sources take a few minutes to load the first time; the Setup list shows them arrive.'));
    const go = el('div', 'row');
    for (const [t, h] of [['Open World Assistant', '/'], ['Modules', '/settings#modules']]) { const a = el('a', null, t); a.href = h; go.append(a); }
    w.append(go);
  }
  nav.append(back, el('span'), skip, next); w.append(nav);
}
function wizDone() { $('wizard').hidden = true; try { localStorage.setItem('wa_wizard', 'done'); } catch (e) {} }
$('wizgo').onclick = () => wizard(0);

/*MODULES_JS*/
// --- tabs, backups, updates, system ------------------------------------------------------------------
const PARTS = ['updates', 'backups', 'look'];  // parts of System that a link can go straight to
function tab(name) {
  const show = PARTS.includes(name) ? 'system' : name;
  document.querySelectorAll('.seg button[data-tab]').forEach(b => b.classList.toggle('on', b.dataset.tab === show));
  document.querySelectorAll('[data-pane]').forEach(p => p.hidden = p.dataset.pane !== show);
  try { history.replaceState(null, '', '#' + name); } catch (e) {}
  if (show !== name) { const p = $('p-' + name); if (p) p.scrollIntoView(); }
}
document.querySelectorAll('.seg button[data-tab]').forEach(b => b.onclick = () => tab(b.dataset.tab));
const AU_WORDS = { updated: 'Updated', unchanged: 'Already up to date', refused: 'Not applied',
  rolled_back: 'Update failed its checks; the previous version is running again', failed: 'Needs attention',
  held: 'Waiting', restored: 'Restored' };
async function auLoad() {
  try {
    const d = await api('/v1/auto-deploy'), l = d.last_run; $('au').checked = d.enabled; $('uptakes').textContent = takes(d);
    if (document.activeElement !== $('auat')) $('auat').value = d.nightly_at || '04:00';
    $('auwait').checked = d.wait_while_charging !== false;
    $('aumsg').textContent = 'Running ' + d.running.version + '. ' + (l ? 'Last run ' + new Date(l.reported).toLocaleString() + ': '
      + (AU_WORDS[l.result] || l.result) + (l.message ? ' (' + l.message + ')' : '') + '.' : 'The nightly job has not reported yet.');
  } catch (e) { $('aumsg').textContent = e.message; }
}
const auBody = () => JSON.stringify({ enabled: $('au').checked, at: $('auat').value || null, wait_while_charging: $('auwait').checked });
$('ausave').onclick = async () => {
  try { await api('/v1/auto-deploy', { method: 'PUT', body: auBody() }); await auLoad(); } catch (e) { $('aumsg').textContent = 'Could not save: ' + e.message; }
};
$('au').onchange = async ev => {
  try { await api('/v1/auto-deploy', { method: 'PUT', body: auBody() }); await auLoad(); }
  catch (e) { ev.target.checked = !ev.target.checked; $('aumsg').textContent = 'Could not save: ' + e.message; }
};
// Update now: ask, then follow it (asked, picked up, the restart, the outcome) until the server reports
let UP = { watching: false, from: null, timer: null, kind: 'update' };
const hm = iso => new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
// the average of the last few updates, rounded to 5 minutes (a guess until one has been timed)
const takes = d => { const t = d && d.update_takes; return t ? 'about ' + t.minutes + ' minutes' : 'about 15 minutes'; };
const KIND_RUNNING = { update: 'Updating since ', check: 'Checking since ', restore: 'Restoring since ', apply: 'Applying settings since ' };
const KIND_TITLE = { update: 'Updating', check: 'Checking for updates', restore: 'Restoring a backup', apply: 'Applying settings' };
const STEP_MARK = { pending: '\u25CB', running: '\u25B6', done: '\u2713', failed: '\u2717', skipped: '\u2013' };
// The checklist of the job in progress (or finished in the last hour), ticked by the updater as it goes.
function stepsShow(d) {
  const p = d.progress, card = $('upcard');
  const recent = p && (!p.finished || Date.now() - new Date(p.finished) < 3600e3);
  // an hour after a job finished, the card shows the version now running instead of the job's steps
  $('upsteps').hidden = !recent;
  if (!recent) { $('uptitle').textContent = 'Running version ' + (d.running && d.running.version || 'unknown'); return; }
  $('uptitle').textContent = (KIND_TITLE[p.kind] || 'Working') + (p.finished ? ': ' + (AU_WORDS[p.result] || p.result || 'finished') : '...');
  $('upsteps').replaceChildren(...p.steps.map(x => {
    const li = el('li', 'step ' + x.state); li.append(el('span', 'mark', STEP_MARK[x.state] || ''), document.createTextNode(' ' + x.label));
    if (x.note) li.append(el('span', 'dim', ' \u2014 ' + x.note));
    return li;
  }));
}
// What a check found: whether a newer release exists, and what changed in it, to read before updating.
const vnum = v => String(v || '').split(/[.-]/).map(x => parseInt(x, 10) || 0);
function vnewer(a, b) { const x = vnum(a), y = vnum(b); for (let i = 0; i < Math.max(x.length, y.length); i++) { if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0); } return false; }
function availShow(d) {
  const a = d.available, box = $('upavail'); box.replaceChildren();
  if (!a) return;
  // the check is a snapshot: judge it against the version running now, not the one running when it was made
  const newer = a.newer && vnewer(a.version, d.running.version);
  box.append(el('p', newer ? 'good' : 'dim', (newer ? 'Version ' + a.version + ' is available; this server runs ' + d.running.version + '.'
    : 'This server is up to date (' + d.running.version + ').') + ' Checked ' + new Date(a.at).toLocaleString('en-GB') + '.'));
  if (!newer) return;
  if (!a.notes.length) box.append(el('p', 'dim', 'No change log to show: ' + (a.notes_missing || 'none was found') + '.'));
  const det = el('details'); det.open = true; det.append(el('summary', null, 'What changed'));
  for (const n of a.notes) { det.append(el('h3', null, 'Version ' + n.version)); const pre = el('pre', 'notes'); pre.textContent = n.text; det.append(pre); }
  if (a.notes.length) box.append(det);
}
function upShow(d) {
  const r = d.request, l = d.last_run, m = $('upmsg');
  if (r) UP.kind = r.kind;
  $('up').disabled = $('upcheck').disabled = !!r; $('upcancel').hidden = !(r && !r.claimed);
  document.querySelectorAll('#bklist button').forEach(b => { if (b.dataset.act !== 'download') b.disabled = !!r || b.dataset.off === '1'; });
  availShow(d); stepsShow(d);
  if (r && !r.claimed) {
    const mins = (Date.now() - new Date(r.asked)) / 60000;
    m.textContent = mins < 3 ? 'Asked at ' + hm(r.asked) + '. Waiting for the server to start it (it looks every minute)...'
      : 'Asked at ' + hm(r.asked) + ' and not picked up yet. The updater container may not be running on the server: see "The updater container" in the runbook.';
  } else if (r) m.textContent = (KIND_RUNNING[r.kind] || 'Working since ') + hm(r.claimed) + (r.kind === 'update' ? ' (it usually takes ' + takes(d) + ')...' : '...');
  else if (UP.watching) {
    if (UP.kind === 'check') m.textContent = 'Checked.';
    else if (l) {
      m.replaceChildren(document.createTextNode((AU_WORDS[l.result] || l.result) + (l.message ? ': ' + l.message : '') + '. '));
      if (d.running.version !== UP.from || UP.kind === 'restore') { const b = document.createElement('button'); b.type = 'button'; b.textContent = 'Reload the page';
        b.onclick = () => location.reload(); m.append(b); }
    }
    UP.watching = false; bkLoad();
  }
}
async function upPoll() {
  clearTimeout(UP.timer);
  let d;
  try { d = await api('/v1/auto-deploy'); }
  catch (e) { if (UP.watching) { $('upmsg').textContent = 'The server is not answering for a moment...'; UP.timer = setTimeout(upPoll, 5000); } return; }
  if (d.request && !UP.watching) { UP.watching = true; UP.from = d.running.version; }
  upShow(d); auLoad();
  if (d.request || UP.watching) UP.timer = setTimeout(upPoll, 5000);
}
async function upAsk(kind, backup) {
  try {
    const d = await api('/v1/auto-deploy/request', { method: 'POST', body: JSON.stringify({ kind, backup: backup || null }) });
    UP.watching = true; UP.from = d.running.version; UP.kind = kind; upShow(d); UP.timer = setTimeout(upPoll, 5000);
  } catch (e) { $('upmsg').textContent = 'Could not ask: ' + e.message; }
}
$('up').onclick = () => {
  if (!confirm('Update this server to the newest release now? It takes a backup first and puts the old version back if the checks fail.')) return;
  upAsk('update');
};
$('upcheck').onclick = () => upAsk('check');
$('upcancel').onclick = async () => {
  try { const d = await api('/v1/auto-deploy/request', { method: 'DELETE' }); UP.watching = false; upShow(d); $('upmsg').textContent = 'Cancelled.'; }
  catch (e) { $('upmsg').textContent = e.message; }
};
async function bkLoad() {
  try {
    const d = await api('/v1/backups');
    const PLACES = { nas: ['🖥️', 'On this server'], onedrive: ['☁️', 'On OneDrive'], pc: ['💻', 'On the PC'] };
    const head = document.createElement('tr'); ['Backup', 'Version, size', 'Held on', ''].forEach(h => { const th = el('th', null, h); head.append(th); });
    $('bklist').replaceChildren(head, ...d.backups.map(b => {
      const tr = document.createElement('tr');
      tr.insertCell().textContent = b.name;
      tr.insertCell().textContent = b.offsite_only ? '' : (b.app_version ? 'v' + b.app_version + ', ' : '') + Math.max(1, Math.round(b.size_bytes / 1024)) + ' KB';
      const where = tr.insertCell(); (b.held || ['nas']).forEach(k => { const [icon, label] = PLACES[k] || ['?', k]; const sp = el('span', 'held', icon); sp.title = label; sp.setAttribute('aria-label', label); where.append(sp, ' '); });
      if (b.offsite_only) { tr.insertCell().textContent = 'Only off-site: see docs/backup.md, "Restoring from off-site".'; tr.classList.add('dim'); return tr; }
      const cell = tr.insertCell(), act = (label, key, fn, cls) => { const x = el('button', cls, label); x.type = 'button'; x.dataset.act = key; x.onclick = fn; cell.append(x, ' '); return x; };
      act('Download', 'download', () => bkDownload(b.name));
      const rs = act('Restore', 'restore', () => bkRestore(b));
      if (!b.compatible) { rs.dataset.off = '1'; rs.disabled = true; rs.title = b.readable ? 'Its database layout differs from the current one (it came from ' + (b.app_version ? 'v' + b.app_version : 'another version') + '), so it cannot be put back here.' : 'This file cannot be read as a backup.'; }
      act('Delete', 'delete', () => bkDelete(b));
      return tr;
    }));
    $('bkmsg').textContent = d.backups.length ? 'Keeping the latest ' + d.keep + '.' : 'No backups yet.';
    const off = d.offsite || {};
    if (off.set_up) {
      const mb = n => { const m = (n || 0) / 1048576; return m >= 1024 ? (m / 1024).toFixed(1) + ' GB' : Math.round(m) + ' MB'; };
      const rows = Object.entries(off.targets || {}).map(([k, t]) => { const p = el('div', t.running ? '' : t.never ? 'dim' : t.ok && !t.stale ? 'good' : 'bad');
        const last = t.never ? 'no copy yet' : t.ok ? 'last copy ' + new Date(t.finished).toLocaleString() + ' (' + mb(t.added_bytes) + ' new' + (t.checked ? ', data checked' : '') + ')'
          + (t.stale ? (k === 'pc' ? '. Switch the PC on for a while to bring it up to date.' : '. It has stopped running.') : '') + (t.error ? ' · ' + t.error : '')
          : 'the last run failed: ' + (t.error || 'see offsite.log');
        const now = t.running ? 'copying now (started ' + new Date(t.running).toLocaleString() + '). ' : '';
        const next = k === 'onedrive' ? ' Next: tonight at ' + (off.at || '02:30') + '.' : ' Next: when the PC is next on.';
        p.textContent = t.label + ': ' + now + (t.running && t.never ? 'the first copy takes longest.' : last + '.') + (t.running ? '' : next);
        return p; });
      $('offsite').replaceChildren(...(rows.length ? rows : [el('div', 'dim', 'Set up: the first copy runs tonight (OneDrive at ' + (off.at || '02:30') + '), and to the PC when it is next on.')]));
    } else {
      $('offsite').textContent = 'Not set up: run scripts/setup.sh and answer yes to "Off-site backup". (If you have, it shows here once World Assistant has restarted with it: the next update does that, or docker compose up -d.)';
    }
  } catch (e) { $('bkmsg').textContent = e.message; }
}
async function bkDelete(b) {
  if (!confirm('Delete ' + b.name + '? It is removed from the server for good.')) return;
  try { await api('/v1/backups/' + encodeURIComponent(b.name), { method: 'DELETE' }); await bkLoad(); $('bkmsg').textContent = 'Deleted ' + b.name + '.'; }
  catch (e) { $('bkmsg').textContent = 'Could not delete: ' + e.message; }
}
function bkRestore(b) {
  const word = prompt('Restore ' + b.name + '?\\n\\nEverything backed up is replaced by what was in this backup' + (b.app_version ? ' (made on v' + b.app_version + ')' : '') + '. A copy of the data as it is now is saved first, the worker stops for a short while, and the page may not answer for a moment.\\n\\nType RESTORE to go ahead.');
  if (word === null) return;
  if (word.trim().toUpperCase() !== 'RESTORE') { $('bkmsg').textContent = 'Not restored: the word was not typed.'; return; }
  upAsk('restore', b.name);
}
async function bkDownload(name) {
  const r = await fetch('/v1/backups/' + encodeURIComponent(name), { headers: hdr() });
  if (!r.ok) { $('bkmsg').textContent = 'Not downloaded. ' + WA.words(r.status); return; }
  const url = URL.createObjectURL(await r.blob()), a = document.createElement('a');
  a.href = url; a.download = name; document.body.append(a); a.click(); a.remove(); URL.revokeObjectURL(url);
}
$('bk').onclick = async () => {
  $('bkmsg').textContent = 'Backing up...';
  try { const b = await api('/v1/backups', { method: 'POST' }); await bkLoad(); $('bkmsg').textContent = 'Saved ' + b.name + '.'; }
  catch (e) { $('bkmsg').textContent = e.message; }
};
async function sysLoad() {
  const d = await api('/v1/status');
  $('out').textContent = JSON.stringify(d, null, 2);
  $('sys').textContent = 'Version ' + d.version + ' (' + String(d.commit).slice(0, 7) + '). Worker last seen: '
    + (d.worker_heartbeat ? ago(d.worker_heartbeat) : 'not yet') + '.';
}
$('copy').onclick = () => {
  const t = $('out').textContent;
  if (navigator.clipboard && window.isSecureContext) { navigator.clipboard.writeText(t); return; }
  const ta = document.createElement('textarea'); ta.value = t; ta.style.position = 'fixed'; ta.style.opacity = '0';
  document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove();
};
$('refresh').onclick = () => load();

// --- health, clients and the audit log ------------------------------------------------------------------
async function healthLoad() {
  const h = await api('/v1/health/watch'), box = $('hlist'); box.replaceChildren();
  if (!h.problems.length) box.append(el('p', 'good', 'All well: the worker, every job, the disks and the backups.'));
  for (const p of h.problems) box.append(el('p', 'err', p.text));
  const r = h.restore_check;
  $('hmore').textContent = 'Database ' + h.database_gb + ' GB. ' + (r ? 'Last restore check ' + ago(r.at) + ': ' +
    (r.ok ? 'the newest backup (' + r.backup + ') restored, ' + r.tables + ' tables, ' + r.rows + ' rows, all as backed up.' : 'failed.')
    : 'The restore check runs early on Sundays.') + ' Checked ' + ago(h.checked_at) + '.';
}
function cell(tr, text) { const td = el('td', null, text == null ? '' : String(text)); tr.append(td); return td; }
async function clientsLoad() {
  const d = await api('/v1/clients'), t = $('clist'); t.replaceChildren();
  const hd = el('tr'); ['Name', 'Access', 'Token', 'Last used', ''].forEach(x => hd.append(el('th', null, x))); t.append(hd);
  const words = { read: 'read only', assistant: 'read, assistant', full: 'everything' };
  for (const c of d.clients) {
    const tr = el('tr'); cell(tr, c.name); cell(tr, words[c.access] + (c.paths.length ? ' (' + c.paths.join(', ') + ')' : ''));
    cell(tr, '…' + c.hint); cell(tr, c.revoked_at ? 'revoked ' + ago(c.revoked_at) : c.last_used_at ? ago(c.last_used_at) : 'not yet');
    const td = cell(tr, '');
    if (!c.revoked_at) { const b = el('button', null, 'Revoke'); b.type = 'button';
      b.onclick = async () => { if (!confirm('Revoke ' + c.name + '? Its token stops working at once.')) return;
        try { await api('/v1/clients/' + c.id + '/revoke', { method: 'POST' }); clientsLoad(); } catch (e) { $('cmsg').textContent = e.message; } };
      td.append(b); }
    t.append(tr);
  }
  if (!d.clients.length) { const tr = el('tr'); cell(tr, 'None yet.'); t.append(tr); }
}
$('cadd').onclick = async () => {
  $('ctok').hidden = true;
  try {
    const r = await api('/v1/clients', { method: 'POST', body: JSON.stringify({ name: $('cname').value.trim(), access: $('caccess').value,
      paths: $('cpaths').value.split(',').map(x => x.trim()).filter(Boolean) }) });
    $('cmsg').textContent = 'The token for ' + r.name + ', shown this once: copy it into the client now.';
    $('ctok').textContent = r.token; $('ctok').hidden = false; $('cname').value = ''; clientsLoad();
  } catch (e) { $('cmsg').textContent = e.message; }
};


async function load() {
  $('msg').textContent = '';
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  try { await refreshKeys(); } catch (e) { $('msg').textContent = 'Could not load: ' + e.message; return; }
  xload(); bkLoad(); auLoad(); upPoll(); sysLoad().catch(e => $('sys').textContent = e.message);
  healthLoad().catch(e => $('hlist').textContent = e.message); clientsLoad().catch(e => $('cmsg').textContent = e.message);
  let done = false; try { done = localStorage.getItem('wa_wizard') === 'done'; } catch (e) {}
  if (!done && setup.you.find(x => x.id === 'home').state !== 'ready') wizard(0);
}
$('go').onclick = load;
const TABS = ['modules', 'system', 'setup', ...PARTS];
// links and bookmarks from before the tabs were reorganised
const OLD_TABS = { keys: 'modules', outside: 'modules', backup: 'updates', mqtt: 'modules' };
// Notifications and People are pages of their own now (MQTT is in the Modules list, under Core)
const MOVED = { notify: '/notifications', people: '/people' };
if (MOVED[location.hash.slice(1)]) location.replace(MOVED[location.hash.slice(1)]);
// --- look: the theme and light or dark, kept on this device ------------------------------------------
const THEMES = /*THEMES*/, MODES = /*MODES*/;
function look() {
  const r = document.documentElement, ms = $('modes'), ts = $('themes'), dark = r.hasAttribute('data-dark');
  ms.replaceChildren(...Object.entries(MODES).map(([id, name]) => { const b = el('button', r.dataset.mode === id ? 'on' : '', name); b.type = 'button';
    b.setAttribute('role', 'radio'); b.setAttribute('aria-checked', r.dataset.mode === id); b.onclick = () => { window.waTheme(null, id); look(); }; return b; }));
  ts.replaceChildren(...THEMES.map(t => {
    const b = el('button', 'theme' + (r.dataset.theme === t.id ? ' on' : '')); b.type = 'button'; b.setAttribute('aria-pressed', r.dataset.theme === t.id);
    const sw = el('span', 'sw'); for (const c of Object.values(dark ? t.dark : t.light)) { const i = el('i'); i.style.background = c; sw.append(i); }
    b.append(el('b', null, t.name), el('span', 'about', t.about), sw); b.onclick = () => { window.waTheme(t.id, null); look(); }; return b; }));
}
function lookWho() {
  const sv = window.waServer || {}, name = id => (THEMES.find(t => t.id === id) || {}).name || id;
  $('lookwho').textContent = "The server’s default: " + name(sv.theme) + ', ' + (MODES[sv.mode] || sv.mode).toLowerCase() + '. This device ' +
    (window.waOwn && window.waOwn() ? 'has its own choice.' : 'follows it.');
  $('lookfollow').hidden = !(window.waOwn && window.waOwn());
}
$('lookdefault').onclick = async () => { $('lookmsg').textContent = ''; try {
  const r = document.documentElement, got = await api('/v1/settings/look', { method: 'PUT', body: JSON.stringify({ theme: r.dataset.theme, mode: r.dataset.mode }) });
  window.waServer = got; window.waTheme(); $('lookmsg').textContent = 'Saved: devices that have not chosen their own now show this.'; } catch (e) { $('lookmsg').textContent = e.message; } };
$('lookfollow').onclick = () => { window.waTheme(); look(); };
addEventListener('wa-theme', () => { look(); lookWho(); }); look(); lookWho();
// --- 3rd party modules ---------------------------------------------------------------------------------------------
const XSTATE = { checking: 'Checking its image…', previewed: 'Ready for you to decide', refused: 'Cannot be installed', installing: 'Installing…',
  running: 'Running', updating: 'Updating…', starting: 'Starting…', failed: 'Did not start', stopped_limit: 'Stopped: over a limit', removing: 'Removing…' };
let xpoll = null;
function xline(label, list, cls) { if (!list || !list.length) return null; const p = el('p', cls || 'small'); p.append(el('b', null, label + ': '), document.createTextNode(list.join('; '))); return p; }
function xasks(a, d, editable) {
  const box = el('div');
  box.append(...[xline('It reads', a.reads), xline('It gives', a.gives), xline('It controls', a.controls, 'small warn'),
    xline('It reaches', a.hosts.map(h => h.host + (h.why ? ' (' + h.why + ')' : ''))), xline("Home Assistant it reads", a.home_assistant_read),
    xline("Home Assistant entities it writes", a.home_assistant_write), a.notifications ? xline('Notifications', ['it may send you notifications']) : null,
    xline('Keys', a.keys.map(k => k.label + (k.required ? ' (needed)' : ''))),
    xline('Limits', ['storage ' + a.limits.storage_mb + ' MB', 'memory ' + a.limits.memory_mb + ' MB',
      a.limits.settings_fields + ' settings', a.limits.pages + ' page(s)', a.limits.requests_per_minute + ' requests a minute']),
    xline('Licence', [a.licence])].filter(Boolean));
  const consent = { data: {}, home_devices: {} };
  if (a.data.length || a.home_devices.length) {
    const c = el('div', 'keycard'); c.append(el('div', 'name', 'What you share with it'));
    for (const x of a.data) {
      const r = el('label', 'row');
      if (x.key === 'home_location') {
        const s = el('select'); const opts = ['none', 'postcode district', 'exact'];
        opts.slice(0, opts.indexOf(x.precision) + 1).forEach(o => { const op = el('option', null, o === 'none' ? 'Do not share' : 'Share: ' + o); op.value = o; s.append(op); });
        s.value = 'none'; s.disabled = !editable; s.onchange = () => consent.data.home_location = s.value; r.append(document.createTextNode(x.what.charAt(0).toUpperCase() + x.what.slice(1) + ' '), s);
      } else {
        const i = el('input'); i.type = 'checkbox'; i.style.width = 'auto'; i.disabled = !editable; i.onchange = () => consent.data[x.key] = i.checked;
        r.append(i, document.createTextNode(' Share ' + x.what));
      }
      c.append(r);
    }
    for (const dev of a.home_devices) {
      const r = el('label'), i = el('input'); i.placeholder = 'its address, e.g. 10.0.2.50'; i.disabled = !editable;
      i.oninput = () => consent.home_devices[dev] = i.value.trim(); r.append(document.createTextNode(dev + ' on your network '), i); c.append(r);
    }
    c.append(el('p', 'dim small', 'Nothing is shared unless you tick it here; it must cope without. Each piece it is given is written to its history.'));
    box.append(c);
  }
  return [box, consent];
}
function xcard(x) {
  const c = el('div', 'xin'), top = el('div', 'item');
  top.append(el('div', 'name', (x.name || x.id) + (x.version ? ' ' + x.version : '')), el('span', 'badge ' + (x.needs_attention ? 'warn' : x.state === 'running' ? 'good' : ''),
    x.needs_attention ? 'Needs your attention' : (XSTATE[x.state] || x.state)));
  top.append(el('div', 'what', x.repository + (x.message ? ' · ' + x.message : '')));
  c.append(top);
  (x.warnings || []).forEach(w => c.append(el('p', 'warn small', w)));
  if (x.problems && x.problems.length && ['previewed', 'refused'].includes(x.state)) x.problems.forEach(p => c.append(el('p', 'err small', p)));
  if (x.asks) {
    const editable = x.state === 'previewed';
    const [box, consent] = xasks(x.asks, x, editable); c.append(box);
    if (editable) {
      const vul = x.checks && (x.checks.high || x.checks.critical);
      let allow = null;
      if (vul) { const l = el('label', 'row'); allow = el('input'); allow.type = 'checkbox'; allow.style.width = 'auto'; l.append(allow, document.createTextNode(' Install this version despite its ' + x.checks.critical + ' critical and ' + x.checks.high + ' high findings')); c.append(l); }
      const b = el('button', 'primary', 'Install with what I ticked'); b.type = 'button';
      b.onclick = async () => { try { await api('/v1/outside/' + x.id + '/install', { method: 'POST', body: JSON.stringify({ ...consent, allow_vulnerable: !!(allow && allow.checked) }) }); xload(); } catch (e) { c.append(el('p', 'err', e.message)); } };
      c.append(b);
    }
  }
  if (x.held) {
    const h = el('div', 'keycard'); h.append(el('div', 'name', 'Update ' + x.held.tag + ' is waiting for you'));
    (x.held.reasons || []).forEach(r => h.append(el('p', 'small', r)));
    const b = el('button', 'primary', 'Approve and install'); b.type = 'button';
    b.onclick = async () => { try { await api('/v1/outside/' + x.id + '/approve', { method: 'POST', body: JSON.stringify({ data: (x.consent || {}).data || {}, home_devices: (x.consent || {}).home_devices || {} }) }); xload(); } catch (e) { h.append(el('p', 'err', e.message)); } };
    h.append(b); c.append(h);
  }
  if (['running', 'stopped_limit', 'failed', 'updating', 'starting'].includes(x.state)) {
    const row = el('div', 'row');
    const au = el('input'); au.type = 'checkbox'; au.style.width = 'auto'; au.checked = x.auto_update;
    au.onchange = async () => { try { await api('/v1/outside/' + x.id + '/auto-update', { method: 'PUT', body: JSON.stringify({ on: au.checked }) }); } catch (e) { au.checked = !au.checked; } };
    const l = el('label', 'row'); l.append(au, document.createTextNode(' Install updates by themselves (held when one asks for more or fails a check)')); row.append(l);
    c.append(row);
    if (x.asks && x.asks.limits.pages > 0 && x.state === 'running') { const a = el('a', null, 'Open its page'); a.href = '/x/' + x.id; c.append(a); }
    if (x.usage) c.append(el('p', 'dim small', 'Using ' + (x.usage.storage_mb ?? '?') + ' of ' + x.asks.limits.storage_mb + ' MB storage, '
      + (x.usage.memory_mb ?? '?') + ' of ' + x.asks.limits.memory_mb + ' MB memory.'));
    if (x.asks && x.asks.settings.length) {
      const f = el('div', 'keycard'); f.append(el('div', 'name', 'Its settings'));
      const vals = { ...(x.settings || {}) };
      for (const s of x.asks.settings) {
        const lab = el('label', null, s.label + ' '); let inp;
        if (s.type === 'choice') { inp = el('select'); s.choices.forEach(o => { const op = el('option', null, o); op.value = o; inp.append(op); }); }
        else { inp = el('input'); inp.type = s.type === 'number' ? 'number' : s.type === 'boolean' ? 'checkbox' : 'text'; if (s.type === 'boolean') inp.style.width = 'auto'; }
        const v = vals[s.key] ?? s.default; if (s.type === 'boolean') inp.checked = !!v; else if (v != null) inp.value = v;
        inp.onchange = () => vals[s.key] = s.type === 'boolean' ? inp.checked : s.type === 'number' ? Number(inp.value) : inp.value;
        lab.append(inp); f.append(lab);
      }
      const sv = el('button', null, 'Save its settings'); sv.type = 'button';
      sv.onclick = async () => { try { await api('/v1/outside/' + x.id + '/settings', { method: 'PUT', body: JSON.stringify(vals) }); sv.textContent = 'Saved'; } catch (e) { f.append(el('p', 'err', e.message)); } };
      f.append(sv); c.append(f);
    }
  }
  if (x.state !== 'removing') {
    const rm = el('button', null, x.installed_at ? 'Remove' : 'Forget it'); rm.type = 'button'; let armed = false;
    rm.onclick = async () => {
      if (!armed) { armed = true; rm.textContent = 'Remove every trace of ' + (x.name || x.id) + ': press again'; rm.className = 'danger'; return; }
      try { await api('/v1/outside/' + x.id + '/remove', { method: 'POST' }); xwatchRemoval(x.id); xload(); } catch (e) { c.append(el('p', 'err', e.message)); }
    };
    c.append(el('div', 'row'), rm);
  }
  return c;
}
// A 3rd party module in the same folded row as the built-in ones: the slider shows whether it is running (it is installed, updated
// and removed below, not switched).
function xrow(x) {
  const key = 'x:' + x.id, running = x.state === 'running';
  const d = el('details', 'mod' + (running ? '' : ' dis')); d.open = mOpened.has(key);
  d.ontoggle = () => { if (d.open) mOpened.add(key); else mOpened.delete(key); };
  const sm = el('summary'), tg = mToggle(running, null, true); tg.title = 'Shows whether it is running';
  sm.append(tg, el('span', 'nm', x.name || x.id)); d.append(sm);
  const body = el('div', 'mbody'); body.append(xcard(x));
  d.append(body); return d;
}
async function xwatchRemoval(id) {
  for (let i = 0; i < 60; i++) {
    await new Promise(r => setTimeout(r, 3000));
    const r = await api('/v1/outside/removed/' + id).catch(() => null);
    if (r && r.state === 'removed') {
      const c = el('div', 'card'); c.append(el('h2', null, id + ' removed: ' + (r.report.clean ? 'nothing left' : 'something was left')));
      r.report.places.forEach(p => c.append(el('p', 'small', p.place + ': ' + (p.found.length ? p.found.join(', ') : 'none found'))));
      c.append(el('p', 'dim small', 'Kept: ' + r.report.kept.join('; ') + '.'));
      $('xlist').prepend(c); xload(); return;
    }
  }
}
async function xload() {
  try {
    const d = await api('/v1/outside'); $('xlist').replaceChildren(...d.modules.map(xrow));
    if (!d.modules.length) $('xlist').append(el('p', 'dim small', 'No 3rd party modules yet.'));
    clearTimeout(xpoll); if (d.modules.some(m => ['checking', 'installing', 'updating', 'starting', 'removing'].includes(m.state))) xpoll = setTimeout(xload, 4000);
    const k = await api('/v1/outside/keys/all'), kb = $('xkeys'); kb.replaceChildren();
    if (k.keys.length) {
      kb.append(el('h3', null, "3rd party modules' keys"));
      for (const x of k.keys) {
        const card = el('div', 'keycard'), f = el('div', 'field'), i = el('input'); i.type = 'password'; i.autocomplete = 'off';
        i.placeholder = x.set ? 'Paste a new key to replace it' : 'Paste the key';
        const b = el('button', 'primary', 'Save'); b.type = 'button';
        b.onclick = async () => { try { await api('/v1/outside/' + x.module + '/keys/' + x.name, { method: 'PUT', body: JSON.stringify({ value: i.value }) }); i.value = ''; xload(); } catch (e) { card.append(el('p', 'err', e.message)); } };
        card.append(el('div', 'name', x.module + ': ' + (x.label || x.name) + (x.set ? ' (set)' : x.required ? ' (needed)' : ''))); f.append(i, b); card.append(f); kb.append(card);
      }
    }
  } catch (e) { $('xmsg').textContent = e.message; }
}
$('xread').onclick = async () => {
  $('xmsg').textContent = 'Reading its newest release…';
  try { await api('/v1/outside/preview', { method: 'POST', body: JSON.stringify({ repository: $('xrepo').value.trim() }) }); $('xmsg').textContent = 'Read. Its image is being checked; that takes a few minutes.'; xload(); }
  catch (e) { $('xmsg').textContent = e.message; }
};
xload();
const wantTab = h => OLD_TABS[h] || h;
const want = wantTab(location.hash.slice(1)); if (TABS.includes(want)) tab(want);
window.addEventListener('hashchange', () => { const h = wantTab(location.hash.slice(1)); if (TABS.includes(h)) tab(h); });
if (tok.value) load();
</script></main></body></html>"""


@page_router.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request) -> str:
    """The page holds no data; it calls /v1/setup, /v1/settings/keys and friends."""
    page = (
        PAGE.replace("<!--MODULES_PANE-->", MODULES_HTML)
        .replace("/*MODULES_CSS*/", MODULES_CSS)
        .replace("/*MODULES_JS*/", MODULES_JS)
        .replace("/*THEMES*/", json.dumps(themes.catalogue()))
        .replace("/*MODES*/", json.dumps(themes.MODES))
    )
    return themed(page, "settings", request)


@page_router.get("/status")
async def old_status_page() -> RedirectResponse:
    """The Status page is now Settings (System has the raw status)."""
    return RedirectResponse("/settings#system", status_code=308)
