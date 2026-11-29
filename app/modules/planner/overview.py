"""The planner page's picture: the stores as gauges, the rate, today and tomorrow, the next 48 hours, and the expected
saving by day, week, month and year. Markup, styles and script only; the data comes from /v1/planner/outlook and
/v1/planner/savings, and every value is put on the page as text or as drawing attributes, never as HTML."""

HTML = """
<div class="gauges" id="gauges"></div>
<div class="card" id="rates"></div>
<div class="pair2"><div class="card" id="d_today"></div><div class="card" id="d_tomorrow"></div></div>
<div class="card"><h2>The next 48 hours</h2><svg id="tl" class="tl" viewBox="0 0 1200 330" role="img" aria-label="The next 48 hours: price, solar forecast and when each load would run"></svg>
  <p class="dim small key"><span class="k free">free</span><span class="k cheap">cheap</span><span class="k std">standard</span><span class="k peak">peak</span><span class="k plan">planned</span><span>dashed: considered, not worth moving</span><span>hatched: quiet hours</span></p></div>
<div class="card"><h2>Expected saving</h2>
  <div class="row seg" id="sp"><button type="button" data-p="day">Day</button><button type="button" data-p="week">Week</button><button type="button" data-p="month" class="primary">Month</button><button type="button" data-p="year">Year</button></div>
  <div id="sv"></div>
  <p class="dim small">Anticipated from the prices and what each load needed, kept each day. It is not read from your bill, which remains the measure of what really happened.</p></div>
"""

CSS = """
.gauges { display: grid; gap: 12px; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); margin-bottom: 14px; }
.gauges .card { margin: 0; text-align: center; } .gauges h2 { margin-bottom: 4px; }
.gauges svg { width: 130px; height: 130px; } .gauges .ln { font-size: 13px; color: var(--dim); min-height: 18px; }
.pair2 { display: grid; gap: 12px; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); } .pair2 .card h3 { margin: 0 0 6px; color: inherit; font-size: 16px; }
.pair2 .shift { display: flex; gap: 10px; align-items: center; margin: 8px 0; } .pair2 .shift b { display: block; }
.pair2 .bolt { width: 38px; height: 38px; border-radius: 10px; display: grid; place-items: center; background: var(--series-1); color: var(--on-accent); font-weight: 700; flex: none; }
.tl { width: 100%; height: auto; } .tl text { fill: currentColor; font-size: 11px; } .tl .dimt { fill: var(--dim); }
.key { display: flex; flex-wrap: wrap; gap: 4px 14px; } .key .k::before { content: ''; display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 5px; background: var(--c); }
.k.free { --c: var(--series-2); } .k.cheap { --c: var(--series-1); } .k.std { --c: var(--series-6); } .k.peak { --c: var(--series-5); } .k.plan { --c: var(--series-1); }
#sp { margin-bottom: 8px; } #sv svg { width: 100%; height: 170px; } #sv .tot { font-size: 1.4em; font-weight: 650; }
"""

JS = """
const COL = { free: 'var(--series-2)', cheap: 'var(--series-1)', std: 'var(--series-6)', peak: 'var(--series-5)' };
const pence = p => (p >= 100 ? '£' + (p / 100).toFixed(2) : Math.round(p) + ' p');
const hm = d => d.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
function gauge(title, frac, centre, sub, color, tgt, lines) {
  const c = el('div', null, 'card'); c.append(el('h2', title));
  const s = svg('svg', { viewBox: '0 0 120 120', role: 'img', 'aria-label': title + ' ' + centre });
  const r = 46, C = 2 * Math.PI * r, f = Math.max(0, Math.min(1, frac == null ? 0 : frac));
  s.append(svg('circle', { cx: 60, cy: 60, r, fill: 'none', stroke: 'currentColor', 'stroke-opacity': .12, 'stroke-width': 12 }));
  if (frac != null) s.append(svg('circle', { cx: 60, cy: 60, r, fill: 'none', stroke: color, 'stroke-width': 12, 'stroke-linecap': 'round', 'stroke-dasharray': (C * f) + ' ' + C, transform: 'rotate(-90 60 60)' }));
  if (tgt != null) { const a = (Math.max(0, Math.min(1, tgt)) * 360 - 90) * Math.PI / 180;
    s.append(svg('line', { x1: 60 + (r - 9) * Math.cos(a), y1: 60 + (r - 9) * Math.sin(a), x2: 60 + (r + 9) * Math.cos(a), y2: 60 + (r + 9) * Math.sin(a), stroke: 'currentColor', 'stroke-width': 3, 'stroke-linecap': 'round' })); }
  const t = svg('text', { x: 60, y: 66, 'text-anchor': 'middle', 'font-size': 22, 'font-weight': 700, fill: 'currentColor' }); t.textContent = centre; s.append(t);
  if (sub) { const u = svg('text', { x: 60, y: 83, 'text-anchor': 'middle', 'font-size': 10, fill: 'currentColor', 'fill-opacity': .6 }); u.textContent = sub; s.append(u); }
  c.append(s); (lines || []).forEach(l => c.append(el('div', l, 'ln'))); return c;
}
function gauges(o) {
  const n = o.now, g = $('gauges'); g.replaceChildren();
  const num = (v, d) => v == null ? '–' : Number(v).toFixed(d == null ? 0 : d);
  g.append(gauge('House battery', n.battery_soc == null ? null : n.battery_soc / 100, num(n.battery_soc) + '%', 'charge', 'var(--series-4)', null, []));
  g.append(gauge('Car', n.car_soc == null ? null : n.car_soc / 100, num(n.car_soc) + '%', 'target ' + num(n.car_target) + '%', 'var(--series-9)', n.car_target / 100, [n.car_status || 'not known']));
  const tk = n.tank_c, tt = n.tank_target_c;
  g.append(gauge('Hot water', tk == null ? null : (tk - 30) / 35, tk == null ? '–' : num(tk) + '°', tt == null ? '' : 'target ' + num(tt) + '°', 'var(--series-3)', tt == null ? null : (tt - 30) / 35, []));
  const hc = n.house_c, ht = n.house_target_c;
  g.append(gauge('House', hc == null ? null : (hc - 12) / 14, hc == null ? '–' : num(hc, 1) + '°', ht == null ? '' : 'target ' + num(ht, 1) + '°', 'var(--series-7)', ht == null ? null : (ht - 12) / 14,
    [n.outdoor_c == null ? '' : 'outside ' + num(n.outdoor_c, 1) + '°']));
  const kwhT = n.solar_today_kwh, kwhM = n.solar_tomorrow_kwh;
  g.append(gauge('Solar', n.solar_power_now_w == null ? null : n.solar_power_now_w / 4000, n.solar_power_now_w == null ? '–' : num(n.solar_power_now_w / 1000, 1) + ' kW', 'forecast now', 'var(--series-6)', null,
    [kwhT == null ? '' : num(kwhT, 1) + ' kWh today', kwhM == null ? '' : num(kwhM, 1) + ' kWh tomorrow']));
}
function rates(o) {
  const c = $('rates'), r = o.now.rate; c.replaceChildren();
  if (!r) { c.append(el('span', 'No rate known yet.', 'dim')); return; }
  const nx = r.next;
  c.append(el('b', 'Rate now ' + r.pence.toFixed(1) + ' p'), el('span', ' (' + r.band + ')'));
  if (nx && nx.pence != null) c.append(el('span', '; next ' + nx.pence.toFixed(1) + ' p' + (nx.start ? ' from ' + hm(new Date(nx.start)) : '') + '.', 'dim'));
  if (o.now.evening_demand_kwh != null) c.append(el('span', ' Expected house use this evening: ' + Number(o.now.evening_demand_kwh).toFixed(1) + ' kWh.', 'dim'));
}
function day(box, label, d, idle) {
  box.replaceChildren(); const h = el('h3', label); box.append(h);
  const dim = (t) => box.append(el('p', t, 'dim'));
  if (d.worth) {
    h.append(el('span', ' saves about ' + pence(d.saving_p), 'pill'));
    d.shifts.forEach(s => { const row = el('div', null, 'shift'); row.append(el('span', '⚡', 'bolt'));
      const t = el('div'); t.append(el('b', s.name + ' ' + hm(new Date(s.start)) + ' to ' + hm(new Date(s.end))), el('span', s.kwh.toFixed(1) + ' kWh at ' + s.pence.toFixed(1) + ' p each, saving ' + pence(s.saving_p), 'dim')); row.append(t); box.append(row); });
  } else { h.append(el('span', ' nothing to move', 'pill')); box.append(el('p', d.reason || 'Nothing is expected to be worth moving.')); }
  const lines = idle.map(x => x.name + ' ' + x.why).join('; '); if (lines) dim(lines + '.');
}
function timeline(o) {
  const s = $('tl'); s.replaceChildren();
  const t0 = new Date(); t0.setHours(0, 0, 0, 0); const T0 = t0.getTime(), SPAN = 48 * 3600e3, L = 110, W = 1070;
  const X = t => L + (t - T0) / SPAN * W, add = (tag, a, txt) => { const e = svg(tag, a); if (txt != null) e.textContent = txt; s.append(e); return e; };
  const defs = svg('defs', {}); const pat = svg('pattern', { id: 'qh', width: 7, height: 7, patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(45)' });
  pat.append(svg('line', { x1: 0, y1: 0, x2: 0, y2: 7, stroke: 'currentColor', 'stroke-opacity': .25, 'stroke-width': 3 })); defs.append(pat); s.append(defs);
  for (let h = 0; h <= 48; h += 6) { add('line', { x1: X(T0 + h * 3600e3), y1: 22, x2: X(T0 + h * 3600e3), y2: 300, stroke: 'currentColor', 'stroke-opacity': h % 24 ? .1 : .3 });
    add('text', { x: X(T0 + h * 3600e3), y: 322, 'text-anchor': 'middle', class: 'dimt' }, String(h % 24).padStart(2, '0') + ':00'); }
  add('text', { x: L + 4, y: 14, 'font-weight': 700 }, 'Today'); add('text', { x: X(T0 + 24 * 3600e3) + 4, y: 14, 'font-weight': 700 }, 'Tomorrow');
  const lane = (y, name) => add('text', { x: 0, y: y + 22, 'font-weight': 600 }, name);
  lane(30, 'Price'); lane(88, 'Solar'); const lanes = ['car', 'water'].concat(Array.from(new Set(Object.values(o.days).flatMap(d => d.shifts.map(x => x.load)))).filter(x => x !== 'car' && x !== 'water'));
  const names = { car: 'Car', water: 'Hot water' }; const ys = {}; lanes.forEach((id, i) => { ys[id] = 190 + i * 40; lane(ys[id], names[id] || id); });
  const sl = o.slots || [], ps = sl.map(x => x.pence).filter(x => x > 0), lo = Math.min(...ps, 1e9), hi = Math.max(...ps, 0);
  const band = p => p <= 0.001 ? 'free' : hi - lo < 1 ? 'std' : p <= lo + (hi - lo) / 3 ? 'cheap' : p <= lo + 2 * (hi - lo) / 3 ? 'std' : 'peak';
  sl.forEach(x => { const a = new Date(x.start).getTime(), b = new Date(x.end).getTime(); const r = add('rect', { x: X(a), y: 30, width: Math.max(1, X(b) - X(a)), height: 30, fill: COL[band(x.pence)] });
    const ti = svg('title', {}); ti.textContent = hm(new Date(a)) + ': ' + x.pence.toFixed(1) + ' p'; r.append(ti); });
  const ph = (arr, off) => { if (!arr) return; const mx = Math.max(...arr, 0.1); const pts = arr.map((v, h) => [X(T0 + (off + h + .5) * 3600e3), 150 - v / mx * 52]);
    add('path', { d: 'M' + X(T0 + off * 3600e3) + ' 150 L' + pts.map(p => p.join(' ')).join(' L') + ' L' + X(T0 + (off + 24) * 3600e3) + ' 150 Z', fill: 'var(--series-6)', 'fill-opacity': .4, stroke: 'var(--series-6)', 'stroke-width': 2 }); };
  ph(o.now.solar_today_hours, 0); ph(o.now.solar_tomorrow_hours, 24);
  if (o.now.solar_today_kwh != null) add('text', { x: X(T0 + 12.5 * 3600e3), y: 84, 'text-anchor': 'middle', 'font-weight': 600 }, o.now.solar_today_kwh.toFixed(1) + ' kWh');
  if (o.now.solar_tomorrow_kwh != null) add('text', { x: X(T0 + 36.5 * 3600e3), y: 84, 'text-anchor': 'middle', 'font-weight': 600 }, o.now.solar_tomorrow_kwh.toFixed(1) + ' kWh');
  lanes.forEach(id => add('rect', { x: L, y: ys[id], width: W, height: 30, fill: 'none', stroke: 'currentColor', 'stroke-opacity': .15 }));
  Object.values(o.days).forEach(d => d.shifts.forEach(x => { const a = new Date(x.start).getTime(), b = new Date(x.end).getTime(), y = ys[x.load];
    add('rect', { x: X(a), y: y + 2, width: Math.max(4, X(b) - X(a)), height: 26, rx: 6, fill: 'var(--series-1)' });
    add('text', { x: X(b) + 6, y: y + 20 }, x.kwh.toFixed(1) + ' kWh · saves ' + pence(x.saving_p)); }));
  o.idle.forEach(x => { if (ys[x.id] != null) add('text', { x: L + 8, y: ys[x.id] + 20, class: 'dimt' }, x.name + ' ' + x.why); });
  const nx = X(Date.now()); add('line', { x1: nx, y1: 22, x2: nx, y2: 300, stroke: 'currentColor', 'stroke-width': 2 }); add('text', { x: nx, y: 320 - 0, 'text-anchor': 'middle', 'font-weight': 700 }, 'now');
}
async function savings(p) {
  const n = { day: 14, week: 12, month: 12, year: 5 }[p];
  document.querySelectorAll('#sp button').forEach(b => b.classList.toggle('primary', b.dataset.p === p));
  const box = $('sv'); box.replaceChildren();
  try {
    const r = await api('/v1/planner/savings?period=' + p + '&count=' + n), ser = r.series.slice().reverse();
    if (!ser.length) { box.append(el('p', 'Nothing kept yet: the planner records each day\\'s expected saving from now on.', 'dim')); return; }
    const tot = ser.reduce((a, x) => a + x.anticipated_p, 0), mx = Math.max(...ser.map(x => x.anticipated_p), 1);
    box.append(el('div', pence(tot) + ' expected over these ' + ser.length + ' ' + p + (ser.length === 1 ? '' : 's'), 'tot'));
    const s = svg('svg', { viewBox: '0 0 600 170', role: 'img', 'aria-label': 'Expected saving by ' + p }), bw = 600 / ser.length;
    ser.forEach((x, i) => { const h = x.anticipated_p / mx * 130, last = i === ser.length - 1;
      const b = svg('rect', { x: i * bw + 3, y: 140 - h, width: Math.max(2, bw - 6), height: Math.max(1, h), rx: 3, fill: last ? 'currentColor' : 'var(--series-1)' });
      const ti = svg('title', {}); ti.textContent = x.start + ': ' + pence(x.anticipated_p) + ' (' + x.kwh + ' kWh)'; b.append(ti); s.append(b); });
    const a = svg('text', { x: 0, y: 160, 'font-size': 11, fill: 'currentColor', 'fill-opacity': .6 }); a.textContent = ser[0].start; s.append(a);
    const z = svg('text', { x: 600, y: 160, 'text-anchor': 'end', 'font-size': 11, fill: 'currentColor', 'fill-opacity': .6 }); z.textContent = ser[ser.length - 1].start; s.append(z);
    box.append(s);
  } catch (e) { box.append(el('p', e.message, 'err')); }
}
document.querySelectorAll('#sp button').forEach(b => b.onclick = () => savings(b.dataset.p));
async function overview() {
  try { const o = await api('/v1/planner/outlook'); gauges(o); rates(o);
    day($('d_today'), 'Today', o.days.today, o.days.today.shifts.length ? [] : o.idle); day($('d_tomorrow'), 'Tomorrow', o.days.tomorrow, o.days.tomorrow.shifts.length ? [] : o.idle);
    timeline(o); await savings('month'); } catch (e) { msg.textContent = e.message; }
}
"""
