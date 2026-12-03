"""The Rooms page (/rooms, Inside → Rooms): heating and cooling and the rooms together. At the top the whole house (the thermostat,
the heat pump, the air conditioning), then Home Assistant's floors and rooms with each room's Automation switch, quiet
hours, target, air conditioners and radiator valves. Holds no data and never builds HTML from it."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

page_router = APIRouter()

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant rooms</title>
<style>
/*BASE_CSS*/
details.sec { border: 1px solid var(--line); border-radius: 14px; margin: 8px 0; background: var(--card); }
details.sec > summary { cursor: pointer; padding: 12px 16px; display: flex; flex-wrap: wrap; gap: 4px 14px; align-items: baseline; list-style: none; }
details.sec > summary::-webkit-details-marker { display: none; }
details.sec > summary::before { content: "\\25B8"; color: var(--dim); }
details.sec[open] > summary::before { content: "\\25BE"; }
details.sec .t { font-weight: 650; } details.sec .now { font-weight: 650; } details.sec .now.on { color: var(--accent); }
details.sec .sub { color: var(--dim); font-size: .9em; flex: 1 1 12em; }
details.sec .body { padding: 0 12px 12px; } details.sec iframe { width: 100%; border: 0; min-height: 200px; display: block; }
details.sec a.own { font-size: .85em; margin-left: auto; }
.floor h2 { margin: 10px 0 4px; }
.room { padding: 6px 0; border-top: 1px solid var(--line); }
.room .head, .item { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 12px; }
.room .nm { min-width: 9em; font-weight: 650; } .gone { opacity: .55; }
.rs { width: min(100%, 440px); margin: 4px 0 2px; font-size: 13px; }
.rs .st { color: var(--dim); font-size: 12px; margin-bottom: 2px; min-height: 1.2em; }
.rs .area { position: relative; height: 54px; user-select: none; touch-action: none; margin: 0 10px; }
.rs .trk { position: absolute; left: 0; right: 0; top: 30px; height: 8px; border-radius: 4px; background: var(--line); }
.rs .band { position: absolute; top: 30px; height: 8px; border-radius: 4px; background: var(--good); opacity: .55; }
.rs .now { position: absolute; top: 24px; width: 2px; height: 20px; background: var(--ink); }
.rs .hd { position: absolute; border-radius: 50%; margin-left: -9px; cursor: grab; background: var(--card); border: 2px solid var(--good); width: 18px; height: 18px; top: 25px; padding: 0; }
.rs .hd.tg { background: var(--accent); border-color: var(--card); width: 22px; height: 22px; margin-left: -11px; top: 23px; }
.rs .hd.dim { opacity: .45; }
.rs .lb { position: absolute; font-size: 12px; transform: translateX(-50%); white-space: nowrap; top: 8px; }
.rs .lb.tg { top: 0; font-weight: 650; color: var(--accent); } .rs .lb.rg { color: var(--good); }
.rs .scale { display: flex; justify-content: space-between; margin: 0 10px; color: var(--dim); font-size: 11px; }
.rs .acts { display: flex; gap: 6px; margin-top: 2px; } .rs .acts button { padding: 2px 8px; font-size: 12px; }
.room .set { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 10px; margin: 2px 0 0; font-size: 13px; }
.room .set label { display: inline-flex; align-items: center; gap: 4px; margin: 0; }
.room .set input { padding: 3px 6px; margin: 0; } .room .set button { padding: 3px 10px; }
.item { padding: 1px 0 1px 14px; font-size: 13px; color: var(--dim); } .item .nm2 { flex: 1 1 14em; }
.room.off .item, .room.off .set { opacity: .6; }
label.auto { display: inline-flex; gap: 6px; align-items: center; font-size: 13px; color: var(--dim); font-weight: 400; cursor: pointer; margin-left: auto; }
label.auto input { width: 34px; height: 18px; appearance: none; -webkit-appearance: none; border-radius: 999px; background: var(--line); position: relative; padding: 0; margin: 0; flex: none; transition: background .15s; }
label.auto input::after { content: ""; position: absolute; top: 2px; left: 2px; width: 14px; height: 14px; border-radius: 50%; background: var(--knob); box-shadow: 0 1px 2px var(--shadow); transition: left .15s; }
label.auto input:checked { background: var(--good); } label.auto input:checked::after { left: 18px; }
</style></head><body><main>
<!--NAV-->
<h1>Rooms</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary" type="button">Load</button>
<button id="sync" type="button">Update from Home Assistant</button></div>
<p id="msg" class="err"></p>
<div id="house"></div>
<div id="list"></div>
<div class="card" id="prebox" hidden><h2>Comfortable range</h2>
  <p class="dim small">A room with an air conditioner can have a comfortable range. Inside it, nothing happens. Just outside it,
  the unit only runs as part of energy shifting (cheap or spare power). Past the unit's own floor or ceiling (Air conditioning
  page) it runs whatever the cost. Bedrooms sleep best at 16 to 19°, and 26° is the usual overheating limit; living rooms 19 to 22°. Give a time and World Assistant also notes when it would have started to have the room in
  range by then, from how fast that room has warmed and cooled before. By default it only notes this: read the notes for a week or two, then switch the box on to let it start the units (once for each note; never in quiet hours or where Automation is off).</p>
  <label class="small"><input type="checkbox" id="preact"> Let it start the units</label> <span id="preactmsg" class="dim small"></span>
  <p id="prerates" class="dim small"></p><div id="prelog" class="dim small"></div></div>
<p class="dim small">Rooms and floors are copied from Home Assistant. Automation off: World Assistant never acts there on its
own (planning, load shifting, pre-heating, valve nudging). Manual control still works, and alerts and recordings carry on.
A room's switch covers everything in it; each item keeps its own. Quiet hours stop the plan starting or changing air
conditioners in a room (a unit's own win). Radiators ignore them: a noisy valve needs maintenance. Valves are set coarsely,
at most once an hour, from the room's own sensors; a valve in a room with no target is never set.</p>
<script>
const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
async function call(method, path, body) {
  const r = await fetch(path, { method, headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
  let d = {}; try { d = await r.json(); } catch (e) {}
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'Could not do that (' + r.status + ')');
  return d;
}
async function get(path) {
  const r = await fetch(path, { headers: { Authorization: 'Bearer ' + tok.value } });
  if (r.status === 404) return { off: true };
  if (!r.ok) throw new Error(path + ': HTTP ' + r.status);
  return r.json();
}
// An "Automation" slider: on = World Assistant may act on its own here. save(on) stores it; a failure puts it back.
function auto(on, save, note) {
  const l = el('label', null, 'auto'), c = el('input'); c.type = 'checkbox'; c.checked = on; l.append(c, el('span', 'Automation'));
  c.onchange = async () => { try { await save(c.checked); if (note) note.textContent = ''; } catch (e) { c.checked = !c.checked; if (note) note.textContent = e.message; else msg.textContent = e.message; } };
  return [l, c];
}
// the whole house: the thermostat, the heat pump and the air conditioning, each a section that opens its page inside it
const SECTIONS = [['nest', 'Heating', '/nest'], ['ecodan', 'Heat pump', '/ecodan'], ['aircon', 'Air conditioning', '/aircon']];
let opened = {};
try { opened = JSON.parse(localStorage.getItem('wa_climate_open') || '{}'); } catch (e) {}
const keep = () => { try { localStorage.setItem('wa_climate_open', JSON.stringify(opened)); } catch (e) {} };
const frames = {};
function section(id, title, path) {
  const d = el('details', null, 'sec'); d.id = 'sec-' + id;
  const s = el('summary'); s.append(el('span', title, 't'), el('span', '', 'now'), el('span', '', 'sub'));
  const own = el('a', 'Open on its own'); own.className = 'own'; own.href = path; own.onclick = e => e.stopPropagation();
  s.append(own); d.append(s);
  const body = el('div', null, 'body'); d.append(body);
  const open = () => { if (!frames[id]) { const f = el('iframe'); f.src = path + '?embed=1'; f.title = title; f.loading = 'lazy'; body.append(f); frames[id] = f; } };
  d.ontoggle = () => { opened[id] = d.open; keep(); if (d.open) open(); };
  if (opened[id]) { d.open = true; open(); }
  return d;
}
const say = (d, now, on, sub) => { const n = d.querySelector('.now'); n.textContent = now; n.className = 'now' + (on ? ' on' : ''); d.querySelector('.sub').textContent = sub || ''; };
addEventListener('message', e => {
  if (e.origin !== location.origin || !e.data || typeof e.data.wa_h !== 'number') return;
  for (const k in frames) if (frames[k].contentWindow === e.source) frames[k].style.height = Math.max(200, e.data.wa_h) + 'px';
});
async function house() {
  if (!$('house').children.length) { const c = el('div', null, 'card'); c.append(el('h2', 'Whole house')); for (const [id, title, path] of SECTIONS) c.append(section(id, title, path)); $('house').append(c); }
  const [nest, eco, ac] = await Promise.all([get('/v1/nest'), get('/v1/ecodan'), get('/v1/airstage')]);
  const n = $('sec-nest'), h = $('sec-ecodan'), a = $('sec-aircon');
  if (nest.off || nest.not_set_up) say(n, 'Set up', false, 'Nest thermostat');
  else { const t = (nest.thermostats || [])[0];
    if (!t) say(n, 'No reading', false, 'Nest thermostat');
    else say(n, t.hvac === 'HEATING' ? 'Heating now' : (t.ambient_c != null ? t.ambient_c.toFixed(1) + '°' : 'Idle'), t.hvac === 'HEATING',
      [t.name, t.ambient_c != null ? 'room ' + t.ambient_c.toFixed(1) + '°' : null, t.setpoint_c != null ? 'target ' + t.setpoint_c.toFixed(1) + '°' : null].filter(Boolean).join(' · ')); }
  if (eco.off || eco.not_set_up) say(h, 'Set up', false, 'Ecodan hot water');
  else { const u = (eco.units || [])[0];
    if (!u) say(h, 'No reading', false, 'Ecodan hot water');
    else say(h, u.tank_c != null ? 'Tank ' + u.tank_c.toFixed(1) + '°' : (u.offline ? 'Offline' : 'On'), !!u.forced_hot_water,
      [u.tank_target_c != null ? 'target ' + u.tank_target_c.toFixed(1) + '°' : null, u.forced_hot_water ? 'hot-water boost' : null, u.outdoor_c != null ? 'outside ' + u.outdoor_c.toFixed(0) + '°' : null].filter(Boolean).join(' · ')); }
  if (ac.off) say(a, 'Set up', false, 'Fujitsu Airstage');
  else { const units = ac.units || [], running = units.filter(u => u.state && u.state.power);
    say(a, units.length ? (running.length ? running.length + ' of ' + units.length + ' on' : 'All off') : 'No units', running.length > 0, units.map(u => u.name).join(', ')); }
}
function rangeSlider(o) {
  const MIN = 10, MAX = 32, S = { tg: o.target, lo: o.low, hi: o.high }, wrap = el('div', null, 'rs');
  const st = el('div', null, 'st'), area = el('div', null, 'area'), trk = el('div', null, 'trk'), band = el('div', null, 'band');
  const mk = (k, aria) => { const h = el('div', null, 'hd ' + k); h.setAttribute('role', 'slider'); h.tabIndex = 0; h.setAttribute('aria-label', aria); return h; };
  const lo = mk('lo', 'Comfortable minimum'), tg = mk('tg', 'Target'), hi = mk('hi', 'Comfortable maximum');
  const lbl = (k) => el('div', null, 'lb ' + k), llo = lbl('rg'), ltg = lbl('tg'), lhi = lbl('rg');
  const nowm = el('div', null, 'now'); nowm.hidden = o.now == null;
  area.append(trk, band, nowm, lo, tg, hi, llo, ltg, lhi);
  const scale = el('div', null, 'scale'); for (const t of ['10°', '16°', '22°', '28°', '32°']) scale.append(el('span', t));
  const acts = el('div', null, 'acts'), bRange = el('button', 'Add comfortable range'), bClear = el('button', 'No target');
  bRange.type = bClear.type = 'button'; acts.append(bClear); if (o.range) acts.prepend(bRange);
  wrap.append(st, area, scale, acts);
  const pct = v => (v - MIN) / (MAX - MIN) * 100, rnd = v => Math.round(v * 2) / 2, clamp = v => Math.min(MAX, Math.max(MIN, v));
  const ranged = () => S.lo != null && S.hi != null;
  function paint() {
    const r = ranged();
    tg.hidden = ltg.hidden = S.tg == null; lo.hidden = hi.hidden = llo.hidden = lhi.hidden = band.hidden = !r;
    if (S.tg != null) { tg.style.left = ltg.style.left = pct(S.tg) + '%'; ltg.textContent = S.tg.toFixed(1) + '°'; }
    if (r) {
      lo.style.left = llo.style.left = pct(S.lo) + '%'; hi.style.left = lhi.style.left = pct(S.hi) + '%';
      llo.textContent = S.lo.toFixed(1) + '°'; lhi.textContent = S.hi.toFixed(1) + '°';
      band.style.left = pct(S.lo) + '%'; band.style.width = (pct(S.hi) - pct(S.lo)) + '%';
    }
    if (o.now != null) nowm.style.left = pct(clamp(o.now)) + '%';
    bRange.textContent = r ? 'Remove range' : 'Add comfortable range'; bClear.hidden = S.tg == null;
    const nowTxt = o.now != null ? 'Room now ' + o.now.toFixed(1) + '°. ' : 'No room reading. ';
    st.textContent = S.tg == null && !r ? nowTxt + 'No target: drag the track to set one.'
      : !r ? nowTxt + (S.tg != null ? 'Target ' + S.tg.toFixed(1) + '°.' : '')
      : nowTxt + (o.now == null ? '' : o.now < S.lo ? 'Below the range: a unit would warm it.' : o.now > S.hi ? 'Above the range: a unit would cool it.' : 'Inside the range: nothing happens.');
  }
  function set(k, v) {
    v = clamp(rnd(v));
    if (k === 'tg') S.tg = ranged() ? Math.min(S.hi - 0.5, Math.max(S.lo + 0.5, v)) : v;
    if (k === 'lo') S.lo = Math.min(v, (S.tg == null ? MAX : S.tg) - 0.5);
    if (k === 'hi') S.hi = Math.max(v, (S.tg == null ? MIN : S.tg) + 0.5);
    paint();
  }
  function drag(h, k) {
    const move = e => { const b = area.getBoundingClientRect(); set(k, MIN + Math.min(1, Math.max(0, (e.clientX - b.left) / b.width)) * (MAX - MIN)); };
    h.addEventListener('pointerdown', e => { h.setPointerCapture(e.pointerId); h.style.cursor = 'grabbing'; h.addEventListener('pointermove', move); });
    h.addEventListener('pointerup', e => { h.releasePointerCapture(e.pointerId); h.style.cursor = ''; h.removeEventListener('pointermove', move); });
    h.addEventListener('keydown', e => { const d = e.key === 'ArrowRight' || e.key === 'ArrowUp' ? 0.5 : e.key === 'ArrowLeft' || e.key === 'ArrowDown' ? -0.5 : 0; if (d) { e.preventDefault(); set(k, S[k] + d); } });
  }
  drag(lo, 'lo'); drag(tg, 'tg'); drag(hi, 'hi');
  area.addEventListener('pointerdown', e => { if (e.target !== area && e.target !== trk && e.target !== band) return;
    const b = area.getBoundingClientRect(), v = rnd(MIN + Math.min(1, Math.max(0, (e.clientX - b.left) / b.width)) * (MAX - MIN)); if (S.tg == null) { S.tg = clamp(v); paint(); } });
  bRange.onclick = () => { if (ranged()) { S.lo = S.hi = null; } else { if (S.tg == null) S.tg = 21; S.lo = clamp(S.tg - 1.5); S.hi = clamp(S.tg + 1.5); } paint(); };
  bClear.onclick = () => { S.tg = null; S.lo = S.hi = null; paint(); };
  paint();
  return { el: wrap, get: () => ({ target: S.tg, low: ranged() ? S.lo : null, high: ranged() ? S.hi : null }) };
}
function draw(rs, vmap, loads) {
  const box = $('list'); box.replaceChildren();
  if (!rs.length) { box.append(el('p', 'No rooms yet. Press Update from Home Assistant.', 'dim')); return; }
  let floor = null, sec = null;
  const gone = rs.filter(x => x.merged_into), all = rs;
  rs = rs.filter(x => !x.merged_into);
  const merge = async (id, into) => { await call(into ? 'POST' : 'DELETE', '/v1/rooms/' + encodeURIComponent(id) + '/merge', into ? { into } : undefined); await load(); };
  for (const r of rs) {
    if (sec === null || r.floor !== floor) { floor = r.floor; sec = el('div', null, 'card floor'); sec.append(el('h2', floor || 'No floor')); box.append(sec); }
    const row = el('div', null, 'room' + (r.present ? '' : ' gone') + (r.automation === false ? ' off' : ''));
    const head = el('div', null, 'head'), note = el('span', '', 'dim small');
    head.append(el('span', r.name + (r.present ? '' : ' (no longer in Home Assistant)'), 'nm'));
    const [rl] = auto(r.automation !== false, async on => { await call('PUT', '/v1/rooms/' + encodeURIComponent(r.area_id), { automation: on }); row.classList.toggle('off', !on); }, note);
    head.append(note, rl); row.append(head);
    const q = (r.quiet && r.quiet[0]) || {};
    const a = el('input'); a.type = 'time'; a.value = q.start || '';
    const b = el('input'); b.type = 'time'; b.value = q.end || '';
    const save = el('button', 'Save'); save.type = 'button';
    const hasAc = (r.aircons || []).length > 0, rvn = vmap[r.area_id];
    const sl = rangeSlider({ target: r.target_c, low: hasAc ? r.comfort_low_c : null, high: hasAc ? r.comfort_high_c : null, range: hasAc, now: rvn && rvn.room_c != null ? Number(rvn.room_c) : null });
    const pb = el('input'); pb.type = 'time'; pb.value = r.comfort_by || '';
    save.onclick = async () => {
      note.textContent = '...';
      const v = sl.get(), body = { quiet_from: a.value || null, quiet_to: b.value || null, target_c: v.target };
      if (hasAc) { body.comfort_low_c = v.low; body.comfort_high_c = v.high; body.comfort_by = pb.value || null; }
      try { await call('PUT', '/v1/rooms/' + encodeURIComponent(r.area_id), body); note.textContent = 'Saved.'; } catch (e) { note.textContent = e.message; }
    };
    row.append(sl.el);
    const set = el('div', null, 'set');
    const la = el('label', 'Quiet from '); la.append(a); const lb = el('label', 'to '); lb.append(b);
    set.append(la, lb);
    if (hasAc) { const l3 = el('label', 'In range by '); l3.append(pb); set.append(l3); }
    set.append(save); row.append(set);
    for (const u of r.aircons || []) {
      const it = el('div', null, 'item'); it.append(el('span', 'Air conditioner: ' + u.name, 'nm2'));
      const on = ((loads.units || {})[u.id] || {}).automation !== false;
      const [ul] = auto(on, async v => {
        const cur = await call('GET', '/v1/airstage/loads'); const units = cur.units || {};
        units[u.id] = { ...(units[u.id] || {}), automation: v };
        await call('PUT', '/v1/airstage/loads', { units, groups: cur.groups || {} });
      }, note);
      it.append(ul); row.append(it);
    }
    const rv = vmap[r.area_id];
    if (rv) {
      const src = rv.sources || [], only = src.length && src.every(x => x.valve);
      const t = el('div', null, 'item');
      t.append(el('span', rv.room_c == null ? 'Room temperature: none. No sensor, so its valves are left alone.'
        : 'Room temperature: ' + rv.room_c + ' °C from ' + src.map(x => x.name).join(', ') + (only ? ' (the valve itself, which reads warm; a sensor in the room would be better)' : ''), 'nm2'));
      row.append(t);
      for (const v of rv.valves || []) {
        const line = el('div', null, 'item');
        const bits = [v.name + ': ' + (v.current_c != null ? 'reads ' + v.current_c + ' °C' : 'no reading') + (v.target_c != null ? ', set to ' + v.target_c + ' °C' : '')];
        if (v.battery_pct != null) bits.push('battery ' + Math.round(v.battery_pct) + '%' + (v.battery_low ? ' (low)' : ''));
        else if (v.battery_low) bits.push('battery low');
        bits.push(v.want_c != null ? 'would set to ' + v.want_c + ' °C: ' + v.why : v.why);
        line.append(el('span', 'Radiator valve - ' + bits.join('; '), 'nm2'));
        row.append(line);
      }
      const [vl] = auto(!!r.valves_automation, async on => { await call('PUT', '/v1/rooms/' + encodeURIComponent(r.area_id), { valves_automation: on }); }, note);
      const vh = el('div', null, 'item'); vh.append(el('span', 'Radiator valves', 'nm2'), vl); row.append(vh);
    }
    const mg = el('div', null, 'set'), ms = document.createElement('select'), mb = el('button', 'Merge'), mm = el('span', '', 'dim small');
    ms.append(el('option', 'Same room as...')); ms.firstChild.value = '';
    for (const o of rs) if (o.area_id !== r.area_id) { const op = el('option', o.name); op.value = o.area_id; ms.append(op); }
    mb.type = 'button'; ms.hidden = mb.hidden = rs.length < 2;
    mb.onclick = async () => { if (!ms.value) return; if (!confirm('Merge ' + r.name + ' into ' + ms.options[ms.selectedIndex].text + '? Its devices and sensors will count for that room. Home Assistant is not changed.')) return; try { await merge(r.area_id, ms.value); } catch (e) { mm.textContent = e.message; } };
    mg.append(ms, mb, mm); row.append(mg);
    sec.append(row);
  }
  if (gone.length) {
    const c = el('div', null, 'card floor'); c.append(el('h2', 'Merged rooms'));
    for (const g of gone) {
      const into = all.find(x => x.area_id === g.merged_into), line = el('div', null, 'item'), ub = el('button', 'Undo'); ub.type = 'button';
      ub.onclick = async () => { try { await merge(g.area_id, null); } catch (e) { msg.textContent = e.message; } };
      line.append(el('span', g.name + ' is part of ' + (into ? into.name : g.merged_into), 'nm2'), ub); c.append(line);
    }
    box.append(c);
  }
}
async function pre() {
  const d = await call('GET', '/v1/rooms/preheat'), box = $('prelog'); box.replaceChildren();
  const rt = Object.entries(d.rates || {}); $('prebox').hidden = !rt.length && !d.log.length;
  $('prerates').textContent = rt.length ? 'Rates: ' + rt.map(([u, v]) => { const f = x => x == null ? 'still learning' : x + '° an hour'; return u + ' warms ' + f(v.warm) + ', cools ' + f(v.cool); }).join('; ') : '';
  $('preact').checked = !!d.acting;
  d.log.forEach(x => box.append(el('div', new Date(x.at).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' }) + ' - ' + x.room + ': ' + x.note)));
  if (!d.log.length && rt.length) box.append(el('div', 'Nothing yet: set a room above.'));
}
$('preact').onchange = async e => { try { await call('PUT', '/v1/rooms/preheat/acting', { on: e.target.checked }); $('preactmsg').textContent = e.target.checked ? 'It will start units from the next note.' : 'Notes only.'; } catch (x) { e.target.checked = !e.target.checked; $('preactmsg').textContent = x.message; } };
async function load() {
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  msg.textContent = '';
  house().catch(e => msg.textContent = e.message);
  let vmap = {}, loads = {};
  try { for (const r of (await call('GET', '/v1/rooms/valves')).rooms) vmap[r.area_id] = r; } catch (e) {}
  try { loads = await call('GET', '/v1/airstage/loads'); } catch (e) {}
  try { draw((await call('GET', '/v1/rooms')).rooms, vmap, loads); } catch (e) { msg.textContent = e.message; }
  pre().catch(() => {});
}
$('go').onclick = load;
$('sync').onclick = async () => { msg.textContent = ''; try { await call('POST', '/v1/rooms/sync'); await load(); } catch (e) { msg.textContent = e.message; } };
load();
setInterval(() => { if (!document.hidden) house().catch(() => {}); }, 60000);
</script></main></body></html>"""


@page_router.get("/rooms", response_class=HTMLResponse, include_in_schema=False)
async def rooms_page(request: Request) -> str:
    return themed(PAGE, "rooms", request)
