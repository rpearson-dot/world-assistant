"""The Inbox page (/inbox, a tab of Home and life): what the shared inbox found in the household's emails, to accept or
ignore, and its setup. The page holds no data itself; it calls /v1/inbox."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant shared inbox</title>
<style>
/*BASE_CSS*/
.prop { border-top: 1px solid var(--line); padding: 10px 0; display: grid; gap: 6px; }
.prop:first-child { border-top: 0; }
.prop .h { display: flex; gap: 8px; align-items: baseline; flex-wrap: wrap; }
.prop .k { font-size: .8em; border: 1px solid var(--line); border-radius: 8px; padding: 0 6px; }
.prop .f { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.prop .f input[type=text] { min-width: 14em; flex: 1; }
.prop .f input[type=date], .prop .f input[type=time] { width: auto; }
.mail { border-top: 1px solid var(--line); padding: 10px 0; }
.mail:first-child { border-top: 0; }
.mail .s { font-weight: 600; }
.small { font-size: .88em; }
.grid2 { display: grid; gap: 10px 14px; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); align-items: end; }
.grid2 label { display: grid; gap: 3px; font-size: 13px; color: var(--dim); font-weight: 600; }
.grid2 label input, .grid2 label select { color: var(--ink); font-weight: 400; font-size: 15px; }
.checks label { display: inline-flex; gap: 6px; align-items: center; margin: 2px 14px 2px 0; font-size: 14px; }
#drop.over { outline: 2px dashed var(--accent); outline-offset: 4px; }
.warn { border-left: 3px solid var(--bad); padding-left: 8px; }
pre.doc { white-space: pre-wrap; max-height: 320px; overflow: auto; font-size: 13px; background: var(--card); border: 1px solid var(--line); padding: 8px; border-radius: 8px; }
</style></head><body><main>
<!--NAV-->
<h1>Shared inbox</h1>
<form id="auth" class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button class="primary">Load</button></form>
<p id="msg" class="err"></p>
<p class="dim">Forward school, club and shopping emails to the shared address. World Assistant reads them and suggests events,
things to do and shopping here; nothing is added until it is accepted (or a kind of sender is set to act by itself, below).</p>

<div class="card" id="drop"><h2>Paste or drop an email</h2>
<p class="dim">Paste an email (or a letter's text) copied from your mail app, or drag emails and files here: saved emails
(.eml), and letters as PDF, Word, Excel or photos. Each email is read just like one forwarded to the shared address; other
files are read together, with any text pasted. Include the From, Sent and Subject lines if your app copies them: they say
who sent it and when.</p>
<textarea id="paste" rows="6" style="width:100%" placeholder="Paste the email here, or drop emails and files on this box" aria-label="Paste an email"></textarea>
<div id="pfiles" class="small"></div>
<div class="row"><button id="pgo" class="primary" type="button">Process</button>
<label class="small">or choose files <input id="peml" type="file" multiple accept=".eml,message/rfc822,.pdf,.docx,.xlsx,.ics,.txt,image/*"></label>
<span id="pmsg" class="dim"></span></div></div>

<div class="card"><h2>To review <span id="nwait" class="dim"></span></h2><div id="props"><p class="dim">Nothing to review.</p></div></div>

<div class="card"><h2>Coming up</h2><div id="cal" class="small"></div></div>

<div class="card"><h2>Recent emails</h2><div id="mails"><p class="dim">None yet.</p></div><div id="detail"></div></div>

<div class="card" id="qcard" hidden><h2>Set aside, unread</h2>
<p class="dim">From addresses not allowed to email Home and life, or whose signature did not check out. Only who, when and the
subject are kept, for 30 days. To allow someone, add their address on the People page and tick "May email Home and life":
it applies to their next email.</p><div id="quar" class="small"></div></div>

<details class="card" id="setup"><summary><h2 style="display:inline">Set up</h2></summary>
<h3>The shared mailbox</h3>
<p class="dim">Gmail: turn on 2-Step Verification for the shared account, then make an app password at
myaccount.google.com/apppasswords and paste it here. It is used to read the mailbox (read-only: nothing is marked read,
moved or deleted) and to send calendar invitations from it.</p>
<div class="grid2">
  <label>Shared address <input id="addr" maxlength="254" placeholder="family@example.com"></label>
  <label>App password <input id="pw" type="password" autocomplete="new-password" placeholder="(saved: leave blank to keep)"></label>
  <label>Folder <input id="folder" maxlength="120" value="INBOX"></label>
  <label>Reading server <input id="imap" maxlength="120" value="imap.gmail.com"></label>
  <label>Sending server <input id="smtp" maxlength="120" value="smtp.gmail.com"></label>
  <label>Keep emails for (days) <input id="keep" type="number" min="1" max="365" value="30"></label>
</div>
<p class="checks"><label><input id="on" type="checkbox"> Collect every 15 minutes</label></p>
<div class="row"><button id="test" type="button">Test signing in</button><button id="now" type="button">Collect now</button><span id="tmsg" class="dim"></span></div>
<p id="who" class="dim"></p>

<h3>Calendar invitations</h3>
<p class="dim">An accepted event is sent as an invitation from the shared address to the people it is for (their addresses on the
People page), so it lands in their own calendars. Each person allows invitations from the shared address in Google Calendar
(or adds it to their contacts).</p>
<p class="dim">When nobody is named, invite:</p><div id="dinv" class="checks"></div>
<p class="checks"><label><input id="self" type="checkbox" checked> Also invite the shared address (its own calendar)</label></p>
<div class="grid2"><label>The shared calendar's private iCal address (optional, for the view above)
  <input id="feed" type="password" placeholder="(saved: leave blank to keep)"></label></div>

<h3>Reading the text</h3>
<p class="dim">Calendar files and PDF text are always read. A model reads the wording too (letters, newsletters); choose one
you have or the bundled one.</p>
<div class="grid2">
  <label>Model <select id="kind"></select></label>
  <label id="lurl">Address <input id="url" maxlength="300" placeholder="http://ollama:11434"></label>
  <label id="lmodel">Model name <input id="model" maxlength="120"></label>
  <label id="lthreads">CPU threads <input id="threads" type="number" min="1" max="64" value="6"></label>
  <label id="lkey">Key <input id="key" type="password" autocomplete="new-password" placeholder="(saved: leave blank to keep)"></label>
</div>
<p class="checks" id="lhosted"><label><input id="hosted" type="checkbox"> This server is outside the house</label></p>
<p class="warn checks" id="lok"><label><input id="hostedok" type="checkbox"> I accept that email text (school letters about the
children included) is sent to it</label></p>
<p id="bund" class="dim"></p>
<p id="mfp" class="dim small"></p>
<div class="row"><button id="mtest" type="button">Try it on a made-up letter</button><span id="mmsg" class="dim"></span></div>

<h3>Names</h3>
<p class="dim">Words that mean a person: a child's name, their class, year group or scout section. Events and things to do that
mention one are for that person (their invitations, their reminders).</p>
<div id="aliases"></div>
<div class="row"><input id="aname" placeholder="Year 6, Cubs, a name" maxlength="60"><select id="aperson"></select><button id="aadd" type="button">Add</button></div>

<h3>Links</h3>
<p class="dim">Links are only read on the sender's own website and these sites. Anything that looks like an action (pay, reply,
unsubscribe, sign in) is never opened: it is shown for you to tap.</p>
<div class="row"><input id="sites" placeholder="school.example, scouts-group.example" style="flex:1"></div>

<h3>Acting by itself</h3>
<p class="dim">For these kinds of sender, events and things to do are accepted without asking (shopping always asks).</p>
<div id="auto" class="checks"></div>
<p class="checks"><label><input id="asst" type="checkbox"> Let the assistant read what the inbox added (not the emails)</label>
<label><input id="dig" type="checkbox" checked> Send each person their week ahead on Sundays</label></p>
<div class="row"><button id="save" class="primary" type="button">Save</button><span id="smsg" class="dim"></span></div>
<h3>Sender rules</h3><div id="rules" class="small"></div>
</details>

<script>
const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg');
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
function button(text, onclick, cls) { const b = el('button', cls || null, text); b.type = 'button'; b.onclick = onclick; return b; }
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
async function api(method, path, body) {
  const r = await fetch(path, { method, headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
  let d = null; try { d = await r.json(); } catch (e) {}
  if (!r.ok) { let m = d && d.detail; if (Array.isArray(m)) m = m.map(x => x.msg).join('; '); throw new Error(m || ('HTTP ' + r.status)); }
  return d;
}
const day = s => new Date(s.slice(0, 10) + 'T12:00:00').toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' });
const when = iso => iso ? new Date(iso).toLocaleString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '';
const KIND = { event: 'Event', action: 'To do', order: 'Order', decision: 'Your choice' };
let D = null, aliases = {};

function input(type, value, ph) { const i = el('input'); i.type = type; i.value = value || ''; if (ph) i.placeholder = ph; return i; }
function peopleBoxes(sel) { const w = el('span', 'checks'); D.people.forEach(p => { const l = el('label'), c = el('input'); c.type = 'checkbox'; c.value = p.id; c.checked = (sel || []).includes(p.id); l.append(c, p.name); w.append(l); }); return w; }

function decisionView(p, m) {
  const d = p.data, box = el('div', 'prop'), h = el('div', 'h');
  h.append(el('span', 'k', 'Your choice'), el('span', 'dim small', 'from ' + (m.orig_subject || m.subject)));
  box.append(h, el('div', 's', d.question || 'Take part?'));
  if (m.info) box.append(el('div', 'small', m.info));
  if (d.earlier) box.append(el('div', 'small', 'Earlier, on ' + day(d.earlier.on) + ', you said ' + (d.earlier.decision === 'yes' ? 'yes' : 'no') + ' to something like this.'));
  if (d.deadline) box.append(el('div', 'small', 'Reply by ' + day(d.deadline) + ' (on Home and life until then).'));
  if (d.link) { let host = ''; try { host = new URL(d.link).hostname; } catch (e) {}
    const a = el('a', '', 'Open the form (' + host + ')'); a.href = d.link; a.target = '_blank'; a.rel = 'noopener noreferrer'; box.append(a);
    if (/^(bit\.ly|tinyurl\.com|ow\.ly|t\.co|cutt\.ly|rb\.gy|tiny\.cc|is\.gd|t\.ly)$/.test(host)) box.append(el('div', 'dim small', 'A shortened link: you only see where it goes once it opens.')); }
  const opts = d.options || [], boxes = [];
  if (opts.length) { box.append(el('div', 'small dim', 'What you could agree to (tick what you signed up for; each with a date becomes a reminder):'));
    opts.forEach((o, i) => { const l = el('label', 'small'), c = el('input'); c.type = 'checkbox'; c.checked = true; c.value = i; boxes.push(c);
      l.append(c, ' ' + o.choice + (o.when ? ' (from ' + day(o.when) + ')' : '')); box.append(el('div', null), l); }); }
  const acts = el('div', 'row'), out = el('span', 'dim small');
  acts.append(button("We're taking part", async () => {
    try { const r = await api('POST', '/v1/inbox/proposals/' + p.id + '/decide', { take_part: true, chosen: boxes.filter(c => c.checked).map(c => Number(c.value)) });
      out.textContent = r.reminders.length ? r.reminders.length + ' reminder' + (r.reminders.length === 1 ? '' : 's') + ' added to Home and life for what you agreed to.' : 'Noted.';
      setTimeout(load, 1500); } catch (e) { out.textContent = e.message; } }, 'primary'),
    button('Not for us', async () => { try { await api('POST', '/v1/inbox/proposals/' + p.id + '/decide', { take_part: false }); load(); } catch (e) { out.textContent = e.message; } }), out);
  box.append(acts); return box;
}

function propView(p, m) {
  if (p.kind === 'decision') return decisionView(p, m);
  const d = p.data, box = el('div', 'prop'), h = el('div', 'h');
  h.append(el('span', 'k', KIND[p.kind] + (p.replaces ? ': change of date' : '')), el('span', 'dim small', 'from ' + (m.orig_subject || m.subject) + (p.source ? ' (' + p.source + ')' : '')));
  if (d.change_of) h.append(el('span', 'err small', 'was ' + day(d.change_of)));
  box.append(h);
  const f = el('div', 'f'), what = input('text', d.what || (d.shop ? 'Order from ' + d.shop : 'Order'));
  const fields = { what };
  if (p.kind === 'event') { fields.date = input('date', d.date); fields.start_time = input('time', d.start_time); fields.end_time = input('time', d.end_time);
    fields.where = input('text', d.where, 'where'); f.append(what, fields.date, fields.start_time, '–', fields.end_time, fields.where);
    if (d.bring) box.append(el('div', 'small', 'Bring: ' + d.bring)); if (d.cost) box.append(el('div', 'small', 'Cost: ' + d.cost));
    if (d.repeats) box.append(el('div', 'small dim', 'Repeats in the calendar file; only the first is sent.')); }
  else if (p.kind === 'action') { fields.due = input('date', d.due); f.append(what, el('span', 'dim small', 'by'), fields.due);
    if (d.link) { const a = el('a', '', 'Open (' + new URL(d.link).hostname + ')'); a.href = d.link; a.target = '_blank'; a.rel = 'noopener noreferrer'; box.append(a); }
    if (d.cost) box.append(el('div', 'small', 'Cost: ' + d.cost)); }
  else { f.append(el('span', '', (d.items || []).join(', ') || 'Delivery' + (d.delivery ? ' ' + day(d.delivery) : '')));
    if ((d.add_to_list || []).length) { fields.add_to_list = input('text', d.add_to_list.join(', ')); box.append(el('div', 'small', 'Add to the shopping list:'), fields.add_to_list); } }
  box.append(f);
  const ppl = peopleBoxes(p.people); if (p.kind !== 'order') { const w = el('div', 'small'); w.append(el('span', 'dim', 'For: '), ppl); box.append(w); }
  const acts = el('div', 'row'), out = el('span', 'dim small');
  acts.append(button(p.kind === 'event' ? (p.replaces ? 'Move the event' : 'Add and invite') : p.kind === 'action' ? 'Add to Home and life' : 'Accept', async () => {
    const data = {}; for (const [k, i] of Object.entries(fields)) data[k] = k === 'add_to_list' ? i.value.split(',').map(s => s.trim()).filter(Boolean) : (i.value || null);
    try { const r = await api('POST', '/v1/inbox/proposals/' + p.id + '/accept', { data, people: [...ppl.querySelectorAll('input:checked')].map(c => c.value) });
      out.textContent = r.sent ? (r.sent.ok ? 'Invitation sent to ' + r.sent.to.join(', ') : 'Accepted, but the invitation was not sent: ' + r.sent.error) : (r.shopping ? 'Added: ' + (r.shopping.added.join(', ') || 'nothing') + (r.shopping.why ? ' (' + r.shopping.why + ')' : '') : 'Added.');
      setTimeout(load, 1500); } catch (e) { out.textContent = e.message; } }, 'primary'),
    button('Ignore', async () => { try { await api('POST', '/v1/inbox/proposals/' + p.id + '/ignore'); load(); } catch (e) { out.textContent = e.message; } }), out);
  box.append(acts); return box;
}

function mailView(m) {
  const box = el('div', 'mail'), s = el('div', 's', m.orig_subject || m.subject || '(no subject)');
  box.append(s);
  const by = D.people.find(p => p.id === m.person_id);
  box.append(el('div', 'dim small', (m.orig_name || m.orig_from || '') + (m.orig_from && m.orig_name ? ' <' + m.orig_from + '>' : '') + (m.pasted ? ' · pasted by ' + (by ? by.name : 'someone') : ' · forwarded by ' + (by ? by.name : m.from_addr)) + ' · ' + when(m.collected_at)));
  if (m.note) box.append(el('div', 'small', 'Note: ' + m.note));
  if (m.info) box.append(el('div', 'small', m.info));
  if (m.status === 'read' && !m.proposals.length) box.append(el('div', 'small dim', 'Nothing to do in this one.'));
  const st = { queued: 'waiting for the model', reading: 'being read', read: 'read' + (m.model ? ' (' + m.model + ')' : '') }[m.status] || m.status;
  box.append(el('div', 'dim small', st + (m.error ? ': ' + m.error : '')));
  const row = el('div', 'row small'), cat = el('select');
  Object.entries(D.categories).filter(([k]) => k !== 'unsorted' || m.category === 'unsorted').forEach(([k, v]) => { const o = el('option', null, v); o.value = k; cat.append(o); });
  cat.value = m.category || 'unsorted';
  cat.onchange = async () => { try { const r = await api('POST', '/v1/inbox/messages/' + m.id + '/label', { category: cat.value, whole_domain: true }); msg.textContent = 'Senders at ' + r.rule + ' are now ' + D.categories[r.category] + '.'; } catch (e) { msg.textContent = e.message; } };
  row.append(el('span', 'dim', 'Kind of sender:'), cat, button('Show what was read', () => detail(m.id)));
  if (m.kept) row.append(button('Process', async () => { try { await api('POST', '/v1/inbox/messages/' + m.id + '/process'); load(); } catch (e) { msg.textContent = e.message; } }));
  const waiting = m.proposals.filter(p => p.state === 'proposed' && p.kind !== 'decision').length;
  if (waiting) row.append(button('Add all ' + waiting, async () => {
    if (!confirm('Add all ' + waiting + ' suggestion' + (waiting === 1 ? '' : 's') + ' from this email as they are (events are sent as invitations)?')) return;
    try { const r = await api('POST', '/v1/inbox/messages/' + m.id + '/add');
      msg.textContent = 'Added ' + r.added.length + (r.not_added.length ? '; not added: ' + r.not_added.map(x => x.why).join('; ') : '') + '.'; load(); } catch (e) { msg.textContent = e.message; } }));
  row.append(button('Remove', async () => {
    const acc = m.proposals.filter(p => p.state === 'accepted').length;
    if (!confirm('Remove this email and its suggestions?' + (acc ? ' The ' + acc + ' thing' + (acc === 1 ? '' : 's') + ' already added from it stay.' : ''))) return;
    try { await api('DELETE', '/v1/inbox/messages/' + m.id); load(); } catch (e) { msg.textContent = e.message; } }));
  box.append(row);
  const done = m.proposals.filter(p => p.state === 'accepted');
  m.proposals.filter(p => p.kind === 'decision' && p.state !== 'proposed').forEach(p => box.append(el('div', 'small',
    (p.data.decision === 'yes' ? '✓ Taking part' : '✗ Not for us') + ': ' + (p.data.question || '') + (p.data.decision === 'yes' && (p.data.options || []).length ? ' (' + (p.data.chosen || []).map(i => (p.data.options[i] || {}).choice).filter(Boolean).join('; ') + ')' : ''))));
  done.filter(p => p.kind !== 'decision').forEach(p => { const l = el('div', 'small'); l.append(el('span', '', '✓ ' + KIND[p.kind] + ': ' + (p.data.what || 'order') + (p.data.date ? ', ' + day(p.data.date) : p.data.due ? ', by ' + day(p.data.due) : '') + (p.via === 'auto' ? ' (by itself)' : '')));
    if (p.kind !== 'order') l.append(' ', button('Take back', async () => { if (!confirm('Take this back' + (p.kind === 'event' ? ' and cancel the invitation' : '') + '?')) return; try { await api('POST', '/v1/inbox/proposals/' + p.id + '/cancel'); load(); } catch (e) { msg.textContent = e.message; } }));
    box.append(l); });
  return box;
}

async function detail(id) {
  const d = await api('GET', '/v1/inbox/messages/' + id), box = $('detail'); box.replaceChildren();
  const c = el('div', 'card'); c.append(el('h3', null, d.orig_subject || d.subject));
  (d.parts || []).forEach((p, i) => { const h = el('div', 'small');
    const name = p.kind === 'page' || p.kind === 'linked pdf' ? el('a', '', p.name) : el('a', '', p.name);
    if (p.url) { name.href = p.url; name.target = '_blank'; name.rel = 'noopener noreferrer'; } else if (d.kept) { name.href = '#'; name.onclick = ev => { ev.preventDefault(); openAtt(id, i, p.name); }; }
    h.append(name, el('span', 'dim', ' · ' + p.kind + (p.pages ? ', ' + p.pages + ' page' + (p.pages === 1 ? '' : 's') : '') + (p.ocr_pages && p.ocr_pages.length ? ', scanned pages read: ' + p.ocr_pages.join(', ') : '') + (p.form ? ', a form' : '') + (p.note ? ' (' + p.note + ')' : '')));
    c.append(h); if (p.text) { const pre = el('pre', 'doc', p.text); c.append(pre); } });
  const lk = d.links || []; if (lk.length) { c.append(el('h4', null, 'Links'));
    lk.forEach(l => { const a = el('a', '', l.host || l.real); a.href = l.real; a.target = '_blank'; a.rel = 'noopener noreferrer'; const line = el('div', 'small'); line.append(a, el('span', 'dim', ' · ' + ({ 'open-yourself': 'not opened: ', read: 'read: ', listed: 'not read: ' }[l.how] || '') + l.why + (l.read && l.read !== 'read' ? ' (' + l.read + ')' : '')));
      if (l.how === 'listed' && l.host) line.append(' ', button('Always read links from this site', async () => { $('sites').value = [...new Set([...$('sites').value.split(',').map(s => s.trim()).filter(Boolean), l.host])].join(', '); await save(); }));
      c.append(line); }); }
  c.append(el('h4', null, 'The email'), el('pre', 'doc', d.body_text || '(no longer kept)'));
  box.append(c); box.scrollIntoView({ behavior: 'smooth' });
}
async function openAtt(id, n, name) {
  const r = await fetch('/v1/inbox/messages/' + id + '/attachments/' + n, { headers: { Authorization: 'Bearer ' + tok.value } });
  if (!r.ok) { msg.textContent = 'Not kept any more.'; return; }
  const url = URL.createObjectURL(await r.blob()); const a = el('a'); a.href = url; a.target = '_blank'; a.rel = 'noopener'; if (!/\.(pdf|png|jpe?g|txt)$/i.test(name)) a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 60000);
}

function shownKind() { const k = $('kind').value;
  $('lurl').hidden = !(k === 'ollama' || k === 'openai'); $('lmodel').hidden = k === 'none'; $('lthreads').hidden = k !== 'ollama';
  $('lkey').hidden = !(k === 'openai' || k === 'anthropic'); $('lhosted').hidden = k !== 'openai';
  $('lok').hidden = !(k === 'anthropic' || (k === 'openai' && $('hosted').checked));
  $('model').placeholder = (D && D.default_models[k]) || '';
  $('bund').textContent = k === 'ollama' ? (D && D.bundled_ollama ? 'The bundled Ollama is running: leave the address blank to use it.' : 'Give your Ollama\'s address. (Setup can add a bundled one: run scripts/setup.sh again.)') : k === 'anthropic' ? 'Uses your Anthropic API key; the default model is quick and cheap.' : ''; }

function paintModel(m) {
  const b = $('mfp'); b.replaceChildren(); if (!m || !m.name) return;
  if (m.missing) { b.textContent = 'Ollama does not have ' + m.name + ' yet' + (m.bundled ? ' (it downloads and is checked when the stack starts).' : '.'); return; }
  b.append(el('span', '', 'Model ' + m.name + (m.parameters ? ' (' + m.parameters + (m.quantization ? ', ' + m.quantization : '') + ')' : '') + ', fingerprint '),
    Object.assign(el('code', 'k', (m.digest || '').slice(0, 12)), { title: m.digest || '' }),
    el('span', '', m.first_seen ? ', since ' + when(m.first_seen) : ''),
    el('span', '', m.checked_before_start ? '. Checked against its published digests and read safely before Ollama started.' : '.'));
  if (m.changed_at) b.append(el('div', 'err', 'It changed on ' + when(m.changed_at) + ' (it was ' + (m.previous || '').slice(0, 12) + '). If nobody fetched it again on purpose, look into it.'));
}
function paintSettings(st) {
  $('addr').value = st.address; $('folder').value = st.folder; $('imap').value = st.imap_host; $('smtp').value = st.smtp_host; $('keep').value = st.retention_days;
  $('on').checked = st.enabled; $('self').checked = st.invite_self; $('asst').checked = st.assistant; $('dig').checked = st.digest;
  $('pw').placeholder = D.keys.app_password ? '(saved: leave blank to keep)' : 'not set'; $('feed').placeholder = D.keys.calendar_feed ? '(saved: leave blank to keep)' : 'not set';
  $('key').placeholder = D.keys.model_key ? '(saved: leave blank to keep)' : 'not set';
  $('kind').replaceChildren(...Object.entries(D.models).map(([k, v]) => Object.assign(el('option', null, v), { value: k })));
  $('kind').value = st.ai.kind; $('url').value = st.ai.url; $('model').value = st.ai.model; $('threads').value = st.ai.threads; $('hosted').checked = st.ai.hosted; $('hostedok').checked = st.ai.hosted_ok;
  $('dinv').replaceChildren(peopleBoxes(st.default_invitees));
  $('aperson').replaceChildren(...D.people.map(p => Object.assign(el('option', null, p.name), { value: p.id })));
  aliases = { ...st.aliases }; paintAliases();
  $('sites').value = st.link_sites.join(', ');
  $('auto').replaceChildren(...Object.entries(D.categories).filter(([k]) => k !== 'shopping').map(([k, v]) => { const l = el('label'), c = el('input'); c.type = 'checkbox'; c.value = k; c.checked = !!st.auto[k]; l.append(c, v); return l; }));
  $('who').textContent = D.senders.length ? 'May email Home and life: ' + D.senders.join(', ') + '. Change this on the People page.' : 'Nobody may email Home and life yet: on the People page, add each person\'s address and tick "May email Home and life".';
  if (!st.enabled || !D.keys.app_password) $('setup').open = true;
  shownKind();
}
function paintAliases() { $('aliases').replaceChildren(...Object.entries(aliases).map(([a, pid]) => { const p = D.people.find(x => x.id === pid), r = el('div', 'small');
  r.append(el('span', '', a + ' → ' + (p ? p.name : '?') + ' '), button('Remove', () => { delete aliases[a]; paintAliases(); })); return r; })); }

async function save() {
  const body = { enabled: $('on').checked, address: $('addr').value.trim(), imap_host: $('imap').value.trim(), smtp_host: $('smtp').value.trim(), folder: $('folder').value.trim() || 'INBOX',
    retention_days: Number($('keep').value) || 30, link_sites: $('sites').value.split(',').map(s => s.trim()).filter(Boolean), aliases, invite_self: $('self').checked,
    default_invitees: [...$('dinv').querySelectorAll('input:checked')].map(c => c.value), auto: Object.fromEntries([...$('auto').querySelectorAll('input')].map(c => [c.value, c.checked])),
    assistant: $('asst').checked, digest: $('dig').checked,
    ai: { kind: $('kind').value, url: $('url').value.trim(), model: $('model').value.trim(), threads: Number($('threads').value) || 6, hosted: $('hosted').checked, hosted_ok: $('hostedok').checked } };
  try {
    for (const [id, name] of [['pw', 'inbox_app_password'], ['feed', 'inbox_ical_url'], ['key', 'inbox_llm_api_key']]) {
      const v = $(id).value.replace(/\s+/g, id === 'pw' ? '' : ' ').trim(); if (v) { await api('PUT', '/v1/settings/keys/' + name, { value: v }); $(id).value = ''; } }
    await api('PUT', '/v1/inbox/settings', body); $('smsg').textContent = 'Saved.'; await load();
  } catch (e) { $('smsg').textContent = e.message; }
}

async function load() {
  try { D = await api('GET', '/v1/inbox'); msg.textContent = ''; } catch (e) { msg.textContent = e.message; return; }
  const waiting = []; D.messages.forEach(m => m.proposals.filter(p => p.state === 'proposed').forEach(p => waiting.push([p, m])));
  $('nwait').textContent = waiting.length ? '(' + waiting.length + ')' : '';
  $('props').replaceChildren(...(waiting.length ? waiting.map(([p, m]) => propView(p, m)) : [el('p', 'dim', D.queued ? D.queued + ' email' + (D.queued === 1 ? ' is' : 's are') + ' waiting to be read.' : 'Nothing to review.')]));
  $('mails').replaceChildren(...(D.messages.length ? D.messages.map(mailView) : [el('p', 'dim', 'None yet.')]));
  $('qcard').hidden = !D.quarantined.length;
  $('quar').replaceChildren(...D.quarantined.map(q => { const d = el('div', null, when(q.collected_at) + ' · ' + (q.from_addr || '?') + ' · ' + (q.subject || '') + ' · ' + q.why + ' ');
    d.append(button('Remove', async () => { try { await api('DELETE', '/v1/inbox/messages/' + q.id); load(); } catch (e) { msg.textContent = e.message; } })); return d; }));
  paintSettings(D.settings); paintModel(D.model);
  try { const c = await api('GET', '/v1/inbox/calendar?days=30'); const box = $('cal'); box.replaceChildren();
    if (!c.added.length && !c.shared.length) box.append(el('p', 'dim', 'Nothing in the next 30 days.'));
    c.added.forEach(i => box.append(el('div', null, day(i.when) + (i.time ? ' ' + i.time : '') + ' · ' + i.what + (i.kind === 'action' ? ' (to do)' : '') + (i.where ? ' · ' + i.where : ''))));
    if (c.shared.length) { box.append(el('h4', null, 'The shared calendar')); c.shared.forEach(i => box.append(el('div', 'dim', (i.all_day ? day(i.when) : when(i.when)) + ' · ' + i.what + (i.repeats ? ' (repeats)' : '')))); }
    if (c.shared_note) box.append(el('p', 'err', c.shared_note)); } catch (e) {}
  try { const r = await api('GET', '/v1/inbox/rules'); $('rules').replaceChildren(...(r.rules.length ? r.rules.map(x => { const d = el('div'); d.append(x.match + ' → ' + D.categories[x.category] + ' ', button('Remove', async () => { await api('DELETE', '/v1/inbox/rules/' + x.id); load(); })); return d; }) : [el('p', 'dim', 'None yet: choose a kind of sender on an email to make one. ' + r.known + ' school, club and shop services are known already.')])); } catch (e) {}
}
let dropped = [];
const isEmail = f => /\.eml$/i.test(f.name) || f.type === 'message/rfc822';
function showFiles() { $('pfiles').replaceChildren(...dropped.map((f, i) => { const d = el('div', null, (isEmail(f) ? 'Email: ' : 'File: ') + f.name + ' (' + Math.ceil(f.size / 1024) + ' kB) ');
  d.append(button('Remove', () => { dropped.splice(i, 1); showFiles(); })); return d; })); }
function addFiles(list) { for (const f of list) { if (/\.msg$/i.test(f.name)) { $('pmsg').textContent = f.name + ': Outlook .msg files cannot be read yet; save it as .eml, or paste its text.'; continue; } dropped.push(f); } showFiles(); }
async function b64(f) { const b = new Uint8Array(await f.arrayBuffer()); let s = ''; for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode(...b.subarray(i, i + 32768)); return btoa(s); }
const zone = $('drop');
['dragenter', 'dragover'].forEach(t => zone.addEventListener(t, e => { e.preventDefault(); zone.classList.add('over'); }));
['dragleave', 'drop'].forEach(t => zone.addEventListener(t, e => { if (t === 'dragleave' && zone.contains(e.relatedTarget)) return; zone.classList.remove('over'); }));
zone.addEventListener('drop', e => {
  e.preventDefault();
  const dt = e.dataTransfer; if (!dt) return;
  if (dt.files && dt.files.length) addFiles(dt.files);
  else { const t = dt.getData('text/plain'); if (t) $('paste').value = ($('paste').value ? $('paste').value + '\n\n' : '') + t; }
});
$('peml').onchange = () => { addFiles($('peml').files); $('peml').value = ''; };
$('pgo').onclick = async () => {
  const t = $('paste').value, emails = dropped.filter(isEmail), others = dropped.filter(f => !isEmail(f));
  if (!t.trim() && !dropped.length) { $('pmsg').textContent = 'Paste an email first, or drop emails or files here.'; return; }
  if (others.reduce((n, f) => n + f.size, 0) > 30e6 || emails.some(f => f.size > 5e6)) { $('pmsg').textContent = 'Too large: 30 MB of files, and 5 MB an email, at most.'; return; }
  $('pmsg').textContent = 'Reading…';
  let read = 0, queued = 0; const errs = [];
  const one = async body => { try { const r = await api('POST', '/v1/inbox/paste', body); r.status === 'queued' ? queued++ : read++; } catch (e) { errs.push(e.message); } };
  for (const f of emails) await one({ text: '', eml: await b64(f) });
  if (others.length || t.trim()) await one({ text: t, files: await Promise.all(others.map(async f => ({ name: f.name, type: f.type || 'application/octet-stream', data: await b64(f) }))) });
  if (!errs.length) { $('paste').value = ''; dropped = []; showFiles(); }
  $('pmsg').textContent = (read ? read + ' read: see what it suggests below. ' : '') + (queued ? queued + ' waiting for the model. ' : '') + (errs.length ? 'Not taken: ' + errs.join('; ') : '');
  load();
};
$('kind').onchange = shownKind; $('hosted').onchange = shownKind;
$('aadd').onclick = () => { const a = $('aname').value.trim(); if (!a) return; aliases[a] = $('aperson').value; $('aname').value = ''; paintAliases(); };
$('save').onclick = save;
$('test').onclick = async () => { $('tmsg').textContent = 'Signing in…'; try { const r = await api('POST', '/v1/inbox/test'); $('tmsg').textContent = Object.values(r).map(x => (x.ok ? '✓ ' : '✗ ') + x.detail).join(' · '); } catch (e) { $('tmsg').textContent = e.message; } };
$('now').onclick = async () => { $('tmsg').textContent = 'Collecting…'; try { const r = await api('POST', '/v1/inbox/collect'); $('tmsg').textContent = r.skipped || ((r.admitted || 0) + ' taken in, ' + (r.quarantined || 0) + ' set aside.'); load(); } catch (e) { $('tmsg').textContent = e.message; } };
$('mtest').onclick = async () => { $('mmsg').textContent = 'Asking the model (a local one can take a minute or two)…'; try { const r = await api('POST', '/v1/inbox/model/test');
  $('mmsg').textContent = r.ok ? '✓ It found: ' + [...r.answer.events.map(e => e.what + ' ' + e.date), ...r.answer.actions.map(a => a.what + (a.due ? ' by ' + a.due : ''))].join('; ') : '✗ ' + (r.error || 'it answered, but found nothing'); } catch (e) { $('mmsg').textContent = e.message; } };
$('auth').onsubmit = ev => { ev.preventDefault(); try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {} load(); };
load();
</script></main></body></html>"""

page_router = APIRouter()


@page_router.get("/inbox", response_class=HTMLResponse, include_in_schema=False)
async def inbox_page(request: Request) -> str:
    """The page holds no data itself; it asks for the token and calls /v1/inbox."""
    return themed(PAGE, "inbox", request)
