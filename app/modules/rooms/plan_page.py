"""The Plan page (/rooms/plan, a tab of Rooms): each floor's plan with its rooms coloured by an overlay: heating (each room's
temperature against its target) or household jobs (Home and life: overdue, due today, coming up). Edit adds a floor's
picture (exported from a floor plan app) and draws each room on it as one or more rectangles. Holds no data and never
builds HTML from it."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

page_router = APIRouter()

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant plan</title>
<style>
/*BASE_CSS*/
.tools { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 0 0 10px; }
.tools .seg button.on { background: var(--accent); border-color: var(--accent); color: var(--on-accent); }
.tools label { display: inline-flex; gap: 6px; align-items: center; font-size: 14px; }
.stage { display: grid; grid-template-columns: minmax(0, 1fr) 260px; gap: 14px; align-items: start; }
@media (max-width: 760px) { .stage { grid-template-columns: 1fr; } }
.planwrap { position: relative; background: var(--card); border: 1px solid var(--line); border-radius: 14px; padding: 10px; }
.planbox { position: relative; margin: 0 auto; max-width: 100%; }
.planbox img { display: block; width: 100%; height: auto; user-select: none; -webkit-user-drag: none; }
.planbox svg { position: absolute; inset: 0; width: 100%; height: 100%; touch-action: none; }
.planbox svg.edit { cursor: crosshair; }
.shape { fill-opacity: .42; stroke-width: 2; cursor: pointer; vector-effect: non-scaling-stroke; }
.shape.sel { stroke-width: 4; fill-opacity: .6; }
.shape.free { fill-opacity: .12; stroke-dasharray: 6 4; }
.room { opacity: .45; } .room .shape { fill-opacity: 1; stroke: none; } .room.sel { opacity: .62; }
.outline { fill: none; stroke-width: 2; vector-effect: non-scaling-stroke; pointer-events: none; } .outline.sel { stroke-width: 4; }
.lbl { font: 600 13px system-ui, sans-serif; fill: var(--ink); paint-order: stroke; stroke: var(--card); stroke-width: 3px; pointer-events: none; }
.lbl.v { font-weight: 400; font-size: 12px; }
.side h3 { margin: 0 0 6px; color: var(--ink); font-size: 16px; }
.side .row { display: block; margin: 2px 0; }
.key { display: flex; flex-wrap: wrap; gap: 4px 12px; font-size: 12px; color: var(--dim); margin-top: 8px; }
.key i { display: inline-block; width: 12px; height: 12px; border-radius: 3px; margin-right: 5px; vertical-align: -2px; opacity: .7; }
.empty { padding: 40px 10px; text-align: center; color: var(--dim); }
.editbar { display: grid; gap: 8px; margin-top: 10px; }
.editbar .row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
</style></head><body><main>
<!--NAV-->
<h1>Plan</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary" type="button">Load</button></div>
<p id="msg" class="err"></p>
<div class="tools">
  <span class="seg" id="floors"></span>
  <label>Show <select id="overlay"><option value="heat">Heating</option><option value="jobs">Home and life jobs</option><option value="none">Just the rooms</option></select></label>
  <button id="editbtn" type="button">Edit</button>
</div>
<div class="stage">
  <div class="planwrap"><div class="planbox" id="box"><div class="empty" id="empty">Loading…</div></div>
    <div class="editbar" id="editbar" hidden>
      <div class="row"><label>Plan picture <input id="file" type="file" accept=".svg,.png,.jpg,.jpeg,.webp,image/*"></label>
        <label class="small"><input id="tidy" type="checkbox" checked> Remove door and window symbols (keep the walls and rooms)</label>
        <button id="delplan" type="button">Remove this floor's plan</button></div>
      <div class="row"><label>Room <select id="room"></select></label>
        <span class="dim small">Choose a room, then tap its area on the plan (found from the plan's walls). Where none was
        found, drag a rectangle over it.</span> <button id="findbtn" type="button">Find the rooms again</button></div>
      <div class="row"><button id="delshape" type="button">Delete the selected shape</button>
        <button id="save" type="button" class="primary">Save shapes</button><button id="cancel" type="button">Cancel</button>
        <span id="emsg" class="dim small"></span></div>
    </div>
  </div>
  <div class="card side" id="side"><p class="dim">Tap a room for its details.</p></div>
</div>
<div class="key" id="key"></div>
<p class="dim small">The picture is your floor plan app's export (SVG, PNG, JPEG or WebP) of one floor. Rooms are the ones
on the Rooms page (merged rooms count as one). Heating compares each room's temperature with its target, or its
comfortable range; jobs come from Home and life by room.</p>
<script>
const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg'), NS = 'http://www.w3.org/2000/svg';
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
async function call(method, path, body) {
  const r = await fetch(path, { method, headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
  if (r.status === 204) return null;
  let d = null; try { d = await r.json(); } catch (e) {}
  if (!r.ok) { let m = d && d.detail; if (Array.isArray(m)) m = m.map(x => x.msg).join('; '); const e = new Error(m || ('HTTP ' + r.status)); e.status = r.status; throw e; }
  return d;
}
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
function sv(tag, attrs) { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v); return e; }
const shade = n => getComputedStyle(document.documentElement).getPropertyValue('--' + n).trim();
let P = null, cur = null, ROOMS = {}, TEMP = {}, JOBS = null, editing = false, draft = [], sel = null, img = null;
const topOf = id => { const r = ROOMS[id]; return r && r.merged_into ? r.merged_into : id; };

function heatOf(id) {
  const r = ROOMS[topOf(id)] || {}, t = TEMP[topOf(id)];
  if (!t) return { c: 'line', v: 'no reading', why: 'No temperature reading in the last while.' };
  const c = t.room_c, tg = r.target_c, lo = r.comfort_low_c, hi = r.comfort_high_c;
  const words = c.toFixed(1) + '°';
  if (tg != null) { const d = c - tg;
    return { c: d < -1 ? 'series-1' : d > 1.5 ? 'warn' : 'good', v: words + ' / ' + tg + '°', why: 'Target ' + tg + '°; ' + (Math.abs(d) < 0.25 ? 'on target' : (d > 0 ? (d.toFixed(1) + '° above') : (-d).toFixed(1) + '° below')) + ' (' + t.from + ').' }; }
  if (lo != null && hi != null) return { c: c < lo ? 'series-1' : c > hi ? 'warn' : 'good', v: words, why: 'Comfortable ' + lo + '–' + hi + '° (' + t.from + ').' };
  return { c: c < 17 ? 'series-1' : c > 23 ? 'warn' : 'series-11', v: words, why: 'No target set (' + t.from + ').' };
}
function jobsOf(id) {
  if (!JOBS) return { c: 'line', v: '', why: 'Home and life is off or not reachable.' };
  const mine = JOBS.filter(j => j.active && j.room && topOf(j.room) === topOf(id) && j.status !== 'done');
  const n = s => mine.filter(j => j.status === s).length, o = n('overdue'), d = n('today'), s = n('soon');
  const v = o ? o + ' overdue' : d ? d + ' today' : s ? s + ' coming up' : 'clear';
  return { c: o ? 'bad' : d ? 'warn' : s ? 'series-1' : 'good', v, jobs: mine };
}
function look(id) { const o = $('overlay').value; return o === 'heat' ? heatOf(id) : o === 'jobs' ? jobsOf(id) : { c: 'series-3', v: '' }; }
function key() {
  const o = $('overlay').value, k = $('key'); k.replaceChildren();
  const items = o === 'heat' ? [['series-1', 'below target'], ['good', 'on target or in range'], ['warn', 'above'], ['line', 'no reading']]
    : o === 'jobs' ? [['bad', 'overdue'], ['warn', 'due today'], ['series-1', 'coming up'], ['good', 'clear']] : [];
  for (const [c, t] of items) { const s = el('span'), i = el('i'); i.style.background = shade(c); s.append(i, document.createTextNode(t)); k.append(s); }
}
function draw() {
  const box = $('box'); box.replaceChildren(); key();
  if (!cur) { box.append(el('div', 'empty', 'No floors yet: update the rooms from Home Assistant on the Rooms page.')); return; }
  if (!cur.image) { box.append(el('div', 'empty', editing ? 'Choose this floor\\'s plan picture below.' : 'No plan for this floor yet: Edit to add its picture.')); return; }
  box.style.width = 'min(100%, ' + Math.round(Math.max(320, innerHeight * 0.72) * cur.width / cur.height) + 'px)';  // the whole floor in view
  if (img) { const i = el('img'); i.src = img; i.alt = 'Plan of ' + cur.floor; box.append(i); }
  const svg = sv('svg', { viewBox: '0 0 ' + cur.width + ' ' + cur.height, preserveAspectRatio: 'none' });
  svg.setAttribute('class', editing ? 'edit' : '');
  const shapes = editing ? draft : cur.shapes;
  const byRoom = {};
  shapes.forEach((s, i) => { const k = s.area_id || ('?' + s.group); (byRoom[k] = byRoom[k] || []).push(i); });
  if (editing) shapes.forEach((s, i) => {  // each rectangle on its own, to pick and delete; a found area waits for its room
    const free = !s.area_id, L = free ? { c: 'dim' } : look(s.area_id), poly = sv('polygon', { points: s.points.map(p => p.join(',')).join(' ') });
    poly.setAttribute('class', 'shape' + (free ? ' free' : '') + (sel === i ? ' sel' : ''));
    poly.style.fill = shade(L.c); poly.style.stroke = 'none';  // the outline is drawn per room or found area, below
    poly.addEventListener('pointerdown', ev => { ev.stopPropagation(); const room = $('room').value;
      if (s.group != null && room) { for (const t of draft) if (t.group === s.group) t.area_id = room; $('emsg').textContent = 'Not saved yet.'; }
      sel = i; draw(); });
    svg.append(poly); });
  else for (const [a, idx] of Object.entries(byRoom)) {  // a room as one: no line where two of its rectangles meet
    const L = look(a), g = sv('g'), on = idx.includes(sel); g.setAttribute('class', 'room' + (on ? ' sel' : '')); g.style.fill = shade(L.c);
    for (const i of idx) { const poly = sv('polygon', { points: shapes[i].points.map(p => p.join(',')).join(' ') }); poly.setAttribute('class', 'shape');
      poly.addEventListener('pointerdown', ev => { ev.stopPropagation(); sel = i; detail(a); draw(); }); g.append(poly); }
    svg.append(g);
    const line = sv('path', { d: outline(idx.map(i => shapes[i].points)) }); line.setAttribute('class', 'outline' + (on ? ' sel' : '')); line.style.stroke = shade(L.c); svg.append(line);
  }
  if (editing) for (const [a, idx] of Object.entries(byRoom)) {  // each room or found area as one outline; the selected rectangle on its own
    const free = a.startsWith('?'), line = sv('path', { d: outline(idx.map(i => shapes[i].points)) });
    line.setAttribute('class', 'outline'); line.style.stroke = shade(free ? 'dim' : look(a).c); if (free) line.style.strokeDasharray = '6 4'; svg.append(line); }
  if (editing && sel != null && shapes[sel]) { const p = sv('polygon', { points: shapes[sel].points.map(q => q.join(',')).join(' ') });
    p.setAttribute('class', 'outline sel'); p.style.stroke = shade('ink'); svg.append(p); }
  for (const [a, idx] of Object.entries(byRoom)) {  // one label per room, in its biggest shape
    const s = idx.map(i => shapes[i]).sort((p, q) => area(q.points) - area(p.points))[0];
    const free = a.startsWith('?'), [cx, cy] = centre(s.points), r = ROOMS[a], L = free ? {} : look(a), k = cur.width / Math.max(1, box.clientWidth);  // plan units per screen pixel
    const t1 = sv('text', { x: cx, y: cy - 2 * k, 'text-anchor': 'middle' }); t1.setAttribute('class', 'lbl'); t1.style.fontSize = (13 * k) + 'px';
    t1.textContent = free ? 'Which room?' : r ? r.name : a;
    svg.append(t1);
    if (L.v) { const t2 = sv('text', { x: cx, y: cy + 13 * k, 'text-anchor': 'middle' }); t2.setAttribute('class', 'lbl v'); t2.style.fontSize = (12 * k) + 'px'; t2.textContent = L.v; svg.append(t2); }
  }
  if (editing) rubber(svg);
  box.append(svg);
}
function isRect(p) { return p.length === 4 && new Set(p.map(q => q[0])).size === 2 && new Set(p.map(q => q[1])).size === 2; }
function outline(polys) {  // the outside edge of a room's shapes: for rectangles, only the edges with the room on one side
  const rects = polys.filter(isRect), other = polys.filter(p => !isRect(p));
  let d = other.map(p => 'M' + p.map(q => q.join(',')).join('L') + 'Z').join('');
  if (!rects.length) return d;
  const xs = [...new Set(rects.flatMap(p => p.map(q => q[0])))].sort((a, b) => a - b), ys = [...new Set(rects.flatMap(p => p.map(q => q[1])))].sort((a, b) => a - b);
  const box = p => [Math.min(...p.map(q => q[0])), Math.min(...p.map(q => q[1])), Math.max(...p.map(q => q[0])), Math.max(...p.map(q => q[1]))];
  const B = rects.map(box), inside = (i, j) => { if (i < 0 || j < 0 || i >= xs.length - 1 || j >= ys.length - 1) return false;
    const cx = (xs[i] + xs[i + 1]) / 2, cy = (ys[j] + ys[j + 1]) / 2; return B.some(b => cx > b[0] && cx < b[2] && cy > b[1] && cy < b[3]); };
  for (let i = 0; i < xs.length - 1; i++) for (let j = 0; j < ys.length - 1; j++) { if (!inside(i, j)) continue;
    if (!inside(i, j - 1)) d += 'M' + xs[i] + ',' + ys[j] + 'H' + xs[i + 1];
    if (!inside(i, j + 1)) d += 'M' + xs[i] + ',' + ys[j + 1] + 'H' + xs[i + 1];
    if (!inside(i - 1, j)) d += 'M' + xs[i] + ',' + ys[j] + 'V' + ys[j + 1];
    if (!inside(i + 1, j)) d += 'M' + xs[i + 1] + ',' + ys[j] + 'V' + ys[j + 1]; }
  return d;
}
function area(p) { const xs = p.map(q => q[0]), ys = p.map(q => q[1]); return (Math.max(...xs) - Math.min(...xs)) * (Math.max(...ys) - Math.min(...ys)); }
function centre(p) { const xs = p.map(q => q[0]), ys = p.map(q => q[1]); return [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2]; }
function rubber(svg) {  // drag a rectangle for the chosen room
  let start = null, rect = null;
  const at = ev => { const b = svg.getBoundingClientRect(); return [Math.round((ev.clientX - b.left) / b.width * cur.width), Math.round((ev.clientY - b.top) / b.height * cur.height)]; };
  svg.addEventListener('pointerdown', ev => { if (!$('room').value) { $('emsg').textContent = 'Choose the room first.'; return; }
    start = at(ev); rect = sv('rect', { x: start[0], y: start[1], width: 0, height: 0 }); rect.setAttribute('class', 'shape'); rect.style.fill = shade('accent'); rect.style.stroke = shade('accent');
    svg.append(rect); svg.setPointerCapture(ev.pointerId); });
  svg.addEventListener('pointermove', ev => { if (!start) return; const p = at(ev);
    rect.setAttribute('x', Math.min(p[0], start[0])); rect.setAttribute('y', Math.min(p[1], start[1]));
    rect.setAttribute('width', Math.abs(p[0] - start[0])); rect.setAttribute('height', Math.abs(p[1] - start[1])); });
  svg.addEventListener('pointerup', ev => { if (!start) return; const p = at(ev), a = start; start = null;
    const x0 = Math.max(0, Math.min(a[0], p[0])), x1 = Math.min(cur.width, Math.max(a[0], p[0])), y0 = Math.max(0, Math.min(a[1], p[1])), y1 = Math.min(cur.height, Math.max(a[1], p[1]));
    if (x1 - x0 < 6 || y1 - y0 < 6) { draw(); return; }
    draft.push({ area_id: $('room').value, points: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]] }); sel = draft.length - 1; $('emsg').textContent = 'Not saved yet.'; draw(); });
}
function detail(id) {
  const d = $('side'); d.replaceChildren(); const r = ROOMS[topOf(id)];
  d.append(el('h3', null, r ? r.name : id));
  const H = heatOf(id); d.append(el('span', 'row', 'Temperature: ' + H.v)); if (H.why) d.append(el('span', 'row dim small', H.why));
  const J = jobsOf(id);
  if (JOBS) { d.append(el('span', 'row', 'Jobs: ' + J.v));
    for (const j of (J.jobs || []).slice(0, 8)) d.append(el('span', 'row dim small', j.title + ' (' + (j.status === 'overdue' ? 'overdue' : j.status === 'today' ? 'today' : 'due ' + j.due) + ')' + (j.now_for.length ? ' · ' + j.now_for.map(p => p.name).join(', ') : '')));
    const a = el('a', 'row small', 'Open in Home and life'); a.href = '/household'; d.append(a); }
  const b = el('a', 'row small', 'Open the Rooms page'); b.href = '/rooms'; d.append(b);
}
function floors() {
  const f = $('floors'); f.replaceChildren();
  for (const x of P.floors) { const b = el('button', cur && cur.floor === x.floor ? 'on' : '', x.floor); b.type = 'button'; b.onclick = () => pick(x.floor); f.append(b); }
}
async function pick(name) {
  cur = P.floors.find(x => x.floor === name) || P.floors[0] || null; sel = null;
  $('side').replaceChildren(el('p', 'dim', 'Tap a room for its details.')); img = null; editing = false; $('editbar').hidden = true; $('editbtn').textContent = 'Edit';
  try { localStorage.setItem('wa_plan_floor', cur ? cur.floor : ''); } catch (e) {}
  floors();
  if (cur && cur.image) { try { const r = await fetch('/v1/rooms/plans/' + encodeURIComponent(cur.floor) + '/image', { headers: { Authorization: 'Bearer ' + tok.value } });
    if (r.ok) img = URL.createObjectURL(await r.blob()); } catch (e) {} }
  roomsFor(); draw();
}
function roomsFor() { const s = $('room'); s.replaceChildren(el('option', null, 'Choose a room'));
  s.options[0].value = '';
  const list = cur ? cur.rooms.filter(r => !r.merged_into) : [];
  const others = Object.values(ROOMS).filter(r => !r.merged_into && !list.some(x => x.area_id === r.area_id));
  for (const r of list.concat(others)) s.append(Object.assign(el('option', null, r.name), { value: r.area_id })); }
async function load() {
  msg.textContent = '';
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  try {
    const [p, rs] = await Promise.all([call('GET', '/v1/rooms/plans'), call('GET', '/v1/rooms')]);
    P = p; ROOMS = {}; for (const r of rs.rooms) ROOMS[r.area_id] = r;
  } catch (e) { msg.textContent = e.message; return; }
  try { TEMP = (await call('GET', '/v1/rooms/temperatures')).rooms || {}; } catch (e) { TEMP = {}; }
  try { JOBS = (await call('GET', '/v1/household')).jobs; } catch (e) { JOBS = null; }
  $('overlay').querySelector('option[value=jobs]').hidden = !JOBS;
  let want = null; try { want = localStorage.getItem('wa_plan_floor'); } catch (e) {}
  await pick(cur ? cur.floor : want);
}
$('overlay').onchange = () => { draw(); if (sel != null && cur) { const s = (editing ? draft : cur.shapes)[sel]; if (s) detail(s.area_id); } };
$('editbtn').onclick = () => { if (!cur) return; editing = !editing; $('editbar').hidden = !editing; $('editbtn').textContent = editing ? 'Stop editing' : 'Edit';
  draft = cur.shapes.map(s => ({ area_id: s.area_id, points: s.points.map(p => p.slice()) })); sel = null; $('emsg').textContent = ''; draw(); };
$('cancel').onclick = () => { editing = false; $('editbar').hidden = true; $('editbtn').textContent = 'Edit'; sel = null; draw(); };
$('delshape').onclick = () => { if (sel == null) { $('emsg').textContent = 'Tap a shape first.'; return; } draft.splice(sel, 1); sel = null; $('emsg').textContent = 'Not saved yet.'; draw(); };
$('save').onclick = async () => { const keep = draft.filter(s => s.area_id).map(s => ({ area_id: s.area_id, points: s.points }));
  try { await call('PUT', '/v1/rooms/plans/' + encodeURIComponent(cur.floor) + '/shapes', { shapes: keep });
    cur.shapes = keep; const left = new Set(draft.filter(s => !s.area_id).map(s => s.group)).size;
    $('emsg').textContent = 'Saved.' + (left ? ' ' + left + ' area' + (left === 1 ? '' : 's') + ' not given a room (left off).' : ''); } catch (e) { $('emsg').textContent = e.message; } };
$('delplan').onclick = async () => { if (!cur || !cur.image || !confirm('Remove the plan of ' + cur.floor + ' and its room shapes?')) return;
  try { await call('DELETE', '/v1/rooms/plans/' + encodeURIComponent(cur.floor)); await load(); } catch (e) { $('emsg').textContent = e.message; } };
// A plan app draws walls in a strong colour, rooms in a pale tint, and doors, windows, furniture and the grid in grey.
// Tidying keeps only the first two: each pixel is a wall, a room or the background, and anything else (grey ink and its
// soft edges) takes whichever of room or background is nearest. Short breaks in a wall (where a junction marker was) are
// closed. Done here in the browser; what is uploaded is the tidied picture.
function tidy(img, w, h) {
  const cv = document.createElement('canvas'); cv.width = w; cv.height = h;
  const cx = cv.getContext('2d'); cx.drawImage(img, 0, 0, w, h);
  const id = cx.getImageData(0, 0, w, h), d = id.data, n = w * h, lab = new Uint8Array(n);  // 0 unknown, 1 room, 2 background, 3 wall
  const count = [new Map(), new Map(), new Map(), new Map()];
  for (let i = 0; i < n; i++) { const r = d[4 * i], g = d[4 * i + 1], b = d[4 * i + 2], hi = Math.max(r, g, b), lo = Math.min(r, g, b), s = hi - lo;
    const L = d[4 * i + 3] < 128 ? 2 : s > 60 ? 3 : s >= 12 && lo > 200 ? 1 : lo >= 246 ? 2 : 0; lab[i] = L;  // see-through is background
    if (L) { const k = (r << 16) | (g << 8) | b, m = count[L]; m.set(k, (m.get(k) || 0) + 1); } }
  const top = (m, dflt) => { let best = dflt, c = -1; for (const [k, v] of m) if (v > c) { c = v; best = k; } return best; };
  const col = [0, top(count[1], 0xe6f3fb), top(count[2], 0xffffff), top(count[3], 0x1c9cd6)];
  const near = new Uint8Array(n), q = new Int32Array(n); let qh = 0, qt = 0;  // nearest room or background, breadth first
  for (let i = 0; i < n; i++) if (lab[i] === 1 || lab[i] === 2) { near[i] = lab[i]; q[qt++] = i; }
  while (qh < qt) { const i = q[qh++], x = i % w;
    for (const j of [x > 0 ? i - 1 : -1, x < w - 1 ? i + 1 : -1, i - w, i + w]) if (j >= 0 && j < n && !near[j]) { near[j] = near[i]; q[qt++] = j; } }
  const wall = new Uint8Array(n); for (let i = 0; i < n; i++) wall[i] = lab[i] === 3 ? 1 : 0;
  // a break in a straight wall (a doorway, or where a junction marker was) is closed: a gap of up to GAP with a wall
  // running along the same line for RUN pixels on at least one side (so a wall meets the wall it runs into; a room's
  // width, between two walls that only cross the line, is never filled)
  const GAP = Math.max(12, Math.round(Math.max(w, h) / 12)), RUN = 6;
  const isW = (x, y) => x >= 0 && y >= 0 && x < w && y < h && wall[y * w + x] === 1;  // what is already mended counts
  const along = (x, y, dx, dy) => { for (let k = 0; k < RUN; k++) if (!isW(x + k * dx, y + k * dy)) return false; return true; };
  for (let pass = 0; pass < 2; pass++) {  // across, then down, twice: a junction marker can hide both walls
    for (let y = 0; y < h; y++) { let last = -1; for (let x = 0; x < w; x++) if (wall[y * w + x]) {
      if (last >= 0 && x - last > 1 && x - last <= GAP && (along(last, y, -1, 0) || along(x, y, 1, 0))) for (let k = last + 1; k < x; k++) wall[y * w + k] = 1; last = x; } }
    for (let x = 0; x < w; x++) { let last = -1; for (let y = 0; y < h; y++) if (wall[y * w + x]) {
      if (last >= 0 && y - last > 1 && y - last <= GAP && (along(x, last, 0, -1) || along(x, y, 0, 1))) for (let k = last + 1; k < y; k++) wall[k * w + x] = 1; last = y; } } }
  const cls = new Uint8Array(n);
  for (let i = 0; i < n; i++) { cls[i] = wall[i] ? 3 : (near[i] || 2); const c = col[cls[i]]; d[4 * i] = c >> 16; d[4 * i + 1] = (c >> 8) & 255; d[4 * i + 2] = c & 255; d[4 * i + 3] = 255; }
  cx.putImageData(id, 0, 0); return { data: cv.toDataURL('image/png'), cls };
}
// The rooms in a plan: each area of room colour closed in by walls, as rectangles (rows with the same runs make one
// rectangle), grown a pixel to meet the wall. Tiny ones (a cupboard, a gap) are left out.
function regions(cls, w, h) {
  const n = w * h, comp = new Int32Array(n).fill(-1), q = new Int32Array(n), out = [], min = Math.max(60, n * 0.002);
  for (let s = 0; s < n; s++) { if (cls[s] !== 1 || comp[s] >= 0) continue;
    const k = out.length; let qh = 0, qt = 0; q[qt++] = s; comp[s] = k; const cells = [];
    while (qh < qt) { const i = q[qh++], x = i % w; cells.push(i);
      for (const j of [x > 0 ? i - 1 : -1, x < w - 1 ? i + 1 : -1, i - w, i + w]) if (j >= 0 && j < n && cls[j] === 1 && comp[j] < 0) { comp[j] = k; q[qt++] = j; } }
    out.push(cells); }
  const rooms = [];
  out.forEach((cells, k) => { if (cells.length < min) return;
    let x0 = w, x1 = 0, y0 = h, y1 = 0; for (const i of cells) { const x = i % w, y = (i - x) / w; x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y); }
    if (Math.min(x1 - x0, y1 - y0) < 10 || cells.length < 0.3 * (x1 - x0 + 1) * (y1 - y0 + 1)) return;  // a sliver along a wall's soft edge
    const rows = new Map(); for (const i of cells) { const y = Math.floor(i / w); (rows.get(y) || rows.set(y, []).get(y)).push(i % w); }
    const runsOf = xs => { xs.sort((a, b) => a - b); const r = []; let a = xs[0], p = xs[0]; for (const x of xs.slice(1)) { if (x !== p + 1) { r.push([a, p]); a = x; } p = x; } r.push([a, p]); return r; };
    const ys = [...rows.keys()].sort((a, b) => a - b), rects = []; let open = [];
    for (const y of ys) { const runs = runsOf(rows.get(y)), next = [];
      for (const [a, b] of runs) { const o = open.find(t => t.a === a && t.b === b && t.y1 === y - 1); if (o) { o.y1 = y; next.push(o); } else next.push({ a, b, y0: y, y1: y }); }
      for (const o of open) if (!next.includes(o)) rects.push(o); open = next; }
    rects.push(...open);
    const big = rects.filter(r => (r.b - r.a + 1) * (r.y1 - r.y0 + 1) >= 12).map(r => [[r.a - 1, r.y0 - 1], [r.b + 2, r.y0 - 1], [r.b + 2, r.y1 + 2], [r.a - 1, r.y1 + 2]]
      .map(([x, y]) => [Math.max(0, Math.min(w, x)), Math.max(0, Math.min(h, y))]));
    if (big.length) rooms.push(big); });
  return rooms;
}
function unassigned(found) {  // what was found, waiting to be told which room it is
  const g0 = draft.reduce((m, s) => Math.max(m, s.group == null ? -1 : s.group), -1) + 1;
  found.forEach((rects, k) => rects.forEach(points => draft.push({ area_id: '', group: g0 + k, points })));
}
let pending = null;
$('findbtn').onclick = () => { if (!cur || !img) return; const im = new Image();
  im.onload = () => { try { const r = regions(tidy(im, cur.width, cur.height).cls, cur.width, cur.height);
      draft = draft.filter(s => s.area_id); unassigned(r); sel = null;
      $('emsg').textContent = r.length + ' areas found: choose a room above, then tap its area.'; draw(); }
    catch (e) { $('emsg').textContent = 'The rooms could not be found in this picture.'; } };
  im.src = img; };
$('file').onchange = () => { const f = $('file').files[0]; if (!f) return;
  const rd = new FileReader();
  rd.onload = () => { let data = String(rd.result); const probe = new Image();
    probe.onload = async () => { const w = probe.naturalWidth || 800, h = probe.naturalHeight || 600;
      if ($('tidy').checked) { if (w * h > 12e6) { $('emsg').textContent = 'That picture is too big to tidy: untick the box to keep it as it is.'; return; }
        try { const t = tidy(probe, w, h); data = t.data; pending = regions(t.cls, w, h); }
        catch (e) { $('emsg').textContent = 'The picture could not be tidied: untick the box to keep it as it is.'; return; } }
      try { await call('PUT', '/v1/rooms/plans/' + encodeURIComponent(cur.floor) + '/image', { data, width: w, height: h });
        const keep = cur.floor, found = pending; pending = null; await load(); await pick(keep); $('editbtn').click();
        if (found) { unassigned(found); draw(); }
        $('emsg').textContent = found ? found.length + ' areas found: choose a room above, then tap its area. Then Save.' : 'Picture saved: drag a rectangle over each room.'; }
      catch (e) { $('emsg').textContent = e.message; } };
    probe.onerror = () => { $('emsg').textContent = 'That picture could not be opened.'; };
    probe.src = data; };
  rd.readAsDataURL(f); };
addEventListener('wa-theme', () => { draw(); });
$('go').onclick = load;
load();
</script></main></body></html>"""


@page_router.get("/rooms/plan", response_class=HTMLResponse, include_in_schema=False)
async def plan_page(request: Request) -> str:
    return themed(PAGE, "roomplan", request)
