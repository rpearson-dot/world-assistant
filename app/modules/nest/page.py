"""The Nest page (/nest, In the home → Heating): each thermostat's room temperature, target, humidity, mode and whether
it is calling for heat, with controls (mode, heat target, Eco), how long it takes to warm, and a history chart. Holds no
data, calls /v1/nest."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

page_router = APIRouter()

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant heating</title>
<style>
/*BASE_CSS*/
.t { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 18px; }
.t .big { font-size: 2.2em; font-weight: 650; font-variant-numeric: tabular-nums; }
.t .set { color: var(--dim); } .heat { color: var(--bad); font-weight: 650; }
.tiles { display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr)); margin-top: 8px; }
.tile { border: 1px solid var(--line); border-radius: 12px; padding: 8px 10px; } .tile .k { font-size: 12px; color: var(--dim); }
.tile .v { font-size: 1.2em; font-weight: 650; font-variant-numeric: tabular-nums; }
.chart { width: 100%; height: 200px; } .chart path.ln { fill: none; stroke-width: 2; }
.chart path.a { stroke: var(--series-1); } .chart path.s { stroke: var(--series-2); stroke-dasharray: 4 3; }
.chart line.ax { stroke: var(--line); } .chart rect.h { fill: var(--bad); opacity: .12; } .chart text { fill: var(--dim); font-size: 11px; }
.seg select { min-width: 0; } .leg span { margin-right: 14px; } .leg i { display: inline-block; width: 14px; height: 3px; vertical-align: middle; margin-right: 4px; }
</style></head><body><main>
<!--NAV-->
<h1>Heating</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary" type="button">Load</button></div>
<p id="msg" class="err"></p>

<div class="card" id="none" hidden><div class="say">The Nest isn't connected yet.</div>
  <p class="dim">Do the one-time Google Device Access setup, then connect it here. You need the Device Access project ID
  and the OAuth client ID and secret.</p></div>

<div class="card" id="connect" hidden><h2 id="chead">Connect Nest</h2>
  <p id="cagain" hidden>Google has ended the sign-in, so nothing new is being read. Your project and client are still saved: only the two steps below are needed.</p>
  <div class="row" id="ckeys"><label>Project ID <input id="cp" autocomplete="off" placeholder="from console.nest.google.com/device-access"></label>
    <label>OAuth client ID <input id="cc" autocomplete="off"></label>
    <label>OAuth client secret <input id="cs" type="password" autocomplete="off"></label></div>
  <p><button id="clink" type="button">1. Make the Google link</button> <a id="curl" href="#" target="_blank" rel="noopener" hidden>Open it and allow access</a></p>
  <p class="dim small">Choose your Google account and your Nest home, then allow. Your browser ends up on a google.com page that may look
  blank or say it can't be reached: that is expected. Copy the whole address from the address bar and paste it here.</p>
  <div class="row"><label>Address you landed on <input id="cpaste" autocomplete="off" placeholder="https://www.google.com/?code=..."></label></div>
  <p><button id="cgo" class="primary" type="button">2. Connect</button></p>
  <p id="cmsg" class="err"></p>
  <p class="dim small">Before this, set the OAuth consent screen to <b>In production</b>: in Testing, Google ends the connection after
  7 days. If it stays in Testing, add your own Google account under Test users.</p></div>

<section id="view" hidden>
<div id="cards"></div>
<div class="card" id="ctl"><h2>Control</h2>
  <div class="row seg"><label>Thermostat <select id="cdev"></select></label>
    <label>Mode <select id="cmode"></select></label>
    <label>Heat target &deg;C <input id="ctarget" type="number" step="0.5" min="9" max="32" style="width:90px"></label></div>
  <p><button id="cset" class="primary" type="button">Set mode and target</button>
    <button id="ceco" type="button">Eco on</button></p>
  <p><label><input id="cmain" type="checkbox"> This thermostat controls the whole house</label></p>
  <p id="cmsg2" class="dim small"></p>
  <p class="dim small">Changes go straight to the thermostat. The target can only be set when the thermostat is on, and
  Eco keeps its own temperatures (set in the Nest app), so turning Eco off or setting a target takes it out of Eco first.</p>
  <h3>Time to temperature</h3>
  <div class="row"><label>Aim for &deg;C <input id="wt" type="number" step="0.5" min="9" max="32" style="width:90px"></label>
    <label>Be there by <input id="wby" type="time"></label>
    <button id="wgo" type="button">Work it out</button></div>
  <p id="wout" class="say"></p><p class="dim small" id="wnote"></p></div>
<details class="card"><summary>What this thermostat can do</summary><div id="capsbox" class="dim small"></div>
  <h3>Recent changes</h3><div id="cmds" class="dim small"></div></details>
<div class="card"><h2>History</h2>
  <div class="row seg"><label>Thermostat <select id="dev"></select></label>
    <label>Over <select id="days"><option value="1">a day</option><option value="7" selected>a week</option>
      <option value="30">a month</option></select></label></div>
  <p class="leg dim small"><span><i style="background:var(--series-1)"></i>room</span><span><i style="background:var(--series-2)"></i>target</span><span><i class="h" style="background:var(--bad);opacity:.3"></i> heating</span></p>
  <svg class="chart" id="chart" viewBox="0 0 600 200" role="img" aria-label="Room temperature and target over time"></svg>
  <p class="dim small" id="chartnote"></p></div>
</section>

<script>
const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
async function api(path) {
  const r = await fetch(path, { headers: { Authorization: 'Bearer ' + tok.value } });
  if (!r.ok) { let d = r.status; try { d = (await r.json()).detail; } catch (e) {} throw new Error(typeof d === 'string' ? d : JSON.stringify(d)); }
  return r.json();
}
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
const ago = s => { if (!s) return 'never'; const m = Math.round((Date.now() - new Date(s)) / 60000); return m < 1 ? 'just now' : m < 90 ? m + ' min ago' : m < 1440 ? Math.round(m / 60) + ' h ago' : Math.round(m / 1440) + ' d ago'; };
const NS = 'http://www.w3.org/2000/svg', svg = (t, a) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); return e; };
const mode = m => ({ HEAT: 'Heat', COOL: 'Cool', HEATCOOL: 'Heat/Cool', OFF: 'Off' }[m] || m || '–');

let data = null;
const cur = () => data && data.thermostats.find(t => t.device === $('dev').value);
function cards() {
  const box = $('cards'); box.replaceChildren();
  for (const t of data.thermostats) {
    const c = el('div', null, 'card');
    const head = el('div', null, 't');
    head.append(el('b', t.name));
    if (data.main === t.device) head.append(el('span', 'controls the whole house', 'dim small'));
    if (t.ambient_c != null) head.append(el('span', t.ambient_c.toFixed(1) + '°C', 'big'));
    if (t.hvac === 'HEATING') head.append(el('span', 'heating now', 'heat'));
    if (t.setpoint_c != null) head.append(el('span', 'target ' + t.setpoint_c.toFixed(1) + '°C', 'set'));
    c.append(head);
    const tiles = [['Mode', mode(t.mode)], ['Humidity', t.humidity != null ? Math.round(t.humidity) + '%' : null],
      ['Eco', t.eco && t.eco !== 'OFF' ? 'On' : 'Off'], ['Status', t.online ? 'Online' : 'Offline']];
    const tb = el('div', null, 'tiles');
    tiles.filter(([, v]) => v != null).forEach(([k, v]) => { const d = el('div', null, 'tile'); d.append(el('div', k, 'k'), el('div', v, 'v')); tb.append(d); });
    c.append(tb);
    c.append(el('p', 'Reported ' + ago(t.at), 'dim small'));
    box.append(c);
  }
}
function chart(points) {
  const s = $('chart'); s.replaceChildren();
  const temps = points.filter(p => p.ambient_c != null);
  if (!temps.length) { $('chartnote').textContent = 'No history yet.'; return; }
  const xs = points.map(p => new Date(p.at).getTime());
  const ys = points.flatMap(p => [p.ambient_c, p.setpoint_c].filter(v => v != null));
  const x0 = Math.min(...xs), x1 = Math.max(...xs), lo = Math.min(...ys), hi = Math.max(...ys);
  const pad = (hi - lo) * 0.1 || 1, YLO = lo - pad, YHI = hi + pad;
  const px = x => 40 + (x1 === x0 ? 0.5 : (x - x0) / (x1 - x0)) * 549, py = y => 188 - (y - YLO) / (YHI - YLO) * 176;
  // heating shading
  for (let i = 0; i < points.length - 1; i++) {
    if (points[i].hvac === 'HEATING') {
      const a = px(new Date(points[i].at).getTime()), b = px(new Date(points[i + 1].at).getTime());
      s.append(svg('rect', { x: a, y: 8, width: Math.max(1, b - a), height: 180, class: 'h' }));
    }
  }
  s.append(svg('line', { x1: 40, y1: 188, x2: 589, y2: 188, class: 'ax' }));
  const line = (field, cls) => {
    const pts = points.filter(p => p[field] != null);
    if (pts.length < 2) return;
    s.append(svg('path', { d: pts.map((p, i) => (i ? 'L' : 'M') + px(new Date(p.at).getTime()).toFixed(1) + ' ' + py(p[field]).toFixed(1)).join(' '), class: 'ln ' + cls }));
  };
  line('ambient_c', 'a'); line('setpoint_c', 's');
  const tx = (x, y, t, a) => { const e = svg('text', { x, y, 'text-anchor': a || 'start' }); e.textContent = t; s.append(e); };
  tx(2, 12, Math.round(hi) + '°'); tx(2, 186, Math.round(lo) + '°');
  const fmt = t => new Date(t).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  tx(40, 199, fmt(x0)); tx(589, 199, fmt(x1), 'end');
  $('chartnote').textContent = points.length + ' readings.';
}
async function drawChart() {
  const c = cur(); if (!c) return;
  try { const r = await api('/v1/nest/history?device=' + encodeURIComponent(c.device) + '&days=' + $('days').value); chart(r.points); }
  catch (e) { $('chartnote').textContent = e.message; }
}
async function load() {
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  msg.textContent = '';
  try {
    data = await api('/v1/nest');
    const have = data.thermostats.length > 0;
    $('none').hidden = have || data.configured; const again = !!data.sign_in_again;
    $('connect').hidden = data.configured && !again && !location.search.includes('signin=1'); $('ckeys').hidden = data.configured; $('cagain').hidden = !again;
    $('chead').textContent = data.configured ? 'Sign in to Google again' : 'Connect Nest'; $('view').hidden = !have;
    if (!have) { if (data.configured && !again) msg.textContent = 'Connected, but no thermostat has reported yet.'; return; }
    const keep = $('dev').value;
    $('dev').replaceChildren(...data.thermostats.map(t => new Option(t.name, t.device)));
    if (keep && data.thermostats.some(t => t.device === keep)) $('dev').value = keep;
    cards(); control(); await drawChart();
  } catch (e) { msg.textContent = e.message; }
}
$('dev').onchange = $('days').onchange = () => drawChart();
const tcur = () => data && data.thermostats.find(t => t.device === $('cdev').value);
const MODE_NAMES = { HEAT: 'Heat', COOL: 'Cool', HEATCOOL: 'Heat/Cool', OFF: 'Off' };
function control() {
  const keep = $('cdev').value;
  $('cdev').replaceChildren(...data.thermostats.map(t => new Option(t.name, t.device)));
  if (keep && data.thermostats.some(t => t.device === keep)) $('cdev').value = keep;
  const t = tcur(); if (!t) return;
  const caps = (data.caps || {})[t.device] || {};
  const modes = (caps.modes && caps.modes.length ? caps.modes : ['HEAT', 'OFF']);
  $('cmode').replaceChildren(...modes.map(m => new Option(MODE_NAMES[m] || m, m)));
  if (t.mode && !$('cmode').dataset.dirty) $('cmode').value = t.mode;
  if (t.setpoint_c != null && !$('ctarget').dataset.dirty) $('ctarget').value = t.setpoint_c;
  const eco = t.eco && t.eco !== 'OFF';
  $('ceco').textContent = eco ? 'Eco off' : 'Eco on'; $('ceco').dataset.on = eco ? '1' : '';
  $('ceco').hidden = caps.eco === false;
  if (!$('wt').value) $('wt').value = t.setpoint_c != null ? t.setpoint_c : 20;
  $('cmain').checked = data.main === t.device;
  const bits = [];
  bits.push('Modes: ' + modes.map(m => MODE_NAMES[m] || m).join(', ') + '.');
  bits.push(caps.eco === false ? 'No Eco.' : 'Eco available' + (caps.eco_heat_c != null ? ' (holds the house at ' + caps.eco_heat_c + ' °C or above)' : '') + '.');
  bits.push(caps.fan ? 'Has a fan.' : 'No fan control.');
  bits.push('Temperatures in ' + (caps.scale === 'FAHRENHEIT' ? 'Fahrenheit on the unit (WA uses Celsius)' : 'Celsius') + '.');
  bits.push('Heat target from ' + (caps.heat_min_c || 9) + ' to ' + (caps.heat_max_c || 32) + ' °C.');
  bits.push('Not available from Google: the Nest schedule, and Home/Away (Eco is the nearest thing).');
  $('capsbox').replaceChildren(...bits.map(b => el('div', b)));
  const cm = $('cmds'); cm.replaceChildren();
  if (!(data.commands || []).length) cm.append(el('div', 'None yet.'));
  for (const c of data.commands || []) cm.append(el('div', ago(c.at) + ': ' + c.action + ' ' + c.value + ' - ' + (c.ok ? 'done' : 'refused') + ' (' + (c.detail || '') + ')'));
}
async function send(action, value) {
  const t = tcur(); if (!t) return;
  $('cmsg2').className = 'dim small'; $('cmsg2').textContent = 'Sending...';
  try { await post('/v1/nest/command', { device: t.device, action, value }); $('cmsg2').textContent = 'Done.'; delete $('cmode').dataset.dirty; delete $('ctarget').dataset.dirty; await load(); }
  catch (e) { $('cmsg2').className = 'err small'; $('cmsg2').textContent = e.message; }
}
$('cdev').onchange = control;
$('cmain').onchange = async () => {
  const t = tcur(); if (!t) return;
  if (!$('cmain').checked) { $('cmain').checked = true; $('cmsg2').textContent = 'Tick another thermostat to move it. One thermostat is always the main one.'; return; }
  try { await fetch('/v1/nest/main', { method: 'PUT', headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' }, body: JSON.stringify({ device: t.device }) }); await load(); }
  catch (e) { $('cmsg2').textContent = e.message; }
};
$('cmode').onchange = () => { $('cmode').dataset.dirty = '1'; };
$('ctarget').oninput = () => { $('ctarget').dataset.dirty = '1'; };
$('cset').onclick = async () => {
  const t = tcur(); if (!t) return;
  const m = $('cmode').value, tg = $('ctarget').value;
  if (m !== t.mode) await send('mode', m);
  if (m === 'HEAT' && tg !== '' && Number(tg) !== t.setpoint_c) await send('heat', Number(tg));
};
$('ceco').onclick = () => send('eco', !$('ceco').dataset.on);
$('wgo').onclick = async () => {
  const t = tcur(); if (!t) return;
  $('wout').textContent = ''; $('wnote').textContent = '';
  try {
    const q = '/v1/nest/warmup?device=' + encodeURIComponent(t.device) + '&target=' + encodeURIComponent($('wt').value) + ($('wby').value ? '&by=' + $('wby').value : '');
    const r = await api(q);
    if (r.minutes == null) { $('wout').textContent = 'Not enough history yet.'; }
    else {
      let txt = r.minutes === 0 ? 'Already at ' + r.target_c + ' °C.' : 'About ' + r.minutes + ' minutes to reach ' + r.target_c + ' °C.';
      if (r.start_at && r.minutes > 0) txt += ' To be there by ' + new Date(r.by).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) + ', start at ' + new Date(r.start_at).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) + '.';
      $('wout').textContent = txt;
    }
    $('wnote').textContent = r.note || (r.rate_c_per_h != null ? 'Usual rise while heating: ' + r.rate_c_per_h + ' °C an hour, from ' + r.runs + ' heating runs.' : '');
  } catch (e) { $('wout').textContent = e.message; }
};
async function post(path, body) {
  const r = await fetch(path, { method: 'POST', headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  let d = {}; try { d = await r.json(); } catch (e) {}
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'Could not do that (' + r.status + ')');
  return d;
}
$('clink').onclick = async () => {
  $('cmsg').textContent = '';
  try { const d = await post('/v1/nest/connect/link', { project_id: $('cp').value, client_id: $('cc').value });
    $('curl').href = d.url; $('curl').hidden = false; }
  catch (e) { $('cmsg').textContent = e.message; }
};
$('cgo').onclick = async () => {
  $('cmsg').textContent = '';
  try { await post('/v1/nest/connect', { project_id: $('cp').value, client_id: $('cc').value, client_secret: $('cs').value, pasted: $('cpaste').value });
    $('cs').value = ''; $('cpaste').value = ''; $('cmsg').textContent = 'Connected. The thermostat is read within five minutes, and this box then goes.'; $('cmsg').className = 'dim'; load(); }
  catch (e) { $('cmsg').className = 'err'; $('cmsg').textContent = e.message; }
};
$('go').onclick = load;
load();
setInterval(() => { if (!document.hidden && data) load(); }, 60000);
</script></main></body></html>"""


@page_router.get("/nest", response_class=HTMLResponse, include_in_schema=False)
async def nest_page(request: Request) -> str:
    return themed(PAGE, "nest", request)
