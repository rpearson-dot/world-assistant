"""The Ecodan page (/ecodan, Energy → Heat pump): each heat pump's tank temperature and target, the hot-water boost,
flow/return and outdoor temperatures, the heating zone, power and daily energy, with a history chart. Read-only; holds
no data, calls /v1/ecodan."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

page_router = APIRouter()

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant heat pump</title>
<style>
/*BASE_CSS*/
.t { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 18px; }
.t .big { font-size: 2.2em; font-weight: 650; font-variant-numeric: tabular-nums; }
.t .set { color: var(--dim); } .boost { color: var(--series-1); font-weight: 650; }
.tiles { display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr)); margin-top: 8px; }
.tile { border: 1px solid var(--line); border-radius: 12px; padding: 8px 10px; } .tile .k { font-size: 12px; color: var(--dim); }
.tile .v { font-size: 1.2em; font-weight: 650; font-variant-numeric: tabular-nums; }
.chart { width: 100%; height: 200px; } .chart path.ln { fill: none; stroke-width: 2; }
.chart path.tank { stroke: var(--series-1); } .chart path.tgt { stroke: var(--series-1); stroke-dasharray: 4 3; opacity: .6; }
.chart path.flow { stroke: var(--series-2); } .chart path.ret { stroke: var(--series-3); }
.chart line.ax { stroke: var(--line); } .chart rect.b { fill: var(--series-1); opacity: .12; } .chart text { fill: var(--dim); font-size: 11px; }
.seg select { min-width: 0; } .leg span { margin-right: 14px; } .leg i { display: inline-block; width: 14px; height: 3px; vertical-align: middle; margin-right: 4px; }
</style></head><body><main>
<!--NAV-->
<h1>Heat pump</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary" type="button">Load</button></div>
<p id="msg" class="err"></p>

<div class="card" id="none" hidden><div class="say">The heat pump isn't connected yet.</div>
  <p class="dim">Add your MELCloud login on the <a href="/settings#modules">Modules page</a>: <code>melcloud_email</code> and
  <code>melcloud_password</code>. World Assistant reads the Ecodan every ten minutes (MELCloud limits how often it can
  be asked). It does not control the heat pump yet.</p></div>

<section id="view" hidden>
<div id="cards"></div>
<div class="card"><h2>History</h2>
  <div class="row seg"><label>Heat pump <select id="dev"></select></label>
    <label>Over <select id="days"><option value="1">a day</option><option value="7" selected>a week</option>
      <option value="30">a month</option></select></label></div>
  <p class="leg dim small"><span><i style="background:var(--series-1)"></i>tank</span><span><i style="background:var(--series-2)"></i>flow</span><span><i style="background:var(--series-3)"></i>return</span><span><i class="b" style="background:var(--series-1);opacity:.3"></i> hot-water boost</span></p>
  <svg class="chart" id="chart" viewBox="0 0 600 200" role="img" aria-label="Tank, flow and return temperatures over time"></svg>
  <p class="dim small" id="chartnote"></p></div>
<div class="card"><h2>Energy by day</h2><div id="energy" class="small"></div></div>
<div class="card"><h2>Zones</h2>
  <p class="dim small">How many heating zones to show. Auto reads it from the heat pump; set 1 if it reports a second
  zone you do not have.</p>
  <div class="row seg"><label>Zones <select id="zn"><option value="auto">Auto</option><option value="1">1</option>
    <option value="2">2</option></select></label>
    <label>Zone 1 name <input id="zn1" maxlength="30" placeholder="Radiators"></label>
    <label>Zone 2 name <input id="zn2" maxlength="30" placeholder="Underfloor"></label>
    <button id="zsave" type="button">Save</button></div><p id="zmsg" class="dim small"></p></div>
<div class="card" data-setup><h2>Hot-water control</h2>
  <p class="dim small">Boost the hot water on spare solar and in cheap windows, sharing power with the car and battery
  through the planner. <b>Shadow</b> records what it would do and sends nothing to the heat pump. Space heating is
  never touched here.</p>
  <div class="row seg"><label>Mode <select id="cm"><option value="shadow">Shadow (log only)</option><option value="act">Act</option></select></label>
    <label><input type="checkbox" id="cb_solar"> Boost on spare solar</label>
    <label><input type="checkbox" id="cb_cheap"> Boost in cheap windows</label>
    <label><input type="checkbox" id="cb_pre"> Pre-heat the house in cheap windows (recorded only)</label></div>
  <h3>Whole-house temperature</h3>
  <p class="dim small">The air conditioners' room sensors (counted less while a unit is running: it senses its own air) and the
  Home Assistant temperature sensors you tick below. Each sensor keeps the room and floor Home Assistant gives it. Sensors in
  one room count as one room, so a room with three sensors does not outvote another. Use the correction to fix a sensor
  that reads warm or cold, or a whole floor that runs warm (upstairs). Pre-heat needs this.</p>
  <div id="housebox" class="small"></div>
  <div class="row seg"><label>House target °C <input id="h_t" type="number" step="0.5" min="10" max="26" style="width:5em"></label>
    <label>Pre-heat up to target + <input id="h_tol" type="number" step="0.5" min="0" max="4" style="width:5em"> °C</label>
    <label>Running unit counts <input id="h_rw" type="number" step="0.1" min="0.1" max="1" style="width:5em"></label></div>
  <details class="box"><summary>Sensor batteries and offline sensors</summary>
    <p class="dim small">A battery sensor on the same device as a temperature sensor is found automatically. You are told on your phone
    (ntfy) when a battery is low (once a week) or a sensor goes quiet (once a day). While a sensor is offline the whole-house temperature
    uses what it usually reads at that hour, marked estimated and counted at a reduced weight, until it has been gone too long.
    It needs a few days of readings first.</p>
    <div class="row seg"><label>Battery low at (%) <input id="sh_b" type="number" min="5" max="50" style="width:5em"></label>
      <label>Silent for (hours) before telling you <input id="sh_o" type="number" min="1" max="72" style="width:5em"></label>
      <label>Stand in for up to (hours) <input id="sh_m" type="number" min="0" max="336" style="width:5em"></label>
      <label>An estimate counts <input id="sh_w" type="number" step="0.1" min="0.1" max="1" style="width:5em"></label></div></details>
  <div id="picker" class="small"></div>
  <p><button id="pk_reload" type="button">Reload sensors from Home Assistant</button> <span id="pk_msg" class="dim small"></span></p>
  <div class="row seg"><label>Solar target °C <input id="c_pv" type="number" step="1" min="30" max="60" style="width:5em"></label>
    <label>Cheap target °C <input id="c_ch" type="number" step="1" min="30" max="60" style="width:5em"></label>
    <label>Comfort floor °C <input id="c_mn" type="number" step="1" min="30" max="60" style="width:5em"></label>
    <label>Compressor kW <input id="c_kw" type="number" step="0.1" min="0.5" max="8" style="width:5em"></label>
    <label>Min on (min) <input id="c_on" type="number" min="0" max="240" style="width:5em"></label>
    <label>Min off (min) <input id="c_off" type="number" min="0" max="240" style="width:5em"></label></div>
  <div class="row seg"><label>Quiet hours (no start or stop) <input id="c_q" placeholder="22:30-07:00" maxlength="11" style="width:9em"></label>
    <button id="csave" type="button">Save</button></div><p id="cmsg" class="dim small"></p>
  <h3>What it decided</h3><div id="decisions" class="small"></div></div>
<div class="card" data-setup><h2>What this heat pump reports</h2>
  <p class="dim small">The unit's own record with account and house details hidden, and which settings World Assistant
  can change. Read from the last poll, so it makes no extra MELCloud call.</p>
  <button id="cap" type="button">Show</button><pre id="capout" class="small" style="white-space:pre-wrap;max-height:320px;overflow:auto" hidden></pre></div>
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
const c1 = v => v == null ? null : v.toFixed(1) + '°C';

let data = null;
const cur = () => data && data.units.find(u => u.device === $('dev').value);
function cards() {
  const box = $('cards'); box.replaceChildren();
  for (const u of data.units) {
    const c = el('div', null, 'card');
    const head = el('div', null, 't');
    head.append(el('b', u.name));
    if (u.tank_c != null) head.append(el('span', u.tank_c.toFixed(1) + '°C', 'big'), el('span', 'tank', 'set'));
    if (u.forced_hot_water) head.append(el('span', 'heating water now', 'boost'));
    if (u.tank_target_c != null) head.append(el('span', 'target ' + u.tank_target_c.toFixed(0) + '°C', 'set'));
    c.append(head);
    const kwh = v => v != null ? v.toFixed(1) + ' kWh' : null;
    const cop = (out, inp) => (out != null && inp) ? (out / inp).toFixed(1) : null;
    const dt = u.detail || {};
    const tiles = [['Doing now', dt.status], ['Flow', c1(u.flow_c)], ['Return', c1(u.return_c)], ['Outside', c1(u.outdoor_c)],
      ['Compressor', dt.HeatPumpFrequency != null ? dt.HeatPumpFrequency + ' Hz' : null],
      ['Defrost', dt.DefrostMode ? 'Defrosting' : null], ['Fault', dt.HasError ? (dt.ErrorMessage || dt.ErrorCode || 'Yes') : null],
      ['Max tank', c1(dt.MaxTankTemperature)], ['Eco hot water', dt.EcoHotWater == null ? null : dt.EcoHotWater ? 'On' : 'Off'],
      ['Holiday mode', dt.HolidayMode ? 'On' : null], ['Power', u.power ? 'On' : 'Off'],
      ['Hot water today', kwh(u.water_in_kwh)], ['Heating today', kwh(u.heating_in_kwh)],
      ['Hot-water CoP', cop(u.water_out_kwh, u.water_in_kwh)], ['Heating CoP', cop(u.heating_out_kwh, u.heating_in_kwh)],
      ['Link', u.offline ? 'Offline' : 'Online']];
    const tb = el('div', null, 'tiles');
    tiles.filter(([, v]) => v != null).forEach(([k, v]) => { const d = el('div', null, 'tile'); d.append(el('div', k, 'k'), el('div', v, 'v')); tb.append(d); });
    c.append(tb);
    for (const z of (dt.zones || [])) {
      const zb = el('div', null, 'tiles'); zb.append(el('h3', z.name));
      [['Office sensor', c1(z.room_c)], ['Set to', c1(z.set_c)], ['Mode', z.mode], ['Flow target', c1(z.heat_flow_set_c)],
       ['Calling for heat', z.calling == null ? null : z.calling ? 'Yes' : 'No'], ['Stopped', z.prohibited ? 'Yes' : null]]
        .filter(([, v]) => v != null).forEach(([k, v]) => { const d = el('div', null, 'tile'); d.append(el('div', k, 'k'), el('div', v, 'v')); zb.append(d); });
      c.append(zb);
    }
    c.append(el('p', 'Reported ' + ago(u.at), 'dim small'));
    box.append(c);
  }
}
function chart(points) {
  const s = $('chart'); s.replaceChildren();
  const have = points.filter(p => p.tank_c != null);
  if (!have.length) { $('chartnote').textContent = 'No history yet.'; return; }
  const xs = points.map(p => new Date(p.at).getTime());
  const ys = points.flatMap(p => [p.tank_c, p.tank_target_c, p.flow_c, p.return_c].filter(v => v != null));
  const x0 = Math.min(...xs), x1 = Math.max(...xs), lo = Math.min(...ys), hi = Math.max(...ys);
  const pad = (hi - lo) * 0.1 || 1, YLO = lo - pad, YHI = hi + pad;
  const px = x => 40 + (x1 === x0 ? 0.5 : (x - x0) / (x1 - x0)) * 549, py = y => 188 - (y - YLO) / (YHI - YLO) * 176;
  for (let i = 0; i < points.length - 1; i++) {
    if (points[i].forced_hot_water) {
      const a = px(new Date(points[i].at).getTime()), b = px(new Date(points[i + 1].at).getTime());
      s.append(svg('rect', { x: a, y: 8, width: Math.max(1, b - a), height: 180, class: 'b' }));
    }
  }
  s.append(svg('line', { x1: 40, y1: 188, x2: 589, y2: 188, class: 'ax' }));
  const line = (field, cls) => {
    const pts = points.filter(p => p[field] != null);
    if (pts.length < 2) return;
    s.append(svg('path', { d: pts.map((p, i) => (i ? 'L' : 'M') + px(new Date(p.at).getTime()).toFixed(1) + ' ' + py(p[field]).toFixed(1)).join(' '), class: 'ln ' + cls }));
  };
  line('tank_c', 'tank'); line('tank_target_c', 'tgt'); line('flow_c', 'flow'); line('return_c', 'ret');
  const tx = (x, y, t, a) => { const e = svg('text', { x, y, 'text-anchor': a || 'start' }); e.textContent = t; s.append(e); };
  tx(2, 12, Math.round(hi) + '°'); tx(2, 186, Math.round(lo) + '°');
  const fmt = t => new Date(t).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
  tx(40, 199, fmt(x0)); tx(589, 199, fmt(x1), 'end');
  $('chartnote').textContent = points.length + ' readings.';
}
async function drawChart() {
  const u = cur(); if (!u) return;
  try { const r = await api('/v1/ecodan/history?device=' + encodeURIComponent(u.device) + '&days=' + $('days').value); chart(r.points); }
  catch (e) { $('chartnote').textContent = e.message; }
}
async function energy() {
  const u = cur(), box = $('energy'); box.replaceChildren(); if (!u) return;
  try {
    const r = await api('/v1/ecodan/energy?device=' + encodeURIComponent(u.device) + '&days=14');
    const t = el('table'); const h = el('tr'); ['Day', 'Hot water kWh', 'Heating kWh', 'CoP'].forEach(x => h.append(el('th', x))); t.append(h);
    r.days.slice().reverse().forEach(d => { const row = el('tr');
      [d.day, d.water_in_kwh == null ? '' : d.water_in_kwh.toFixed(1), d.heating_in_kwh == null ? '' : d.heating_in_kwh.toFixed(1), d.cop == null ? '' : d.cop].forEach(x => row.append(el('td', x))); t.append(row); });
    box.append(t);
  } catch (e) { box.textContent = e.message; }
}
async function zones() {
  try { const s = await api('/v1/ecodan/settings'); $('zn').value = s.zones; $('zn1').value = s.zone_names['1'] || ''; $('zn2').value = s.zone_names['2'] || ''; } catch (e) {}
}
$('zsave').onclick = async () => {
  try {
    const r = await fetch('/v1/ecodan/settings', { method: 'PUT', headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' },
      body: JSON.stringify({ zones: $('zn').value, zone_names: { '1': $('zn1').value, '2': $('zn2').value } }) });
    $('zmsg').textContent = r.ok ? 'Saved. It applies from the next reading (within ten minutes).' : 'Could not save.';
  } catch (e) { $('zmsg').textContent = e.message; }
};
$('cap').onclick = async () => {
  const o = $('capout'); try { const r = await api('/v1/ecodan/capabilities'); o.textContent = JSON.stringify(r.units, null, 2); o.hidden = false; } catch (e) { o.textContent = e.message; o.hidden = false; }
};
let PK = null, CUR = null;
const inp = (cls, val, w, type) => { const i = el('input'); i.className = cls; i.value = val == null ? '' : val; i.style.width = w; if (type) { i.type = type; i.step = '0.1'; } return i; };
async function picker() {
  const box = $('picker'); box.replaceChildren(el('div', 'Reading Home Assistant...', 'dim'));
  try { PK = await api('/v1/ecodan/sensors'); } catch (e) { box.textContent = e.message; return; }
  let HL = {}; try { HL = (await api('/v1/ecodan/sensors/health')).sensors || {}; } catch (e) { /* health is optional */ }
  box.replaceChildren();
  if (PK.error) box.append(el('div', PK.error, 'err'));
  const floors = [...new Set([...PK.sensors, ...PK.units].map(s => s.floor || ''))];
  for (const f of floors) {
    const head = el('div', null, 'row seg'); head.append(el('b', f || 'No floor set'));
    if (f) { const o = inp('fo', (PK.floor_offsets || {})[f] || 0, '4.5em', 'number'); o.dataset.floor = f; head.append(el('label', 'correction °C '), o); }
    box.append(head);
    for (const s of PK.sensors.filter(x => (x.floor || '') === f)) {
      const r = el('div', null, 'row seg'), t = el('input'); t.type = 'checkbox'; t.className = 'pk'; t.checked = s.ticked; t.dataset.entity = s.entity; t.dataset.name = s.name;
      const rm = inp('pk_area', s.area, '9em'), fl = inp('pk_floor', s.floor, '7em');
      const h = HL[s.entity], badge = h ? el('span', h.status === 'ok' ? h.say : h.say, h.status === 'ok' ? 'dim small' : 'err small') : el('span', '');
      r.append(t, el('span', s.name + (s.c != null ? '  ' + s.c + '°C' : '  (no reading)')), badge, el('label', ' room '), rm, el('label', ' floor '), fl,
        el('label', ' weight '), inp('pk_w', s.weight, '3.5em', 'number'), el('label', ' correction '), inp('pk_o', s.offset_c, '3.5em', 'number'));
      r.dataset.entity = s.entity; box.append(r);
    }
    for (const u of PK.units.filter(x => (x.floor || '') === f)) unitRow(box, u);
  }
  if (!PK.sensors.length && !PK.error) box.append(el('div', 'No temperature sensors found in Home Assistant.', 'dim'));
}
function unitRow(box, u) {
  const r = el('div', null, 'row seg');
  r.append(el('span', u.name + ' (air conditioner' + (u.c != null ? ', ' + u.c + '°C' : '') + ')'), el('label', ' room '), inp('un_area', u.area, '9em'), el('label', ' floor '), inp('un_floor', u.floor, '7em'));
  r.dataset.unit = u.id; box.append(r);
}
function picked() {
  if (!PK) return { house_sensors: CUR ? CUR.house_sensors : [], floor_offsets: CUR ? CUR.floor_offsets : {}, unit_rooms: CUR ? CUR.unit_rooms : {} };
  const rows = [...$('picker').querySelectorAll('div.row[data-entity]')];
  const house_sensors = rows.filter(r => r.querySelector('.pk').checked).map(r => ({ entity: r.dataset.entity, name: r.querySelector('.pk').dataset.name,
    weight: +r.querySelector('.pk_w').value || 1, offset_c: +r.querySelector('.pk_o').value || 0, area: r.querySelector('.pk_area').value.trim(), floor: r.querySelector('.pk_floor').value.trim() }));
  const floor_offsets = {}; $('picker').querySelectorAll('input.fo').forEach(i => { if (+i.value) floor_offsets[i.dataset.floor] = +i.value; });
  const unit_rooms = {}; $('picker').querySelectorAll('div.row[data-unit]').forEach(r => { const a = r.querySelector('.un_area').value.trim(); if (a) unit_rooms[r.dataset.unit] = { area: a, floor: r.querySelector('.un_floor').value.trim() }; });
  return { house_sensors, floor_offsets, unit_rooms };
}
$('pk_reload').onclick = () => { PK = null; picker(); };
async function control() {
  try {
    const c = await api('/v1/ecodan/control'); $('cm').value = c.mode;
    $('cb_solar').checked = !!c.behaviours.solar_boost; $('cb_cheap').checked = !!c.behaviours.cheap_boost;
    $('cb_pre').checked = !!c.behaviours.preheat; $('h_t').value = c.house_target_c; $('h_tol').value = c.preheat_tolerance_c; $('h_rw').value = c.running_weight; $('sh_b').value = c.sensor_battery_low_pct; $('sh_o').value = c.sensor_offline_alert_h; $('sh_m').value = c.estimate_max_h; $('sh_w').value = c.estimate_weight;
    CUR = c; if (!PK) await picker();
    $('c_pv').value = c.pv_tank_c; $('c_ch').value = c.cheap_tank_c; $('c_mn').value = c.min_tank_c; $('c_kw').value = c.draw_kw;
    $('c_on').value = c.min_on_min; $('c_off').value = c.min_off_min;
    $('c_q').value = (c.quiet && c.quiet[0]) ? c.quiet[0].start + '-' + c.quiet[0].end : '';
    try {
      const h = await api('/v1/ecodan/house'), hb = $('housebox'); hb.replaceChildren();
      hb.append(el('div', h.c == null ? 'House temperature: not known (' + h.why + ')' : 'House temperature: ' + h.c.toFixed(1) + '°C (' + h.why + ')'));
      for (const f of h.floors || []) hb.append(el('div', '  ' + f.floor + ': ' + f.c.toFixed(1) + '°C (' + f.rooms + ' room' + (f.rooms === 1 ? '' : 's') + ')'));
      for (const u of h.used) hb.append(el('div', '  ' + (u.area ? u.area + ' · ' : '') + u.name + ' ' + u.c + '°C, counts ' + u.weight + (u.note ? ' (' + u.note + ')' : '')));
      for (const u of h.left_out) hb.append(el('div', '  left out: ' + u.name + ' (' + u.why + ')'));
    } catch (e) { $('housebox').textContent = e.message; }
    const d = (await api('/v1/ecodan/decisions?limit=12')).decisions, box = $('decisions'); box.replaceChildren();
    if (!d.length) box.textContent = 'Nothing yet: it decides every ten minutes.';
    for (const x of d) box.append(el('div', new Date(x.at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) + '  ' +
      x.intent + ' (' + x.reason + ')' + (x.acted ? ' - ' + x.acted : '')));
  } catch (e) { $('cmsg').textContent = e.message; }
}
$('csave').onclick = async () => {
  const q = $('c_q').value.trim().match(/^(\\d\\d:\\d\\d)-(\\d\\d:\\d\\d)$/);
  if ($('c_q').value.trim() && !q) { $('cmsg').textContent = 'Quiet hours look like 22:30-07:00.'; return; }
  try {
    const r = await fetch('/v1/ecodan/control', { method: 'PUT', headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode: $('cm').value, behaviours: { solar_boost: $('cb_solar').checked, cheap_boost: $('cb_cheap').checked, preheat: $('cb_pre').checked },
        house_target_c: +$('h_t').value, preheat_tolerance_c: +$('h_tol').value, running_weight: +$('h_rw').value,
        sensor_battery_low_pct: +$('sh_b').value, sensor_offline_alert_h: +$('sh_o').value, estimate_max_h: +$('sh_m').value, estimate_weight: +$('sh_w').value,
        ...picked(),
        pv_tank_c: +$('c_pv').value, cheap_tank_c: +$('c_ch').value, min_tank_c: +$('c_mn').value, draw_kw: +$('c_kw').value,
        min_on_min: +$('c_on').value, min_off_min: +$('c_off').value, quiet: q ? [{ days: [], start: q[1], end: q[2] }] : [] }) });
    $('cmsg').textContent = r.ok ? 'Saved.' : 'Could not save: ' + ((await r.json()).detail || r.status);
    if (r.ok) { PK = null; await picker(); }
  } catch (e) { $('cmsg').textContent = e.message; }
};
async function load() {
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  msg.textContent = '';
  try {
    data = await api('/v1/ecodan');
    const have = data.units.length > 0;
    $('none').hidden = have || data.configured; $('view').hidden = !have;
    if (!have) { if (data.configured) msg.textContent = 'Connected, but no heat pump has reported yet.'; return; }
    const keep = $('dev').value;
    $('dev').replaceChildren(...data.units.map(u => new Option(u.name, u.device)));
    if (keep && data.units.some(u => u.device === keep)) $('dev').value = keep;
    cards(); await drawChart(); await energy(); await zones(); await control();
  } catch (e) { msg.textContent = e.message; }
}
$('dev').onchange = () => { drawChart(); energy(); };
$('days').onchange = () => drawChart();
$('go').onclick = load;
load();
setInterval(() => { if (!document.hidden && data) load(); }, 60000);
</script></main></body></html>"""


@page_router.get("/ecodan", response_class=HTMLResponse, include_in_schema=False)
async def ecodan_page(request: Request) -> str:
    return themed(PAGE, "ecodan", request)
