"""A single-page view of the bus tracker, with guided setup. The token is typed in the browser, as
on /fuel and /trains. No external resources, and the page never builds HTML from data."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

page_router = APIRouter()

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant buses</title>
<style>
/*BASE_CSS*/
.form>*,.form label,.form .row>*{min-width:0;max-width:100%}.form{grid-template-columns:minmax(0,1fr)}.form input,.form select{width:100%;box-sizing:border-box;min-width:0;max-width:100%}.form .row>label{flex:1 1 130px}#watch{flex:1 1 160px;width:auto}
.why .small{font-size:.85em;margin-top:3px;max-width:30em;white-space:normal}</style></head><body><main>
<!--NAV-->
<h1>Buses</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<select id="tr" aria-label="Tracker"></select><button id="go" class="primary" type="button">Load</button></div>
<p id="msg" class="err"></p>

<section id="view" class="hidden">
  <div class="card hero"><div class="say" id="summary"></div><div><span id="state" class="pill"></span>
    <div class="dim" id="status"></div></div></div>
  <div class="card"><h2>Next buses</h2><div id="next" class="next"></div></div>
  <div class="grid">
    <div class="card"><h2>Today's buses</h2><table id="hits"></table><p id="pending" class="dim"></p></div>
    <div class="card"><h2>Leg times today</h2><table id="cond"></table></div>
  </div>
  <div class="grid">
    <div class="card"><h2>How reliable each bus is</h2><table id="rel"></table></div>
    <div class="card"><h2>Recent events</h2><table id="an"></table></div>
  </div>
</section>

<div class="card" id="setupcard" data-setup>
  <h2>Set up a tracker</h2>
  <div class="form">
    <div class="row"><label style="flex:1 1 120px">Bus route <input id="line" placeholder="e.g. 213, 93, X26" maxlength="20"></label>
      <button id="load" type="button" style="align-self:end">Find the stops</button></div>
    <p class="dim" id="srcnote">Any route in Britain. London routes use TfL's live predictions; others use Bus Open Data (BODS), which needs a free key under Settings.</p>
    <div id="steps" class="form hidden">
      <label>Where do you get on?<select id="board"></select></label>
      <label>Where do you need to get to?<select id="target"></select>
        <span class="hint">Choose the boarding stop for the direction you travel (the name says where that bus is heading). Only stops after it, in that direction, are listed.</span></label>
      <label>Any other stops to time on the way? <span class="hint">Optional. Busy stops where delays build up.</span>
        <div class="row"><select id="watch"></select><button id="addwatch" type="button">Add</button></div>
        <div id="watched" class="chips"></div></label>
      <div class="row">
        <label>Earliest bus I would catch <input id="earliest" type="time" value="07:00"></label>
        <label>I must arrive by <input id="deadline" type="time" value="08:10"></label>
        <label>Tracker name <input id="name" placeholder="the route number" maxlength="40"></label>
      </div>
      <label style="display:flex;align-items:flex-start;gap:8px"><input id="back" type="checkbox" style="width:auto;flex:none;margin-top:3px">
        <span>Also track the way back <span class="hint">from where you got off to where you got on, using the other side of each stop</span></span></label>
      <div class="row hidden" id="backtimes">
        <label>Earliest bus back <input id="bearliest" type="time" value="15:00"></label>
        <label>I must be back by <input id="bdeadline" type="time" value="17:30"></label>
        <label>Get on at <select id="bboard"></select></label>
        <label>Get off at <select id="btarget"></select></label>
        <p id="backnote" class="hint"></p>
      </div>
      <div class="row"><button id="save" class="primary" type="button">Start tracking</button></div>
      <p id="setupmsg" class="dim"></p>
    </div>
  </div>
  <details style="margin-top:12px"><summary>Advanced: paste settings as JSON</summary>
    <p class="dim">For full control. See docs/bus.md. Saved on your server only.</p>
    <div class="row"><input id="tid" placeholder="Tracker name, e.g. main"></div>
    <textarea id="cfg" spellcheck="false" placeholder='{"line": "213", "stops": [...], "target": {...}}'></textarea>
    <div class="row"><button id="savejson" type="button">Save</button><button id="del" type="button">Delete tracker</button></div>
  </details>
</div>

<script>
const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
async function api(method, path, body) {
  const r = await fetch(path, { method, headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined });
  if (!r.ok) { let d = r.status; try { d = (await r.json()).detail; } catch (e) {} throw new Error(typeof d === 'string' ? d : JSON.stringify(d)); }
  return r.status === 204 ? null : r.json();
}
const hhmm = iso => iso ? new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) : '';
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
function table(id, head, rows, empty) {
  const t = $(id); t.replaceChildren();
  if (!rows.length) { const c = t.insertRow().insertCell(); c.textContent = empty; c.className = 'dim'; return; }
  const h = t.createTHead().insertRow(); head.forEach(x => h.appendChild(el('th', x)));
  for (const row of rows) { const r = t.insertRow(); for (const v of row) { const c = r.insertCell();
    if (v instanceof Node) c.appendChild(v); else c.textContent = v == null ? '' : v; } }
}
const badge = (text, kind) => el('span', text, 'badge ' + kind);
function meter(missRate) {
  const hit = Math.round((1 - missRate) * 100), m = el('div', null, 'meter' + (hit < 50 ? ' bad' : hit < 80 ? ' low' : ''));
  const s = el('span'); s.style.width = hit + '%'; m.appendChild(s); m.title = hit + '% of days it made it'; return m;
}
async function trackers() {
  const list = await api('GET', '/v1/bus/trackers'), keep = $('tr').value;
  $('tr').replaceChildren(...list.map(x => new Option(x.id + (x.enabled ? '' : ' (off)'), x.id)));
  if (keep && list.some(x => x.id === keep)) $('tr').value = keep;
  return list;
}
async function load() {
  msg.textContent = '';
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  try {
    const list = await trackers();
    $('view').classList.toggle('hidden', !list.length);
    if (!list.length) { if (window.waSetup) waSetup(true); return; }
    const base = '/v1/bus/trackers/' + $('tr').value;
    const [live, target, rel, cond, an] = await Promise.all([api('GET', base + '/live'),
      api('GET', base + '/target').catch(() => null), api('GET', base + '/reliability'),
      api('GET', base + '/conditions'), api('GET', base + '/anomalies?limit=15')]);
    $('summary').textContent = target ? target.summary : 'Tracker saved. No target set.';
    const on = target && target.tracking_now;
    $('state').textContent = on ? 'Tracking now' : 'Waiting for the next window'; $('state').className = 'pill' + (on ? ' on' : '');
    $('status').textContent = target ? 'Counting buses from ' + target.earliest + ', arriving by ' + target.deadline + '. ' + live.active.length + ' bus(es) followed.' : '';
    const next = $('next'); next.replaceChildren();
    for (const [key, rows] of Object.entries(live.next)) {
      if (!rows.length) continue;
      const box = el('div', null, 'stop'); box.appendChild(el('div', rows[0].label, 'name'));
      box.appendChild(el('div', rows[0].minutes + ' min', 'mins'));
      if (rows[0].occupancy) box.appendChild(el('div', occText(rows[0]), 'more'));
      if (rows.length > 1) box.appendChild(el('div', 'then ' + rows.slice(1).map(r => r.minutes + ' min' + (r.occupancy ? ' (' + occText(r).toLowerCase() + ')' : '')).join(', '), 'more'));
      next.appendChild(box);
    }
    if (!next.children.length) next.appendChild(el('p', 'No buses predicted at your stops right now.', 'dim'));
    const lab = n => (n || '').split(' (')[0];
    const mins = m => badge((m > 0 ? '+' : '') + m + ' min', m >= 5 ? 'bad' : m >= 2 ? 'warn' : 'good');
    const rows = target ? (target.journeys || []) : [];
    table('hits', ['Scheduled', 'Actual', 'How full', 'Scheduled', 'Late / early', 'Arrived today?'],
      rows.map(j => [j.slot || '', j.left || '', j.vehicle ? full(j) : '', j.due_arrive || '', j.late_min == null ? '' : mins(j.late_min),
        j.status === 'arrived' ? badge('Arrived ' + (j.arrived || ''), 'good')
          : j.status === 'missed' ? missed(j) : el('span', 'Not yet', 'dim')]),
      'No buses scheduled in the window.');
    const t = $('hits');
    if (rows.length) { const g = t.tHead.insertRow(0);
      for (const [text, span] of [[lab(target.board_label) || 'Start', 3], [lab(target.alight_label) || 'Target', 2], ['', 1]]) {
        const c = el('th', text, 'group'); c.colSpan = span; c.style.textAlign = 'center'; g.appendChild(c); } }
    const o = target && target.occupancy;
    $('pending').textContent = !o ? '' : o.shared ? 'How full: as each bus reported it to Bus Open Data when it left.'
      : 'How full: not shared by the buses on this route yet' + (o.reports ? ' (none of ' + o.reports + ' GPS reports in the last 30 days said)' : '') + '. It is recorded as soon as they start.';
    table('cond', ['Leg', 'Usual', 'Last 30 min', ''], cond.map(c => [c.from + ' to ' + c.to,
      c.day_avg_min == null ? '' : c.day_avg_min + ' min', c.recent_avg_min == null ? '' : c.recent_avg_min + ' min',
      c.delta_min == null ? '' : badge((c.delta_min > 0 ? '+' : '') + c.delta_min + ' min', c.delta_min >= 3 ? 'bad' : c.delta_min >= 1.5 ? 'warn' : 'good')]),
      'No leg times yet today.');
    table('rel', ['Bus', 'Days', 'Made it'], rel.slots.map(s => [s.slot, s.days_scheduled, s.miss_rate == null ? '' : meter(s.miss_rate)]),
      'History builds up over the days the tracker runs.');
    table('an', ['When', 'Bus', 'What happened'], events(an).map(a => [hhmm(a.when), a.vehicle, anomalyText(a)]), 'Nothing recorded.');
  } catch (e) { msg.textContent = e.message; }
}
const OCC = { full: 'Full', standingAvailable: 'Standing room only', seatsAvailable: 'Seats available' };
function occText(r) {  // how full a bus said it was, with seat counts when its operator adds them
  const c = r.occupancy_counts || {}, seats = c.SeatedOccupancy != null && c.SeatedCapacity ? ' (' + c.SeatedOccupancy + ' of ' + c.SeatedCapacity + ' seats taken)' : '';
  return (OCC[r.occupancy] || r.occupancy) + seats;
}
function full(j) {
  if (!j.occupancy) return el('span', 'Not shared', 'dim');
  return badge(occText(j), j.occupancy === 'full' ? 'bad' : j.occupancy === 'standingAvailable' ? 'warn' : 'good');
}
function missed(j) {  // the bus (vehicle id) that was meant to make this run, and why it did not
  const box = el('div', null, 'why'); box.appendChild(badge('Did not arrive', 'bad'));
  if (j.why) box.appendChild(el('div', (j.vehicle ? 'Bus ' + j.vehicle + ': ' : '') + j.why + '.', 'dim small'));
  return box;
}
// One time per event, when it happened: an early end is logged only once the bus shows up going the other way, so
// it takes the time the bus was last at the stop where it ended, not the time it was logged. The same thing logged
// again within 15 minutes (the feed flickering a bus between directions) is shown once.
function events(an) {
  const out = [];
  const rows = an.map(a => ({ ...a, when: (a.detail || {}).at && a.type === 'early_termination' ? new Date(a.detail.at * 1000).toISOString() : a.at }))
    .sort((x, y) => new Date(x.when) - new Date(y.when));
  for (const a of rows) {
    const k = a.vehicle + '|' + a.type + '|' + ((a.detail || {}).stop || '');
    if (out.some(b => b.key === k && new Date(a.when) - new Date(b.when) < 15 * 60000)) continue;
    out.push({ ...a, key: k });
  }
  return out.reverse();
}
const way = t => t ? ' towards ' + t : '';
const gps = l => l ? ' GPS: ' + (l.destination ? 'destination ' + l.destination : 'seen') + (l.bearing != null ? ', bearing ' + Math.round(l.bearing) + '°' : '') + (l.recorded_at ? ' at ' + hhmm(l.recorded_at) : '') + '.' : '';
function anomalyText(a) { return anomalyBase(a) + gps((a.detail || {}).live); }
function anomalyBase(a) {
  const d = a.detail || {}, at = d.stop ? ' at ' + d.stop : '';
  if (a.type === 'early_termination')
    return 'Ended early' + at + ', heading' + way(d.towards) + ' (' + (d.kind || 'ended') + ', ' + d.stops_before_end + ' stops short of the end)'
      + (d.resumed_stop ? '; then due at ' + d.resumed_stop + (d.resumed_at ? ' ' + hhmm(new Date(d.resumed_at * 1000).toISOString()) : '') : '');
  if (a.type === 'turnaround')
    return 'Turned round at ' + (d.place || '').replaceAll('_', ' ') + (d.from_towards ? ': was heading' + way(d.from_towards) + ', now' + way(d.to_towards) : '')
      + ' (' + d.gap_s + ' s between sides)';
  if (a.type === 'direction_change')
    return 'Changed direction' + at + (d.from_towards ? ': was heading' + way(d.from_towards) + ', now' + way(d.towards) : '');
  if (a.type === 'trip_start') return 'Started its route' + at + (d.towards ? ', heading' + way(d.towards) : '');
  return a.type;
}
/* ---- guided setup ---- */
let stops = null, src = {}; const watched = new Map(); const dirs = () => Object.keys(stops).filter(k => !k.startsWith('_'));
const label = (d, s) => s.name + ' (towards ' + stops[d].towards + ')';
function fillBoard() {
  const b = $('board'); b.replaceChildren();
  for (const d of dirs()) { const g = document.createElement('optgroup'); g.label = 'Towards ' + stops[d].towards;
    for (const s of stops[d].stops.slice(0, -1)) { const o = new Option(label(d, s), s.id); o.dataset.dir = d; g.appendChild(o); } b.appendChild(g); }
  fillTarget();
}
function fillTarget() {
  const o = $('board').selectedOptions[0]; if (!o) return;
  const d = o.dataset.dir, pos = stops[d].stops.findIndex(s => s.id === o.value), after = stops[d].stops.slice(pos + 1);
  $('target').replaceChildren(...after.map(s => new Option(s.name, s.id)));
  $('watch').replaceChildren(...after.slice(0, -1).map(s => new Option(s.name, s.id)));
  watched.clear(); drawChips(); fillBack();
}
function drawChips() {
  const c = $('watched'); c.replaceChildren();
  for (const [sid, name] of watched) { const chip = el('span', name, 'chip'); const x = el('button', '×', 'link');
    x.type = 'button'; x.onclick = () => { watched.delete(sid); drawChips(); }; chip.appendChild(x); c.appendChild(chip); }
}
$('load').onclick = async () => {
  $('setupmsg').textContent = ''; msg.textContent = '';
  try { stops = await api('GET', '/v1/bus/lines/' + encodeURIComponent($('line').value.trim()) + '/stops');
    src = { source: stops._source, operator: stops._operator };
    $('srcnote').textContent = src.source === 'bods'
      ? 'Stops and times from the Bus Open Data Service. Where each bus is comes from its GPS, so the countdown is an estimate (no traffic).'
      : 'Stops and live predictions from TfL.';
    fillBoard(); $('steps').classList.remove('hidden'); }
  catch (e) { msg.textContent = e.message; }
};
$('board').onchange = fillTarget;
$('back').onchange = () => { $('backtimes').classList.toggle('hidden', !$('back').checked); fillBack(); };
$('target').onchange = fillBack;
const same = s => s.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
function fillBack() {  // the way back: the other side of the road, found by name; choose where the names differ
  const o = $('board').selectedOptions[0], t = $('target').selectedOptions[0]; if (!o || !t || !stops) return;
  const other = dirs().find(x => x !== o.dataset.dir), list = other ? stops[other].stops : [];
  const fill = (id, want) => { const sel = $(id); sel.replaceChildren(new Option('choose…', ''), ...list.map(s => new Option(s.name, s.id)));
    const hit = list.find(s => same(s.name) === same(want)); sel.value = hit ? hit.id : ''; return !!hit; };
  const from = (stops[o.dataset.dir].stops.find(s => s.id === o.value) || {}).name || '';
  const a = fill('bboard', t.textContent), b = fill('btarget', from);
  $('backnote').textContent = (a && b) ? 'Found on the other side of the road by name; change them if they are wrong.'
    : 'No stop on the way back has the same name as ' + [!a && t.textContent, !b && from].filter(Boolean).join(' or ') + ': choose the stop across the road.';
}
$('addwatch').onclick = () => { const o = $('watch').selectedOptions[0]; if (o) { watched.set(o.value, o.textContent); drawChips(); } };
$('save').onclick = async () => {
  try {
    const r = await api('POST', '/v1/bus/setup', { line: $('line').value.trim(), board: $('board').value, target: $('target').value,
      watch: [...watched.keys()], earliest: $('earliest').value, deadline: $('deadline').value,
      name: $('name').value.trim() || $('line').value.trim().toLowerCase(), source: src.source, operator: src.operator,
      ...($('back').checked ? { return_earliest: $('bearliest').value, return_deadline: $('bdeadline').value,
        return_board: $('bboard').value || null, return_target: $('btarget').value || null } : {}) });
    $('setupmsg').className = 'ok'; $('setupmsg').textContent = 'Tracking ' + r.stops_tracked.join(', ') + '.' +
      (r.return_side_found ? ' The opposite-side stop at your destination was found automatically.' : '') +
      (r.return_tracker ? ' The way back (' + r.return_tracker.board + ' to ' + r.return_tracker.target + ', ' + r.return_tracker.earliest + ' to ' + r.return_tracker.deadline + ') is tracked as "' + r.return_tracker.id + '".' : '');
    load();
  } catch (e) { $('setupmsg').className = 'err'; $('setupmsg').textContent = e.message; }
};
$('savejson').onclick = async () => {
  try { await api('PUT', '/v1/bus/trackers/' + $('tid').value.trim(), { config: JSON.parse($('cfg').value), enabled: true });
    $('cfg').value = ''; load(); } catch (e) { msg.textContent = e.message; }
};
$('del').onclick = async () => { try { await api('DELETE', '/v1/bus/trackers/' + $('tid').value.trim()); load(); } catch (e) { msg.textContent = e.message; } };
$('go').onclick = load; $('tr').onchange = load;
if (tok.value) load();
setInterval(() => { if (tok.value && !document.hidden) load(); }, 30000);
</script></main></body></html>"""


@page_router.get("/bus", response_class=HTMLResponse, include_in_schema=False)
async def bus_page(request: Request) -> str:
    return themed(PAGE, "bus", request)
