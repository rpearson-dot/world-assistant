"""The Home and life page: the household's jobs by when they are due, ticked off by whoever does them.

The page holds no data itself; it calls /v1/household.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant tasks</title>
<style>
/*BASE_CSS*/
.grp h2 { display: flex; gap: 8px; align-items: baseline; }
.grp h2 .n { color: var(--dim); font-weight: 400; font-size: .85em; }
.job { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 2px 10px; align-items: start; padding: 9px 2px;
  border-bottom: 1px solid var(--line); }
.job:last-child { border-bottom: 0; }
.job input[type=checkbox] { width: 1.35em; height: 1.35em; margin-top: 2px; }
.job .t { font-weight: 600; }
.job .m { color: var(--dim); font-size: .88em; }
.job .m.bad { color: var(--bad); }
.job .acts { display: flex; gap: 6px; flex-wrap: wrap; justify-content: flex-end; }
.job .acts button { padding: 2px 8px; font-size: .85em; }
.job.done .t { text-decoration: line-through; color: var(--dim); }
.tag { display: inline-block; border: 1px solid var(--line); border-radius: 8px; padding: 0 6px; font-size: .8em; margin-right: 4px; }
.filters { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.jform { display: grid; gap: 12px 14px; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); align-items: end; }
.jform .wide { grid-column: 1 / -1; }
.jform > label { display: grid; gap: 3px; font-size: 13px; color: var(--dim); font-weight: 600; min-width: 0; }
.jform > label > input, .jform > label > select { width: 100%; min-width: 0; color: var(--ink); font-weight: 400; font-size: 15px; }
.jform .sub { font-size: 13px; color: var(--dim); font-weight: 600; margin-bottom: 2px; }
.jform .sub span { font-weight: 400; }
.checks { display: flex; gap: 4px 0; flex-wrap: wrap; align-items: center; }
.checks label, label.checks { display: inline-flex; gap: 6px; align-items: center; margin: 3px 16px 3px 0;
  color: var(--ink); font-weight: 400; font-size: 14px; }
label.checks { flex-wrap: nowrap; }
.checks input[type=checkbox], label.checks input[type=checkbox] { width: 1.1em; height: 1.1em; margin: 0; padding: 0; box-shadow: none; flex: none; }
.hist { font-size: .88em; margin: 4px 0 0; padding-left: 1.2em; }
.list { display: grid; gap: 2px 16px; grid-template-columns: repeat(auto-fill, minmax(min(340px, 100%), 1fr)); margin: 6px 0 10px; }
.list .it { display: flex; gap: 8px; align-items: center; justify-content: space-between; padding: 3px 0; }
.list .it label { display: inline-flex; gap: 6px; align-items: center; font-size: 14px; min-width: 0; }
.list .it select { padding: 3px 6px; font-size: 13px; width: 11.5em; flex: none; }
.list input[type=checkbox] { width: 1.1em; height: 1.1em; margin: 0; padding: 0; box-shadow: none; flex: none; }
.room { border-top: 1px solid var(--line); padding: 10px 0 4px; }
.room:first-of-type { border-top: 0; }
.room .nm { font-weight: 600; margin-right: 10px; }
.room summary { cursor: pointer; color: var(--link); font-size: 14px; margin-top: 4px; }
.menu { display: grid; grid-template-columns: repeat(auto-fit, minmax(120px, 1fr)); gap: 8px; }
.menu .d { border: 1px solid var(--line); border-radius: 10px; padding: 6px 8px; min-height: 3.2em; }
.menu .d b { display: block; font-size: .85em; color: var(--dim); }
.menu .d.none { border-style: dashed; }
.menu .d .ctx { font-size: .8em; color: var(--dim); }
.menu .d .ctx.hol { color: var(--accent); }
.menu .d .ev { font-size: .8em; border-top: 1px solid var(--line); margin-top: 4px; padding-top: 2px; }
</style></head><body><main>
<!--NAV-->
<h1>Tasks</h1>
<form id="auth" class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button class="primary">Load</button></form>
<p id="msg" class="err"></p>

<div class="card"><div class="filters">
  <label>Show <select id="who"><option value="mine">Mine and unassigned</option><option value="all">Everyone's</option></select></label>
  <label>Area <select id="area"><option value="">All</option></select></label>
  <label>Room <select id="roomf"><option value="">All</option></select></label>
  <button id="addbtn" type="button" class="primary">Add a job</button>
  <span id="whoami" class="dim"></span>
</div></div>

<div class="card" id="editcard" hidden><h2 id="edith">Add a job</h2>
<form id="jform" class="jform">
  <label class="wide">What <input id="ftitle" maxlength="200" required placeholder="Wash the bed linen"></label>
  <label>How often <select id="fhow"></select></label>
  <label>Room <select id="froom"><option value="">(not a room's)</option></select></label>
  <label>Area <select id="farea"></select></label>
  <label id="lkind">Repeats <select id="fkind">
    <option value="done">Every so often, from when it was last done</option>
    <option value="schedule">On a schedule (the calendar)</option>
    <option value="once">Once</option></select></label>
  <label id="lev">Every <input id="fevery" type="number" min="1" max="366" value="1"></label>
  <label id="lunit">Unit <select id="funit"><option value="day">days</option><option value="week" selected>weeks</option>
    <option value="month">months</option><option value="year">years</option></select></label>
  <label id="lstart">Starting <input id="fstart" type="date"></label>
  <div id="lwd" class="wide"><div class="sub">On</div><div id="lwdb" class="checks"></div></div>
  <label id="lmd">Day of the month <select id="fmd"><option value="">(the start's day)</option></select></label>
  <label>Show it, days before <input id="flead" type="number" min="0" max="120" value="2"></label>
  <label id="lticks" hidden>Ticks itself when <select id="fticks"><option value="">(only by hand)</option></select></label>
  <label>Remind <select id="fnotify"><option value="due">on the day, and each day overdue</option>
    <option value="lead">when it comes into view, then on the day</option><option value="none">never</option></select></label>
  <div class="wide"><div class="sub">Who <span id="fwhohint">(nobody ticked: everyone's)</span></div><div id="fwho" class="checks"></div>
    <label class="checks"><input id="frot" type="checkbox"> Take turns (one person each time, in this order)</label></div>
  <label class="wide">Notes <input id="fnotes" maxlength="2000" placeholder="optional"></label>
  <div class="wide row"><button class="primary">Save</button><button id="fcancel" type="button">Cancel</button>
    <button id="fdel" type="button" hidden>Delete</button><span id="fmsg" class="err"></span></div>
</form></div>

<div class="card" id="menucard" hidden><h2>This week's menu</h2>
<p class="dim">From KitchenOwl's planner: choose recipes and give each a day there; their ingredients are offered on the
shopping list. A "Plan the menu" job ticks itself off once each day until the next planning day has a recipe. Each day
shows school days and who needs a lunch, holidays and bank holidays, and what is in the calendar (from People: profiles and schools).</p>
<p id="menudiets" class="dim"></p>
<div id="menu" class="menu"></div>
<p><a id="plannerlink" target="_blank" rel="noopener noreferrer" hidden>Plan in KitchenOwl</a> <span id="menumsg" class="dim"></span></p>
</div>

<div id="groups"></div>

<div class="card" id="roomscard" hidden><h2>Rooms</h2>
<p class="dim">Give a room its people (whoever looks after it) and its cleaning jobs: they go to the room's people unless a
job names someone else. The rooms are Home Assistant's areas, as on the Rooms page.</p>
<div id="rooms"></div></div>

<div class="card"><h2>Add common jobs</h2>
<p class="dim">Tick the ones that fit your home and change how often if you like; each can be changed afterwards.</p>
<div id="starters" class="list"></div>
<div class="row"><span class="dim">Assign them to</span> <span id="swho" class="checks"></span>
  <button id="sadd" type="button" class="primary">Add the ticked ones</button><span id="smsg" class="dim"></span></div>
</div>

<div class="card"><h2>Reminders</h2>
<p class="dim">Sent through Notifications (Household jobs), each to the assigned person's own topic: subscribe to yours
on the Notifications page. A job nobody is assigned to goes to the household's topic.</p>
<div class="row"><label>Send them at <select id="rhour"></select></label><button id="rsave" type="button">Save</button><span id="rmsg" class="dim"></span></div>
</div>

<script>
const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg');
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
function button(text, onclick, cls) { const b = el('button', cls || null, text); b.type = 'button'; b.onclick = onclick; return b; }
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
async function api(method, path, body) {
  const r = await fetch(path, { method, headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined });
  if (r.status === 204) return null;
  let d = null; try { d = await r.json(); } catch (e) {}
  if (!r.ok) { let m = d && d.detail; if (Array.isArray(m)) m = m.map(x => x.msg).join('; '); throw new Error(m || ('HTTP ' + r.status)); }
  return d;
}
const day = s => new Date(s + 'T12:00:00').toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' });
const when = iso => new Date(iso).toLocaleString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
const WD = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const GROUPS = [['overdue', 'Overdue'], ['today', 'Today'], ['soon', 'Coming up'], ['later', 'Later'], ['done', 'Done']];
let D = null, editing = null;

function dueWords(j) {
  if (j.status === 'done') return 'done';
  if (j.status === 'overdue') return 'overdue since ' + day(j.due) + ' (' + (-j.days) + ' day' + (j.days === -1 ? '' : 's') + ')';
  if (j.status === 'today') return 'due today';
  return 'due ' + day(j.due) + (j.days === 1 ? ' (tomorrow)' : ' (in ' + j.days + ' days)');
}
function row(j) {
  const r = el('div', 'job' + (j.status === 'done' ? ' done' : ''));
  const cb = document.createElement('input'); cb.type = 'checkbox'; cb.checked = j.status === 'done'; cb.title = 'Done';
  cb.onchange = async () => { cb.disabled = true; msg.textContent = '';
    try { await api('POST', '/v1/household/jobs/' + j.id + (cb.checked ? '/done' : '/undo')); await load(); }
    catch (e) { msg.textContent = e.message; cb.checked = !cb.checked; cb.disabled = false; } };
  const mid = el('div');
  const t = el('div', 't'); if (j.source) t.append(el('span', 'tag', j.area_name)); if (j.room_name) t.append(el('span', 'tag', j.room_name)); t.append(j.link ? Object.assign(el('a', null, j.title), { href: j.link }) : j.title); mid.append(t);
  mid.append(el('div', 'm' + (j.status === 'overdue' ? ' bad' : ''), dueWords(j) + ' · ' + j.rule_words));
  const who = j.now_for.map(p => p.name).join(', ');
  const bits = [who ? (j.rotate ? 'turn: ' : 'for ') + who + (j.from_room ? ' (the room\'s)' : '') : 'anyone'];
  if (j.last) bits.push((j.last.skipped ? 'skipped by ' : 'last done by ') + j.last.by_name + ', ' + when(j.last.at) + (j.last.note ? ' (' + j.last.note + ')' : ''));
  mid.append(el('div', 'm', bits.join(' · ')));
  if (j.notes) mid.append(el('div', 'm', j.notes));
  const hist = el('ul', 'hist'); hist.hidden = true; mid.append(hist);
  const acts = el('div', 'acts');
  if (j.status !== 'done') acts.append(button('Skip', async () => { try { await api('POST', '/v1/household/jobs/' + j.id + '/skip'); await load(); } catch (e) { msg.textContent = e.message; } }));
  acts.append(button('History', async () => {
    if (!hist.hidden) { hist.hidden = true; return; }
    try { const h = (await api('GET', '/v1/household/jobs/' + j.id + '/history')).history;
      hist.replaceChildren(...(h.length ? h.map(x => el('li', null, when(x.at) + ': ' + (x.skipped ? 'skipped' : 'done') + ' by ' + x.by_name + ' (for ' + day(x.for_due) + ')' + (x.note ? ' · ' + x.note : ''))) : [el('li', 'dim', 'Not done yet.')]));
      hist.hidden = false; } catch (e) { msg.textContent = e.message; } }));
  acts.append(button('Edit', () => edit(j)));
  r.append(cb, mid, acts); return r;
}
function render() {
  const g = $('groups'); g.replaceChildren(); if (!D) return;
  const mine = $('who').value === 'mine', area = $('area').value, room = $('roomf').value;
  const jobs = D.jobs.filter(j => j.active && (!area || j.area === area) && (!room || j.room === room) && (!mine || !D.me || !j.now_for.length || j.now_for.some(p => p.id === D.me)));
  for (const [k, name] of GROUPS) {
    const list = jobs.filter(j => j.status === k); if (!list.length && k !== 'today') continue;
    const card = el('div', 'card grp'); const h = el('h2', null, name); h.append(el('span', 'n', String(list.length))); card.append(h);
    if (k === 'later' || k === 'done') { const d = el('details'); d.append(el('summary', 'dim', 'Show ' + list.length)); list.forEach(j => d.append(row(j))); card.append(d); }
    else if (!list.length) card.append(el('p', 'dim', 'Nothing due today.'));
    else list.forEach(j => card.append(row(j)));
    g.append(card);
  }
  const off = D.jobs.filter(j => !j.active && !j.source);
  if (off.length) { const card = el('div', 'card grp'); card.append(el('h2', null, 'Paused')); off.forEach(j => card.append(row(j))); g.append(card); }
}
function people(box, chosen) {
  box.replaceChildren(...D.people.map(p => { const l = el('label'), c = document.createElement('input'); c.type = 'checkbox'; c.value = p.id; c.checked = chosen.includes(p.id);
    l.append(c, document.createTextNode(p.name)); return l; }));
  if (!D.people.length) box.append(el('span', 'dim', 'Add people on the People page to assign jobs.'));
}
const same = (a, b) => JSON.stringify(Object.keys(a).sort().map(k => [k, a[k]])) === JSON.stringify(Object.keys(b).sort().map(k => [k, b[k]]));
function howOf(r) {  // the quick choice a rule is, 'once', or 'custom'
  if (r.once) return 'once';
  const bare = Object.fromEntries(Object.entries(r).filter(([k]) => k !== 'start' && !(k === 'from' && r.from === 'done')));
  for (const [k, o] of Object.entries(D.often)) {
    const want = Object.fromEntries(Object.entries(o.rule).filter(([x]) => !(x === 'from' && o.rule.from === 'done')));
    if (same(bare, want)) return k;
  }
  return 'custom';
}
function shown() {
  const how = $('fhow').value, custom = how === 'custom';
  if (!custom) $('fkind').value = how === 'once' ? 'once' : ((D.often[how] || {}).rule || {}).from === 'schedule' ? 'schedule' : 'done';
  const k = $('fkind').value, unit = $('funit').value;
  $('lkind').hidden = !custom; $('lev').hidden = $('lunit').hidden = !custom || k === 'once';
  $('lstart').firstChild.textContent = how === 'once' || (custom && k === 'once') ? 'Due ' : 'Starting (optional) ';
  $('lwd').hidden = !(custom && k === 'schedule' && unit === 'week'); $('lmd').hidden = !(custom && k === 'schedule' && unit === 'month');
  const room = D.rooms.find(x => x.id === $('froom').value);
  $('fwhohint').textContent = room && room.people.length ? '(nobody ticked: ' + room.name + "'s people, " + room.people.map(p => p.name).join(', ') + ')' : "(nobody ticked: everyone's)";
  $('lwd').hidden = !(k === 'schedule' && unit === 'week'); $('lmd').hidden = !(k === 'schedule' && unit === 'month');
}
function edit(j) {
  editing = j || null; $('editcard').hidden = false; $('edith').textContent = j ? 'Change ' + j.title : 'Add a job'; $('fmsg').textContent = '';
  const r = j ? j.rule : { every: 1, unit: 'week', from: 'done' };
  $('ftitle').value = j ? j.title : ''; $('farea').value = j ? j.area : 'home'; $('fnotes').value = j && j.notes || '';
  $('fkind').value = r.once ? 'once' : (r.from === 'schedule' ? 'schedule' : 'done'); $('fhow').value = j ? howOf(r) : 'weekly';
  $('froom').value = j && j.room || '';
  $('fevery').value = r.every || 1; $('funit').value = r.unit || 'week'; $('fstart').value = r.once || r.start || '';
  $('lwd').querySelectorAll('input').forEach(c => { c.checked = (r.weekdays || []).includes(Number(c.value)); });
  $('fmd').value = r.monthday != null ? String(r.monthday) : '';
  $('fticks').value = j && j.ticks_when || '';
  $('flead').value = j ? j.lead_days : 2; $('fnotify').value = j ? j.notify : 'due'; $('frot').checked = !!(j && j.rotate);
  people($('fwho'), j ? j.assignees.map(p => p.id) : []);
  const fixed = !!(j && j.source); $('ftitle').disabled = $('fhow').disabled = $('froom').disabled = $('fkind').disabled = $('fevery').disabled = $('funit').disabled = $('fstart').disabled = fixed;
  $('fdel').hidden = !j || fixed; shown(); $('editcard').scrollIntoView({ behavior: 'smooth' });
}
function ruleFromForm() {
  const how = $('fhow').value, k = $('fkind').value;
  if (how === 'once') return { once: $('fstart').value };
  if (how !== 'custom') { const r = { ...D.often[how].rule }; if ($('fstart').value) r.start = $('fstart').value; return r; }
  if (k === 'once') return { once: $('fstart').value };
  const r = { every: Number($('fevery').value) || 1, unit: $('funit').value, from: k };
  if ($('fstart').value) r.start = $('fstart').value;
  if (k === 'schedule' && r.unit === 'week') { const w = [...$('lwd').querySelectorAll('input:checked')].map(c => Number(c.value)); if (w.length) r.weekdays = w; }
  if (k === 'schedule' && r.unit === 'month' && $('fmd').value) r.monthday = Number($('fmd').value);
  return r;
}
async function load() {
  msg.textContent = '';
  try {
    D = await api('GET', '/v1/household');
    const me = D.people.find(p => p.id === D.me);
    $('whoami').textContent = me ? 'You are ' + me.name + '.' : 'Not signed in through Tailscale: ticks are recorded as "someone".';
    if ($('area').options.length === 1) for (const [k, v] of Object.entries(D.areas)) { $('area').append(Object.assign(el('option', null, v), { value: k })); $('farea').append(Object.assign(el('option', null, v), { value: k })); }
    if ($('fhow').options.length === 0) {
      for (const [k, o] of Object.entries(D.often)) $('fhow').append(Object.assign(el('option', null, o.label), { value: k }));
      $('fhow').append(Object.assign(el('option', null, 'Once, on a date'), { value: 'once' }), Object.assign(el('option', null, 'Something else…'), { value: 'custom' }));
    }
    for (const sel of [$('froom'), $('roomf')]) { const keep = sel.value; sel.replaceChildren(sel.options[0]);
      D.rooms.forEach(r => sel.append(Object.assign(el('option', null, r.name), { value: r.id }))); sel.value = keep; }
    $('roomf').parentElement.hidden = !D.rooms.length; $('froom').parentElement.hidden = !D.rooms.length;
    $('rhour').value = String(D.settings.remind_hour);
    const tk = Object.entries(D.checks || {}); $('lticks').hidden = !tk.length;
    if ($('fticks').options.length === 1) for (const [k, v] of tk) $('fticks').append(Object.assign(el('option', null, v), { value: k }));
    loadMenu(); loadRooms();
    render(); people($('swho'), []);
    const s = (await api('GET', '/v1/household/starters')).starters;
    $('starters').replaceChildren(...s.map(x => { const it = el('div', 'it'), l = el('label'), c = document.createElement('input'); c.type = 'checkbox'; c.value = x.key; c.disabled = x.added;
      l.title = x.rule_words; l.append(c, document.createTextNode(x.title + (x.added ? ' (added)' : ''))); it.append(l);
      if (x.often && !x.added) it.append(oftenSelect(x.often, 'often-' + x.key)); else it.append(el('span', 'dim', x.rule_words));
      return it; }));
  } catch (e) { msg.textContent = e.message; }
}
function oftenSelect(value, name) {
  const s = el('select'); s.name = name; s.setAttribute('aria-label', 'How often');
  for (const [k, o] of Object.entries(D.often)) s.append(Object.assign(el('option', null, o.label), { value: k }));
  s.value = value; return s;
}
async function loadRooms() {
  let R; try { R = await api('GET', '/v1/household/rooms'); } catch (e) { $('roomscard').hidden = true; return; }
  $('roomscard').hidden = !R.rooms.length;
  $('rooms').replaceChildren(...R.rooms.map(r => {
    const box = el('div', 'room'), top = el('div', 'checks'); top.append(el('span', 'nm', r.name));
    if (r.also && r.also.length) top.append(el('span', 'dim', '(with ' + r.also.join(', ') + ')\u00a0\u00a0'));
    const st = el('span', 'dim');
    D.people.forEach(p => { const l = el('label'), c = document.createElement('input'); c.type = 'checkbox'; c.value = p.id; c.checked = r.people.some(x => x.id === p.id);
      c.onchange = async () => { st.textContent = '';
        try { await api('PUT', '/v1/household/rooms/' + encodeURIComponent(r.id), { people: [...top.querySelectorAll('input:checked')].map(x => x.value) });
          st.textContent = 'Saved.'; await load(); } catch (e) { st.textContent = e.message; c.checked = !c.checked; } };
      l.append(c, document.createTextNode(p.name)); top.append(l); });
    top.append(st); box.append(top);
    const added = r.cleaning.filter(t => t.added).length, d = el('details');
    d.append(el('summary', null, 'Cleaning jobs' + (added ? ' (' + added + ' added)' : '')));
    const list = el('div', 'list');
    r.cleaning.forEach(t => { const it = el('div', 'it'), l = el('label'), c = document.createElement('input'); c.type = 'checkbox'; c.value = t.key;
      c.checked = t.suggested && !t.added; c.disabled = t.added; l.append(c, document.createTextNode(t.title + (t.added ? ' (added)' : ''))); it.append(l);
      if (!t.added) it.append(oftenSelect(t.often, 'often-' + t.key)); list.append(it); });
    const m = el('span', 'dim');
    const add = button('Add the ticked ones', async () => {
      const tasks = [...list.querySelectorAll('input:checked')].map(c => ({ key: c.value, often: list.querySelector('select[name="often-' + c.value + '"]').value }));
      if (!tasks.length) return;
      try { const x = await api('POST', '/v1/household/rooms/' + encodeURIComponent(r.id) + '/cleaning', { tasks }); m.textContent = x.added + ' added.'; await load(); }
      catch (e) { m.textContent = e.message; } }, 'primary');
    const bar = el('div', 'row'); bar.append(add, m); d.append(list, bar); box.append(d);
    return box; }));
}
async function loadMenu() {  // KitchenOwl's planner, when the Shopping module is on and set up
  if (!WA.has('shopping')) { $('menucard').hidden = true; return; }
  try {
    const [m, sch, cal, bh] = await Promise.all([api('GET', '/v1/shopping/menu?days=7'),
      api('GET', '/v1/people/days?days=7').catch(() => null),
      WA.has('inbox') ? api('GET', '/v1/inbox/calendar?days=7').catch(() => null) : null, api('GET', '/v1/bank-holidays').catch(() => null)]);
    const hols = Object.fromEntries(((bh || {}).next || []).map(x => [x.date, x.title]));
    const school = Object.fromEntries(((sch || {}).days || []).map(x => [x.date, x])), names = Object.fromEntries(((D || {}).people || []).map(p => [p.id, p.name]));
    const evs = {}; const on = (d, line) => (evs[d] = evs[d] || []).push(line);
    for (const i of (cal || {}).added || []) if (i.kind === 'event') on(i.when, (i.time ? i.time + ' ' : '') + i.what + ((i.people || []).length ? ' (' + i.people.map(p => names[p] || '?').join(', ') + ')' : ''));
    for (const i of (cal || {}).shared || []) on(String(i.when).slice(0, 10), (i.all_day ? '' : new Date(i.when).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) + ' ') + i.what);
    const diets = ((sch || {}).diets || []).map(x => x.name + ': ' + [x.diet, x.allergies && 'allergic to ' + x.allergies].filter(Boolean).join(', '));
    $('menudiets').textContent = diets.length ? 'Cooking for: ' + diets.join('; ') + '.' : '';
    $('menu').replaceChildren(...m.days.map(d => { const c = el('div', 'd' + (d.recipes.length ? '' : ' none')); c.append(el('b', null, day(d.date)));
      const s = school[d.date], sc = (s && s.schools) || [], wk = new Date(d.date + 'T12:00:00').getDay() % 6 === 0;
      if (hols[d.date] || (s && s.bank_holiday)) c.append(el('div', 'ctx hol', hols[d.date] || s.bank_holiday));
      else if (!wk) for (const x of sc) if (!x.school) c.append(el('div', 'ctx hol', (sc.length > 1 ? x.name + ': ' : '') + (x.why === 'outside term' ? 'school holidays' : x.why)));
      const L = (s && s.lunches) || {}, lw = { packed: 'Packed lunch', school: 'School dinners', home: 'Lunch at home', 'not said': 'At school' };
      for (const k of Object.keys(lw)) if (L[k]) c.append(el('div', 'ctx', lw[k] + ': ' + L[k].join(', ')));
      if (d.recipes.length) d.recipes.forEach(r => c.append(el('div', null, r.name))); else c.append(el('span', 'dim', 'nothing planned'));
      for (const e of evs[d.date] || []) c.append(el('div', 'ev', e));
      return c; }));
    $('plannerlink').hidden = !m.planner; if (m.planner) $('plannerlink').href = m.planner;
    $('menumsg').textContent = m.empty.length ? m.empty.length + ' of 7 days with nothing planned.' : '';
    $('menucard').hidden = false;
  } catch (e) { $('menucard').hidden = !/KitchenOwl|Shopping/.test(e.message); $('menumsg').textContent = e.message; $('menu').replaceChildren(); }
}
for (let i = 0; i < 7; i++) { const l = el('label'), c = document.createElement('input'); c.type = 'checkbox'; c.value = i; l.append(c, document.createTextNode(WD[i])); $('lwdb').append(l); }
$('fmd').append(Object.assign(el('option', null, 'the last day'), { value: '-1' }));
for (let i = 1; i <= 31; i++) $('fmd').append(Object.assign(el('option', null, String(i)), { value: String(i) }));
for (let h = 5; h <= 22; h++) $('rhour').append(Object.assign(el('option', null, String(h).padStart(2, '0') + ':00'), { value: String(h) }));
$('fkind').onchange = shown; $('funit').onchange = shown; $('fhow').onchange = shown; $('froom').onchange = shown;
$('who').onchange = render; $('area').onchange = render; $('roomf').onchange = render;
$('addbtn').onclick = () => edit(null);
$('fcancel').onclick = () => { $('editcard').hidden = true; };
$('fdel').onclick = async () => { if (!editing || !confirm('Delete ' + editing.title + ' and its history?')) return;
  try { await api('DELETE', '/v1/household/jobs/' + editing.id); $('editcard').hidden = true; await load(); } catch (e) { $('fmsg').textContent = e.message; } };
$('jform').onsubmit = async ev => { ev.preventDefault(); $('fmsg').textContent = '';
  const body = { title: $('ftitle').value, area: $('farea').value, notes: $('fnotes').value || null, rule: ruleFromForm(), lead_days: Number($('flead').value) || 0,
    assignees: [...$('fwho').querySelectorAll('input:checked')].map(c => c.value), rotate: $('frot').checked, notify: $('fnotify').value, active: true,
    ticks_when: $('fticks').value || null, room: $('froom').value || null };
  try { await api(editing ? 'PUT' : 'POST', editing ? '/v1/household/jobs/' + editing.id : '/v1/household/jobs', body); $('editcard').hidden = true; await load(); }
  catch (e) { $('fmsg').textContent = e.message; } };
$('sadd').onclick = async () => { const keys = [...$('starters').querySelectorAll('input:checked')].map(c => c.value); if (!keys.length) return;
  const often = Object.fromEntries(keys.map(k => [k, ($('starters').querySelector('select[name="often-' + k + '"]') || {}).value]).filter(x => x[1]));
  try { const r = await api('POST', '/v1/household/starters', { keys, often, assignees: [...$('swho').querySelectorAll('input:checked')].map(c => c.value) });
    $('smsg').textContent = r.added + ' added.'; await load(); } catch (e) { $('smsg').textContent = e.message; } };
$('rsave').onclick = async () => { try { await api('PUT', '/v1/household/settings', { remind_hour: Number($('rhour').value) }); $('rmsg').textContent = 'Saved.'; } catch (e) { $('rmsg').textContent = e.message; } };
$('auth').onsubmit = ev => { ev.preventDefault(); try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {} load(); };
load();
</script></main></body></html>"""

page_router = APIRouter()


@page_router.get("/household", response_class=HTMLResponse, include_in_schema=False)
async def household_page(request: Request) -> str:
    """The page holds no data itself; it asks for the token and calls /v1/household."""
    return themed(PAGE, "household", request)
