"""The Energy flow page's pictures: a live drawing of where energy comes from, where it is kept and what uses it (now,
or as planned for the next cheap window), then today by the hour and the last two weeks. Markup, styles and script only;
the data comes from /v1/planner/live and /v1/energyflow/history and is put on the page as text and drawing attributes."""

HTML = """
<div class="card"><div class="row seg" id="fv"><button type="button" data-v="now" class="primary">Now</button><button type="button" data-v="next">Next planned</button><button type="button" data-v="tomorrow">Tomorrow 12:00</button></div>
  <div class="cols3 dim small"><span>Where it comes from</span><span>Where it is kept</span><span>What uses it</span></div>
  <svg id="fl" class="fl" viewBox="0 0 1200 680" role="img" aria-label="Energy flowing from sources through stores to uses"></svg>
  <p class="say" id="fsay"></p><p class="dim small" id="fnote"></p></div>
<div class="card"><h2>Today, hour by hour</h2><svg id="hr" class="hist" viewBox="0 0 720 190" role="img" aria-label="Where the house's power came from each hour today"></svg>
  <p class="dim small key"><span class="k solar">solar</span><span class="k battery">battery</span><span class="k mains">grid</span></p></div>
<div class="card"><h2>The last two weeks: where the power came from</h2><svg id="dy" class="hist" viewBox="0 0 720 190" role="img" aria-label="Share of the house's power from solar, battery and grid, by day"></svg>
  <p class="dim small key"><span class="k solar">solar</span><span class="k battery">battery</span><span class="k mains">grid</span></p></div>
"""

CSS = """
.cols3 { display: grid; grid-template-columns: repeat(3, 1fr); text-transform: uppercase; letter-spacing: .08em; margin-top: 8px; } .cols3 span:nth-child(2) { text-align: center; } .cols3 span:nth-child(3) { text-align: right; }
.fl { width: 100%; height: auto; } .fl text { fill: currentColor; font-size: 13px; } .fl .dimt { fill: var(--dim); font-size: 12px; } .fl .b { font-weight: 700; }
.hist { width: 100%; height: auto; } .hist text { fill: var(--dim); font-size: 11px; }
.key { display: flex; flex-wrap: wrap; gap: 4px 14px; } .key .k::before { content: ''; display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 5px; background: var(--c); }
.k.solar { --c: var(--series-6); } .k.battery { --c: var(--series-4); } .k.mains { --c: var(--series-11); }
"""

JS = """
const SC = { solar: 'var(--series-6)', grid: 'var(--series-11)', battery: 'var(--series-4)', car: 'var(--series-9)', water: 'var(--series-3)', heat: 'var(--series-7)', house: 'var(--series-9)', export: 'var(--series-11)' };
const hm = d => d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
const pence = p => (p >= 100 ? '£' + (p / 100).toFixed(2) : Math.round(p) + ' p');
const kw1 = v => (Math.round(v * 10) / 10).toString();
function flowState(live, view) {
  const n = live.now, inv = live.inverter, ef = live.efficiency, cop = n.hot_water_cop || 3, L = [], notes = [];
  const pct = (v, a, b) => v == null ? 0 : Math.max(0, Math.min(100, (v - a) / (b - a) * 100));
  const S = { bat: { name: 'House battery', now: n.battery_soc == null ? '–' : Math.round(n.battery_soc) + '%', pct: n.battery_soc || 0, l1: '', l2: '', eff: Math.round(ef.battery * 100) + '% kept round trip' + (ef.assumed.indexOf('battery') >= 0 ? ' (assumed)' : ' (measured)'), c: SC.battery },
    car: { name: 'Car', now: n.car_soc == null ? '–' : Math.round(n.car_soc) + '%', pct: n.car_soc || 0, tgt: n.car_target, l1: n.car_status || '', l2: '', eff: Math.round(ef.car * 100) + '% of grid power reaches it (assumed)', c: SC.car },
    hw: { name: 'Hot water', now: n.tank_c == null ? '–' : Math.round(n.tank_c) + '°', pct: pct(n.tank_c, 30, 65), tgt: n.tank_target_c == null ? null : pct(n.tank_target_c, 30, 65), l1: n.tank_target_c == null ? '' : 'target ' + Math.round(n.tank_target_c) + '°', l2: '', eff: 'Heat pump COP ' + cop + (n.hot_water_cop_measured ? ' (measured)' : ' (set)'), c: SC.water },
    ph: { name: 'House pre-heat', now: n.house_c == null ? '–' : n.house_c.toFixed(1) + '°', pct: pct(n.house_c, 12, 26), tgt: n.house_target_c == null ? null : pct(n.house_target_c, 12, 26), l1: n.house_target_c == null ? '' : 'target ' + n.house_target_c.toFixed(1) + '°', l2: n.outdoor_c == null ? '' : 'outside ' + n.outdoor_c.toFixed(1) + '°', eff: 'Heat pump COP ' + ((live.measured || {}).heating_cop || cop) + ((live.measured || {}).heating_cop ? ' (measured)' : ' (set)'), c: SC.heat } };
  const m = live.measured || {}, cut = x => (Math.round(x * 100) / 100);
  if (view === 'tomorrow') {
    const hrs = n.solar_tomorrow_hours, typ = m.typical_load_kw;
    if (!hrs) return { S, L, notes: ['There is no solar forecast for tomorrow yet.'], head: 'Tomorrow 12:00' };
    const pv = hrs[12] || 0, ld = typ ? typ[12] : 0, sh = Math.min(pv, ld), spare = Math.max(0, pv - sh);
    if (sh >= 0.05) L.push(['solar', 'house', sh]); if (spare >= 0.05) L.push(['solar', 'bat', spare]);
    return { S, L, pv, gi: 0, head: 'Tomorrow 12:00', notes: ['Forecast for 12:00 tomorrow: the panels make about ' + kw1(pv) + ' kW and the house typically uses ' + (typ ? kw1(ld) + ' kW at that hour (the last two weeks)' : 'an unknown amount (no history yet)') +
      '. The spare ' + kw1(spare) + ' kW would go to the battery first. The levels shown are as they are now.'] };
  }
  if (view === 'now') {
    if (!inv) return { S, L, notes: ['The inverter has not reported in the last 20 minutes, so the live flows are not shown. The stores above are the latest known.'], head: 'Now' };
    const pv = Math.max(0, inv.pv_w || 0) / 1000, ld = Math.max(0, inv.load_w || 0) / 1000, gi = Math.max(0, inv.grid_w || 0) / 1000;
    const bd = Math.max(0, inv.battery_w || 0) / 1000, bc = Math.max(0, -(inv.battery_w || 0)) / 1000;
    const sh = Math.min(pv, ld), sb = Math.min(bc, Math.max(0, pv - sh)), se = Math.max(0, pv - sh - sb), gb = Math.max(0, bc - sb), gl = Math.max(0, gi - gb);
    const car = Math.min(m.car_kw || 0, ld), hp = Math.min(m.heat_pump_kw || 0, Math.max(0, ld - car)), rest = Math.max(0, ld - car - hp);
    const hpTo = n.tank_c != null && n.tank_target_c != null && n.tank_c < n.tank_target_c - 0.5 ? 'hw' : 'ph';
    const pool = { solar: sh, bat: bd, grid: gl }, loads = { house: rest, car, [hpTo]: hp };
    Object.keys(pool).forEach(src => Object.keys(loads).forEach(dst => { const v = ld > 0 ? pool[src] * loads[dst] / ld : 0; if (v >= 0.05) L.push([src, dst, cut(v)]); }));
    if (se >= 0.05) L.push(['solar', 'export', se]); if (sb >= 0.05) L.push(['solar', 'bat', sb]); if (gb >= 0.05) L.push(['grid', 'bat', gb]);
    S.bat.l1 = bc >= 0.05 ? 'charging ' + kw1(bc) + ' kW' : bd >= 0.05 ? 'discharging ' + kw1(bd) + ' kW' : 'holding';
    if (car >= 0.05) S.car.l1 = 'charging ' + kw1(car) + ' kW';
    if (hp >= 0.05) { const c = m.hot_water_cop || cop; S[hpTo].l1 = 'heat pump on ' + kw1(hp) + ' kW'; S[hpTo].l2 = 'makes about ' + kw1(hp * c) + ' kW of heat'; }
    const parts = [];
    parts.push('The inverter reports the house using ' + kw1(ld) + ' kW in total');
    parts.push(m.car_kw != null ? 'the car is taking ' + kw1(car) + ' kW (from the charger)' : 'the car is not charging');
    parts.push(m.heat_pump_kw != null ? 'the heat pump about ' + kw1(hp) + ' kW (worked out from its meter counter, so approximate; sent to ' + (hpTo === 'hw' ? 'hot water' : 'the rooms') + ' by whether the tank is below target)' : 'the heat pump power is not known');
    return { S, L, head: 'Now', pv, gi, notes: [parts.join('; ') + '.'] };
  }
  const all = [];
  Object.values(live.days).forEach(d => d.shifts.forEach(s => { if (new Date(s.end) > new Date()) all.push(s); }));
  all.sort((a, b) => new Date(a.start) - new Date(b.start));
  if (!all.length) return { S, L, notes: [], head: 'Next planned', none: true };
  const first = new Date(all[0].start).getTime(), sel = all.filter(s => new Date(s.start).getTime() <= first + 12 * 3600e3);
  sel.forEach(s => { const draw = s.kw / (s.load === 'car' ? ef.car : 1), id = s.load === 'car' ? 'car' : s.load === 'water' ? 'hw' : null;
    if (!id) return; L.push(['grid', id, draw]);
    const st = S[id]; st.l1 = hm(new Date(s.start)) + ' to ' + hm(new Date(s.end)); st.l2 = s.kwh.toFixed(1) + ' kWh stored' + (id === 'car' ? ', ' + (s.kwh / ef.car).toFixed(1) + ' kWh bought' : '');
    notes.push(s.name + ' ' + hm(new Date(s.start)) + ' to ' + hm(new Date(s.end)) + ' at ' + s.pence.toFixed(1) + ' p, saving ' + pence(s.saving_p) + (id === 'car' ? '; charging losses are included, so ' + (s.kwh / ef.car).toFixed(1) + ' kWh is bought for ' + s.kwh.toFixed(1) + ' kWh stored.' : '.')); });
  return { S, L, notes, head: 'Next planned' };
}
function drawFlow(st) {
  const s = $('fl'); s.replaceChildren(); const k = 40, SX = 230, TX = 505, TW = 200, CX = 1000, SH = 130;
  const add = (tag, a, txt) => { const e = svg(tag, a); if (txt != null) e.textContent = txt; s.append(e); return e; };
  const src = { solar: [150, SC.solar, 'Solar'], grid: [330, SC.grid, 'Grid'] }, con = { house: [20, SC.house, 'House'], trips: [190, SC.car, 'Car trips'], shower: [360, SC.water, 'Hot water use'], rooms: [530, SC.heat, 'Rooms (heat)'], export: [620, SC.export, 'Export'] };
  const stores = { bat: 20, car: 190, hw: 360, ph: 530 }, pos = {}, sum = (i, j) => st.L.filter(x => x[j] === i).reduce((a, x) => a + x[2], 0);
  Object.keys(src).forEach(i => pos[i] = [SX, src[i][0], Math.max(sum(i, 0) * k, 24)]); Object.keys(con).forEach(i => pos[i] = [CX, con[i][0], Math.max(sum(i, 1) * k, 24)]); Object.keys(stores).forEach(i => pos[i] = [TX, stores[i], SH]);
  const out = {}, inn = {}; Object.keys(pos).forEach(i => { out[i] = 0; inn[i] = 0; });
  const cols = { solar: SC.solar, grid: SC.grid, bat: SC.battery, car: SC.car, hw: SC.water, ph: SC.heat }, back = [], front = [];
  st.L.forEach(([a, b, v]) => { const t = Math.max(v * k, 4), xa = pos[a][0] + (src[a] ? 14 : TW), xb = b in con ? CX : TX, ya = pos[a][1] + out[a], yb = pos[b][1] + inn[b], m = (xa + xb) / 2;
    out[a] += t; inn[b] += t; (src[a] && con[b] ? back : front).push({ d: 'M' + xa + ' ' + ya + ' C' + m + ' ' + ya + ' ' + m + ' ' + yb + ' ' + xb + ' ' + yb + ' L' + xb + ' ' + (yb + t) + ' C' + m + ' ' + (yb + t) + ' ' + m + ' ' + (ya + t) + ' ' + xa + ' ' + (ya + t) + ' Z', c: cols[a], x: m, y: (ya + yb) / 2 + t / 2, v }); });
  back.concat(front).forEach(p => { add('path', { d: p.d, fill: p.c, 'fill-opacity': .38 }); add('text', { x: p.x, y: p.y + 4, 'text-anchor': 'middle', class: 'b', stroke: 'var(--panel)', 'stroke-width': 4, 'paint-order': 'stroke' }, kw1(p.v) + ' kW'); });
  const tot = { solar: st.pv, grid: st.gi };
  Object.keys(src).forEach(i => { const [x, y, h] = pos[i]; add('rect', { x, y, width: 14, height: h, rx: 4, fill: src[i][1] });
    add('text', { x: x - 10, y: y + h / 2 - 2, 'text-anchor': 'end', class: 'b' }, src[i][2]); add('text', { x: x - 10, y: y + h / 2 + 14, 'text-anchor': 'end', class: 'dimt' }, kw1(sum(i, 0)) + ' kW'); });
  Object.keys(stores).forEach(i => { const q = st.S[i], y = stores[i];
    add('rect', { x: TX, y, width: TW, height: SH, rx: 16, fill: 'var(--panel)', stroke: q.c, 'stroke-width': 2 }); add('text', { x: TX + 14, y: y + 24, class: 'b' }, q.name); add('text', { x: TX + TW - 14, y: y + 24, 'text-anchor': 'end', class: 'b', fill: q.c }, q.now);
    add('rect', { x: TX + 14, y: y + 36, width: TW - 28, height: 10, rx: 5, fill: 'currentColor', 'fill-opacity': .12 }); add('rect', { x: TX + 14, y: y + 36, width: (TW - 28) * Math.max(0, Math.min(100, q.pct)) / 100, height: 10, rx: 5, fill: q.c });
    if (q.tgt != null) { const tx = TX + 14 + (TW - 28) * Math.max(0, Math.min(100, q.tgt)) / 100; add('line', { x1: tx, y1: y + 32, x2: tx, y2: y + 50, stroke: 'currentColor', 'stroke-width': 3, 'stroke-linecap': 'round' }); }
    add('text', { x: TX + 14, y: y + 68, class: 'dimt' }, q.l1); add('text', { x: TX + 14, y: y + 88, class: 'dimt' }, q.l2);
    add('rect', { x: TX + 14, y: y + 98, width: TW - 28, height: 24, rx: 12, fill: q.c, 'fill-opacity': .14 }); add('text', { x: TX + TW / 2, y: y + 114, 'text-anchor': 'middle', class: 'b', style: 'font-size:11px' }, q.eff); });
  Object.keys(con).forEach(i => { const [x, y, h] = pos[i], v = sum(i, 1); add('rect', { x, y, width: 14, height: h, rx: 4, fill: v > 0 ? con[i][1] : 'currentColor' });
    add('text', { x: x + 24, y: y + h / 2 - 2, class: 'b' }, con[i][2]); add('text', { x: x + 24, y: y + h / 2 + 14, class: 'dimt' }, v > 0 ? kw1(v) + ' kW' : 'idle'); });
}
async function flowView(view) {
  if (!WA.has('planner')) { $('fnote').textContent = 'The flow comes from the Planner module, which is off.'; return; }
  document.querySelectorAll('#fv button').forEach(b => b.classList.toggle('primary', b.dataset.v === view));
  try { const live = await api('/v1/planner/live'), st = flowState(live, view); drawFlow(st);
    $('fsay').textContent = st.none ? 'Nothing is planned to move in the next day or so (see the Planner page for why).' : '';
    $('fnote').textContent = (st.notes || []).join(' ') + ' Efficiencies marked assumed are typical figures; measured ones come from your own records over the last two to four weeks.';
  } catch (e) { $('fnote').textContent = 'The flow needs the Planner module: ' + e.message; }
}
function bars(id, rows, keys, max, label) {
  const s = $(id); s.replaceChildren(); const bw = 720 / rows.length;
  rows.forEach((r, i) => { let y = 160; keys.forEach(k => { const h = (r[k] || 0) / max * 150; if (h > 0) { s.append(svg('rect', { x: i * bw + 2, y: y - h, width: Math.max(2, bw - 4), height: h, fill: SC[k] })); y -= h; } });
    if (i % Math.ceil(rows.length / 8) === 0) { const t = svg('text', { x: i * bw + 2, y: 180 }); t.textContent = label(r); s.append(t); } });
}
async function history() {
  try { const h = await api('/v1/energyflow/history?days=14'), ks = ['grid', 'battery', 'solar'];
    const hrs = h.today.map(r => ({ ...r, s: r.hour })); const mx = Math.max(0.5, ...hrs.map(r => (r.solar || 0) + (r.battery || 0) + (r.grid || 0)));
    bars('hr', hrs, ks, mx, r => String(r.hour).padStart(2, '0') + ':00');
    bars('dy', h.days.map(d => ({ day: d.day, solar: d.share.solar, battery: d.share.battery, grid: d.share.grid })), ks, 100, r => r.day.slice(5));
  } catch (e) { $('fnote').textContent += ' History: ' + e.message; }
}
document.querySelectorAll('#fv button').forEach(b => b.onclick = () => flowView(b.dataset.v));
async function pictures() { await flowView('now'); await history(); }
"""
