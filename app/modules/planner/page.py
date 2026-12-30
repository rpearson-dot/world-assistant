"""The planner page (/planner, a tab of Energy): what World Assistant does with the car now and why, what charging cost
month by month, and how predictable evening demand is from the cold. The page holds no data and never builds HTML
from it."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.modules.planner import overview
from app.pagestyle import themed

page_router = APIRouter()

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant planner</title>
<style>
/*BASE_CSS*/
.big { font-size: 1.5em; font-weight: 650; } .big::first-letter { text-transform: uppercase; }
.pair { display: grid; gap: 10px; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); }
table.t { width: 100%; border-collapse: collapse; font-size: .9em; } table.t td, table.t th { padding: 4px 6px; border-bottom: 1px solid var(--line); text-align: left; }
.scatter { width: 100%; height: 220px; } .scatter circle { fill: var(--series-1); opacity: .75; } .scatter line.fit { stroke: var(--series-2); stroke-width: 2; }
.scatter line.ax { stroke: var(--line); } .scatter text { fill: var(--dim); font-size: 11px; }
.grid { display: grid; gap: 8px 12px; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); }
.grid label { display: grid; gap: 3px; min-width: 0; }
.grid input, .grid select { width: 100%; box-sizing: border-box; min-width: 0; }
.fset { border: 1px solid var(--line); border-radius: 12px; padding: 8px 12px 12px; margin: 0 0 12px; min-width: 0; }
.fset > legend { font-weight: 650; padding: 0 4px; }
.fset > .chk, .fset > .grid { margin-top: 4px; }
.chk { display: flex; gap: 7px; align-items: flex-start; }
.chk input { margin-top: 2px; flex: none; }
p.hint { margin: 7px 0 0; }
/*OVERVIEW_CSS*/
.fset > summary { font-weight: 650; cursor: pointer; padding: 2px 4px; }
</style></head><body><main>
<!--NAV-->
<h1>Planner</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary" type="button">Load</button></div>
<p id="msg" class="err"></p>
<!--OVERVIEW-->
<div class="card"><h2>Car charging</h2>
  <div><div class="dim">World Assistant's plan</div><div class="big" id="wa">–</div><div id="why"></div></div>
  <p class="dim small" id="mode"></p></div>
<div class="card"><h2>Sharing power between loads</h2>
  <p class="dim small">Shadow only: how World Assistant would share the power now between the car, the house battery and any other flexible load (hot water, air conditioning). Nothing here acts on its own.</p>
  <p id="lwin" class="say"></p><table class="t" id="loads"></table></div>
<div class="card"><h2>Month by month</h2><p id="sofar"></p><table class="t" id="months"></table>
  <p class="dim small">What charging the car really cost, and what it would have with the planner in charge: the same kWh
  bought at the times it said "charge", at the rates in force. Worked out on the 1st and sent to your phone. An estimate
  from five-minute readings of the car's power.</p></div>
<div class="card"><h2>How predictable are your evenings?</h2><p id="dsay">Loading…</p>
  <svg class="scatter" id="sc" viewBox="0 0 600 220" role="img" aria-label="Each evening's use against how cold it was"></svg>
  <p class="dim small">Each dot an evening: across, how cold (heating degree-hours below 15.5 °C); up, the kWh the house used.
  <span id="fitnote">The line is the best straight fit. R² is how much of the difference between evenings the cold explains.</span></p>
  <p id="tomorrow"></p></div>
<details class="card" data-setup><summary>Settings</summary>
<form id="f">
  <details class="fset"><summary>Evening demand (the house, not the car)</summary>
    <div class="grid">
      <label>House use statistic (kWh) <select id="demand_statistic"></select></label>
      <label>Days of history <input id="demand_days" type="number" min="14" max="365"></label>
      <label>Evening from (hour) <input id="evening_from" type="number" min="0" max="23"></label>
      <label>Evening to (hour) <input id="evening_to" type="number" min="1" max="24"></label>
    </div>
    <p class="dim small hint">How closely the house's evening use follows the cold. This section is about household electricity; it has nothing to do with charging the car.</p>
  </details>
  <details class="fset"><summary>Charging the car from spare solar</summary>
    <p class="dim small">Once the house battery is full and the panels are making more than the house is using, World Assistant can send the surplus to the <strong>car charger</strong>. The house battery below is read only as a signal — it is never charged or controlled here.</p>
    <div class="grid">
      <label>House battery level (entity) <input id="battery_entity" placeholder="sensor.office_inverter_battery_soc"></label>
      <label>Grid / export power (entity, W) <input id="grid_entity" placeholder="sensor.inverter_grid_power"></label>
      <label>Smallest saving worth moving a day's load for (pence) <input id="min_saving_p" type="number" min="0" max="5000"></label>
      <label>Start the car charging at export of (W) <input id="solar_start_w" type="number" min="500" max="20000"></label>
      <label>Keep the car charging while spare is at least (W) <input id="solar_stop_w" type="number" min="0" max="20000"></label>
    </div>
    <label class="chk"><input id="export_is_negative" type="checkbox"> <span>Export shows as a negative figure on the grid-power entity</span></label>
    <label class="chk"><input id="use_inverter" type="checkbox"> <span>Take the battery level and grid power from the <strong>inverter</strong> (the Inverter page) instead of these entities</span></label>
    <p class="dim small" id="invline"></p>
  </details>
  <details class="fset"><summary>Sharing power between loads</summary>
    <p class="dim small">The two limits, and how the car, battery and other loads share what is left. See the design in the project docs.</p>
    <div class="grid">
      <label>Inverter limit (kW) <input id="inverter_kw" type="number" step="0.1" min="0.1" max="50"></label>
      <label>Mains fuse (A) <input id="mains_fuse_a" type="number" min="16" max="200"></label>
      <label>Plan up to (% of the fuse) <input id="mains_margin_pct" type="number" min="10" max="100"></label>
      <label>Supply phases <input id="phases" type="number" min="1" max="3"></label>
      <label>Car charger draw (kW) <input id="car_kw" type="number" step="0.1" min="0.1" max="22"></label>
      <label>Weight: car <input id="weight_car" type="number" min="0" max="1000"></label>
      <label>Weight: house battery <input id="weight_battery" type="number" min="0" max="1000"></label>
      <label>Weight: hot water <input id="weight_water" type="number" min="0" max="1000"></label>
      <label>Weight: air conditioning <input id="weight_aircon" type="number" min="0" max="1000"></label>
      <label>The car counts as cold below (°C) <input id="cold_below_c" type="number" step="0.5" min="-20" max="30"></label>
      <label>Car priority tapers from (%) <input id="taper_from_soc" type="number" min="10" max="99"></label>
      <label>Car priority when warm (% of cold) <input id="warm_factor_pct" type="number" min="0" max="100"></label>
    </div>
  </details>
  <details class="fset"><summary>Control the car charger</summary>
    <label class="chk"><input id="act" type="checkbox"> <span>Let World Assistant start and stop the <strong>car charger</strong> itself</span></label>
    <p class="dim small hint">In Auto only, and only for a charger on World Assistant's OCPP. This controls the car's charger — never the house battery.</p>
  </details>
</form>
<p><button id="save" type="button">Save</button> <span id="saved" class="dim"></span></p></details>
<script>
const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
async function api(path, opts) {
  const r = await fetch(path, { ...(opts || {}), headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' } });
  if (!r.ok) { let d = r.status; try { d = (await r.json()).detail; } catch (e) {} throw new Error(typeof d === 'string' ? d : JSON.stringify(d)); }
  return r.json();
}
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
const when = s => new Date(s).toLocaleString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
const NS = 'http://www.w3.org/2000/svg', svg = (tag, at) => { const e = document.createElementNS(NS, tag); for (const k in at) e.setAttribute(k, at[k]); return e; };
const FIELDS = ['demand_statistic', 'demand_days', 'evening_from', 'evening_to', 'battery_entity', 'grid_entity', 'export_is_negative', 'solar_start_w', 'solar_stop_w', 'use_inverter', 'min_saving_p', 'act', 'inverter_kw', 'mains_fuse_a', 'mains_margin_pct', 'phases', 'car_kw', 'weight_car', 'weight_battery', 'weight_water', 'weight_aircon', 'cold_below_c', 'taper_from_soc', 'warm_factor_pct'];
function scatter(days, fit) {
  const s = $('sc'); s.replaceChildren(); if (!days.length) return;
  const xs = days.map(d => d.evening_degree_hours), ys = days.map(d => d.evening_kwh);
  const X = Math.max(...xs, 1), Y = Math.max(...ys, 1), px = x => 40 + x / X * 545, py = y => 200 - y / Y * 185;
  s.append(svg('line', { x1: 40, y1: 200, x2: 585, y2: 200, class: 'ax' }), svg('line', { x1: 40, y1: 15, x2: 40, y2: 200, class: 'ax' }));
  const tx = (x, y, t, a) => { const e = svg('text', { x, y, 'text-anchor': a || 'start' }); e.textContent = t; s.append(e); };
  tx(585, 215, Math.round(X) + ' degree-hours', 'end'); tx(4, 14, Y.toFixed(1) + ' kWh');
  if (fit && fit.enough) s.append(svg('line', { x1: px(0), y1: py(Math.max(0, fit.base_kwh)), x2: px(X), y2: py(Math.max(0, fit.base_kwh + fit.kwh_per_degree_hour * X)), class: 'fit' }));
  days.forEach(d => { const c = svg('circle', { cx: px(d.evening_degree_hours), cy: py(d.evening_kwh), r: 4 });
    const ti = svg('title', {}); ti.textContent = d.day + ': ' + d.evening_kwh + ' kWh, ' + d.evening_degree_hours + ' degree-hours'; c.append(ti); s.append(c); });
}
/*OVERVIEW_JS*/
async function load() {
  overview();
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  msg.textContent = '';
  try {
    const [c, st] = await Promise.all([api('/v1/planner/charging?days=7'), api('/v1/planner/settings')]);
    const l = c.latest;
    $('wa').textContent = l ? l.plan : 'no decision yet'; $('why').textContent = l ? l.why + ' (' + when(l.at) + ')' : 'The first comes within five minutes of the worker starting.';
    const iv = l && l.inputs && l.inputs.inverter;
    $('invline').textContent = !iv ? '' : typeof iv === 'string' ? 'Inverter: ' + iv + '.' :
      'Latest check: the inverter says battery ' + (iv.soc != null ? Math.round(iv.soc) + '%' : '–') + ', ' + (iv.export_w != null ? (iv.export_w >= 0 ? 'exporting ' : 'importing ') + Math.abs(Math.round(iv.export_w)) + ' W' : 'grid –') +
      '; Home Assistant says ' + (iv.ha_soc != null ? Math.round(iv.ha_soc) + '%' : '–') + ', ' + (iv.ha_export_w != null ? Math.round(iv.ha_export_w) + ' W exported' : 'no grid entity') + '. ' + (iv.used ? 'The inverter figures are being used.' : 'Not used yet: tick the box once they agree.');
    $('mode').textContent = (c.act ? 'World Assistant is acting on this (in Auto).' : 'Decide-only: World Assistant works out the plan but does not act — turn on "Control the car charger" in Settings to let it.') + (l && l.acted ? ' Last: ' + l.acted + '.' : '');
    FIELDS.forEach(k => { const e = $(k); if (!e || k === 'demand_statistic') return; if (e.type === 'checkbox') e.checked = !!st[k]; else e.value = st[k] ?? ''; });
    try {
      const lp = await api('/v1/planner/loads'), lt = $('loads'); lt.replaceChildren();
      $('lwin').textContent = 'Right now: ' + lp.window + (lp.extra_kw ? ', up to ' + lp.extra_kw + ' kW to spend' : ', nothing to spend beyond what loads must have') + '. House limit ' + lp.cap_kw + ' kW; the plan uses ' + lp.total_kw + ' kW' + (lp.temp_c != null ? '; outside ' + lp.temp_c + '°C' : '') + '.';
      const h = el('tr'); ['Load', 'Could use', 'Plan', 'Weight', 'Why'].forEach(x => h.append(el('th', x))); lt.append(h);
      lp.loads.forEach(x => { const r = el('tr'); [x.name + (x.enabled ? '' : ' (not enabled)'), x.wants_kw + ' kW', (x.duty > 0 && x.duty < 1 ? Math.round(x.duty * 100) + '% of the time' : x.kw + ' kW'), x.weight, x.reason + (x.why ? ' (' + x.why + ')' : '')].forEach(v => r.append(el('td', String(v)))); lt.append(r); });
    } catch (e) { $('lwin').textContent = 'Not available: ' + e.message; }
    const rv = await api('/v1/planner/reviews'), mt = $('months');
    $('sofar').textContent = rv.so_far.summary; mt.replaceChildren();
    if (rv.months.length) { const h = el('tr'); ['Month', 'Car kWh', 'Real', 'With the planner', 'Difference'].forEach(x => h.append(el('th', x))); mt.append(h);
      rv.months.forEach(m => { const r = el('tr'); [m.month, m.car_kwh, '£' + m.real_pounds.toFixed(2), '£' + m.planner_pounds.toFixed(2),
        (m.saving_pounds >= 0 ? '£' + m.saving_pounds.toFixed(2) + ' less' : '£' + (-m.saving_pounds).toFixed(2) + ' more')].forEach(x => r.append(el('td', String(x)))); mt.append(r); }); }
    const d = await api('/v1/planner/demand'), sel = $('demand_statistic');
    sel.replaceChildren(el('option', '(choose)')); sel.firstChild.value = '';
    (d.choices || []).forEach(o => { const e = el('option', o.name + ' (' + o.id + ')'); e.value = o.id; sel.append(e); });
    sel.value = d.statistic || st.demand_statistic || '';
    $('sc').hidden = !!d.error; if (d.error) { $('dsay').textContent = d.error; return; }
    const f = d.fit;
    $('fitnote').textContent = f.enough ? 'The line is the best straight fit. R² is how much of the difference between evenings the cold explains.' : 'No line yet: it appears once there are enough evenings to fit one.';
    $('dsay').textContent = !f.enough ? f.why : 'Evenings ' + d.window + ' are ' + f.verdict + ' from the cold (R² ' + f.r2 + ', over ' + f.days +
      ' evenings): about ' + f.base_kwh + ' kWh plus ' + f.kwh_per_degree_hour + ' kWh per degree-hour, give or take ' + f.spread_kwh + ' kWh.';
    scatter(d.days || [], f);
    $('tomorrow').textContent = d.tomorrow ? 'Tomorrow evening (' + d.tomorrow.degree_hours + ' degree-hours): likely ' + d.tomorrow.likely_kwh +
      ' kWh; 9 evenings in 10 under ' + d.tomorrow.nine_in_ten_kwh + ' kWh, and at least ' + d.tomorrow.at_least_kwh + ' kWh.' +
      (d.solar_tomorrow_kwh != null ? ' The panels should make about ' + d.solar_tomorrow_kwh.toFixed(1) + ' kWh tomorrow.' : '') : '';
  } catch (e) { msg.textContent = e.message; }
}
$('save').onclick = async () => {
  const body = {}; FIELDS.forEach(k => { const e = $(k); body[k] = e.type === 'checkbox' ? e.checked : e.type === 'number' ? Number(e.value) : e.value.trim(); });
  try { await api('/v1/planner/settings', { method: 'PUT', body: JSON.stringify(body) }); $('saved').textContent = 'Saved'; load(); }
  catch (e) { $('saved').textContent = e.message; }
};
$('go').onclick = load;
load();
</script></main></body></html>"""


@page_router.get("/planner", response_class=HTMLResponse, include_in_schema=False)
async def planner_page(request: Request) -> str:
    return themed(
        PAGE.replace("/*OVERVIEW_CSS*/", overview.CSS)
        .replace("<!--OVERVIEW-->", overview.HTML)
        .replace("/*OVERVIEW_JS*/", overview.JS),
        "planner",
        request,
    )
