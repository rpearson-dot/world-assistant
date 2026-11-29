"""The Rooms page (/rooms, In the home → Rooms): Home Assistant's floors and rooms as World Assistant has them, with each
room's quiet hours and the air conditioners and thermostats in it. Holds no data and never builds HTML from it."""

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
.floor h2 { margin-top: 18px; } .room { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px; padding: 10px 0; border-top: 1px solid var(--line); }
.room .nm { min-width: 11em; font-weight: 650; } .room .dv { color: var(--dim); font-size: 13px; flex: 1 1 14em; }
.gone { opacity: .55; }
</style></head><body><main>
<!--NAV-->
<h1>Rooms</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary" type="button">Load</button>
<button id="sync" type="button">Update from Home Assistant</button></div>
<p id="msg" class="err"></p>
<p class="dim">The rooms and floors are copied from Home Assistant and kept up to date from there. Quiet hours are set here
and apply to devices that make noise, which means air conditioners: in a room's quiet hours the plan never starts or
changes them (a unit's own quiet hours, on the Air conditioning page, win over its room's). Radiators and their valves
ignore quiet hours: if one is noisy it needs maintenance.</p>
<div class="card" id="ctlbox"><h2>Radiator valves</h2>
  <p><label><input id="trv" type="checkbox"> Let World Assistant set the radiator valves</label></p>
  <p class="dim small">Off by default. When on, a valve in a room with a target is moved coarsely: opened a couple of degrees
  when the room is more than half a degree below its target, eased off when above, and otherwise left at the target; at
  most once an hour, judged by the room's own sensors (a valve reads warm beside its radiator). A heat pump system is
  slow and steady, so fine control would only add noise. A valve in a room with no target is never set. Low batteries are reported either way.</p>
  <p id="trvmsg" class="dim small"></p></div>
<div id="list"></div>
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
function draw(rs, vmap) {
  const box = $('list'); box.replaceChildren();
  if (!rs.length) { box.append(el('p', 'No rooms yet. Press Update from Home Assistant.', 'dim')); return; }
  let floor = null, sec = null;
  for (const r of rs) {
    if (sec === null || r.floor !== floor) { floor = r.floor; sec = el('div', null, 'card floor'); sec.append(el('h2', floor || 'No floor')); box.append(sec); }
    const row = el('div', null, 'room' + (r.present ? '' : ' gone'));
    row.append(el('span', r.name + (r.present ? '' : ' (no longer in Home Assistant)'), 'nm'));
    const q = (r.quiet && r.quiet[0]) || {};
    const a = el('input'); a.type = 'time'; a.value = q.start || '';
    const b = el('input'); b.type = 'time'; b.value = q.end || '';
    const tg = el('input'); tg.type = 'number'; tg.step = '0.5'; tg.min = '10'; tg.max = '26'; tg.style.width = '5em'; tg.value = r.target_c != null ? r.target_c : '';
    const save = el('button', 'Save'); save.type = 'button';
    const note = el('span', '', 'dim small');
    save.onclick = async () => { note.textContent = '...'; try { await call('PUT', '/v1/rooms/' + encodeURIComponent(r.area_id), { quiet_from: a.value || null, quiet_to: b.value || null, target_c: tg.value === '' ? null : Number(tg.value) }); note.textContent = 'Saved.'; } catch (e) { note.textContent = e.message; } };
    const la = el('label', 'Quiet from '); la.append(a); const lb = el('label', 'to '); lb.append(b);
    const lt = el('label', 'Target °C '); lt.append(tg);
    row.append(lt, la, lb, save, note);
    row.append(el('span', r.devices.length ? r.devices.join(', ') : 'no air conditioners or thermostats', 'dv'));
    sec.append(row);
    const rv = vmap[r.area_id];
    if (rv) {
      const src = rv.sources || [], only = src.length && src.every(x => x.valve);
      const t = el('div', null, 'dv small');
      t.textContent = rv.room_c == null ? '  Room temperature: none. This room has no temperature sensor, so its valves are left alone.'
        : '  Room temperature: ' + rv.room_c + ' °C from ' + src.map(x => x.name).join(', ') + (only ? ' (the valve itself, which reads warm; a sensor in the room would be better)' : '');
      sec.append(t);
    }
    for (const v of (vmap[r.area_id] || {}).valves || []) {
      const line = el('div', null, 'dv small');
      const bits = [v.name + ': ' + (v.current_c != null ? 'reads ' + v.current_c + ' °C' : 'no reading') + (v.target_c != null ? ', set to ' + v.target_c + ' °C' : '')];
      if (v.battery_pct != null) bits.push('battery ' + Math.round(v.battery_pct) + '%' + (v.battery_low ? ' (low)' : ''));
      else if (v.battery_low) bits.push('battery low');
      bits.push(v.want_c != null ? 'would set to ' + v.want_c + ' °C: ' + v.why : v.why);
      line.textContent = '  Radiator valve - ' + bits.join('; ');
      sec.append(line);
    }
  }
}
async function load() {
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  msg.textContent = '';
  let vmap = {};
  try {
    const v = await call('GET', '/v1/rooms/valves');
    for (const r of v.rooms) vmap[r.area_id] = r;
    $('trv').checked = !!v.control.on; $('trvmsg').textContent = Object.keys(vmap).length ? '' : 'No radiator valves found in Home Assistant rooms yet.';
  } catch (e) { $('trvmsg').textContent = e.message; }
  try { draw((await call('GET', '/v1/rooms')).rooms, vmap); } catch (e) { msg.textContent = e.message; }
}
$('trv').onchange = async () => { try { await call('PUT', '/v1/rooms/control', { on: $('trv').checked }); } catch (e) { $('trvmsg').textContent = e.message; $('trv').checked = !$('trv').checked; } };
$('go').onclick = load;
$('sync').onclick = async () => { msg.textContent = ''; try { await call('POST', '/v1/rooms/sync'); await load(); } catch (e) { msg.textContent = e.message; } };
load();
</script></main></body></html>"""


@page_router.get("/rooms", response_class=HTMLResponse, include_in_schema=False)
async def rooms_page(request: Request) -> str:
    return themed(PAGE, "rooms", request)
