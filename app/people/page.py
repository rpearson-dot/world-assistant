"""The People and access page (/people), the one place for people: who they are (add, disable, clear sign-in methods), your
own sign-in methods, admin mode (elevated rights), the break-glass account, and what would have needed admin mode. It holds
no data itself; it calls /v1/me, /v1/elevate and /v1/people."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

page_router = APIRouter(include_in_schema=False)

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant People and access</title>
<style>
/*BASE_CSS*/
  .badge { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 13px; background: var(--line); }
  .badge.on { background: var(--good); color: var(--knob); }
  code.k { font-size: 17px; letter-spacing: 1px; word-break: break-all; }
  .codes { columns: 2; max-width: 320px; font-family: ui-monospace, monospace; font-size: 16px; }
  table.t td, table.t th { padding: 4px 10px; text-align: left; font-size: 14px; vertical-align: top; }
  .need { color: var(--bad); font-size: 13px; }
  .school { border-top: 1px solid var(--line); padding-top: 10px; margin-top: 10px; }
</style></head><body><main>
<!--NAV-->
<h1>People and access</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary" type="button">Load</button></div>
<p id="msg" class="err"></p>

<div class="card" id="who"><h2>You</h2><p id="whotxt" class="dim"></p></div>

<div class="card" id="adm" hidden><h2>Admin mode</h2>
  <p class="dim">Admin mode lets an admin do the things that could stop the house working (the charger, the heat pump, keys,
  updates, people) for a short time after confirming it is them. Nothing is refused yet: World Assistant only records what
  would have needed it (below).</p>
  <p><span id="admstate" class="badge">Off</span> <span id="admleft" class="dim"></span></p>
  <div id="admform" class="form" hidden>
    <div class="row"><button id="admpk" type="button" hidden>Confirm with a passkey</button></div>
    <div class="row"><label>Authenticator code or backup code
      <input id="admcode" autocomplete="one-time-code" inputmode="text" placeholder="123456 or abcd-efgh" style="width:200px"></label>
      <button id="admgo" class="primary" type="button">Confirm</button></div>
  </div>
  <div class="row"><button id="admon" class="primary" type="button">Admin mode</button><button id="admoff" type="button" hidden>Done</button>
  <span id="admmsg" class="dim"></span></div></div>

<div class="card" id="signin"><h2>Your sign-in methods</h2>
  <p class="dim">An authenticator app (any app that makes six-digit codes: Google or Microsoft Authenticator, Authy, 1Password,
  Bitwarden) and/or a passkey (your phone's or computer's own unlock). Add at least one; both is better.</p>
  <ul id="creds"></ul>
  <div class="row"><button id="addtotp" type="button">Add an authenticator app</button>
  <button id="addpk" type="button">Add a passkey</button><span id="cmsg" class="dim"></span></div>
  <div id="totpbox" class="form" hidden>
    <p>Open your authenticator app, choose add account, and scan this code with its camera. On this same phone, take a
    screenshot or use a second device: the link form opens the Passwords app instead.</p>
    <img id="totpqr" alt="QR code to add World Assistant to an authenticator app" width="220" height="220" style="background:white;border-radius:8px">
    <p class="dim">Cannot scan? In the app choose enter a key and type: <code class="k" id="totpkey"></code></p>
    <div class="row"><label>The code it shows<input id="totpcode" inputmode="numeric" autocomplete="one-time-code" style="width:130px"></label>
    <button id="totpgo" class="primary" type="button">Check and save</button></div></div>
  <div id="codesbox" hidden><h3>Backup codes</h3>
    <p class="dim">Each works once if you lose your authenticator. They are shown only now: copy them somewhere safe.</p>
    <div class="codes" id="codes"></div></div>
  <p class="dim"><span id="left"></span> <button id="newcodes" type="button">Make new backup codes</button></p>
</div>

<div class="card" id="oidc" hidden><h2>Sign-in service (Pocket ID): on trial</h2>
  <p class="dim">Pocket ID is a separate sign-in service that signs you in with a passkey. It is being tried out: link your account
  there and World Assistant checks that the two agree. It grants nothing yet: who you are here still comes from Tailscale.</p>
  <p id="oidcme" class="dim"></p>
  <div class="row"><button id="oidclink" class="primary" type="button">Link my Pocket ID</button>
  <button id="oidcunlink" type="button" hidden>Unlink</button></div>
  <p id="oidcmsg" class="dim" aria-live="polite"></p>
  <div id="oidcadm" hidden>
    <h3>Settings (admins)</h3>
    <p class="dim">In Pocket ID, add an OIDC client for World Assistant with the callback URL below, and give it the
    groups who may use it. Then copy its client ID and secret here.</p>
    <p>Callback URL <code class="k" id="oidcback"></code> <button id="oidcbackcp" type="button">Copy</button></p>
    <div class="form">
      <div class="row"><label>Trial <select id="oidcmode"><option value="off">Off</option><option value="shadow">On: link and compare only</option></select></label></div>
      <div class="row"><label>Pocket ID address <input id="oidciss" placeholder="https://id.your-tailnet.ts.net" maxlength="200" style="width:320px"></label></div>
      <div class="row"><label>Client ID <input id="oidccid" maxlength="200" style="width:320px"></label></div>
      <div class="row"><label>Client secret <input id="oidcsec" type="password" autocomplete="off" placeholder="unchanged" style="width:320px"></label> <span id="oidcsecst" class="dim"></span></div>
      <div class="row"><label>Internal address <input id="oidcint" maxlength="200" style="width:320px"></label></div>
      <div class="row"><button id="oidcsave" class="primary" type="button">Save</button> <button id="oidctest" type="button">Test connection</button></div>
    </div>
    <p id="oidcamsg" class="dim" aria-live="polite"></p>
    <table class="t" id="oidct"></table>
  </div></div>

<div class="card" id="ppl" hidden><h2>People</h2>
  <p class="dim">The people who use this server. Change a name, make someone an admin or not, or set the Tailscale login that identifies them, then Save.
  A person is recognised by the login their phone or laptop sends through Tailscale. Authenticator apps and passkeys are set up by
  the person themselves, on their own device (under Your sign-in methods): the table shows who has what. Lost both? The other admin
  clears them here and the person adds new ones.</p>
  <p class="dim">Email: a person's addresses are the one from Pocket ID (once they link) and any added here. Tick "May email Home and life"
  for whoever forwards school, scout and shopping emails to the shared inbox: mail from anyone else is set aside unread.</p>
  <table class="t" id="pplt"></table>
  <div class="row"><input id="pplname" placeholder="Name" maxlength="60"><input id="ppllogin" placeholder="Tailscale login (optional)" maxlength="120">
  <select id="pplrole"><option value="user">User</option><option value="admin">Admin</option></select>
  <button id="ppladd" class="primary" type="button">Add person</button></div>
  <p id="pplmsg" class="dim" aria-live="polite"></p></div>

<div class="card" id="prof" hidden><h2>Profiles</h2>
  <p class="dim">A little about each person, to plan for them: meals (Home and life's menu shows school days, who needs a lunch, and
  diets), and school runs. Only <b>adult or child</b> is needed; everything else is optional and stays on this server.</p>
  <table class="t" id="proft"></table>
  <p id="profmsg" class="dim" aria-live="polite"></p></div>

<div class="card" id="schools" hidden><h2>Schools</h2>
  <p class="dim">Each school's term dates, holidays and INSET days. A child's profile names their school; the bus route log and the
  week's menu follow them. Terms are school days; holidays and INSET days inside them are not. What is over is taken out each night.</p>
  <div id="schoollist"></div>
  <div class="row"><input id="newschool" placeholder="School name" maxlength="80"><button id="addschool" type="button">Add a school</button></div>
  <p id="schoolmsg" class="dim" aria-live="polite"></p></div>

<div class="card" id="bg" hidden><h2>Break-glass account</h2>
  <p class="dim">For when every admin is locked out. One generated username and password, kept offline. Its only power is to
  clear someone's sign-in methods, from the home network. Making a new one replaces the old one.</p>
  <p class="dim" id="bgstate"></p>
  <div class="row"><button id="bggen" class="primary" type="button">Generate break-glass account</button><span id="bgmsg" class="dim"></span></div>
  <div id="bgbox" class="form" hidden>
    <p class="dim">Shown only now. Copy both and keep them somewhere safe, offline.</p>
    <div class="row"><label>Username <code class="k" id="bguser"></code></label><button id="bgcu" type="button">Copy</button></div>
    <div class="row"><label>Password <code class="k" id="bgpass"></code></label><button id="bgcp" type="button">Copy</button></div>
  </div></div>

<div class="card" id="bgreset"><h2>Locked out? Use the break-glass account</h2>
  <p class="dim">From the home network only. Clears the chosen person's sign-in methods so they can add new ones.</p>
  <div class="form">
    <div class="row"><label>Username<input id="bgru" autocomplete="off" style="width:220px"></label>
    <label>Password<input id="bgrp" type="password" autocomplete="off" style="width:280px"></label></div>
    <div class="row"><label>Person<select id="bgrw"></select></label>
    <button id="bgrgo" type="button">Clear their sign-in methods</button><span id="bgrmsg" class="dim"></span></div></div></div>

<div class="card" id="shadow"><h2>What would have needed admin mode</h2>
  <p class="dim" id="shsum"></p>
  <table class="t" id="sht"></table></div>
<script>
const $ = id => document.getElementById(id), tok = $('t');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
const hdr = (json) => Object.assign({ Authorization: 'Bearer ' + tok.value }, json ? { 'Content-Type': 'application/json' } : {});
async function api(path, opts) {
  const r = await fetch(path, Object.assign({ headers: hdr(opts && opts.body), credentials: 'same-origin' }, opts || {}));
  if (!r.ok) { let d = WA.words(r.status); try { d = (await r.json()).detail || d; } catch (e) {} throw new Error(WA.said(d, r.status)); }
  return r.status === 204 ? null : r.json();
}
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
const b64u = buf => btoa(String.fromCharCode(...new Uint8Array(buf))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
const unb64u = s => Uint8Array.from(atob(s.replace(/-/g, '+').replace(/_/g, '/') + '==='.slice((s.length + 3) % 4)), c => c.charCodeAt(0));
let me = null, timer = null;

function showCodes(codes) {
  if (!codes || !codes.length) return;
  const box = $('codes'); box.textContent = '';
  codes.forEach(c => box.append(el('div', '', c)));
  $('codesbox').hidden = false;
}
function left(until) {
  const s = Math.max(0, Math.round((new Date(until) - Date.now()) / 1000));
  return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0') + ' left';
}
function paintAdmin() {
  const on = me && me.elevated_until && new Date(me.elevated_until) > new Date();
  $('admstate').textContent = on ? 'On' : 'Off'; $('admstate').className = 'badge' + (on ? ' on' : '');
  $('admon').hidden = on; $('admoff').hidden = !on; if (on) $('admform').hidden = true;
  $('admleft').textContent = on ? left(me.elevated_until) : '';
  if (timer) clearInterval(timer);
  if (on) timer = setInterval(() => { if (new Date(me.elevated_until) <= new Date()) { me.elevated_until = null; paintAdmin(); } else $('admleft').textContent = left(me.elevated_until); }, 1000);
}
async function load() {
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  $('msg').textContent = '';
  try { me = await api('/v1/me/access'); } catch (e) { $('msg').textContent = e.message; return; }
  if (!me.person) { $('whotxt').textContent = me.why; $('adm').hidden = true; }
  else {
    $('whotxt').textContent = me.person.name + ' (' + me.person.role + ')';
    $('adm').hidden = me.person.role !== 'admin';
    $('admon').disabled = !me.can_elevate;
    $('admmsg').textContent = me.can_elevate ? '' : 'Add a sign-in method first.';
    $('addpk').disabled = !me.passkeys_here;
    $('addpk').title = me.passkeys_here ? '' : 'Passkeys need the https tailnet address';
    if (!me.passkeys_here) $('cmsg').textContent = 'Passkeys need World Assistant opened on its https tailnet address (the one ending .ts.net), not the home-network address.';
  }
  const ul = $('creds'); ul.textContent = '';
  (me.credentials || []).forEach(c => {
    const li = el('li', '', (c.kind === 'totp' ? 'Authenticator app' : 'Passkey: ' + c.label) + (c.last_used_at ? ', last used ' + new Date(c.last_used_at).toLocaleDateString() : ', not used yet') + ' ');
    const b = el('button', '', 'Remove'); b.type = 'button';
    b.onclick = async () => { if (!confirm('Remove this sign-in method?')) return; try { await api('/v1/me/credentials/' + c.id, { method: 'DELETE' }); load(); } catch (e) { $('cmsg').textContent = e.message; } };
    li.append(b); ul.append(li);
  });
  if (!(me.credentials || []).length) ul.append(el('li', 'dim', 'None yet.'));
  $('left').textContent = (me.backup_codes_left || 0) + ' backup codes left.';
  paintAdmin();
  loadPeople(); loadBreakGlass(); loadShadow(); loadOidc(); loadProfiles();
}
let SCHOOLS = [];
function sel(options, value, label) { const s = el('select'); s.setAttribute('aria-label', label);
  for (const [v, t] of options) { const o = el('option', '', t); o.value = v; s.append(o); } s.value = value ?? ''; return s; }
function inp(value, label, max, type) { const i = el('input'); i.value = value || ''; i.setAttribute('aria-label', label); i.placeholder = label;
  if (max) i.maxLength = max; if (type) i.type = type; return i; }
async function loadProfiles() {
  if (me.person && me.person.role !== 'admin') { $('prof').hidden = $('schools').hidden = true; return; }
  try {
    const [d, sc] = await Promise.all([api('/v1/people'), api('/v1/people/schools')]); SCHOOLS = sc.schools;
    const t = $('proft'); t.textContent = '';
    const th = el('tr'); ['Name', 'Adult or child', 'Born', 'School', 'Lunch', 'Diet', 'Allergies', 'Notes', ''].forEach(h => th.append(el('th', '', h))); t.append(th);
    d.people.filter(p => !p.disabled_at).forEach(p => {
      const pr = p.profile || {}, tr = el('tr');
      const kind = sel([['', 'choose…'], ['adult', 'Adult'], ['child', 'Child']], pr.kind, 'Adult or child');
      const born = inp(pr.born, 'Born', 0, 'date'); born.max = new Date().toISOString().slice(0, 10);
      const school = sel([['', 'none'], ...SCHOOLS.map(x => [String(x.id), x.name])], pr.school_id != null ? String(pr.school_id) : '', 'School');
      const lunch = sel([['', '—'], ['school', 'School dinners'], ['packed', 'Packed lunch'], ['home', 'At home']], pr.lunch, 'Lunch');
      const diet = inp(pr.diet, 'e.g. vegetarian', 120), all = inp(pr.allergies, 'e.g. nuts', 200), notes = inp(pr.notes, 'Notes', 500);
      [diet, all].forEach(i => i.style.width = '120px'); notes.style.width = '160px';
      const sync = () => { school.disabled = lunch.disabled = kind.value !== 'child'; }; kind.onchange = sync; sync();
      const c0 = el('td', '', p.name); if (!pr.kind) c0.append(el('div', 'need', 'adult or child needed'));
      const sv = el('button', 'primary', 'Save'); sv.type = 'button';
      sv.onclick = async () => {
        if (!kind.value) { $('profmsg').textContent = 'Choose adult or child for ' + p.name + '.'; kind.focus(); return; }
        const child = kind.value === 'child';
        const body = { kind: kind.value, born: born.value || null, school_id: child && school.value ? Number(school.value) : null,
          lunch: child && lunch.value ? lunch.value : null, diet: diet.value.trim() || null, allergies: all.value.trim() || null, notes: notes.value.trim() || null };
        try { await api('/v1/people/' + p.id + '/profile', { method: 'PUT', body: JSON.stringify(body) }); $('profmsg').textContent = 'Saved ' + p.name + '.'; loadProfiles(); }
        catch (e) { $('profmsg').textContent = e.message; } };
      const cells = [kind, born, school, lunch, diet, all, notes, sv].map(x => { const td = el('td'); td.append(x); return td; });
      tr.append(c0, ...cells); t.append(tr);
    });
    drawSchools(); $('prof').hidden = $('schools').hidden = false;
  } catch (e) { $('prof').hidden = $('schools').hidden = true; }
}
const KINDS = [['terms', 'Term'], ['breaks', 'Holiday'], ['inset', 'INSET day'], ['notes', 'Note']];
function calRow(body, kind, name, from, to) {
  const tr = el('tr'), k = sel(KINDS, kind, 'What'), n = inp(name, 'Name', 120), f = inp(from, 'From', 0, 'date'), t = inp(to, 'To', 0, 'date');
  const sync = () => { t.disabled = k.value === 'inset' || k.value === 'notes'; if (t.disabled) t.value = ''; }; k.onchange = sync; sync();
  const x = el('button', '', 'Remove'); x.type = 'button'; x.onclick = () => tr.remove();
  [k, n, f, t, x].forEach(i => { const td = el('td'); td.append(i); tr.append(td); }); body.append(tr);
}
function drawSchools() {
  const box = $('schoollist'); box.textContent = '';
  if (!SCHOOLS.length) box.append(el('p', 'dim', 'No schools yet: add one, then its term dates (from the school or council website).'));
  for (const x of SCHOOLS) {
    const d = el('div', 'school'), name = inp(x.name, 'School name', 80), tb = el('table', 't'), body = el('tbody'), c = x.calendar || {};
    const head = el('tr'); ['What', 'Name', 'From', 'To', ''].forEach(h => head.append(el('th', '', h))); tb.append(head, body);
    [...(c.terms || []).map(r => ['terms', r.name, r.from, r.to]), ...(c.breaks || []).map(r => ['breaks', r.name, r.from, r.to]),
     ...(c.inset || []).map(v => ['inset', 'INSET day', v, '']), ...(c.notes || []).map(v => ['notes', v.note, v.date, ''])]
      .sort((a, b) => a[2] < b[2] ? -1 : a[2] > b[2] ? 1 : 0).forEach(r => calRow(body, ...r));
    const add = el('button', '', 'Add a row'); add.type = 'button'; add.onclick = () => calRow(body, 'breaks', '', '', '');
    const save = el('button', 'primary', 'Save the dates'); save.type = 'button';
    save.onclick = async () => {
      const cal = { terms: [], breaks: [], inset: [], notes: [] };
      for (const tr of body.children) { const [k, n, f, t] = [...tr.querySelectorAll('select, input')].map(i => i.value); if (!f) continue;
        if (k === 'inset') cal.inset.push(f); else if (k === 'notes') cal.notes.push({ date: f, note: n }); else cal[k].push({ name: n, from: f, to: t || f }); }
      try { await api('/v1/people/schools/' + x.id, { method: 'PUT', body: JSON.stringify({ name: name.value.trim() || x.name, calendar: cal }) });
        $('schoolmsg').textContent = 'Saved ' + (name.value.trim() || x.name) + '.'; loadProfiles(); } catch (e) { $('schoolmsg').textContent = e.message; } };
    const rm = el('button', '', 'Remove the school'); rm.type = 'button';
    rm.onclick = async () => { if (!confirm('Remove ' + x.name + ' and its dates? Children at it will have no school set.')) return;
      try { await api('/v1/people/schools/' + x.id, { method: 'DELETE' }); loadProfiles(); } catch (e) { $('schoolmsg').textContent = e.message; } };
    const row = el('div', 'row'); row.append(add, save, rm);
    d.append(name, tb, row); box.append(d);
  }
}
$('addschool').onclick = async () => { const n = $('newschool').value.trim(); if (!n) return;
  try { await api('/v1/people/schools', { method: 'POST', body: JSON.stringify({ name: n, calendar: {} }) }); $('newschool').value = ''; loadProfiles(); }
  catch (e) { $('schoolmsg').textContent = e.message; } };
async function loadPeople() {
  // admins manage people; a device that is not matched to anyone can too (how the first admin is added), a plain user cannot
  if (me.person && me.person.role !== 'admin') { $('ppl').hidden = true; return; }
  try {
    const d = await api('/v1/people'), t = $('pplt'); t.textContent = '';
    const th = el('tr'); ['Name', 'Role', 'Tailscale login', 'Email', 'Sign-in methods', ''].forEach(h => th.append(el('th', '', h))); t.append(th);
    d.people.forEach(p => {
      const tr = el('tr'), nm = el('input'), rl = el('select'), lg = el('input'), self = me.person && p.id === me.person.id;
      nm.value = p.name; nm.maxLength = 60; nm.style.width = '140px'; nm.setAttribute('aria-label', 'Name');
      for (const r of ['user', 'admin']) { const o = el('option', '', r === 'admin' ? 'Admin' : 'User'); o.value = r; rl.append(o); }
      rl.value = p.role; rl.setAttribute('aria-label', 'Role');
      lg.value = p.login || ''; lg.maxLength = 120; lg.style.width = '190px'; lg.placeholder = 'none'; lg.setAttribute('aria-label', 'Tailscale login');
      const si = p.signin || {}, bits = [];
      if (si.totp) bits.push('authenticator');
      if (si.passkeys) bits.push(si.passkeys + (si.passkeys === 1 ? ' passkey' : ' passkeys'));
      const sc = el('td', bits.length ? '' : 'dim', bits.length ? bits.join(', ') + (si.backup_codes ? ', ' + si.backup_codes + ' backup codes' : '') : 'none yet');
      if (self) { const a = el('a', '', ' Set up'); a.href = '#signin'; sc.append(a); }
      else if (!bits.length && !p.disabled_at) sc.append(el('div', 'dim small', 'They add these themselves, on their own phone or laptop.'));
      const td = el('td'), sv = el('button', 'primary', 'Save'); sv.type = 'button';
      sv.onclick = async () => {
        const body = { name: nm.value.trim(), role: rl.value }, was = (p.login || '').trim(), now = lg.value.trim();
        if (now) body.login = now; else if (was) body.clear_login = true;
        try { await api('/v1/people/' + p.id, { method: 'PATCH', body: JSON.stringify(body) }); $('pplmsg').textContent = 'Saved ' + nm.value.trim() + '.'; loadPeople(); loadResetPeople(); }
        catch (e) { $('pplmsg').textContent = e.message; } };
      td.append(sv, ' ');
      if (!self && !p.disabled_at) {
        const b = el('button', '', 'Clear sign-in methods'); b.type = 'button';
        b.onclick = async () => { if (!confirm('Clear all of ' + p.name + "'s sign-in methods?")) return;
          try { const r = await api('/v1/people/' + p.id + '/credentials', { method: 'DELETE' }); $('pplmsg').textContent = 'Cleared ' + r.cleared + '.'; loadPeople(); } catch (e) { $('pplmsg').textContent = e.message; } };
        td.append(b, ' ');
      }
      const o = el('button', '', p.disabled_at ? 'Enable' : 'Disable'); o.type = 'button';
      o.onclick = async () => { try { await api('/v1/people/' + p.id, { method: 'PATCH', body: JSON.stringify({ disabled: !p.disabled_at }) }); loadPeople(); }
        catch (e) { $('pplmsg').textContent = e.message; } };
      td.append(o);
      const c0 = el('td'); c0.append(nm); if (p.disabled_at) c0.append(el('span', 'dim small', ' (disabled)'));
      const c1 = el('td'), c2 = el('td'); c1.append(rl); c2.append(lg);
      tr.append(c0, c1, c2, emailCell(p), sc, td); t.append(tr);
    });
    $('ppl').hidden = false;
  } catch (e) { $('ppl').hidden = true; }
}
function emailCell(p) {
  const c = el('td'), em = p.emails || [], ok = em.some(e => !e.clash);
  em.forEach(e => {
    const line = el('div', 'small'), src = e.sources.includes('added') ? (e.sources.includes('pocketid') ? 'from Pocket ID, kept here' : 'added here') : 'from Pocket ID';
    line.append(el('span', '', e.address + ' '), el('span', 'dim', '(' + src + ')'));
    if (e.clash) line.append(el('span', 'err', ' another person has it too: neither gets it'));
    if (e.sources.includes('added')) { const x = el('button', '', 'Remove'); x.type = 'button'; x.style.marginLeft = '6px';
      x.onclick = async () => { try { await api('/v1/people/' + p.id + '/emails/' + encodeURIComponent(e.address), { method: 'DELETE' }); loadPeople(); } catch (er) { $('pplmsg').textContent = er.message; } };
      line.append(x); }
    else { const k = el('button', '', 'Keep as an extra address'); k.type = 'button'; k.style.marginLeft = '6px';
      k.title = 'So it stays if Pocket ID is unlinked or goes';
      k.onclick = async () => { try { await api('/v1/people/' + p.id + '/emails', { method: 'POST', body: JSON.stringify({ address: e.address }) }); loadPeople(); } catch (er) { $('pplmsg').textContent = er.message; } };
      line.append(k); }
    c.append(line);
  });
  const row = el('div', 'small'), inp = el('input'), add = el('button', '', 'Add'); inp.placeholder = 'another address'; inp.maxLength = 254;
  inp.style.width = '170px'; inp.setAttribute('aria-label', 'Add an email address for ' + p.name); add.type = 'button';
  add.onclick = async () => { if (!inp.value.trim()) return;
    try { await api('/v1/people/' + p.id + '/emails', { method: 'POST', body: JSON.stringify({ address: inp.value.trim() }) }); loadPeople(); } catch (er) { $('pplmsg').textContent = er.message; } };
  row.append(inp, ' ', add); c.append(row);
  const lab = el('label', 'small'), cb = el('input'); cb.type = 'checkbox'; cb.checked = !!p.may_email_household; cb.disabled = !ok && !p.may_email_household;
  lab.append(cb, ' May email Home and life'); if (!ok) lab.title = 'Add an address first';
  cb.onchange = async () => { try { await api('/v1/people/' + p.id, { method: 'PATCH', body: JSON.stringify({ may_email_household: cb.checked }) });
    $('pplmsg').textContent = p.name + (cb.checked ? ' may now email Home and life.' : ' may no longer email Home and life.'); } catch (er) { cb.checked = !cb.checked; $('pplmsg').textContent = er.message; } };
  c.append(lab); return c;
}
$('ppladd').onclick = async () => {
  try { await api('/v1/people', { method: 'POST', body: JSON.stringify({ name: $('pplname').value, role: $('pplrole').value, login: $('ppllogin').value || null }) });
    $('pplname').value = $('ppllogin').value = ''; $('pplmsg').textContent = 'Added.'; loadPeople(); loadResetPeople(); }
  catch (e) { $('pplmsg').textContent = e.message; }
};
async function loadShadow() {
  try {
    const d = await api('/v1/people/shadow'), t = $('sht'); t.textContent = '';
    $('shsum').textContent = d.of ? d.would_have_needed + ' of the last ' + d.of + ' risky changes were made without admin mode. Nothing was refused.' : 'No risky changes in the last two weeks.';
    d.items.slice(0, 40).forEach(i => {
      const tr = el('tr'); tr.append(el('td', 'dim', new Date(i.at).toLocaleString()), el('td', '', i.person || i.client), el('td', '', i.method + ' ' + i.path), el('td', '', i.class.replace('_', '-')), el('td', i.elevated ? 'ok' : 'err', i.elevated ? 'admin mode' : 'would have needed it'));
      t.append(tr);
    });
  } catch (e) { $('shsum').textContent = ''; }
}

// --- break-glass account ------------------------------------------------------------------------------------
async function copyText(text, msgEl) {
  try { await navigator.clipboard.writeText(text); msgEl.textContent = 'Copied.'; return; } catch (e) {}
  const ta = el('textarea'); ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0'; document.body.append(ta); ta.select();
  try { document.execCommand('copy'); msgEl.textContent = 'Copied.'; } catch (e) { msgEl.textContent = 'Copy failed: select the text and copy it.'; }
  ta.remove();
}
async function loadBreakGlass() {
  if (!me.person || me.person.role !== 'admin') { $('bg').hidden = true; return; }
  try {
    const d = await api('/v1/people/break-glass');
    $('bgstate').textContent = d.exists ? 'There is a break-glass account (' + d.username + '), made ' + new Date(d.created_at).toLocaleDateString() +
      (d.last_used_at ? ', last used ' + new Date(d.last_used_at).toLocaleString() : ', never used') + '.' : 'There is no break-glass account yet.';
    $('bg').hidden = false;
  } catch (e) { $('bg').hidden = true; }
}
$('bggen').onclick = async () => {
  $('bgmsg').textContent = '';
  if (!$('bgbox').hidden || /^There is a break/.test($('bgstate').textContent)) { if (!confirm('This replaces the current break-glass account: its username and password will stop working. Continue?')) return; }
  try {
    const d = await api('/v1/people/break-glass', { method: 'POST' });
    $('bguser').textContent = d.username; $('bgpass').textContent = d.password; $('bgbox').hidden = false;
    loadBreakGlass();
  } catch (e) { $('bgmsg').textContent = e.message; }
};
$('bgcu').onclick = () => copyText($('bguser').textContent, $('bgmsg'));
$('bgcp').onclick = () => copyText($('bgpass').textContent, $('bgmsg'));
async function loadResetPeople() {
  try {
    const d = await api('/v1/people'), s = $('bgrw'); s.textContent = '';
    d.people.filter(p => !p.disabled_at).forEach(p => { const o = el('option', '', p.name + ' (' + p.role + ')'); o.value = p.id; s.append(o); });
  } catch (e) {}
}
$('bgrgo').onclick = async () => {
  $('bgrmsg').textContent = '';
  if (!$('bgrw').value || !confirm('Clear all of this person\'s sign-in methods?')) return;
  try {
    const r = await fetch('/v1/break-glass/reset', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: $('bgru').value, password: $('bgrp').value, person_id: $('bgrw').value }) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(WA.said(d.detail, r.status));
    $('bgrmsg').textContent = 'Cleared ' + d.cleared + '. They can add new sign-in methods now.'; $('bgrp').value = '';
  } catch (e) { $('bgrmsg').textContent = e.message; }
};
loadResetPeople();

// --- admin mode -----------------------------------------------------------------------------------------------
let pkOpts = null;
$('admon').onclick = async () => {
  $('admmsg').textContent = '';
  try {
    const d = await api('/v1/elevate/begin', { method: 'POST' });
    pkOpts = d.passkey || null; $('admpk').hidden = !pkOpts;
    $('admcode').parentElement.parentElement.hidden = !(d.methods.includes('totp'));
    $('admform').hidden = false;
  } catch (e) { $('admmsg').textContent = e.message; }
};
async function elevated(r) { me.elevated_until = r.elevated_until; paintAdmin(); loadShadow(); $('admcode').value = ''; $('admmsg').textContent = ''; }
$('admgo').onclick = async () => {
  const code = $('admcode').value.trim(), method = code.includes('-') ? 'backup' : 'totp';
  try { await elevated(await api('/v1/elevate', { method: 'POST', body: JSON.stringify({ method, code }) })); }
  catch (e) { $('admmsg').textContent = e.message; }
};
$('admpk').onclick = async () => {
  try {
    const o = pkOpts, cred = await navigator.credentials.get({ publicKey: { challenge: unb64u(o.challenge), rpId: o.rpId, userVerification: 'required', timeout: o.timeout,
      allowCredentials: o.allowCredentials.map(c => ({ type: 'public-key', id: unb64u(c.id) })) } });
    const r = cred.response;
    await elevated(await api('/v1/elevate', { method: 'POST', body: JSON.stringify({ method: 'passkey', credential_id: b64u(cred.rawId),
      client_data_json: b64u(r.clientDataJSON), authenticator_data: b64u(r.authenticatorData), signature: b64u(r.signature) }) }));
  } catch (e) { $('admmsg').textContent = e.message; }
};
$('admoff').onclick = async () => { try { await api('/v1/elevate', { method: 'DELETE' }); me.elevated_until = null; paintAdmin(); } catch (e) { $('admmsg').textContent = e.message; } };

// --- the sign-in service on trial (Pocket ID): link and compare only --------------------------------------------
const OIDC_SAY = { linked: 'Linked. World Assistant will compare it each time you test it.', match: 'Tested: it is the same account as before.',
  other: 'That was a different Pocket ID account from the one linked. The link is unchanged.', taken: 'That Pocket ID account is already linked to someone else.',
  cancelled: 'Cancelled.', failed: 'It did not work: ', refused: 'Refused: ' };
function when(t) { return t ? new Date(t).toLocaleString() : ''; }
async function loadOidc() {
  let d; try { d = await api('/v1/me/oidc'); } catch (e) { return; }
  const isAdmin = !me.person || me.person.role === 'admin';
  $('oidc').hidden = d.mode === 'off' && !isAdmin;
  const l = d.link;
  $('oidcme').textContent = d.mode === 'off' ? 'The trial is off.' : !d.configured ? 'The trial is on but not set up yet.'
    : l ? 'Linked to ' + (l.username || l.email || 'an account') + (l.groups && l.groups.length ? ' (groups: ' + l.groups.join(', ') + ')' : '') + '. Last tested ' + when(l.checked_at) + '.'
    : 'Not linked yet.';
  $('oidclink').hidden = d.mode === 'off' || !d.configured || !me.person; $('oidclink').textContent = l ? 'Test again' : 'Link my Pocket ID';
  $('oidcunlink').hidden = !l;
  const q = new URLSearchParams(location.search), r = q.get('oidc');
  if (r) { $('oidcmsg').textContent = (OIDC_SAY[r] || r) + (q.get('why') || ''); history.replaceState(null, '', '/people'); }
  if (isAdmin) loadOidcAdmin();
}
async function loadOidcAdmin() {
  let d; try { d = await api('/v1/people/oidc'); } catch (e) { return; }
  $('oidcadm').hidden = false;
  $('oidcback').textContent = d.redirect_uri || 'open this page on its https tailnet address to see it';
  $('oidcmode').value = d.mode; $('oidciss').value = d.issuer; $('oidccid').value = d.client_id; $('oidcint').value = d.internal_url;
  $('oidcsecst').textContent = d.secret_set ? 'set' : 'not set';
  const t = $('oidct'); t.textContent = '';
  const th = el('tr'); ['Person', 'Pocket ID account', 'Groups', 'Last test', 'Result'].forEach(h => th.append(el('th', '', h))); t.append(th);
  d.people.forEach(p => { const tr = el('tr'), l = p.link || {};
    [p.name, l.username || l.email || '-', (l.groups || []).join(', '), when(l.checked_at), l.last_result || 'not linked'].forEach(v => tr.append(el('td', '', v))); t.append(tr); });
}
$('oidcbackcp').onclick = () => copyText($('oidcback').textContent, $('oidcamsg'));
$('oidcsave').onclick = async () => {
  $('oidcamsg').textContent = '';
  try {
    if ($('oidcsec').value.trim()) { await api('/v1/settings/keys/pocketid_client_secret', { method: 'PUT', body: JSON.stringify({ value: $('oidcsec').value.trim() }) }); $('oidcsec').value = ''; }
    await api('/v1/people/oidc', { method: 'PUT', body: JSON.stringify({ mode: $('oidcmode').value, issuer: $('oidciss').value, client_id: $('oidccid').value, internal_url: $('oidcint').value }) });
    $('oidcamsg').textContent = 'Saved.'; loadOidc();
  } catch (e) { $('oidcamsg').textContent = e.message; }
};
$('oidctest').onclick = async () => {
  $('oidcamsg').textContent = 'Testing...';
  try { const r = await api('/v1/people/oidc/check', { method: 'POST' });
    $('oidcamsg').textContent = r.ok ? 'Reached ' + r.issuer + ': ' + r.keys + ' signing key(s)' + (r.secret_set ? '.' : '. The client secret is not set.') : 'Not working: ' + r.error; }
  catch (e) { $('oidcamsg').textContent = e.message; }
};
$('oidclink').onclick = async () => {
  $('oidcmsg').textContent = '';
  try { location.href = (await api('/v1/me/oidc/link', { method: 'POST' })).url; } catch (e) { $('oidcmsg').textContent = e.message; }
};
$('oidcunlink').onclick = async () => {
  if (!confirm('Unlink your Pocket ID account?')) return;
  try { await api('/v1/me/oidc', { method: 'DELETE' }); $('oidcmsg').textContent = 'Unlinked.'; loadOidc(); } catch (e) { $('oidcmsg').textContent = e.message; }
};

// --- sign-in methods ------------------------------------------------------------------------------------------
let pending = null;
$('addtotp').onclick = async () => {
  $('cmsg').textContent = '';
  try { pending = await api('/v1/me/totp/begin', { method: 'POST' });
    $('totpkey').textContent = pending.secret.replace(/(.{4})/g, '$1 ').trim(); $('totpqr').src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(pending.qr_svg); $('totpbox').hidden = false; }
  catch (e) { $('cmsg').textContent = e.message; }
};
$('totpgo').onclick = async () => {
  try { const r = await api('/v1/me/totp/confirm', { method: 'POST', body: JSON.stringify({ id: pending.id, code: $('totpcode').value }) });
    $('totpbox').hidden = true; $('totpcode').value = ''; showCodes(r.backup_codes); await load(); }
  catch (e) { $('cmsg').textContent = e.message; }
};
$('addpk').onclick = async () => {
  $('cmsg').textContent = '';
  try {
    const o = await api('/v1/me/passkey/begin', { method: 'POST' });
    const cred = await navigator.credentials.create({ publicKey: { challenge: unb64u(o.challenge), rp: o.rp, timeout: o.timeout, attestation: 'none',
      user: { id: unb64u(o.user.id), name: o.user.name, displayName: o.user.displayName }, pubKeyCredParams: o.pubKeyCredParams,
      authenticatorSelection: o.authenticatorSelection, excludeCredentials: o.excludeCredentials.map(c => ({ type: 'public-key', id: unb64u(c.id) })) } });
    const label = prompt('Name this passkey (for example "Rob\'s iPhone")', '') || 'Passkey';
    const r = await api('/v1/me/passkey/finish', { method: 'POST', body: JSON.stringify({ label, client_data_json: b64u(cred.response.clientDataJSON), attestation_object: b64u(cred.response.attestationObject) }) });
    showCodes(r.backup_codes); await load();
  } catch (e) { $('cmsg').textContent = e.message; }
};
$('newcodes').onclick = async () => {
  try { showCodes((await api('/v1/me/backup-codes', { method: 'POST' })).backup_codes); await load(); } catch (e) { $('cmsg').textContent = e.message; }
};
$('go').onclick = load;
if (tok.value) load();
</script></main></body></html>"""


@page_router.get("/people", response_class=HTMLResponse)
async def people_page(request: Request) -> str:
    return themed(PAGE, "people", request)
