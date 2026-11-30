"""The Settings page: a setup wizard, what is working, keys, backups, updates and the system's own status.

It replaces the old Status page (/status now redirects here). The page holds no data; everything comes from
/v1/setup, /v1/settings/keys, /v1/places, /v1/backups, /v1/auto-deploy and /v1/status.
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app import themes
from app.pagestyle import themed

page_router = APIRouter(include_in_schema=False)

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Settings</title>
<style>
/*BASE_CSS*/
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
</style></head><body><main>
<!--NAV-->
<h1>Settings</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary">Load</button></div>
<p id="msg" class="err"></p>

<section id="wizard" class="card wiz" hidden></section>

<div class="seg" role="tablist">
  <button data-tab="setup" class="on" role="tab">Setup</button><button data-tab="keys" role="tab">Keys</button>
  <button data-tab="mqtt" role="tab">MQTT</button><button data-tab="backup" role="tab">Backups and updates</button><button data-tab="system" role="tab">System</button><button data-tab="look" role="tab">Look</button><button data-tab="notify" role="tab">Notifications</button><button data-tab="outside" role="tab">Outside modules</button><button data-tab="people" role="tab">People and access</button>
</div>

<section data-pane="setup">
  <div class="card"><div class="sum"><span class="big" id="sumn">-</span>
    <div><b>working</b><div class="dim" id="sumtext">Loading...</div></div>
    <div class="meter"><span id="sumbar" style="width:0"></span></div>
    <button id="wizgo" class="primary" type="button">Run the setup wizard</button></div></div>
  <div class="card" id="checklist"></div>
</section>

<section data-pane="keys" hidden>
  <div class="card"><h2>Modules</h2>
  <p class="dim">Choose what World Assistant does and see what each part needs. <a href="/modules">Open Modules</a>.</p></div>
  <div class="card"><h2>Keys</h2>
  <p class="dim">Every key is free and optional; a feature without its key says so. Keys saved here are kept on the
  server in its own keys folder and work straight away. They are never shown again, only whether one is set.</p>
  <p id="kwarn" class="note" hidden></p>
  <div id="tovault" class="keycard" hidden><div class="name">Move the keys into the vault</div>
    <p class="dim" id="tvtext"></p>
    <label>Vault token that can write (root or admin; used once, not kept)
      <div class="field"><input id="tvtoken" type="password" autocomplete="off" placeholder="Paste the token">
      <button id="tvgo" class="primary" type="button">Copy to the vault</button></div></label>
    <span class="dim" id="tvmsg"></span></div>
  <div id="keylist"></div>
  <div id="xkeys"></div></div>
</section>

<section data-pane="mqtt" hidden>
  <div class="card"><h2>MQTT broker</h2>
  <p class="dim">Where World Assistant sends its sensors for Home Assistant. Leave the server empty to send nothing.</p>
  <p id="mqnow"></p>
  <div class="form">
    <label>Server<span class="hint">A host name or IP address. With encryption on, use the name the certificate is for.</span>
      <input id="mqhost" autocomplete="off" placeholder="192.168.1.10 or mqtt.example.com"></label>
    <div class="row">
      <label>Port<input id="mqport" type="number" min="1" max="65535" style="width:110px"></label>
      <label>User<input id="mquser" autocomplete="off" style="width:180px"></label>
      <label>Password<input id="mqpw" type="password" autocomplete="new-password" placeholder="Leave empty to keep"></label>
    </div>
    <label class="switch"><input id="mqtls" type="checkbox"> <span><b>Encrypted (TLS)</b><br>
      <span class="hint" id="mqtlshint">The broker's certificate is checked against the server name. Your own certificate
      authority (scripts/mqtt-ca.sh) is trusted automatically.</span></span></label>
  </div>
  <p id="mqbundled" class="note" hidden>This is the broker bundled with World Assistant. Its password is managed by the stack
  (mqtt_password.txt), and inside the stack the connection never leaves this server, so encryption is not needed here.
  To encrypt connections from outside (a car's OVMS module), add certificates to the broker (docs/mqtt-tls.md).</p>
  <div class="row" style="margin-top:12px"><button id="mqtest" type="button">Test connection</button>
    <button id="mqsave" class="primary" type="button">Save</button><button id="mqreset" type="button">Use .env</button>
    <button id="mqca" type="button" hidden>Download ca.pem</button>
    <span id="mqmsg" class="dim"></span></div></div>
</section>

<section data-pane="backup" hidden>
  <div class="card"><h2>Update now</h2>
    <p class="dim">Installs the newest signed release straight away, the same way as the nightly update: a backup first,
    then the new version starts beside the running one, is checked, tried on a share of requests, and takes over,
    with the old one ready to take them back. Everything keeps answering throughout. It starts within a minute and
    takes about a quarter of an hour.</p>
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
  <div class="card"><h2>Backups</h2>
    <p class="dim">Your places, trips, vehicles, boards and bus history. Fuel prices and road events refill by themselves
    and are not included. Download a copy and keep it somewhere other than this server.</p>
    <div class="row"><button id="bk" class="primary" type="button">Back up now</button>
    <span id="bkmsg" class="dim"></span></div>
    <p class="dim">Restore puts a backup's data back: it first saves a copy of the data as it is now, stops the worker,
    replaces the backed-up tables, and starts everything again. Only backups made by this version's database layout can be
    restored here. Delete removes a backup from the server for good.</p>
    <div class="scroll"><table id="bklist"></table></div></div>
</section>

<section data-pane="look" hidden>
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

<section data-pane="notify" hidden>
  <div class="card"><h2>Notifications</h2>
    <p class="dim">Alerts on your phone through World Assistant's own ntfy server, reached over your tailnet. Nothing is sent
    through a third party except, for an iPhone, a wake-up via ntfy.sh that carries no message.</p>
    <div id="nfstate" class="dim"></div>
    <ol id="nfhow" class="small"></ol>
    <label class="row" style="font-weight:600"><input id="nfon" type="checkbox" style="width:auto"> Send notifications</label>
    <div id="nfkinds"></div>
    <div class="row"><label>Quiet from <input id="nfqf" type="time"></label><label>until <input id="nfqt" type="time"></label></div>
    <p class="dim small">In quiet hours notifications wait until they end (a severe flood warning does not). Each is sent once.</p>
    <div class="row"><button id="nfsave" class="primary" type="button">Save</button><button id="nftest" type="button">Send a test</button><button id="nfcheck" type="button">Check each step</button>
    <button id="nfnew" type="button">New topic</button></div>
    <p id="nfmsg" class="dim"></p><ol id="nfsteps" class="small"></ol></div>
  <div class="card"><h2>Sent lately</h2><div id="nflog" class="small dim">Nothing yet.</div></div>
</section>

<section data-pane="people" hidden>
  <div class="card"><h2>People</h2>
    <p class="dim">The people who use this server. A person is recognised by the sign-in login their phone or laptop sends through Tailscale.
    For now people are identified and recorded in the audit log: nothing is refused because of who it is, and admin step-up is not on yet.</p>
    <p id="pplme" class="dim"></p>
    <div class="scroll"><table id="ppllist"></table></div>
    <div class="row"><input id="pplname" placeholder="Name" maxlength="60"><input id="ppllogin" placeholder="Tailscale login (optional)" maxlength="120">
    <select id="pplrole"><option value="user">User</option><option value="admin">Admin</option></select>
    <button id="ppladd" class="primary" type="button">Add person</button></div>
    <p id="pplmsg" class="dim" aria-live="polite"></p></div>
</section>

<section data-pane="outside" hidden>
  <div class="card"><h2>Outside modules</h2>
    <p class="dim">Modules other people publish on GitHub. Each runs in its own sealed container and can reach only what it
    declares and you agree to. Its image must be signed by its own repository, carry proof of where it was built and a
    software bill of materials, and pass a vulnerability scan. Updates install by themselves unless one asks for more,
    or fails a check: then it waits for you.</p>
    <div class="field"><input id="xrepo" placeholder="github.com/owner/name" autocomplete="off">
      <button id="xread" class="primary" type="button">Read it</button></div>
    <p id="xmsg" class="dim"></p></div>
  <div id="xlist"></div>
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
  <details class="card"><summary>Audit log: changes made and tokens refused</summary><table id="alog" class="small"></table></details>
  <details class="card"><summary>Raw status</summary><pre id="out">Loading...</pre></details>
</section>

<script>
const $ = id => document.getElementById(id), tok = $('t');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
const hdr = (json) => Object.assign({ Authorization: 'Bearer ' + tok.value }, json ? { 'Content-Type': 'application/json' } : {});
async function api(path, opts) {
  const r = await fetch(path, Object.assign({ headers: hdr(opts && opts.body) }, opts || {}));
  if (!r.ok) { let d = r.status; try { d = (await r.json()).detail || d; } catch (e) {} throw new Error(d); }
  return r.status === 204 ? null : r.json();
}
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const STATE = { ready: ['good', 'Working'], limited: ['warn', 'Works, better with a key'], waiting: ['warn', 'Starting'],
  off: ['', 'Off'], missing: ['warn', 'Not set up'], failing: ['bad', 'Failing'] };
const LABELS = { nh_subscription_key: 'Primary key', nh_subscription_key_secondary: 'Secondary key (optional)',
  fuel_finder_client_id: 'Client ID', fuel_finder_client_secret: 'Client secret', skiddle_api_key: 'Skiddle API key',
  ticketmaster_api_key: 'Ticketmaster consumer key', datathistle_token: 'Data Thistle access token', datathistle_refresh_token: 'Data Thistle refresh token', what3words_api_key: 'what3words API key', tfl_app_key: 'App key', nr_access_token: 'Consumer key',
  bods_api_key: 'API key', pollen_api_key: 'API key', octopus_api_key: 'API key', pihole_app_password: 'Pi-hole app password',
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
    const b = el('button', 'link', 'Add the key here'); b.type = 'button'; b.onclick = () => tab('keys'); more.append(' ', b);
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
    else if (x.enabled && x.keys && x.keys.length) { const k = el('button', null, 'Set up'); k.type = 'button'; k.onclick = () => tab('keys'); acts.append(k); }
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
function renderSetup() {
  const all = [...setup.you, ...setup.keys, ...setup.free], n = all.filter(x => x.state === 'ready' || x.state === 'limited').length;
  $('sumn').textContent = n + ' / ' + all.length;
  $('sumbar').style.width = Math.round(100 * n / all.length) + '%';
  $('sumtext').textContent = setup.local ? 'You are on the home network, so no token is needed here.' : 'Signed in with the token.';
  const c = $('checklist'); c.replaceChildren();
  // You first, then each category in its curated order: what a module is for, not whether it needs a key
  c.append(el('div', 'group', 'You'), ...setup.you.map(item));
  const mods = [...setup.keys, ...setup.free];
  for (const [cat, title] of Object.entries(setup.categories || AREAS)) {
    const list = mods.filter(x => (x.category || 'data') === cat).sort((a, b) => a.name.localeCompare(b.name));
    if (list.length) c.append(el('div', 'group', title), ...list.map(item));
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
  $('kwarn').hidden = keys.writable; $('kwarn').textContent = keys.writable ? '' :
    'Keys cannot be saved from here yet: ' + keys.reason + '. You can still put them in the secrets folder on the server (scripts/setup.sh).';
  $('keylist').replaceChildren(...setup.keys.map(s => keyCard(s, renderAll)));
  const outside = keys.keys.filter(k => ['settings', 'file', 'env'].includes(k.source));
  $('tovault').hidden = keys.backend !== 'vault' || !outside.length;
  $('tvtext').textContent = outside.length + ' key(s) are kept outside the vault (' + outside.map(k => k.name).join(', ')
    + '). This copies them into it and forgets the copies saved on this page; secret files on the server are left for you to delete.';
  renderSetup();
}
$('tvgo').onclick = async () => {
  const t = $('tvtoken').value.trim(); if (!t) return;
  $('tvmsg').textContent = 'Copying...';
  try { const r = await api('/v1/settings/keys/to-vault', { method: 'POST', body: JSON.stringify({ token: t }) });
    $('tvtoken').value = ''; $('tvmsg').textContent = r.message + '.'; await refreshKeys(); }
  catch (e) { $('tvmsg').textContent = e.message; }
};
function renderAll() { renderSetup(); if (!$('wizard').hidden) wizard(wizStep); }

// --- the wizard -------------------------------------------------------------------------------------
let wizStep = 0;
const STEPS = 6;
const AREAS = { transport: 'Getting around', place: 'Places and what is near them', energy: 'Energy and vehicles', home: 'In the home', network: 'Your network', service: 'Services', data: 'Other data' };
function wizard(step) {
  wizStep = step;
  const w = $('wizard'); w.hidden = false; w.replaceChildren();
  const dots = el('div', 'steps'); for (let i = 0; i < STEPS; i++) dots.append(el('span', i <= step ? 'done' : ''));
  w.append(dots);
  const nav = el('div', 'nav'), back = el('button', null, 'Back'), next = el('button', 'primary', step === STEPS - 1 ? 'Finish' : 'Next');
  back.type = next.type = 'button'; back.disabled = step === 0;
  back.onclick = () => wizard(step - 1);
  next.onclick = () => step === STEPS - 1 ? wizDone() : wizard(step + 1);
  const skip = el('button', 'link', 'Close'); skip.type = 'button'; skip.onclick = wizDone;
  if (step === 0) {
    w.append(el('h2', null, 'Set up World Assistant'),
      el('p', null, 'A few minutes: where home is, the free keys for the things you want, and Home Assistant if you use it. Everything is optional and you can come back any time.'));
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
      el('p', 'dim', 'Tick the areas you want. Everything else stays switched off, costs nothing and can be added any time under Modules.'));
    const box = el('div'), st = el('span', 'dim');
    w.append(box);
    api('/v1/modules').then(d => {
      for (const [cat, title] of Object.entries(d.categories || AREAS)) {
        const mods = d.modules.filter(m => m.category === cat && !m.core && m.listed !== false); if (!mods.length) continue;
        box.append(el('h3', null, title));
        for (const m of mods) {
          const lab = el('label', 'row'), cb = el('input'); cb.type = 'checkbox'; cb.value = m.id; cb.checked = m.enabled;
          lab.append(cb, el('span', null, ' ' + m.name + ': ' + m.unlocks + (m.suggested ? ' (suggested: ' + m.suggested + ')' : '')));
          box.append(lab);
        }
      }
      const save = el('button', 'primary', 'Save these'); save.type = 'button';
      save.onclick = async () => {
        const on = [...box.querySelectorAll('input[type=checkbox]:checked')].map(x => x.value);
        try { await api('/v1/modules', { method: 'PUT', body: JSON.stringify({ mode: 'only', on }) });
          st.textContent = 'Saved: ' + on.length + ' switched on.'; setup = await api('/v1/setup'); }
        catch (e) { st.textContent = e.message; }
      };
      box.append(el('p'), save, st);
    }).catch(e => box.append(el('p', 'note', e.message)));
  } else if (step === 3) {
    w.append(el('h2', null, 'Free keys'), el('p', 'dim', 'Each one unlocks something. Open "Get a key", sign up, paste it here and Save. Skip any you do not want.'));
    if (!keys.writable) w.append(el('p', 'note', 'Keys cannot be saved from the browser on this server yet (' + keys.reason + '). Use scripts/setup.sh on the server instead.'));
    w.append(...setup.keys.map(s => keyCard(s, renderAll)));
  } else if (step === 4) {
    const ha = setup.you.find(x => x.id === 'ha');
    w.append(el('h2', null, 'Home Assistant'), badge(ha.state), el('p', null, details(ha) || 'Publishing sensors to Home Assistant.'));
    const a = el('a', null, 'Open the Home Assistant setup page'); a.href = '/ha';
    w.append(el('p', 'dim', 'The page gives you the packages, the secrets.yaml lines and the dashboards for this version.'), a);
    if (ha.state === 'off') w.append(el('p', 'dim', 'No broker is set yet. Skip this if you do not use Home Assistant.'));
    const set = el('button', null, 'Set the MQTT broker'); set.type = 'button'; set.onclick = () => { wizDone(); tab('mqtt'); };
    w.append(el('p'), set);
  } else {
    const all = [...setup.you, ...setup.keys, ...setup.free], n = all.filter(x => x.state === 'ready' || x.state === 'limited').length;
    w.append(el('h2', null, 'All set'), el('p', null, n + ' of ' + all.length + ' things are working. Some sources take a few minutes to load the first time; the Setup list shows them arrive.'));
    const go = el('div', 'row');
    for (const [t, h] of [['Open the map', '/map'], ['Buses', '/bus'], ['Fuel', '/fuel']]) { const a = el('a', null, t); a.href = h; go.append(a); }
    w.append(go);
  }
  nav.append(back, el('span'), skip, next); w.append(nav);
}
function wizDone() { $('wizard').hidden = true; try { localStorage.setItem('wa_wizard', 'done'); } catch (e) {} }
$('wizgo').onclick = () => wizard(0);

// --- tabs, backups, updates, system ------------------------------------------------------------------
function tab(name) {
  document.querySelectorAll('.seg button[data-tab]').forEach(b => b.classList.toggle('on', b.dataset.tab === name));
  document.querySelectorAll('[data-pane]').forEach(p => p.hidden = p.dataset.pane !== name);
  try { history.replaceState(null, '', '#' + name); } catch (e) {}
}
document.querySelectorAll('.seg button[data-tab]').forEach(b => b.onclick = () => tab(b.dataset.tab));
const AU_WORDS = { updated: 'Updated', unchanged: 'Already up to date', refused: 'Not applied',
  rolled_back: 'Update failed its checks; the previous version is running again', failed: 'Needs attention',
  held: 'Waiting', restored: 'Restored' };
async function auLoad() {
  try {
    const d = await api('/v1/auto-deploy'), l = d.last_run; $('au').checked = d.enabled;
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
const KIND_RUNNING = { update: 'Updating since ', check: 'Checking since ', restore: 'Restoring since ' };
const KIND_TITLE = { update: 'Updating', check: 'Checking for updates', restore: 'Restoring a backup' };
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
function availShow(d) {
  const a = d.available, box = $('upavail'); box.replaceChildren();
  if (!a) return;
  const newer = a.newer && a.version !== d.running.version;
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
  } else if (r) m.textContent = (KIND_RUNNING[r.kind] || 'Working since ') + hm(r.claimed) + (r.kind === 'update' ? ' (about 15 minutes)...' : '...');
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
    $('bklist').replaceChildren(...d.backups.map(b => {
      const tr = document.createElement('tr');
      tr.insertCell().textContent = b.name; tr.insertCell().textContent = (b.app_version ? 'v' + b.app_version + ', ' : '') + Math.max(1, Math.round(b.size_bytes / 1024)) + ' KB';
      const cell = tr.insertCell(), act = (label, key, fn, cls) => { const x = el('button', cls, label); x.type = 'button'; x.dataset.act = key; x.onclick = fn; cell.append(x, ' '); return x; };
      act('Download', 'download', () => bkDownload(b.name));
      const rs = act('Restore', 'restore', () => bkRestore(b));
      if (!b.compatible) { rs.dataset.off = '1'; rs.disabled = true; rs.title = b.readable ? 'Its database layout differs from the current one (it came from ' + (b.app_version ? 'v' + b.app_version : 'another version') + '), so it cannot be put back here.' : 'This file cannot be read as a backup.'; }
      act('Delete', 'delete', () => bkDelete(b));
      return tr;
    }));
    $('bkmsg').textContent = d.backups.length ? 'Keeping the latest ' + d.keep + '.' : 'No backups yet.';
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
  if (!r.ok) { $('bkmsg').textContent = 'Download failed: ' + r.status; return; }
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
async function auditLoad() {
  const d = await api('/v1/audit?days=30&limit=200'), t = $('alog'); t.replaceChildren();
  const hd = el('tr'); ['When', 'Who', 'What', ''].forEach(x => hd.append(el('th', null, x))); t.append(hd);
  for (const e of d.entries) { const tr = el('tr'); cell(tr, new Date(e.at).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }));
    cell(tr, e.client + (e.peer ? ' (' + e.peer + ')' : '')); cell(tr, e.method + ' ' + e.path); const s = cell(tr, e.status); if (e.status >= 400) s.className = 'bad'; t.append(tr); }
  if (!d.entries.length) { const tr = el('tr'); cell(tr, 'Nothing in the last 30 days.'); t.append(tr); }
}

// --- MQTT --------------------------------------------------------------------------------------------------
let mq = null;
function mqForm() {
  return { host: $('mqhost').value.trim(), port: parseInt($('mqport').value, 10) || ($('mqtls').checked ? 8883 : 1883),
    user: $('mquser').value.trim(), tls: $('mqtls').checked, password: $('mqpw').value || null };
}
function mqShow(d) {
  mq = d;
  $('mqhost').value = d.host; $('mqport').value = d.port; $('mquser').value = d.user; $('mqtls').checked = d.tls; $('mqpw').value = '';
  const WHERE = { settings: 'saved here', file: 'in mqtt_password.txt', env: 'in the environment' };
  $('mqpw').placeholder = d.password_set ? 'Set ' + (WHERE[d.password_source] || 'in the ' + d.password_source) + ': leave empty to keep' : 'None set';
  $('mqbundled').hidden = !d.bundled; $('mqpw').disabled = d.bundled;
  const lp = d.last_publish, where = d.host ? d.host + ':' + d.port : 'nowhere';
  const state = !d.active ? 'Not publishing: no server set.'
    : lp && lp.ok ? 'Publishing to ' + where + (d.tls ? ', encrypted' : ', not encrypted') + '. Last sent ' + ago(lp.at) + '.'
    : lp ? 'Could not publish to ' + where + ': ' + lp.error : 'Publishing to ' + where + '; the first send is due within a few minutes.';
  $('mqnow').textContent = state + (d.source === 'settings' ? ' (Settings here, which override .env.)' : ' (From .env.)');
  $('mqnow').className = lp && !lp.ok && d.active ? 'err' : 'dim';
  $('mqreset').disabled = d.source !== 'settings';
  $('mqca').hidden = !d.ca_available;
}
// the CA certificate made by scripts/mqtt-ca.sh, for the OVMS module and Home Assistant to trust
$('mqca').onclick = async () => {
  const r = await fetch('/v1/settings/mqtt/ca', { headers: hdr() });
  if (!r.ok) { $('mqmsg').textContent = 'No CA certificate: ' + r.status; return; }
  const url = URL.createObjectURL(await r.blob()), a = document.createElement('a');
  a.href = url; a.download = 'world-assistant-mqtt-ca.pem'; document.body.append(a); a.click(); a.remove(); URL.revokeObjectURL(url);
};
// switching encryption moves the port between the usual pair, unless a custom one was chosen
$('mqtls').onchange = () => {
  const p = $('mqport').value;
  if ($('mqtls').checked && (p === '' || p === '1883')) $('mqport').value = 8883;
  if (!$('mqtls').checked && (p === '' || p === '8883')) $('mqport').value = 1883;
};
async function mqLoad() { try { mqShow(await api('/v1/settings/mqtt')); } catch (e) { $('mqmsg').textContent = e.message; } }
$('mqtest').onclick = async () => {
  $('mqmsg').textContent = 'Connecting...';
  try { const r = await api('/v1/settings/mqtt/test', { method: 'POST', body: JSON.stringify(mqForm()) });
    $('mqmsg').textContent = r.ok ? 'Connected.' : 'Could not connect: ' + r.error; $('mqmsg').className = r.ok ? 'ok' : 'err'; }
  catch (e) { $('mqmsg').textContent = e.message; $('mqmsg').className = 'err'; }
};
$('mqsave').onclick = async () => {
  try { mqShow(await api('/v1/settings/mqtt', { method: 'PUT', body: JSON.stringify(mqForm()) }));
    $('mqmsg').textContent = 'Saved. The worker uses it from its next send (every few minutes).'; $('mqmsg').className = 'dim'; refreshKeys(); }
  catch (e) { $('mqmsg').textContent = e.message; $('mqmsg').className = 'err'; }
};
$('mqreset').onclick = async () => {
  try { mqShow(await api('/v1/settings/mqtt', { method: 'DELETE' })); $('mqmsg').textContent = 'Back to the settings in .env.'; $('mqmsg').className = 'dim'; refreshKeys(); }
  catch (e) { $('mqmsg').textContent = e.message; }
};

async function load() {
  $('msg').textContent = '';
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  try { await refreshKeys(); } catch (e) { $('msg').textContent = 'Could not load: ' + e.message; return; }
  bkLoad(); auLoad(); upPoll(); mqLoad(); nfLoad(); pplLoad(); sysLoad().catch(e => $('sys').textContent = e.message);
  healthLoad().catch(e => $('hlist').textContent = e.message); clientsLoad().catch(e => $('cmsg').textContent = e.message); auditLoad().catch(() => {});
  let done = false; try { done = localStorage.getItem('wa_wizard') === 'done'; } catch (e) {}
  if (!done && setup.you.find(x => x.id === 'home').state !== 'ready') wizard(0);
}
$('go').onclick = load;
const TABS = ['setup', 'keys', 'mqtt', 'backup', 'system', 'look', 'notify', 'outside', 'people'];
// --- people: who uses this server (core, app/people) -----------------------------------------------------
async function pplLoad() {
  try {
    const [d, me] = await Promise.all([api('/v1/people'), api('/v1/people/me')]);
    $('pplme').textContent = me.person ? 'You are signed in as ' + me.person.name + ' (' + me.person.role + ').' : 'This device is not matched to a person.';
    const t = $('ppllist'); t.replaceChildren();
    const h = t.insertRow(); for (const c of ['Name', 'Role', 'Login', '']) { const th = document.createElement('th'); th.textContent = c; h.append(th); }
    for (const p of d.people) {
      const tr = t.insertRow(); tr.insertCell().textContent = p.name + (p.disabled_at ? ' (disabled)' : '');
      tr.insertCell().textContent = p.role; tr.insertCell().textContent = p.login || '';
      const b = el('button', null, p.disabled_at ? 'Enable' : 'Disable'); b.type = 'button';
      b.onclick = async () => { try { await api('/v1/people/' + p.id, { method: 'PATCH', body: JSON.stringify({ disabled: !p.disabled_at }) }); pplLoad(); }
        catch (e) { $('pplmsg').textContent = e.message; } };
      tr.insertCell().append(b);
    }
  } catch (e) { $('pplmsg').textContent = e.message; }
}
$('ppladd').onclick = async () => {
  try { await api('/v1/people', { method: 'POST', body: JSON.stringify({ name: $('pplname').value, role: $('pplrole').value, login: $('ppllogin').value || null }) });
    $('pplname').value = $('ppllogin').value = ''; $('pplmsg').textContent = 'Added.'; pplLoad(); }
  catch (e) { $('pplmsg').textContent = e.message; }
};
// --- notifications: an ntfy topic on World Assistant's own server ----------------------------------------
let nf = null;
function nfShow(d) {
  nf = d; $('nfon').checked = d.enabled; $('nfqf').value = d.quiet_from; $('nfqt').value = d.quiet_to;
  $('nfstate').textContent = d.connected ? 'The ntfy server is part of this install.' : 'No ntfy server: add docker-compose.tailscale.yml (see docs/notifications.md).';
  const how = $('nfhow'); how.replaceChildren();
  if (d.server) for (const [t, code] of [['Install the ntfy app (App Store or Google Play) on a phone that is on your tailnet.', null],
      ['In the app: Settings, Default server: ', d.server], ['Subscribe to the topic: ', d.topic], ['Or open on the phone: ', d.subscribe], ['Then press "Send a test" here.', null]]) {
    const li = el('li', null, t); if (code) li.append(el('code', null, code)); how.append(li); }
  $('nfkinds').replaceChildren(...Object.entries(d.kind_names).map(([k, name]) => { const l = el('label', 'row'), c = el('input'); c.type = 'checkbox'; c.style.width = 'auto';
    c.checked = !!d.kinds[k]; c.dataset.kind = k; l.append(c, document.createTextNode(' ' + name)); return l; }));
}
async function nfLoad() {
  try { nfShow(await api('/v1/notify/settings'));
    const lg = (await api('/v1/notify/log')).sent; if (lg.length) $('nflog').replaceChildren(...lg.map(x => el('div', x.ok ? null : 'err',
      new Date(x.at).toLocaleString('en-GB') + ' · ' + x.title + (x.ok ? '' : ' (not sent: ' + x.error + ')')))); }
  catch (e) { $('nfmsg').textContent = e.message; }
}
async function nfPut(extra) {
  const kinds = {}; document.querySelectorAll('#nfkinds input').forEach(c => { kinds[c.dataset.kind] = c.checked; });
  nfShow(await api('/v1/notify/settings', { method: 'PUT', body: JSON.stringify(Object.assign({ enabled: $('nfon').checked, kinds, quiet_from: $('nfqf').value, quiet_to: $('nfqt').value }, extra || {})) }));
}
$('nfcheck').onclick = async () => {
  const box = $('nfsteps'); box.replaceChildren(); $('nfmsg').textContent = 'Checking…';
  try {
    const r = await api('/v1/notify/check', { method: 'POST' });
    for (const s of r.steps) {
      const li = el('li', s.ok === false ? 'bad' : s.ok ? 'good' : 'dim');
      li.append(el('b', null, (s.ok === false ? '✗ ' : s.ok ? '✓ ' : '? ') + s.step + ': '), document.createTextNode(s.detail)); box.append(li);
    }
    const bad = r.steps.find(s => s.ok === false);
    $('nfmsg').textContent = (bad ? 'The first thing to fix: ' + bad.step + '.' : 'Everything World Assistant can check works.') +
      (r.subscribe ? ' The phone subscribes to ' + r.subscribe : '');
  } catch (e) { $('nfmsg').textContent = e.message; }
};
$('nfsave').onclick = async () => { try { await nfPut(); $('nfmsg').textContent = 'Saved.'; } catch (e) { $('nfmsg').textContent = e.message; } };
$('nftest').onclick = async () => { $('nfmsg').textContent = 'Sending…'; try { await api('/v1/notify/test', { method: 'POST' }); $('nfmsg').textContent = 'Sent: it should be on your phone now.'; nfLoad(); }
  catch (e) { $('nfmsg').textContent = 'Not sent: ' + e.message; } };
$('nfnew').onclick = async () => { if (!confirm('Make a new topic? The phone must subscribe to the new one.')) return;
  try { await nfPut({ new_topic: true }); $('nfmsg').textContent = 'New topic made: subscribe to it on the phone.'; } catch (e) { $('nfmsg').textContent = e.message; } };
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
// --- outside modules ---------------------------------------------------------------------------------------------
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
  const c = el('div', 'card'), top = el('div', 'item');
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
    const d = await api('/v1/outside'); $('xlist').replaceChildren(...d.modules.map(xcard));
    if (!d.modules.length) $('xlist').append(el('div', 'card dim', 'No outside modules yet.'));
    clearTimeout(xpoll); if (d.modules.some(m => ['checking', 'installing', 'updating', 'starting', 'removing'].includes(m.state))) xpoll = setTimeout(xload, 4000);
    const k = await api('/v1/outside/keys/all'), kb = $('xkeys'); kb.replaceChildren();
    if (k.keys.length) {
      kb.append(el('h2', null, "Outside modules' keys"));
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
const want = location.hash.slice(1); if (TABS.includes(want)) tab(want);
window.addEventListener('hashchange', () => { const h = location.hash.slice(1); if (TABS.includes(h)) tab(h); });
if (tok.value) load();
</script></main></body></html>"""


@page_router.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request) -> str:
    """The page holds no data; it calls /v1/setup, /v1/settings/keys and friends."""
    page = PAGE.replace("/*THEMES*/", json.dumps(themes.catalogue())).replace(
        "/*MODES*/", json.dumps(themes.MODES)
    )
    return themed(page, "settings", request)


@page_router.get("/status")
async def old_status_page() -> RedirectResponse:
    """The Status page is now Settings (System has the raw status)."""
    return RedirectResponse("/settings#system", status_code=308)
