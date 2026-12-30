"""The Modules tab of Settings: every module with a master switch, what it is for, what it depends on and its keys, then the
3rd party modules and where the keys are kept.

Settings (app/settings_page.py) puts these three pieces into its page; the page's own helpers ($, api, el) are used. There is
no separate page: /modules sends you to Settings. The tab holds no data; everything comes from /v1/modules and /v1/outside.
A module's keys (and the outside sources that need no key) are set, tested, forgotten and switched on or off from its own row.
A key that an outside service paused because we asked too often shows the reason beside its switch and comes back by itself; one
you switched off stays off until you switch it on. Choices apply within seconds, with no restart.
"""

from __future__ import annotations

MODULES_CSS = """
  .mtop { display: flex; flex-wrap: wrap; gap: 6px 10px; align-items: center; } .mtop > p { margin: 0; flex: 1 1 260px; }
  .mod { border-top: 1px solid var(--line); } .mod:first-of-type { border-top: 0; }
  .mod > summary { display: flex; gap: 8px 10px; align-items: center; padding: 5px 0; list-style: none; cursor: pointer; font-weight: 400; }
  .mod > summary::-webkit-details-marker { display: none; }
  .mod > summary::before { content: '\\25B8'; color: var(--dim); width: 1em; flex: none; } .mod[open] > summary::before { content: '\\25BE'; }
  .mod .nm { font-weight: 650; flex: none; } .mod .one { color: var(--dim); font-size: 13px; flex: 1 1 200px; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .mod.dis .nm, .mod.dis .one { opacity: .55; }
  .tag { font-size: 11px; padding: 0 7px; border-radius: 999px; border: 1px solid var(--line); color: var(--dim); white-space: nowrap; }
  .tag.ok { color: var(--good); border-color: var(--good); } .tag.bad { color: var(--bad); border-color: var(--bad); } .tag.warn { color: var(--warn); border-color: var(--warn); }
  .mbody { padding: 0 0 8px 20px; display: grid; gap: 6px; font-size: 13px; } .mbody p { margin: 0; }
  .facts { display: grid; grid-template-columns: max-content 1fr; gap: 1px 12px; margin: 0; } .facts dt { color: var(--dim); } .facts dd { margin: 0; }
  .krow { display: flex; flex-wrap: wrap; gap: 4px 8px; align-items: center; padding: 4px 0; border-top: 1px dashed var(--line); }
  .krow .kn { flex: 1 1 190px; min-width: 0; } .krow .kn b { font-weight: 650; } .krow .kn span { display: block; color: var(--dim); font-size: 12px; }
  .krow input[type=password] { flex: 1 1 150px; padding: 4px 8px; } .krow button { padding: 3px 9px; font-size: 13px; }
  .krow .note { flex: 1 1 100%; font-size: 12px; color: var(--warn); } .krow .note.user { color: var(--dim); } .krow .res { flex: 1 1 100%; font-size: 12px; }
  .tg { position: relative; display: inline-block; width: 34px; height: 18px; flex: none; }
  .tg input { opacity: 0; width: 100%; height: 100%; margin: 0; position: absolute; inset: 0; cursor: pointer; z-index: 1; }
  .tg i { position: absolute; inset: 0; border-radius: 999px; background: var(--chip); border: 1px solid var(--line); transition: background .15s; }
  .tg i::after { content: ''; position: absolute; top: 1px; left: 1px; width: 14px; height: 14px; border-radius: 50%; background: var(--dim); transition: transform .15s, background .15s; }
  .tg input:checked + i { background: var(--good-bg); border-color: var(--good); } .tg input:checked + i::after { transform: translateX(16px); background: var(--good); }
  .tg input:disabled { cursor: default; } .tg input:disabled + i { opacity: .5; }
  .mqf { display: grid; gap: 6px; margin: 4px 0; } .mqf label { display: grid; gap: 2px; font-size: 12px; color: var(--dim); }
  .mqf .r { display: flex; flex-wrap: wrap; gap: 6px 10px; } .mqf input[type=text], .mqf input[type=password], .mqf input[type=number] { padding: 4px 8px; }
  .mqf label.sw { display: flex; gap: 8px; align-items: center; color: inherit; font-size: 13px; }
  .mqf .note { background: var(--warn-bg); color: var(--warn); border-radius: 8px; padding: 6px 10px; font-size: 12px; }
  .mchoices { display: grid; gap: 2px; margin-top: 4px; } .mchoices div { font-size: 13px; } .mchoices b { display: inline-block; min-width: 9em; }
"""

MODULES_HTML = """<section data-pane="modules">
  <div class="card mtop"><p class="dim" id="mintro"></p>
    <button id="messentials" type="button">Essentials only</button><button id="meverything" type="button">Everything on</button></div>
  <div id="mgroups"></div>
  <div class="card"><h2>3rd party modules</h2>
    <p class="dim small">Modules other people publish on GitHub. Each runs in its own sealed container and can reach only what it
    declares and you agree to. Its image must be signed by its own repository, carry proof of where it was built and a
    software bill of materials, and pass a vulnerability scan. Updates install by themselves unless one asks for more,
    or fails a check: then it waits for you.</p>
    <div class="field"><input id="xrepo" placeholder="github.com/owner/name" autocomplete="off">
      <button id="xread" class="primary" type="button">Read it</button></div>
    <p id="xmsg" class="dim"></p>
    <div id="xlist"></div>
    <div id="xkeys"></div></div>
  <div hidden><div id="msecrets" class="mqf"><p class="dim">Where your keys are kept</p><p id="msecretsnow" class="dim" style="margin:0"></p><div class="mchoices" id="mchoices"></div>
    <p id="kwarn" class="note" hidden></p>
    <div id="tovault" class="keycard" hidden><div class="name">Move the keys into the vault</div>
      <p class="dim" id="tvtext"></p>
      <label>Vault token
        <div class="field"><input id="tvtoken" type="password" autocomplete="off" placeholder="Paste the token">
        <button id="tvgo" class="primary" type="button">Copy to the vault</button></div></label>
      <span class="dim" id="tvmsg"></span></div></div></div>
</section>"""

MODULES_JS = """const MSTATE = { ready: ['ready', 'ok'], limited: ['works, better with a key', 'warn'], waiting: ['set up, no run yet', ''], off: ['poll switched off', 'warn'], missing: ['needs a key', 'bad'], failing: ['last run failed', 'bad'] };
const mOpened = new Set(), mResults = {}; let mLast = null, mNames = {};
function mToggle(on, onchange, disabled) {
  const w = el('label', 'tg'), cb = document.createElement('input'); cb.type = 'checkbox'; cb.checked = on; cb.disabled = !!disabled;
  cb.onchange = () => onchange(cb.checked, cb); w.append(cb, document.createElement('i')); w.onclick = e => e.stopPropagation(); return w;
}
function mAt(iso) { const d = new Date(iso); return isNaN(d) ? '' : d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }); }
function mNameOf(id) { return mNames[id] || id; }
function mFact(dl, k, v) { if (v && v.length) { dl.append(el('dt', null, k), el('dd', null, Array.isArray(v) ? v.join(', ') : v)); } }
function mKeyRow(m, k) {
  const row = el('div', 'krow'), kn = el('div', 'kn'), b = el('b', null, k.name);
  kn.append(b, el('span', null, (k.label || '') + (k.kind === 'key' ? ' \\u00b7 ' + (k.set ? 'set (' + k.source + ')' : 'not set') : '')));
  row.append(kn);
  if (k.kind === 'key' && k.settable) {
    const inp = el('input'); inp.type = 'password'; inp.placeholder = k.set ? 'replace the key' : 'paste the key'; inp.autocomplete = 'off';
    const save = el('button', null, 'Save'), forget = el('button', null, 'Forget'); save.type = forget.type = 'button';
    save.onclick = async () => { if (!inp.value.trim()) return; try { await api('/v1/settings/keys/' + k.name, { method: 'PUT', body: JSON.stringify({ value: inp.value.trim() }) }); mResults[k.name] = 'Saved.'; await modLoad(); } catch (e) { mResults[k.name] = e.message; await modLoad(); } };
    forget.disabled = !k.set || k.source === 'file' || k.source === 'env' || k.source === 'vault';
    forget.title = forget.disabled ? 'Only a key saved here can be forgotten here' : '';
    forget.onclick = async () => { try { await api('/v1/settings/keys/' + k.name, { method: 'DELETE' }); mResults[k.name] = 'Forgotten.'; await modLoad(); } catch (e) { mResults[k.name] = e.message; await modLoad(); } };
    row.append(inp, save, forget);
  }
  if (k.kind === 'key' && m.testable) {
    const t = el('button', null, 'Test'); t.type = 'button'; t.disabled = !k.set;
    t.onclick = async () => { t.disabled = true; t.textContent = 'Testing...'; try { const r = await api('/v1/modules/' + m.id + '/test', { method: 'POST' }); mResults[k.name] = (r.ok === true ? 'OK: ' : r.ok === false ? 'Failed: ' : '') + r.message; } catch (e) { mResults[k.name] = e.message; } await modLoad(); };
    row.append(t);
  }
  row.append(mToggle(k.enabled, async (on, cb) => { try { await api('/v1/modules/feeds/' + k.name + (on ? '/enable' : '/disable'), { method: 'POST' }); await modLoad(); } catch (e) { $('msg').textContent = e.message; cb.checked = !on; } }));
  if (!k.enabled) {
    row.append(k.by === 'rate-limit'
      ? el('div', 'note', 'Paused: ' + (k.reason || 'asked too often') + '. Back on automatically' + (k.until ? ' at ' + mAt(k.until) : ' soon') + '.')
      : el('div', 'note user', 'Switched off by you. It stays off until you switch it on.'));
  }
  if (mResults[k.name]) row.append(el('div', 'res ' + (/^(OK|Saved|Forgotten)/.test(mResults[k.name]) ? 'ok' : 'err'), mResults[k.name]));
  return row;
}
function mqAgo(iso) {
  if (!iso) return '';
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  return m < 1 ? 'just now' : m < 120 ? m + ' min ago' : m < 2880 ? Math.round(m / 60) + ' h ago' : Math.round(m / 1440) + ' days ago';
}
function mqField(label, type, extra) {
  const l = el('label', null, label), i = document.createElement('input'); i.type = type; i.autocomplete = 'off';
  for (const k in (extra || {})) i.setAttribute(k, extra[k]);
  l.append(i); return [l, i];
}
// the broker's settings, in the MQTT row of the core list (the broker World Assistant sends its sensors to)
function mMqttPanel() {
  const box = el('div', 'mqf'), now = el('p', 'dim'), msg = el('span', 'dim');
  const [lh, host] = mqField('Server (a host name or IP address; with encryption on, the name the certificate is for)', 'text', { placeholder: '192.168.1.10 or mqtt.example.com' });
  const [lp, port] = mqField('Port', 'number', { min: 1, max: 65535, style: 'width:110px' });
  const [lu, user] = mqField('User', 'text', { style: 'width:180px' });
  const [lw, pw] = mqField('Password', 'password', { autocomplete: 'new-password' });
  const tls = document.createElement('input'); tls.type = 'checkbox';
  const lt = el('label', 'sw'); lt.append(tls, el('span', null, 'Encrypted (TLS): the broker certificate is checked against the server name'));
  const bundled = el('p', 'note', 'This is the broker bundled with World Assistant. Its password is managed by the stack (mqtt_password.txt), and inside the stack the connection never leaves this server, so encryption is not needed here. To encrypt connections from outside (a car OVMS module), add certificates to the broker (docs/mqtt-tls.md).');
  bundled.hidden = true;
  const row = el('div', 'r'); row.append(lp, lu, lw);
  const bt = el('button', null, 'Test connection'), bs = el('button', 'primary', 'Save'), br = el('button', null, 'Use .env'), bc = el('button', null, 'Download ca.pem');
  for (const b of [bt, bs, br, bc]) b.type = 'button';
  bc.hidden = true;
  const acts = el('div', 'r'); acts.append(bt, bs, br, bc, msg);
  box.append(now, lh, row, lt, bundled, acts);
  const form = () => ({ host: host.value.trim(), port: parseInt(port.value, 10) || (tls.checked ? 8883 : 1883), user: user.value.trim(), tls: tls.checked, password: pw.value || null });
  function show(d) {
    host.value = d.host; port.value = d.port; user.value = d.user; tls.checked = d.tls; pw.value = '';
    const WHERE = { settings: 'saved here', file: 'in mqtt_password.txt', env: 'in the environment' };
    pw.placeholder = d.password_set ? 'Set ' + (WHERE[d.password_source] || 'in the ' + d.password_source) + ': leave empty to keep' : 'None set';
    bundled.hidden = !d.bundled; pw.disabled = !!d.bundled;
    const lpub = d.last_publish, where = d.host ? d.host + ':' + d.port : 'nowhere';
    const state = !d.active ? 'Not publishing: no server set.'
      : lpub && lpub.ok ? 'Publishing to ' + where + (d.tls ? ', encrypted' : ', not encrypted') + '. Last sent ' + mqAgo(lpub.at) + '.'
      : lpub ? 'Could not publish to ' + where + ': ' + lpub.error : 'Publishing to ' + where + '; the first send is due within a few minutes.';
    now.textContent = state + (d.source === 'settings' ? ' (Settings here, which override .env.)' : ' (From .env.)');
    now.className = lpub && !lpub.ok && d.active ? 'err' : 'dim';
    br.disabled = d.source !== 'settings'; bc.hidden = !d.ca_available;
  }
  tls.onchange = () => {
    const v = port.value;
    if (tls.checked && (v === '' || v === '1883')) port.value = 8883;
    if (!tls.checked && (v === '' || v === '8883')) port.value = 1883;
  };
  const say = (t, cls) => { msg.textContent = t; msg.className = cls || 'dim'; };
  bt.onclick = async () => {
    say('Connecting...');
    try { const r = await api('/v1/settings/mqtt/test', { method: 'POST', body: JSON.stringify(form()) }); say(r.ok ? 'Connected.' : 'Could not connect: ' + r.error, r.ok ? 'ok' : 'err'); }
    catch (e) { say(e.message, 'err'); }
  };
  bs.onclick = async () => {
    try { show(await api('/v1/settings/mqtt', { method: 'PUT', body: JSON.stringify(form()) })); say('Saved. The worker uses it from its next send (every few minutes).'); }
    catch (e) { say(e.message, 'err'); }
  };
  br.onclick = async () => {
    try { show(await api('/v1/settings/mqtt', { method: 'DELETE' })); say('Back to the settings in .env.'); }
    catch (e) { say(e.message, 'err'); }
  };
  bc.onclick = async () => {
    const r = await fetch('/v1/settings/mqtt/ca', { headers: { Authorization: 'Bearer ' + tok.value } });
    if (!r.ok) { say('No CA certificate: ' + r.status, 'err'); return; }
    const url = URL.createObjectURL(await r.blob()), a = document.createElement('a');
    a.href = url; a.download = 'world-assistant-mqtt-ca.pem'; document.body.append(a); a.click(); a.remove(); URL.revokeObjectURL(url);
  };
  api('/v1/settings/mqtt').then(show).catch(e => say(e.message, 'err'));
  return box;
}
// where the logs go, in the Logging row of the core list (set on Logs → Send the logs to a syslog server)
function mLogPanel() {
  const box = el('div', 'mqf'), now = el('p', 'dim', 'Reading...');
  const a = el('a', null, 'Change where they go (Logs, Send to a server)'); a.href = '/logs/forwarding';
  box.append(now, a);
  const WHERE = { off: 'Not sent anywhere: each process keeps its own log, and problems are on the Logs page.', bundled: 'Sent to the provided server (wa-logs), kept in daily files.' };
  api('/v1/logs/forwarding').then(d => {
    const s = d.settings || {};
    now.textContent = (WHERE[s.mode] || 'Sent to your server ' + s.host + ':' + s.port + ' over ' + String(s.protocol || '').toUpperCase() + '.')
      + (s.mode !== 'off' ? ' Lowest level: ' + s.level + '.' + (s.containers ? ' The database, Redis and the front door too.' : '') : '');
  }).catch(e => { now.textContent = e.message; now.className = 'err'; });
  return box;
}
// the part of the UK and the next bank holidays, in the Bank holidays row of the core list
function mHolidayPanel() {
  const box = el('div', 'mqf'), sel = document.createElement('select'), msg = el('span', 'dim'), list = el('ul', 'dim');
  const l = el('label', null, 'Part of the UK '); l.append(sel);
  const show = d => {
    sel.replaceChildren(); for (const k in d.divisions) { const o = el('option', null, d.divisions[k]); o.value = k; sel.append(o); }
    sel.value = d.division; list.replaceChildren();
    for (const h of d.next.slice(0, 5)) list.append(el('li', null, h.date + '  ' + h.title));
    if (!d.next.length) list.append(el('li', null, 'None listed.'));
  };
  sel.onchange = async () => {
    try { show(await api('/v1/bank-holidays/division', { method: 'PUT', body: JSON.stringify({ division: sel.value }) })); msg.textContent = 'Saved.'; }
    catch (e) { msg.textContent = e.message; }
  };
  box.append(l, msg, el('p', null, 'Next bank holidays'), list);
  api('/v1/bank-holidays').then(show).catch(e => { msg.textContent = e.message; });
  return box;
}
function mModRow(m) {
  const d = el('details', 'mod' + (m.enabled ? '' : ' dis')); d.open = mOpened.has(m.id);
  d.ontoggle = () => { if (d.open) mOpened.add(m.id); else mOpened.delete(m.id); };
  const s = el('summary'), st = MSTATE[m.state] || [m.state, ''];
  s.append(mToggle(m.enabled, (on, cb) => modFlip(m.id, on, cb), m.core), el('span', 'nm', m.name)); d.append(s);
  const body = el('div', 'body'), tags = el('p');
  tags.append(el('span', 'tag ' + (m.enabled ? st[1] : ''), m.enabled ? st[0] : 'off'));
  if (m.key_rows.some(k => !k.enabled)) tags.append(' ', el('span', 'tag warn', m.key_rows.some(k => !k.enabled && k.by === 'rate-limit') ? 'paused' : 'a key is off'));
  if (m.suggested) tags.append(' ', el('span', 'tag ok', 'suggested'));
  body.append(tags, el('p', null, m.unlocks));
  const dl = el('dl', 'facts');
  mFact(dl, 'Role', m.role);
  mFact(dl, 'Reads', m.reads);
  mFact(dl, 'Gives', m.gives);
  mFact(dl, 'Controls', m.controls);
  mFact(dl, 'Acts on its own', (m.acts || []).map(a => a.what + ' (' + a.starts + ' until you switch it on: ' + a.switch + ')'));
  mFact(dl, 'Needs', m.needs.map(mNameOf));
  mFact(dl, 'Uses if there', m.uses.map(mNameOf));
  mFact(dl, 'Needed by', m.needed_by.map(mNameOf));
  mFact(dl, 'Used by', m.used_by.map(mNameOf));
  mFact(dl, 'People', m.people === 'aware' ? 'asks who is acting and may adjust what it shows' : 'does not care who is acting');
  mFact(dl, 'Optional container', m.services);
  if (m.suggested) mFact(dl, 'Suggested', m.suggested);
  body.append(dl);
  if (m.id === 'mqtt') body.append(mMqttPanel());
  if (m.id === 'bankholidays') body.append(mHolidayPanel());
  if (m.id === 'logs') body.append(mLogPanel());
  if (m.id === 'secrets') body.append(MSEC);  // the keys card's own controls, moved into the row
  if (m.key_rows.length) {
    if (m.any_key) body.append(el('p', 'dim', 'One of these keys is enough.'));
    else if (m.key_optional) body.append(el('p', 'dim', 'Works without a key, better with one.'));
    for (const k of m.key_rows) body.append(mKeyRow(m, k));
  }
  for (const r of m.runs || []) {
    const bad = r.status === 'error' || r.status === 'interrupted' || r.error;
    body.append(el('p', bad ? 'err' : 'dim', 'Last run of ' + r.job + ': ' + r.status + ' at ' + new Date(r.at).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) + (r.error ? ' (' + r.error + ')' : '') + (r.said ? ' \u2014 ' + r.said : '')));
  }
  if (m.problem) {
    const when = new Date(m.problem.at).toLocaleString([], { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });
    const p = el('p', m.problem.level === 'WARNING' ? 'dim' : 'err', 'Last ' + m.problem.level.toLowerCase() + ' (' + when + '): ' + m.problem.message + ' ');
    const a = el('a', 'Open the log'); a.href = '/logs?module=' + encodeURIComponent(m.id); p.append(a);
    body.append(p);
  }
  for (const a of m.actions || []) {
    const row = el('div', 'krow'), b = el('button', null, a.label); b.type = 'button';
    b.onclick = async () => { b.disabled = true; try { const r = await api(a.path, { method: 'POST' }); mResults[a.path] = r.message || 'Done.'; } catch (e) { mResults[a.path] = 'Failed: ' + e.message; } await modLoad(); };
    row.append(b); if (mResults[a.path]) row.append(el('div', 'res', mResults[a.path])); body.append(row);
  }
  if (m.note) body.append(el('p', 'dim', m.note));
  if (m.settings) { const s = el('a', null, 'Its settings'); s.href = m.settings + '?settings=1'; body.append(s); body.append(' '); }
  if (m.page) { const o = el('a', null, 'Open its page'); o.href = m.page; body.append(o); body.append(' '); }
  if (m.link) { const a = el('a', null, 'Where to get a key'); a.href = m.link; a.target = '_blank'; a.rel = 'noopener'; body.append(a); }
  if (m.error) body.append(el('p', 'err', m.error));
  d.append(body); return d;
}
function modRender(d) {
  mLast = d; mNames = {}; for (const m of d.modules) mNames[m.id] = m.name;
  $('mintro').textContent = d.chosen ? 'Switch a module with its slider; open it for what it is for, what it depends on, and its keys. Changes apply within seconds.'
    : 'Nothing has been chosen yet, so every module is on. Switch off what you do not want, or start with the essentials.';
  const groups = $('mgroups'); groups.replaceChildren();
  const cats = d.categories || AREAS;
  for (const cat of Object.keys(cats)) {
    const mods = d.modules.filter(m => m.category === cat && !m.core && m.available !== false); if (!mods.length) continue;
    const card = el('div', 'card'); card.append(el('h2', null, cats[cat]));
    for (const m of mods) card.append(mModRow(m));
    groups.append(card);
  }
  // the core: the same rows, always on, so one page shows everything (the plain core bundle is not a module of its own to show)
  const core = d.modules.filter(m => m.core && m.id !== 'core');
  if (core.length) { const card = el('div', 'card'); card.append(el('h2', null, 'Core (always on)')); for (const m of core) card.append(mModRow(m)); groups.append(card); }
  $k('msecretsnow').textContent = 'Now: ' + d.secrets.backend + '. Changing it is a setting in .env and a restart; each choice says how.';
  $k('mchoices').replaceChildren(...d.secrets.choices.map(c => { const r = el('div'); r.append(el('b', null, c.name + (c.id === d.secrets.backend ? ' (in use)' : '')), c.how); return r; }));
}
async function modLoad() {
  $('msg').textContent = '';
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  try { modRender(await api('/v1/modules')); } catch (e) { $('msg').textContent = e.message; }
}
async function modFlip(id, on, cb) {
  try { modRender(await api('/v1/modules/' + id + (on ? '/enable' : '/disable'), { method: 'POST' })); }
  catch (e) { $('msg').textContent = e.message; cb.checked = !on; }
}
$('messentials').onclick = async () => { try { modRender(await api('/v1/modules', { method: 'PUT', body: JSON.stringify({ mode: 'only', on: (mLast && mLast.start) || [] }) })); } catch (e) { $('msg').textContent = e.message; } };
$('meverything').onclick = async () => { try { modRender(await api('/v1/modules', { method: 'DELETE' })); } catch (e) { $('msg').textContent = e.message; } };
setInterval(() => { const a = document.activeElement; if (tok.value && !document.hidden && !(a && a.tagName === 'INPUT' && a.value)) modLoad(); }, 60000);
"""
