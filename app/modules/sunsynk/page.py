"""The inverter page (/sunsynk, Energy → Inverter): solar, house use, grid and battery now, today's energy, a day chart,
and the inverter serial number(s). Holds no data, calls /v1/sunsynk."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

page_router = APIRouter()

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant inverter</title>
<style>
/*BASE_CSS*/
.tiles { display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); margin-top: 8px; }
.tile { border: 1px solid var(--line); border-radius: 12px; padding: 8px 10px; } .tile .k { font-size: 12px; color: var(--dim); }
.tile .v { font-size: 1.3em; font-weight: 650; font-variant-numeric: tabular-nums; }
.chart { width: 100%; height: 200px; } .chart path.ln { fill: none; stroke-width: 2; }
.chart path.pv { stroke: var(--series-1); } .chart path.ld { stroke: var(--series-2); } .chart path.bt { stroke: var(--series-3); }
.chart line.ax { stroke: var(--line); } .chart text { fill: var(--dim); font-size: 11px; }
.leg span { margin-right: 14px; } .leg i { display: inline-block; width: 14px; height: 3px; vertical-align: middle; margin-right: 4px; }
</style></head><body><main>
<!--NAV-->
<h1>Inverter</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary" type="button">Load</button></div>
<p id="msg" class="err"></p>
<div class="card" id="none" hidden><div class="say">The inverter isn't connected yet.</div>
  <p class="dim small">Put the Sunsynk (or Inteless, for a Deye) account email and password on the Keys page
  (<code>sunsynk_email</code>, <code>sunsynk_password</code>), then enter the inverter's serial number below.</p></div>
<section id="view" hidden>
<div class="card"><div id="say" class="say"></div><div id="tiles" class="tiles"></div>
  <p class="dim small" id="note"></p></div>
<div class="card"><h2>Today</h2>
  <svg class="chart" id="chart" viewBox="0 0 600 200" role="img" aria-label="Solar, house use and battery power over the day"></svg>
  <p class="leg small"><span><i style="background:var(--series-1)"></i>Solar</span><span><i style="background:var(--series-2)"></i>House</span><span><i style="background:var(--series-3)"></i>Battery (discharge up)</span></p></div>
</section>
<div class="card" id="cfgcard"><h2>Charge and discharge windows</h2>
  <p class="dim small">The inverter's six timed slots. Each runs from its start to the next slot's start (slot 6 runs on to slot
  1's). The slots must stay in time order. <b>Check</b> shows what would change without sending it. <b>Send</b> works only when
  the mode below is Act; in Shadow it is only recorded as what would be sent. When sent it reads the inverter first, writes the whole timer, then reads it back to confirm.</p>
  <p class="small"><b>Who changes the slots?</b> The Home Assistant energy plan (the Home charging package) already sets these slots
  from the tariff, Saving Sessions and Free Electricity hours, through the inverter's Home Assistant entities. Keep
  this on <b>Shadow</b> while that plan is applying, or the two would overwrite each other. This page reads the inverter itself
  and checks it against that plan.</p>
  <div id="plancheck" class="small"></div>
  <div id="cfgmode" class="small"></div>
  <table><thead><tr><th>Slot</th><th>Start</th><th>Ends</th><th>Charge to %</th><th>Power W</th><th>Grid charge</th><th>Discharge</th></tr></thead>
  <tbody id="slots"></tbody></table>
  <div class="row" style="margin-top:8px"><button id="cfgread" type="button">Read the configuration</button>
    <button id="cfgcheck" type="button">Check my changes</button><button id="cfgsend" type="button" class="primary">Send my changes</button></div>
  <p id="cfgmsg" class="dim small"></p>
  <h3>What was changed</h3><div id="writes" class="small"></div></div>
<div class="card"><h2>Inverter</h2>
  <p class="dim small">World Assistant reads from the cloud about every five minutes. It changes nothing on the inverter unless you
  set the mode to <b>Act</b> and press Send on a slot change above.</p>
  <div class="row seg"><label>Cloud <select id="srv"><option value="sunsynk">Sunsynk</option><option value="inteless">Inteless (Deye)</option></select></label>
    <label>Serial number <input id="sn" maxlength="24" placeholder="2305012345" style="width:12em"></label>
    <label>Changes to the windows <select id="mode"><option value="shadow">Shadow (record only)</option><option value="act">Act (send to the inverter)</option></select></label>
    <label>Most power per slot (W) <input id="maxw" type="number" min="500" max="30000" step="100" style="width:6em" value="5000"></label>
    <button id="save" type="button">Save</button><button id="now" type="button">Read now</button></div>
  <p id="smsg" class="dim small"></p></div>
<script>
const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
async function api(path, opt) {
  const r = await fetch(path, { ...(opt || {}), headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' } });
  if (!r.ok) { let d = r.status; try { d = (await r.json()).detail; } catch (e) {} throw new Error(typeof d === 'string' ? d : JSON.stringify(d)); }
  return r.json();
}
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
const kw = w => w == null ? null : (Math.abs(w) >= 1000 ? (w / 1000).toFixed(2) + ' kW' : Math.round(w) + ' W');
const kwh = v => v == null ? null : v.toFixed(1) + ' kWh';
let data = null;
function chart(pts) {
  const s = $('chart'); s.replaceChildren();
  const ns = 'http://www.w3.org/2000/svg';
  if (!pts.length) return;
  const t0 = new Date(pts[0].at).getTime(), t1 = new Date(pts[pts.length - 1].at).getTime() || t0 + 1;
  const vals = pts.flatMap(p => [p.pv_w, p.load_w, p.battery_w]).filter(v => v != null);
  const lo = Math.min(0, ...vals), hi = Math.max(1000, ...vals);
  const X = t => 30 + (570 * (t - t0)) / Math.max(1, t1 - t0), Y = v => 180 - (170 * (v - lo)) / (hi - lo);
  const line = (key, cls) => { const d = pts.filter(p => p[key] != null).map((p, i) => (i ? 'L' : 'M') + X(new Date(p.at).getTime()).toFixed(1) + ' ' + Y(p[key]).toFixed(1)).join(' ');
    const p = document.createElementNS(ns, 'path'); p.setAttribute('d', d); p.setAttribute('class', 'ln ' + cls); s.append(p); };
  const ax = document.createElementNS(ns, 'line'); ax.setAttribute('class', 'ax'); ax.setAttribute('x1', 30); ax.setAttribute('x2', 600); ax.setAttribute('y1', Y(0)); ax.setAttribute('y2', Y(0)); s.append(ax);
  const tx = document.createElementNS(ns, 'text'); tx.setAttribute('x', 2); tx.setAttribute('y', 14); tx.textContent = kw(hi); s.append(tx);
  line('pv_w', 'pv'); line('load_w', 'ld'); line('battery_w', 'bt');
}
let cfg = null;
async function config() {
  try {
    const r = await api('/v1/sunsynk/config'), tb = $('slots'); tb.replaceChildren(); cfg = r;
    if (!r.config) { $('cfgmode').textContent = r.note || ''; return; }
    $('cfgmode').textContent = 'Work mode: ' + (r.config.mode || 'unknown') + (r.config.days.length ? '; timer on ' + r.config.days.join(' ') : '') +
      (r.config.remote_control === false ? '; the Sunsynk "allow remote control" is off, so a change may be refused' : '') + '. Read ' + new Date(r.at).toLocaleString();
    for (const x of r.config.slots) {
      const tr = document.createElement('tr'); tr.dataset.n = x.n;
      const cell = (k, type, v, w) => { const td = el('td'), i = el('input'); i.type = type; i.dataset.k = k; i.style.width = w || '5em';
        if (type === 'checkbox') i.checked = !!v; else i.value = v == null ? '' : v; i.dataset.was = String(type === 'checkbox' ? !!v : (v == null ? '' : v)); td.append(i); tr.append(td); };
      tr.append(el('td', String(x.n)));
      cell('start', 'time', x.start, '7em'); tr.append(el('td', x.end));
      cell('target_soc', 'number', x.target_soc); cell('power_w', 'number', x.power_w, '6em');
      cell('grid_charge', 'checkbox', x.grid_charge); cell('discharge', 'checkbox', x.discharge);
      tb.append(tr);
    }
    try {
      const sc = await api('/v1/octopus/schedule'), pc = $('plancheck'); pc.replaceChildren();
      if (sc.available) {
        const diffs = [];
        for (const p of sc.slots) {
          const x = r.config.slots.find(y => y.n === p.n); if (!x) continue;
          if (x.start !== p.start || !!x.grid_charge !== !!p.charge) diffs.push('slot ' + p.n + ': plan ' + p.start + (p.charge ? ' grid charge' : ' no grid charge') + ', inverter ' + x.start + (x.grid_charge ? ' grid charge' : ' no grid charge'));
        }
        pc.append(el('div', diffs.length ? 'The inverter differs from the tariff plan: ' + diffs.join('; ') : 'The inverter\u2019s slot times and grid charge match the tariff plan.'));
      }
    } catch (e) { $('plancheck').textContent = ''; }
    const w = (await api('/v1/sunsynk/writes?limit=8')).writes, wb = $('writes'); wb.replaceChildren();
    if (!w.length) wb.textContent = 'Nothing yet.';
    for (const x of w) wb.append(el('div', new Date(x.at).toLocaleString() + '  ' + x.who + ': ' + x.outcome));
  } catch (e) { $('cfgmsg').textContent = e.message; }
}
function changes() {
  const out = [];
  for (const tr of $('slots').children) {
    const o = { n: +tr.dataset.n }; let any = false;
    for (const i of tr.querySelectorAll('input')) {
      const now = i.type === 'checkbox' ? String(i.checked) : i.value;
      if (now !== i.dataset.was) { any = true; o[i.dataset.k] = i.type === 'checkbox' ? i.checked : i.type === 'number' ? +i.value : i.value; }
    }
    if (any) out.push(o);
  }
  return out;
}
async function putSlots(send) {
  const ch = changes(); if (!ch.length) { $('cfgmsg').textContent = 'Nothing changed.'; return; }
  if (send && !confirm('Send this change to the inverter?')) return;
  $('cfgmsg').textContent = send ? 'Sending (about 15 seconds)…' : 'Checking…';
  try { const r = await api('/v1/sunsynk/slots', { method: 'PUT', body: JSON.stringify({ slots: ch, send }) });
    $('cfgmsg').textContent = (r.sent ? (r.confirmed ? 'Sent and confirmed. ' : 'Sent. ') : 'Not sent. ') + (r.note || '') + ' Would change: ' + JSON.stringify(r.updates);
    if (r.sent) config(); } catch (e) { $('cfgmsg').textContent = e.message; }
}
$('cfgread').onclick = async () => { $('cfgmsg').textContent = 'Reading…'; try { await api('/v1/sunsynk/config/refresh', { method: 'POST' }); $('cfgmsg').textContent = ''; config(); } catch (e) { $('cfgmsg').textContent = e.message; } };
$('cfgcheck').onclick = () => putSlots(false);
$('cfgsend').onclick = () => putSlots(true);
async function load() {
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  msg.textContent = '';
  try {
    data = await api('/v1/sunsynk');
    $('srv').value = data.settings.server; $('mode').value = data.settings.mode || 'shadow'; $('maxw').value = data.settings.max_power_w || 5000; if (!$('sn').value) $('sn').value = (data.settings.serials || [])[0] || '';
    const have = data.units.length > 0;
    $('none').hidden = have || data.configured; $('view').hidden = !have;
    if (!have) { if (data.configured) msg.textContent = 'Connected, but no reading yet: the first one comes within five minutes.'; return; }
    const u = data.units[0];
    $('say').textContent = u.text.charAt(0).toUpperCase() + u.text.slice(1) + '.';
    const tb = $('tiles'); tb.replaceChildren();
    [['Solar', kw(u.pv_w)], ['House', kw(u.load_w)], ['Grid', u.grid_w == null ? null : (u.grid_w > 0 ? 'Import ' : 'Export ') + kw(Math.abs(u.grid_w))],
     ['Battery', u.soc == null ? null : u.soc.toFixed(0) + '%'], ['Battery power', u.battery_w == null ? null : (u.battery_w > 0 ? 'Out ' : 'In ') + kw(Math.abs(u.battery_w))],
     ['Solar today', kwh(u.pv_today_kwh)], ['House today', kwh(u.load_today_kwh)], ['Import today', kwh(u.grid_import_today_kwh)],
     ['Export today', kwh(u.grid_export_today_kwh)], ['Battery temp', u.battery_temp_c == null ? null : u.battery_temp_c.toFixed(0) + '°C']]
      .filter(([, v]) => v != null).forEach(([k, v]) => { const d = el('div', null, 'tile'); d.append(el('div', k, 'k'), el('div', v, 'v')); tb.append(d); });
    $('note').textContent = 'Read ' + Math.round(u.age_min) + ' min ago.' + (u.age_min > 20 ? ' That is old: the cloud or the inverter\\u2019s Wi-Fi stick may be down.' : '');
    config();
    const h = await api('/v1/sunsynk/history?inverter=' + encodeURIComponent(u.inverter) + '&hours=24'); chart(h.points);
  } catch (e) { msg.textContent = e.message; }
}
$('save').onclick = async () => {
  try { await api('/v1/sunsynk/settings', { method: 'PUT', body: JSON.stringify({ server: $('srv').value, serials: [$('sn').value], mode: $('mode').value, max_power_w: +$('maxw').value || 5000 }) });
    $('smsg').textContent = 'Saved. Press Read now, or wait up to five minutes.'; load(); } catch (e) { $('smsg').textContent = e.message; }
};
$('now').onclick = async () => {
  $('smsg').textContent = 'Reading…';
  try { const r = await api('/v1/sunsynk/refresh', { method: 'POST' }); $('smsg').textContent = r.not_set_up || (r.errors ? JSON.stringify(r.errors) : 'Done.'); load(); }
  catch (e) { $('smsg').textContent = e.message; }
};
$('go').onclick = load;
load();
setInterval(() => { if (!document.hidden && data) load(); }, 60000);
</script></main></body></html>"""


@page_router.get("/sunsynk", response_class=HTMLResponse, include_in_schema=False)
async def sunsynk_page(request: Request) -> str:
    return themed(PAGE, "sunsynk", request)
