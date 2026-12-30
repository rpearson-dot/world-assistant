"""The Energy flow page (/energyflow, Energy → Energy flow): sources flowing into where the energy went, as a Sankey
drawing over the last day, week or month, with the choice of data sources. Holds no data, calls
/v1/energyflow."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.modules.energyflow import overview
from app.pagestyle import themed

page_router = APIRouter()

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant energy flow</title>
<style>
/*BASE_CSS*/
.sankey { width: 100%; height: auto; } .sankey text { fill: currentColor; font-size: 12px; }
.sankey path.l { fill-opacity: .35; stroke: none; } .sankey rect.n { stroke: none; }
.sankey .solar { fill: var(--series-1); } .sankey .battery { fill: var(--series-2); } .sankey .grid { fill: var(--series-3); }
.sankey .t { fill: var(--dim); } .pick { display: grid; gap: 6px 14px; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); }
.pick label { display: block; font-size: 13px; } .pick select { width: 100%; }
/*OVERVIEW_CSS*/
</style></head><body><main>
<!--NAV-->
<h1>Energy flow</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary" type="button">Load</button></div>
<p id="msg" class="err"></p>
<!--OVERVIEW-->

<div class="card"><div class="row seg"><label>Over <select id="days"><option value="1">a day</option>
  <option value="7" selected>a week</option><option value="30">a month</option><option value="90">3 months</option></select></label></div>
  <div class="say" id="say"></div>
  <svg class="sankey" id="sk" viewBox="0 0 640 320" role="img" aria-label="Energy sources flowing into where it was used"></svg>
  <p class="dim small" id="note"></p></div>

<details class="card" data-setup><summary>Which data sources</summary>
  <p class="dim small">Where each part's energy comes from. By default World Assistant's own records: the inverter for
  solar, grid in, grid out, battery in, battery out and the house (one inverter feeds all six, so leave them all on
  it), the charger for the car and the Ecodan for the heat pump. Choose a Home Assistant
  energy statistic (a running kWh total) to use that instead, or "not used" to leave a part out. With no house figure,
  the house use is worked out from the others.</p>
  <div id="parts" class="dim small"></div>
  <div class="pick" id="pick"></div>
  <div class="bar"><button id="save" class="primary" type="button">Save</button> <span id="smsg" class="dim small"></span></div></details>

<script>
const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
async function api(path, opts) {
  const r = await fetch(path, { ...(opts || {}), headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' } });
  if (!r.ok) { let d = r.status; try { d = (await r.json()).detail; } catch (e) {} throw new Error(typeof d === 'string' ? d : JSON.stringify(d)); }
  return r.json();
}
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
const NS = 'http://www.w3.org/2000/svg', svg = (t, a) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); return e; };
const LABEL = { solar: 'Solar', battery: 'Battery', grid: 'Grid', house: 'House', car: 'Car', heat_pump: 'Heat pump', export: 'Export' };
const PARTS = { solar: 'Solar generation', grid_import: 'Grid import', grid_export: 'Grid export', battery_charge: 'Battery charging',
  battery_discharge: 'Battery discharging', load: 'Whole-house use', car: 'Car charger', heat_pump: 'Heat pump' };

function draw(r) {
  const s = $('sk'); s.replaceChildren();
  const links = r.links || [];
  if (!links.length) { $('note').textContent = r.not_set_up || 'No flow recorded yet: the first reading is taken within the hour.'; return; }
  const srcs = ['solar', 'battery', 'grid'].filter(k => r.sources[k] > 0), tgts = ['house', 'car', 'heat_pump', 'battery', 'export'].filter(k => r.targets[k] > 0);
  const total = Math.max(srcs.reduce((a, k) => a + r.sources[k], 0), tgts.reduce((a, k) => a + r.targets[k], 0));
  const H = 280, gap = 14, top = 16, scale = (H - gap * Math.max(srcs.length, tgts.length)) / total;
  const place = (keys, vals) => { let y = top; const m = {}; keys.forEach(k => { const h = Math.max(2, vals[k] * scale); m[k] = { y, h, used: 0 }; y += h + gap; }); return m; };
  const L = place(srcs, r.sources), R = place(tgts, r.targets), xl = 120, xr = 520, w = 14;
  links.forEach(k => {
    const a = L[k.source], b = R[k.target]; if (!a || !b) return;
    const h = Math.max(1, k.kwh * scale), y1 = a.y + a.used, y2 = b.y + b.used; a.used += h; b.used += h;
    const mid = (xl + w + xr) / 2;
    const p = svg('path', { class: 'l ' + k.source, d: `M${xl + w},${y1} C${mid},${y1} ${mid},${y2} ${xr},${y2} L${xr},${y2 + h} C${mid},${y2 + h} ${mid},${y1 + h} ${xl + w},${y1 + h} Z` });
    const t = svg('title', {}); t.textContent = LABEL[k.source] + ' → ' + LABEL[k.target] + ': ' + k.kwh.toFixed(1) + ' kWh'; p.append(t); s.append(p);
  });
  const node = (m, key, x, anchor, val, cls) => {
    s.append(svg('rect', { class: 'n ' + (cls || ''), x, y: m.y, width: w, height: m.h, fill: cls ? '' : 'currentColor', 'fill-opacity': cls ? 1 : .55 }));
    const tx = svg('text', { x: anchor === 'end' ? x - 6 : x + w + 6, y: m.y + m.h / 2 + 4, 'text-anchor': anchor });
    tx.textContent = LABEL[key] + '  ' + val.toFixed(1) + ' kWh'; s.append(tx);
  };
  srcs.forEach(k => node(L[k], k, xl, 'end', r.sources[k], k));
  tgts.forEach(k => node(R[k], k, xr, 'start', r.targets[k]));
  $('note').textContent = r.hours + ' hours of readings. Energy is shared out hour by hour (solar serves the house first, then the battery, then export), so flows that crossed within one hour are netted.';
}
async function pick(r) {
  const box = $('pick'); box.replaceChildren();
  let list = [];
  try { list = (await api('/v1/energyflow/statistics')).statistics; } catch (e) { $('smsg').textContent = e.message; }
  Object.keys(PARTS).forEach(key => {
    const lab = el('label', PARTS[key]), sel = document.createElement('select'); sel.dataset.key = key;
    const own = (r.defaults || {})[key];
    sel.append(new Option(own ? 'World Assistant: ' + own : '(not used)', ''));
    if (own) sel.append(new Option('(not used)', 'none'));
    const cur = (r.statistics || {})[key] || '';
    list.forEach(x => sel.append(new Option('Home Assistant: ' + x.name + ' — ' + x.id, x.id)));
    if (cur && cur !== 'none' && !list.some(x => x.id === cur)) sel.append(new Option(cur, cur));
    sel.value = cur; lab.append(sel); box.append(lab);
  });
}
/*OVERVIEW_JS*/
async function load() {
  pictures();
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  msg.textContent = '';
  try {
    const r = await api('/v1/energyflow?days=' + $('days').value);
    $('say').textContent = r.set_up ? r.text : (r.not_set_up || '');
    draw(r);
    if (!$('pick').children.length) await pick(r);
    try {
      const p = (await api('/v1/energyflow/parts?days=' + $('days').value)).parts, box = $('parts'); box.replaceChildren();
      Object.keys(PARTS).forEach(k => { const x = p[k] || {};
        box.append(el('div', PARTS[k] + ': ' + (!x.source ? 'not used' : x.hours ? x.hours + ' hours, ' + x.kwh + ' kWh' : 'nothing recorded' + (x.why ? ' - ' + x.why : ''))));
      });
    } catch (e) {}
  } catch (e) { msg.textContent = e.message; }
}
$('save').onclick = async () => {
  const statistics = {}; document.querySelectorAll('#pick select').forEach(s => statistics[s.dataset.key] = s.value);
  try { await api('/v1/energyflow/settings', { method: 'PUT', body: JSON.stringify({ statistics }) });
    await api('/v1/energyflow/refresh', { method: 'POST' }); $('smsg').textContent = 'Saved; reading the sources now.'; await load(); }
  catch (e) { $('smsg').textContent = e.message; }
};
$('days').onchange = $('go').onclick = load;
load();
</script></main></body></html>"""


@page_router.get("/energyflow", response_class=HTMLResponse, include_in_schema=False)
async def energyflow_page(request: Request) -> str:
    return themed(
        PAGE.replace("/*OVERVIEW_CSS*/", overview.CSS)
        .replace("<!--OVERVIEW-->", overview.HTML)
        .replace("/*OVERVIEW_JS*/", overview.JS),
        "energyflow",
        request,
    )
