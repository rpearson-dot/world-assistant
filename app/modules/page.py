"""The Modules page: every module with a master switch, what it is for, what it depends on and its keys.

The page holds no data; everything comes from /v1/modules. A module's keys (and the outside sources that need no key) are set,
tested, forgotten and switched on or off from its own card. A key that an outside service paused because we asked too often
shows the reason beside its switch and comes back by itself; one you switched off stays off until you switch it on.
Choices apply within seconds, with no restart.
"""

from __future__ import annotations

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Modules and keys</title>
<style>
/*BASE_CSS*/
  main { padding: 10px 14px; } h1 { margin: 2px 0 8px; }
  .bar { margin-bottom: 8px; } .card { padding: 8px 12px; margin-bottom: 8px; } .card h2 { margin: 0 0 4px; }
  .top { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: center; } .top p { margin: 0; flex: 1 1 260px; }
  .mod { border-top: 1px solid var(--line); } .mod:first-of-type { border-top: 0; }
  .mod > summary { display: flex; gap: 8px 10px; align-items: center; padding: 5px 0; list-style: none; cursor: pointer; font-weight: 400; }
  .mod > summary::-webkit-details-marker { display: none; }
  .mod > summary::before { content: '\\25B8'; color: var(--dim); width: 1em; flex: none; } .mod[open] > summary::before { content: '\\25BE'; }
  .mod .nm { font-weight: 650; flex: none; } .mod .one { color: var(--dim); font-size: 13px; flex: 1 1 200px; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .mod.dis .nm, .mod.dis .one { opacity: .55; }
  .tag { font-size: 11px; padding: 0 7px; border-radius: 999px; border: 1px solid var(--line); color: var(--dim); white-space: nowrap; }
  .tag.ok { color: var(--good); border-color: var(--good); } .tag.bad { color: var(--bad); border-color: var(--bad); } .tag.warn { color: var(--warn); border-color: var(--warn); }
  .body { padding: 0 0 8px 20px; display: grid; gap: 6px; font-size: 13px; } .body p { margin: 0; }
  .facts { display: grid; grid-template-columns: max-content 1fr; gap: 1px 12px; margin: 0; } .facts dt { color: var(--dim); } .facts dd { margin: 0; }
  .krow { display: flex; flex-wrap: wrap; gap: 4px 8px; align-items: center; padding: 4px 0; border-top: 1px dashed var(--line); }
  .krow .kn { flex: 1 1 190px; min-width: 0; } .krow .kn b { font-weight: 650; } .krow .kn span { display: block; color: var(--dim); font-size: 12px; }
  .krow input[type=password] { flex: 1 1 150px; padding: 4px 8px; } .krow button { padding: 3px 9px; font-size: 13px; }
  .krow .note { flex: 1 1 100%; font-size: 12px; color: var(--warn); } .krow .note.user { color: var(--dim); } .krow .res { flex: 1 1 100%; font-size: 12px; }
  .sw { position: relative; display: inline-block; width: 34px; height: 18px; flex: none; }
  .sw input { opacity: 0; width: 100%; height: 100%; margin: 0; position: absolute; inset: 0; cursor: pointer; z-index: 1; }
  .sw i { position: absolute; inset: 0; border-radius: 999px; background: var(--chip); border: 1px solid var(--line); transition: background .15s; }
  .sw i::after { content: ''; position: absolute; top: 1px; left: 1px; width: 14px; height: 14px; border-radius: 50%; background: var(--dim); transition: transform .15s, background .15s; }
  .sw input:checked + i { background: var(--good-bg); border-color: var(--good); } .sw input:checked + i::after { transform: translateX(16px); background: var(--good); }
  .sw input:disabled { cursor: default; } .sw input:disabled + i { opacity: .5; }
  .choices { display: grid; gap: 2px; margin-top: 4px; } .choices div { font-size: 13px; } .choices b { display: inline-block; min-width: 9em; }
</style></head><body><main>
<!--NAV-->
<h1>Modules and keys</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary">Load</button></div>
<p id="msg" class="err"></p>
<div id="ui" hidden>
  <div class="card top"><p class="dim" id="intro"></p>
    <button id="essentials" type="button">Essentials only</button><button id="everything" type="button">Everything on</button></div>
  <div id="groups"></div>
  <div class="card"><h2>Where your keys are kept</h2><p id="secretsnow" class="dim" style="margin:0"></p><div class="choices" id="choices"></div></div>
</div>
<script>
const $ = id => document.getElementById(id), tok = $('t');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
const hdr = j => Object.assign({ Authorization: 'Bearer ' + tok.value }, j ? { 'Content-Type': 'application/json' } : {});
async function api(path, opts) {
  const r = await fetch(path, Object.assign({ headers: hdr(opts && opts.body) }, opts || {}));
  let d = null; try { d = await r.json(); } catch (e) {}
  if (!r.ok) throw new Error((d && d.detail) || r.status);
  return d;
}
const CATS = { transport: 'Getting around', place: 'Places and what is near them', energy: 'Energy and vehicles', home: 'In the home', network: 'Your network', service: 'Services', data: 'Other data' };
const STATE = { ready: ['ready', 'ok'], limited: ['works, better with a key', 'warn'], waiting: ['set up, no run yet', ''], off: ['poll switched off', 'warn'], missing: ['needs a key', 'bad'], failing: ['last run failed', 'bad'] };
const opened = new Set(), results = {}; let last = null, names = {};
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
function toggle(on, onchange, disabled) {
  const w = el('label', 'sw'), cb = document.createElement('input'); cb.type = 'checkbox'; cb.checked = on; cb.disabled = !!disabled;
  cb.onchange = () => onchange(cb.checked, cb); w.append(cb, document.createElement('i')); w.onclick = e => e.stopPropagation(); return w;
}
function at(iso) { const d = new Date(iso); return isNaN(d) ? '' : d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }); }
function nameOf(id) { return names[id] || id; }
function fact(dl, k, v) { if (v && v.length) { dl.append(el('dt', null, k), el('dd', null, Array.isArray(v) ? v.join(', ') : v)); } }
function keyRow(m, k) {
  const row = el('div', 'krow'), kn = el('div', 'kn'), b = el('b', null, k.name);
  kn.append(b, el('span', null, (k.label || '') + (k.kind === 'key' ? ' \\u00b7 ' + (k.set ? 'set (' + k.source + ')' : 'not set') : '')));
  row.append(kn);
  if (k.kind === 'key' && k.settable) {
    const inp = el('input'); inp.type = 'password'; inp.placeholder = k.set ? 'replace the key' : 'paste the key'; inp.autocomplete = 'off';
    const save = el('button', null, 'Save'), forget = el('button', null, 'Forget'); save.type = forget.type = 'button';
    save.onclick = async () => { if (!inp.value.trim()) return; try { await api('/v1/settings/keys/' + k.name, { method: 'PUT', body: JSON.stringify({ value: inp.value.trim() }) }); results[k.name] = 'Saved.'; await load(); } catch (e) { results[k.name] = e.message; await load(); } };
    forget.disabled = !k.set || k.source === 'file' || k.source === 'env' || k.source === 'vault';
    forget.title = forget.disabled ? 'Only a key saved here can be forgotten here' : '';
    forget.onclick = async () => { try { await api('/v1/settings/keys/' + k.name, { method: 'DELETE' }); results[k.name] = 'Forgotten.'; await load(); } catch (e) { results[k.name] = e.message; await load(); } };
    row.append(inp, save, forget);
  }
  if (k.kind === 'key' && m.testable) {
    const t = el('button', null, 'Test'); t.type = 'button'; t.disabled = !k.set;
    t.onclick = async () => { t.disabled = true; t.textContent = 'Testing...'; try { const r = await api('/v1/modules/' + m.id + '/test', { method: 'POST' }); results[k.name] = (r.ok === true ? 'OK: ' : r.ok === false ? 'Failed: ' : '') + r.message; } catch (e) { results[k.name] = e.message; } await load(); };
    row.append(t);
  }
  row.append(toggle(k.enabled, async (on, cb) => { try { await api('/v1/modules/feeds/' + k.name + (on ? '/enable' : '/disable'), { method: 'POST' }); await load(); } catch (e) { $('msg').textContent = e.message; cb.checked = !on; } }));
  if (!k.enabled) {
    row.append(k.by === 'rate-limit'
      ? el('div', 'note', 'Paused: ' + (k.reason || 'asked too often') + '. Back on automatically' + (k.until ? ' at ' + at(k.until) : ' soon') + '.')
      : el('div', 'note user', 'Switched off by you. It stays off until you switch it on.'));
  }
  if (results[k.name]) row.append(el('div', 'res ' + (/^(OK|Saved|Forgotten)/.test(results[k.name]) ? 'ok' : 'err'), results[k.name]));
  return row;
}
function moduleRow(m) {
  const d = el('details', 'mod' + (m.enabled ? '' : ' dis')); d.open = opened.has(m.id);
  d.ontoggle = () => { if (d.open) opened.add(m.id); else opened.delete(m.id); };
  const s = el('summary'), st = STATE[m.state] || [m.state, ''];
  s.append(toggle(m.enabled, (on, cb) => flip(m.id, on, cb), m.core), el('span', 'nm', m.name)); d.append(s);
  const body = el('div', 'body'), tags = el('p');
  tags.append(el('span', 'tag ' + (m.enabled ? st[1] : ''), m.enabled ? st[0] : 'off'));
  if (m.key_rows.some(k => !k.enabled)) tags.append(' ', el('span', 'tag warn', m.key_rows.some(k => !k.enabled && k.by === 'rate-limit') ? 'paused' : 'a key is off'));
  if (m.suggested) tags.append(' ', el('span', 'tag ok', 'suggested'));
  body.append(tags, el('p', null, m.unlocks));
  const dl = el('dl', 'facts');
  fact(dl, 'Role', m.role);
  fact(dl, 'Reads', m.reads);
  fact(dl, 'Gives', m.gives);
  fact(dl, 'Controls', m.controls);
  fact(dl, 'Needs', m.needs.map(nameOf));
  fact(dl, 'Uses if there', m.uses.map(nameOf));
  fact(dl, 'Needed by', m.needed_by.map(nameOf));
  fact(dl, 'Used by', m.used_by.map(nameOf));
  fact(dl, 'People', m.people === 'aware' ? 'asks who is acting and may adjust what it shows' : 'does not care who is acting');
  fact(dl, 'Optional container', m.services);
  if (m.suggested) fact(dl, 'Suggested', m.suggested);
  body.append(dl);
  if (m.key_rows.length) {
    if (m.any_key) body.append(el('p', 'dim', 'One of these keys is enough.'));
    else if (m.key_optional) body.append(el('p', 'dim', 'Works without a key, better with one.'));
    for (const k of m.key_rows) body.append(keyRow(m, k));
  }
  for (const r of m.runs || []) {
    const bad = r.status === 'error' || r.error;
    body.append(el('p', bad ? 'err' : 'dim', 'Last run of ' + r.job + ': ' + r.status + ' at ' + new Date(r.at).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) + (r.error ? ' (' + r.error + ')' : '') + (r.said ? ' \u2014 ' + r.said : '')));
  }
  for (const a of m.actions || []) {
    const row = el('div', 'krow'), b = el('button', null, a.label); b.type = 'button';
    b.onclick = async () => { b.disabled = true; try { const r = await api(a.path, { method: 'POST' }); results[a.path] = r.message || 'Done.'; } catch (e) { results[a.path] = 'Failed: ' + e.message; } await load(); };
    row.append(b); if (results[a.path]) row.append(el('div', 'res', results[a.path])); body.append(row);
  }
  if (m.note) body.append(el('p', 'dim', m.note));
  if (m.link) { const a = el('a', null, 'Where to get a key'); a.href = m.link; a.target = '_blank'; a.rel = 'noopener'; body.append(a); }
  if (m.error) body.append(el('p', 'err', m.error));
  d.append(body); return d;
}
function render(d) {
  last = d; names = {}; for (const m of d.modules) names[m.id] = m.name;
  $('intro').textContent = d.chosen ? 'Switch a module with its slider; open it for what it is for, what it depends on, and its keys. Changes apply within seconds.'
    : 'Nothing has been chosen yet, so every module is on. Switch off what you do not want, or start with the essentials.';
  const groups = $('groups'); groups.replaceChildren();
  const cats = d.categories || CATS;
  for (const cat of Object.keys(cats)) {
    const mods = d.modules.filter(m => m.category === cat && !m.core && m.listed !== false); if (!mods.length) continue;
    const card = el('div', 'card'); card.append(el('h2', null, cats[cat]));
    for (const m of mods) card.append(moduleRow(m));
    groups.append(card);
  }
  $('secretsnow').textContent = 'Now: ' + d.secrets.backend + '. Changing it is a setting in .env and a restart; each choice says how.';
  $('choices').replaceChildren(...d.secrets.choices.map(c => { const r = el('div'); r.append(el('b', null, c.name + (c.id === d.secrets.backend ? ' (in use)' : '')), c.how); return r; }));
}
async function load() {
  $('msg').textContent = '';
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  try { render(await api('/v1/modules')); $('ui').hidden = false; } catch (e) { $('msg').textContent = e.message; }
}
async function flip(id, on, cb) {
  try { render(await api('/v1/modules/' + id + (on ? '/enable' : '/disable'), { method: 'POST' })); }
  catch (e) { $('msg').textContent = e.message; cb.checked = !on; }
}
$('essentials').onclick = async () => { try { render(await api('/v1/modules', { method: 'PUT', body: JSON.stringify({ mode: 'only', on: [] }) })); } catch (e) { $('msg').textContent = e.message; } };
$('everything').onclick = async () => { try { render(await api('/v1/modules', { method: 'DELETE' })); } catch (e) { $('msg').textContent = e.message; } };
$('go').onclick = load;
setInterval(() => { const a = document.activeElement; if (tok.value && !document.hidden && !(a && a.tagName === 'INPUT' && a.value)) load(); }, 60000);
if (tok.value) load();
</script></main></body></html>"""
