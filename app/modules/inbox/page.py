"""The Inbox page (/inbox, under Tasks): what the shared inbox found in the household's emails and scanned post,
to accept or ignore; the scanner; the records due for review; and its setup. The page holds no data itself; it calls
/v1/inbox."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant /*TITLE*/</title>
<style>
/*BASE_CSS*/
.prop { border-top: 1px solid var(--line); padding: 10px 0; display: grid; gap: 6px; }
.how .row { flex-wrap: wrap; gap: 6px; align-items: center; } .how .k { font-weight: 600; margin-right: 4px; } .how input { min-width: 14em; flex: 1; } .how button.on { outline: 2px solid var(--accent); } .how table { border-collapse: collapse; } .how td, .how th { padding: 2px 8px; text-align: left; vertical-align: top; }
.prop:first-child { border-top: 0; }
.prop .h { display: flex; gap: 8px; align-items: baseline; flex-wrap: wrap; }
.prop .k { font-size: .8em; border: 1px solid var(--line); border-radius: 8px; padding: 0 6px; }
.prop .f { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.prop .f input[type=text] { min-width: 14em; flex: 1; }
.prop .f input[type=date], .prop .f input[type=time] { width: auto; }
details.group { border: 1px solid var(--line); border-radius: 10px; padding: 10px 12px; margin: 0 0 10px; }
details.group > summary { list-style: none; font-weight: 400; } details.group > summary::-webkit-details-marker { display: none; }
.gt { display: flex; gap: 4px 8px; flex-wrap: wrap; align-items: baseline; } .gt::before { content: '▸'; color: var(--dim); } details.group[open] .gt::before { content: '▾'; }
.gt .s { font-weight: 600; min-width: 0; overflow-wrap: anywhere; } .gt .k { font-size: .8em; border: 1px solid var(--line); border-radius: 8px; padding: 0 6px; }
details.group > .row, details.group > .small { margin: 8px 0; } details.group .prop:first-of-type { border-top: 1px solid var(--line); }
.mail { border-top: 1px solid var(--line); padding: 10px 0; }
.mail:first-child { border-top: 0; }
.way { display: flex; gap: 10px; align-items: flex-start; padding: 10px 0; border-top: 1px solid var(--line); } .way > input { margin-top: 4px; flex: none; } .way > div { min-width: 0; }
.ways { margin: 8px 0; }
.mail .row > * { min-width: 0; max-width: 100%; }
.mail .s { font-weight: 600; }
.small { font-size: .88em; }
.grid2 { display: grid; gap: 10px 14px; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); align-items: end; }
.grid2 label { display: grid; gap: 3px; font-size: 13px; color: var(--dim); font-weight: 600; }
.grid2 label { min-width: 0; } .grid2 label input, .grid2 label select, #blog { max-width: 100%; min-width: 0; }
#peml { width: 100%; min-width: 0; } #drop .row label { grid-template-columns: minmax(0, 1fr); } #drop .row > * { min-width: 0; max-width: 100%; }
#inboxset .row input { min-width: 0; max-width: 100%; }
.grid2 label input, .grid2 label select { color: var(--ink); font-weight: 400; font-size: 15px; }
.checks label { display: inline-flex; gap: 6px; align-items: center; margin: 2px 14px 2px 0; font-size: 14px; }
#drop.over { outline: 2px dashed var(--accent); outline-offset: 4px; }
.warn { border-left: 3px solid var(--bad); padding-left: 8px; }
.thumbs { display: flex; gap: 8px; flex-wrap: wrap; margin: 6px 0; }
.thumbs figure { margin: 0; display: grid; gap: 3px; justify-items: center; font-size: 12px; }
.thumbs img { width: 96px; height: 132px; object-fit: contain; border: 1px solid var(--line); border-radius: 4px; background: var(--card); }
.thumbs .gone img { opacity: .3; }
.ok { color: var(--good); }
.hard { border-left: 3px solid var(--bad); padding: 4px 0 4px 10px; display: grid; gap: 4px; }
.hard .badge, .badge { font-size: .8em; border: 1px solid var(--bad); color: var(--bad); border-radius: 8px; padding: 0 6px; }
.where { position: relative; display: inline-block; max-width: 100%; margin: 4px 0; }
.where img { max-width: 100%; max-height: 80vh; display: block; border: 1px solid var(--line); }
.where .box { position: absolute; border: 2px solid var(--bad); background: color-mix(in srgb, var(--bad) 18%, transparent); pointer-events: none; }
.where.pics img { outline: 3px dashed var(--bad); outline-offset: -3px; }
[data-in]:not([data-in~="/*MODE*/"]) { display: none !important; }
pre.doc { white-space: pre-wrap; max-height: 320px; overflow: auto; font-size: 13px; background: var(--card); border: 1px solid var(--line); padding: 8px; border-radius: 8px; }
</style></head><body><main>
<!--NAV-->
<h1>/*TITLE*/</h1>
<form id="auth" class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button class="primary">Load</button></form>
<p id="msg" class="err"></p>
<p class="dim" data-in="inbox">Forward school, club and shopping emails to the shared address. World Assistant reads them and suggests events,
things to do and shopping here; nothing is added until it is accepted (or a kind of sender is set to act by itself, in its settings).</p>
<p class="dim" data-in="scans">Post scanned at the printer (Scan, then Computer (WSD), then World Assistant): each document is read
like an email, and what it asks of you is suggested here, with where to file it. Nothing is added until it is accepted.</p>
<p class="dim" data-in="archive">What you filed from the inbox and the scanner, kept in the archive (Paperless-ngx). When a record's
review date comes it is listed here: keep it for good, keep it another year, or destroy it (it is deleted from the archive,
and this page says when). Records on hold are never offered for destruction.</p>

<div class="card" id="drop" data-in="inbox"><h2>Paste or drop an email</h2>
<p class="dim">Paste an email (or a letter's text) copied from your mail app, or drag emails and files here: saved emails
(.eml), and letters as PDF, Word, Excel or photos. Each email is read just like one forwarded to the shared address; other
files are read together, with any text pasted. Include the From, Sent and Subject lines if your app copies them: they say
who sent it and when.</p>
<textarea id="paste" rows="6" style="width:100%" placeholder="Paste the email here, or drop emails and files on this box" aria-label="Paste an email"></textarea>
<div id="pfiles" class="small"></div>
<div class="row"><label class="small">This is <select id="pkind"><option value="">post (or as a word in it says)</option>
<option value="recipe">a recipe</option><option value="archive">to archive</option></select></label>
<button id="pgo" class="primary" type="button">Process</button>
<label class="small">or choose files <input id="peml" type="file" multiple accept=".eml,message/rfc822,.pdf,.docx,.xlsx,.ics,.txt,image/*"></label>
<span id="pmsg" class="dim"></span></div></div>

<div class="card" id="scard" data-in="scans"><h2>Scanner</h2><div id="scan" class="small"></div></div>
<div class="card" data-setup data-in="scans"><h2>Scanner</h2><div id="scanset" class="small"></div></div>

<div class="card" data-in="inbox scans"><h2>To review <span id="nwait" class="dim"></span></h2><div id="props"><p class="dim">Nothing to review.</p></div></div>

<div class="card" data-in="inbox"><h2>Coming up</h2><div id="cal" class="small"></div></div>

<div id="detail" data-in="inbox scans"></div>

<details class="card" id="mcard" data-in="inbox scans"><summary><h2 id="mhead" style="display:inline">Processed emails</h2> <span id="nmail" class="dim small"></span></summary>
<div id="mails"><p class="dim">None yet.</p></div></details>

<div class="card" id="rcard" data-in="archive"><h2>Records <span id="ndue" class="dim"></span></h2><div id="recs"></div></div>

<div class="card" data-setup data-in="archive"><h2>Review dates</h2>
<p class="dim">Review dates follow UK guidance (GOV.UK, HMRC): records behind a tax return are kept 22 months after the end of
the tax year, or five years after the 31 January deadline for the self-employed and landlords; policies 6 years; bills and
receipts 2 years; certificates, pensions and medical letters kept for good. Each can be changed when filing.</p>
<p class="checks"><label><input id="selfemp" type="checkbox"> Someone here is self-employed or a landlord</label></p>
<div class="row"><button id="rsave" class="primary" type="button">Save</button><span id="rmsg" class="dim"></span></div></div>

<div class="card" id="qcard" data-in="inbox" hidden><h2>Set aside, unread</h2>
<p class="dim">From addresses not allowed to email Home and life, or whose signature did not check out. Only who, when and the
subject are kept, for 30 days. To allow someone, add their address on the People page and tick "May email Home and life":
it applies to their next email.</p><div id="quar" class="small"></div><p id="quarmsg" class="dim small" role="status"></p></div>

<div class="card" id="inboxset" data-setup data-in="inbox">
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

<div id="bmodels" hidden>
<h3>The bundled Ollama's models</h3>
<p class="dim">The models the bundled Ollama runs, by name: from Ollama's library (phi4-mini) or Hugging Face
(hf.co/&lt;owner&gt;/&lt;repo&gt;:&lt;quantisation&gt;). Download fetches them through the model proxy only, checks them against their
published digests, then puts them in use; nothing changes if the check fails. It takes a few minutes, longer for big models.</p>
<div class="grid2">
  <label>Text model <input id="btext" maxlength="200" list="btexts"></label>
  <label>Vision model (blank for none) <input id="bvision" maxlength="200" list="bvisions" placeholder="granite3.2-vision:2b"></label>
</div>
<datalist id="btexts"></datalist><datalist id="bvisions"></datalist>
<div class="row"><button id="bgo" type="button">Download and check</button><span id="bmsg" class="dim"></span></div>
<pre id="blog" class="doc" hidden></pre>
</div>

<h3>Reading pictures</h3>
<p class="dim">A page Tesseract read badly, or that is mostly pictures (a flyer, a poster, a photo of a form), is marked
<span class="badge">hard to read</span>, with the doubtful lines shown on the page. A vision model can look at those pages
and write out what they say; everything else is read as before. Without a graphics card a page takes a minute or more,
so only the hard pages go to it.</p>
<div class="grid2">
  <label>Vision model <select id="vkind"></select></label>
  <label id="lvurl">Address <input id="vurl" maxlength="300" placeholder="http://ollama:11434"></label>
  <label id="lvmodel">Model name <input id="vmodel" maxlength="120"></label>
  <label>At most, pages a message <input id="vpages" type="number" min="1" max="20" value="4"></label>
</div>
<p class="checks" id="lvhosted"><label><input id="vhosted" type="checkbox"> This server is outside the house</label></p>
<p class="warn checks" id="lvok"><label><input id="vhostedok" type="checkbox"> I accept that pages that were hard to read
(school letters about the children included) are sent to it</label></p>
<p id="vbund" class="dim"></p>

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
<p class="checks"><label><input id="appinv" type="checkbox"> Offer Apple Calendar invitations from the household as events (otherwise they are noted: they are already in your calendars)</label></p>
<div class="row"><button id="save" class="primary" type="button">Save</button><span id="smsg" class="dim"></span></div>
<h3>Sender rules</h3><div id="rules" class="small"></div>
</div>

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
const KIND = { event: 'Event', action: 'To do', order: 'Order', decision: 'Your choice', file: 'File' };
const MODE = '/*MODE*/';
let D = null, aliases = {};

function input(type, value, ph) { const i = el('input'); i.type = type; i.value = value || ''; if (ph) i.placeholder = ph; return i; }
function peopleBoxes(sel) { const w = el('span', 'checks'); D.people.forEach(p => { const l = el('label'), c = el('input'); c.type = 'checkbox'; c.value = p.id; c.checked = (sel || []).includes(p.id); l.append(c, p.name); w.append(l); }); return w; }

function decisionView(p, m) {
  const d = p.data, box = el('div', 'prop'), h = el('div', 'h');
  h.append(el('span', 'k', 'Your choice'));
  box.append(h, el('div', 's', d.question || 'Take part?'));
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

function iso(d) { return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0'); }
function reviewFor(kind, dated) {
  const rule = (D.type_rules || {})[kind] || 'years:1', d = dated ? new Date(dated + 'T12:00:00') : new Date();
  if (rule === 'keep') return null;
  if (rule === 'tax') { const end = new Date(d.getFullYear(), 3, 5, 12); const y = d <= end ? d.getFullYear() : d.getFullYear() + 1; return (y + (D.settings.self_employed ? 6 : 2)) + '-01-31'; }
  const n = Number(rule.split(':')[1]) || 1; return iso(new Date(d.getFullYear() + n, d.getMonth(), Math.min(d.getDate(), 28))); }

function fileView(p, m) {
  const d = p.data, box = el('div', 'prop'), h = el('div', 'h');
  h.append(el('span', 'k', 'File'));
  box.append(h);
  const title = input('text', d.title, 'title'), type = el('select'), corr = input('text', d.correspondent, 'from'), dated = input('date', d.date),
    ref = input('text', d.reference, 'reference'), rev = input('date', d.review_on), keep = el('input'), hold = el('input');
  Object.entries(D.types).forEach(([k, v]) => type.append(Object.assign(el('option', null, v), { value: k }))); type.value = d.type;
  keep.type = 'checkbox'; keep.checked = !!d.keep; hold.type = 'checkbox'; hold.checked = !!d.hold;
  const sync = () => { const r = reviewFor(type.value, dated.value); keep.checked = r === null; rev.value = r || ''; rev.disabled = keep.checked; };
  type.onchange = sync; dated.onchange = sync; keep.onchange = () => { rev.disabled = keep.checked; if (!keep.checked && !rev.value) rev.value = reviewFor(type.value, dated.value) || ''; };
  rev.disabled = keep.checked;
  const f1 = el('div', 'f'); f1.append(title, type); const f2 = el('div', 'f'); f2.append(corr, dated, ref);
  const f3 = el('div', 'f small'); const lk = el('label'), lh = el('label'); lk.append(keep, ' Keep for good'); lh.append(hold, ' On hold (never destroyed)');
  f3.append(el('span', 'dim', 'Review on'), rev, lk, lh);
  if (d.amount) box.append(el('div', 'small', 'Amount: ' + d.amount));
  box.append(f1, f2, f3);
  const ppl = peopleBoxes(p.people), w = el('div', 'small'); w.append(el('span', 'dim', 'For: '), ppl); box.append(w);
  const acts = el('div', 'row'), out = el('span', 'dim small');
  acts.append(button('File', async () => {
    const data = { title: title.value.trim(), type: type.value, correspondent: corr.value.trim() || null, date: dated.value || null, reference: ref.value.trim() || null,
      review_on: keep.checked ? null : (rev.value || null), keep: keep.checked, hold: hold.checked };
    try { await api('POST', '/v1/inbox/proposals/' + p.id + '/accept', { data, people: [...ppl.querySelectorAll('input:checked')].map(c => c.value) });
      out.textContent = 'Filing it in the archive now.'; setTimeout(load, 1500); } catch (e) { out.textContent = e.message; } }, 'primary'),
    button("Don't file", async () => { try { await api('POST', '/v1/inbox/proposals/' + p.id + '/ignore'); load(); } catch (e) { out.textContent = e.message; } }));
  const bm = (D.messages || []).find(x => x.id === p.message_id);
  if (bm && bm.energy_bill && WA.has('tariffs')) { const bo = el('div', 'small'); acts.append(button('Compare tariffs', () => compareBill(p.message_id, bo))); box.append(bo); }
  if (WA.has('recipes') && d.source === 'post') acts.append(button("It's a recipe", async () => { try { const r = await api('POST', '/v1/recipes/from-message/' + p.message_id, {});
    location.href = '/recipes?id=' + r.id; } catch (e) { out.textContent = e.message; } }));
  acts.append(out); box.append(acts); return box;
}

// an order: what was swapped or left out first, then its slot, with a button for the calendar
function orderView(p, m) {
  const d = p.data, box = el('div', 'prop'), h = el('div', 'h'), subs = d.substitutions || [], gone = d.missing || [], url = '/v1/inbox/proposals/' + p.id;
  h.append(el('span', 'k', 'Order'));
  box.append(h, el('div', 's', (d.shop || 'Shop') + ' ' + (d.how || 'order') + (d.cancelled ? ': cancelled' : d.date ? ', ' + day(d.date) + (d.start_time ? ', ' + d.start_time + (d.end_time ? ' to ' + d.end_time : '') : '') : '')));
  const facts = [d.where, d.n_items ? d.n_items + ' items' : '', d.total, d.ref ? 'order ' + d.ref : ''].filter(Boolean); if (facts.length) box.append(el('div', 'dim small', facts.join(' · ')));
  if (subs.length) { box.append(el('div', 'small', subs.length === 1 ? 'Substituted:' : subs.length + ' substitutions:')); const ul = el('ul', 'small');
    subs.forEach(x => { const li = el('li'); li.append(x.ordered + ' → ', el('b', null, x.sent)); ul.append(li); }); box.append(ul); }
  const ticks = [];
  if (gone.length) { box.append(el('div', 'small', 'Not coming (ticked ones go back on the shopping list):'));
    gone.forEach(x => { const l = el('label', 'small'), c = el('input'); c.type = 'checkbox'; c.checked = true; c.value = x; ticks.push(c); l.append(c, ' ' + x); box.append(el('div', null)); box.lastChild.append(l); }); }
  if (d.unread) box.append(el('div', 'small', 'It says something was substituted, but not in a way that could be read. Check the email.'));
  if (d.calendar && d.calendar.same) box.append(el('div', 'small', '✓ In the calendar'));
  else if (d.calendar && !d.cancelled && d.offer_calendar) box.append(el('div', 'small', 'In the calendar as ' + d.calendar.was + '.'));
  const ppl = peopleBoxes(p.people); if (d.offer_calendar) { const w = el('div', 'small'); w.append(el('span', 'dim', 'Invite (none ticked: whoever usually is): '), ppl); box.append(w); }
  const acts = el('div', 'row'), out = el('span', 'dim small'), look = subs.length || gone.length || d.unread;
  const go = f => async () => { try { await f(); } catch (e) { out.textContent = e.message; } };
  if (d.cancelled && d.calendar) acts.append(button('Take it out of the calendar', go(async () => { await api('POST', '/v1/inbox/proposals/' + d.calendar.id + '/cancel'); await api('POST', url + '/accept', { data: { add_to_list: [] } }); load(); }), 'primary'));
  if (d.offer_calendar) acts.append(button(d.calendar ? 'Move it in the calendar' : 'Add to the calendar', go(async () => {
    const r = await api('POST', url + '/calendar', { people: [...ppl.querySelectorAll('input:checked')].map(c => c.value) });
    out.textContent = r.sent.ok ? 'Invitation sent to ' + r.sent.to.join(', ') + '.' : 'Noted, but the invitation was not sent: ' + r.sent.error; setTimeout(load, 2000); }), 'primary'));
  if (gone.length && WA.has('shopping')) acts.append(button('Put back on the list', go(async () => {
    const r = await api('POST', url + '/accept', { data: { add_to_list: ticks.filter(c => c.checked).map(c => c.value) } });
    out.textContent = 'On the list: ' + (r.shopping.added.join(', ') || 'nothing') + (r.shopping.why ? ' (' + r.shopping.why + ')' : ''); setTimeout(load, 1500); })));
  acts.append(button(look ? 'Seen' : 'Ignore', go(async () => { await api('POST', url + '/ignore'); load(); })), out);
  box.append(acts); return box;
}

function propView(p, m) {
  if (p.kind === 'decision') return decisionView(p, m);
  if (p.kind === 'file') return fileView(p, m);
  if (p.kind === 'order' && 'order_key' in p.data) return orderView(p, m);
  const d = p.data, box = el('div', 'prop'), h = el('div', 'h');
  h.append(el('span', 'k', KIND[p.kind] + (p.replaces ? ': change of date' : '')), el('span', 'dim small', p.source ? 'from ' + p.source : ''));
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

function visionName() { const v = D.vision || {}; return v.kind && v.kind !== 'none' ? (v.model || (v.defaults || {})[v.kind] || 'the vision model') : ''; }

async function showWhere(m, h, into) {
  const open = into.querySelector('.where'); if (open) { open.remove(); return; }
  const w = el('div', 'where' + (h.pictures >= 0.45 ? ' pics' : ''));
  const r = await fetch('/v1/inbox/messages/' + m.id + '/attachments/' + h.n + '/pages/' + h.page, { headers: { Authorization: 'Bearer ' + tok.value } });
  if (!r.ok) { into.append(el('div', 'dim', 'The page cannot be shown (' + (r.status === 404 ? 'it is no longer kept' : 'error ' + r.status) + ').')); return; }
  const img = el('img'); img.src = URL.createObjectURL(await r.blob()); img.alt = h.name + ', page ' + h.page; w.append(img);
  (h.boxes || []).forEach(b => { const d = el('div', 'box'); Object.assign(d.style, { left: b[0] * 100 + '%', top: b[1] * 100 + '%', width: b[2] * 100 + '%', height: b[3] * 100 + '%' }); w.append(d); });
  into.append(w, el('div', 'dim small', (h.boxes || []).length ? 'Outlined: the lines with words read with low confidence.' : h.pictures >= 0.45 ? 'Dashed: the page is mostly pictures; their words are not in its text unless a vision model reads them.' : ''));
}

function hardView(m) {
  const box = el('div', 'hard small'), head = el('div');
  const looked = m.hard.filter(h => h.vision).length, vn = visionName();
  head.append(el('span', 'badge', 'hard to read'), ' ' + m.hard.length + ' page' + (m.hard.length === 1 ? ' was' : 's were') + ' hard to read: what was found may be wrong or missing. Check against the page.');
  box.append(head);
  m.hard.forEach(h => { const line = el('div'), where = el('div');
    line.append(el('span', null, (h.name || 'attachment') + (h.kind === 'pdf' || m.scanned ? ', page ' + h.page : '') + ': ' + (h.why || 'hard to read') + '. '),
      el('span', h.vision ? 'ok' : 'dim', h.vision ? 'Read by ' + h.vision + '. ' : h.vision_error ? 'The vision model failed: ' + h.vision_error + '. ' : m.status === 'looking' ? 'Waiting for ' + (vn || 'the vision model') + '. ' : vn ? '' : 'No vision model is chosen (Set up, Reading pictures). '),
      button('Show where', () => showWhere(m, h, where)));
    box.append(line, where); });
  if (m.kept && visionName() && m.status !== 'looking') box.append(button(looked ? 'Read the pictures again' : 'Read the pictures with ' + vn, async () => {
    try { await api('POST', '/v1/inbox/messages/' + m.id + '/look'); msg.textContent = 'Sent to ' + vn + ': a page can take a minute or more.'; load(); } catch (e) { msg.textContent = e.message; } }));
  return box;
}

// what an email (or a scanned document) is, in a line under its subject
function fromLine(m) {
  const by = D.people.find(p => p.id === m.person_id);
  return m.scanned ? 'Scanned at the printer · ' + m.n_parts + ' page' + (m.n_parts === 1 ? '' : 's') + ' · ' + when(m.collected_at)
    : (m.orig_name || m.orig_from || '') + (m.orig_from && m.orig_name ? ' <' + m.orig_from + '>' : '') + (m.pasted ? ' · pasted by ' + (by ? by.name : 'someone') : ' · forwarded by ' + (by ? by.name : m.from_addr)) + ' · ' + when(m.collected_at);
}

// To review: one block for each email, with everything suggested from it. Which are open is remembered while the page is.
const shut = {};
function groupView(m, ps, few) {
  const box = el('details', 'group'), sum = el('summary'), n = ps.length, t = el('div', 'gt');
  box.open = m.id in shut ? !shut[m.id] : few;
  box.ontoggle = () => { shut[m.id] = !box.open; };
  t.append(el('span', 's', m.scanned ? (m.info || 'Scanned document') : m.orig_subject || m.subject || '(no subject)'), ' ', el('span', 'k', n + (n === 1 ? ' suggestion' : ' suggestions')));
  if (m.hard && m.hard.length) t.append(' ', el('span', 'badge', 'hard to read'));
  sum.append(t, el('div', 'dim small', fromLine(m))); box.append(sum);
  if (m.info && !m.scanned) box.append(el('div', 'small', m.info));
  if (m.hard && m.hard.length) box.append(el('div', 'small', 'From pages that were hard to read' + (m.hard.every(h => h.vision) ? ' (read by ' + m.hard[0].vision + ')' : '') + ': check it against the original.'));
  const row = el('div', 'row small'), out = el('span', 'dim');
  row.append(button('Show what was read', () => detail(m.id)));
  const add = ps.filter(p => p.kind !== 'decision').length;
  if (add > 1) row.append(button('Add all ' + add, async () => {
    if (!confirm('Add all ' + add + ' suggestions from this as they are (events are sent as invitations, and anything to file is filed)?')) return;
    try { const r = await api('POST', '/v1/inbox/messages/' + m.id + '/add');
      msg.textContent = 'Added ' + r.added.length + (r.not_added.length ? '; not added: ' + r.not_added.map(x => x.why).join('; ') : '') + '.'; load(); } catch (e) { out.textContent = e.message; } }));
  if (n > 1) row.append(button('Ignore all ' + n, async () => { if (!confirm('Ignore all ' + n + ' suggestions from this?')) return;
    try { await api('POST', '/v1/inbox/messages/' + m.id + '/ignore'); load(); } catch (e) { out.textContent = e.message; } }));
  const more = el('details', 'small'), inner = mailView(m); more.append(el('summary', 'dim', 'More: ' + (m.scanned ? '' : 'kind of sender, ') + 'read it again, remove it'), inner);
  row.append(out); box.append(row, ...ps.map(p => propView(p, m)), more);
  return box;
}

function mailView(m) {
  const box = el('div', 'mail'), s = el('div', 's', m.orig_subject || m.subject || '(no subject)');
  if (m.hard && m.hard.length) s.append(' ', el('span', 'badge', 'hard to read'));
  box.append(s);
  box.append(el('div', 'dim small', fromLine(m)));
  if (m.record) { const r = el('div', 'small'); const st = { queued: 'Filing it…', uploading: 'Filing it…', filed: '✓ Filed in the archive', failed: 'Not filed', destroyed: 'Destroyed' }[m.record.state] || m.record.state;
    r.append(el('span', m.record.state === 'filed' ? 'ok' : '', st)); (m.record.links || []).forEach((u, i) => { const a = el('a', '', i ? ' (' + (i + 1) + ')' : ' (open)'); a.href = u; a.target = '_blank'; a.rel = 'noopener noreferrer'; r.append(a); });
    if (m.record.error) r.append(el('span', 'dim', ' · ' + m.record.error)); box.append(r); }
  if (m.hard && m.hard.length) box.append(hardView(m));
  if (m.note) box.append(el('div', 'small', 'Note: ' + m.note));
  if (m.info) box.append(el('div', 'small', m.info));
  if (m.signed_by && m.signed_by.length) box.append(el('div', 'small', 'Signed by ' + m.signed_by.join(' and ') + '.'));
  if (m.status === 'read' && !m.proposals.length) box.append(el('div', 'small dim', 'Nothing to do in this one.'));
  const st = { queued: 'waiting for the model', reading: 'being read', looking: 'its hard pages are with ' + (visionName() || 'the vision model'), read: 'read' + (m.model ? ' (' + m.model + ')' : '') }[m.status] || m.status;
  box.append(el('div', 'dim small', st + (m.error ? ': ' + m.error : '')));
  const row = el('div', 'row small'), cat = el('select');
  Object.entries(D.categories).filter(([k]) => k !== 'unsorted' || m.category === 'unsorted').forEach(([k, v]) => { const o = el('option', null, v); o.value = k; cat.append(o); });
  cat.value = m.category || 'unsorted';
  cat.onchange = async () => { try { const r = await api('POST', '/v1/inbox/messages/' + m.id + '/label', { category: cat.value, whole_domain: true }); msg.textContent = 'Senders at ' + r.rule + ' are now ' + D.categories[r.category] + '.'; } catch (e) { msg.textContent = e.message; } };
  if (!m.scanned) row.append(el('span', 'dim', 'Kind of sender:'), cat);  // post scanned here has no sender to sort
  row.append(button('Show what was read', () => detail(m.id)));
  if (m.scanned && m.kept) row.append(button('Pages', () => pagesView(m, box)));
  if (D.archive.configured && WA.has('archive') && m.kept && !m.record && !m.proposals.some(p => p.kind === 'file' && p.state === 'proposed'))
    row.append(button('File', async () => { try { await api('POST', '/v1/records/from-message/' + m.id); load(); } catch (e) { msg.textContent = e.message; } }));
  if (RECIPE[m.id]) row.append(Object.assign(el('a', null, 'Recipe: ' + (RECIPE[m.id].title || 'being read')), { href: '/recipes?id=' + RECIPE[m.id].id }));
  else if (m.kept) {  // what is this: post, a recipe or something to archive; changing it reads it again for that
    const what = el('select'); what.setAttribute('aria-label', 'What is this?');
    [['post', 'Post'], ['recipe', 'A recipe'], ['archive', 'To archive']].filter(([k]) => k !== 'recipe' || WA.has('recipes'))
      .forEach(([k, t]) => { const o = el('option', null, t); o.value = k; if ((m.kind || 'post') === k) o.selected = true; what.append(o); });
    what.onchange = async () => { try {
      if (what.value === 'recipe') { const r = await api('POST', '/v1/recipes/from-message/' + m.id, {}); location.href = '/recipes' + (r.id ? '?id=' + r.id : ''); return; }
      await api('POST', '/v1/inbox/messages/' + m.id + '/kind', { kind: what.value });
      msg.textContent = what.value === 'archive' ? 'Reading it again, to file and keep.' : 'Reading it again, as post.'; load();
    } catch (e) { msg.textContent = e.message; } };
    row.append(el('span', 'dim', 'What is this?'), what); }
  if (WA.has('properties') && PROP.all.length) {  // whose post this is: tied by its postcode or meter numbers, or by hand here
    const ps = el('select'); ps.setAttribute('aria-label', 'Property'); ps.append(new Option('no property', ''));
    for (const p of PROP.all) ps.append(new Option(p.name + (p.home ? ' (this house)' : ''), String(p.id)));
    const mine = PROP.of[String(m.id)]; ps.value = mine ? String(mine.id) : '';
    ps.onchange = async () => { try { await api('PUT', '/v1/properties/docs/' + m.id, { property_id: ps.value ? Number(ps.value) : null }); } catch (e) { msg.textContent = e.message; } };
    row.append(el('span', 'dim', 'For:'), ps); }
  if (m.energy_bill && WA.has('properties') && !PROP.of[String(m.id)]) row.append(button('Add a property from this bill', async () => {
    try { const r = await api('POST', '/v1/properties/from-message/' + m.id); location.href = '/properties?id=' + r.id; } catch (e) { msg.textContent = e.message; } }));
  const billOut = el('div', 'small');  // the bill's comparison, under the row (the last one shown again after a reload)
  if (m.energy_bill && WA.has('tariffs')) { row.append(button(BILLS[m.id] ? 'Compare tariffs again' : 'Compare tariffs', () => compareBill(m.id, billOut)));
    if (BILLS[m.id]) paintBill(BILLS[m.id], billOut); }
  if (m.kept) row.append(button('Process',async () => { try { await api('POST', '/v1/inbox/messages/' + m.id + '/process'); load(); } catch (e) { msg.textContent = e.message; } }));
  row.append(button('Remove', async () => {
    const acc = m.proposals.filter(p => p.state === 'accepted').length;
    if (!confirm('Remove this email and its suggestions?' + (acc ? ' The ' + acc + ' thing' + (acc === 1 ? '' : 's') + ' already added from it stay.' : ''))) return;
    try { await api('DELETE', '/v1/inbox/messages/' + m.id); load(); } catch (e) { msg.textContent = e.message; } }));
  box.append(row, billOut);
  const done = m.proposals.filter(p => p.state === 'accepted');
  m.proposals.filter(p => p.kind === 'decision' && p.state !== 'proposed').forEach(p => box.append(el('div', 'small',
    (p.data.decision === 'yes' ? '✓ Taking part' : '✗ Not for us') + ': ' + (p.data.question || '') + (p.data.decision === 'yes' && (p.data.options || []).length ? ' (' + (p.data.chosen || []).map(i => (p.data.options[i] || {}).choice).filter(Boolean).join('; ') + ')' : ''))));
  done.filter(p => p.kind !== 'decision').forEach(p => { const l = el('div', 'small'); l.append(el('span', '', '✓ ' + KIND[p.kind] + ': ' + (p.data.what || 'order') + (p.data.date ? ', ' + day(p.data.date) : p.data.due ? ', by ' + day(p.data.due) : '') + (p.via === 'auto' ? ' (by itself)' : '')));
    if (p.kind !== 'order') l.append(' ', button('Take back', async () => { if (!confirm('Take this back' + (p.kind === 'event' ? ' and cancel the invitation' : '') + '?')) return; try { await api('POST', '/v1/inbox/proposals/' + p.id + '/cancel'); load(); } catch (e) { msg.textContent = e.message; } }));
    box.append(l); });
  return box;
}

function cropView(wrap, url, p, done) {
  // the page as it will be turned, with a box dragged over the part to keep (fractions of the turned page)
  const old = wrap.querySelector('.cropper'); if (old) old.remove();
  const box = el('div', 'cropper'), cv = el('canvas'), out = el('span', 'dim small', 'Drag over the part to keep.');
  cv.style.maxWidth = '100%'; cv.style.cursor = 'crosshair'; cv.style.touchAction = 'none';
  const img = new Image(); let sel = p.crop ? [...p.crop] : null, from = null;
  const css = getComputedStyle(document.body), accent = css.getPropertyValue('--accent') || 'currentColor', shade = css.getPropertyValue('--bg') || 'gray';
  const draw = () => { const g = cv.getContext('2d'), q = p.turn % 180 !== 0, w = cv.width, h = cv.height;
    g.save(); g.clearRect(0, 0, w, h); g.translate(w / 2, h / 2); g.rotate(p.turn * Math.PI / 180);
    g.drawImage(img, -(q ? h : w) / 2, -(q ? w : h) / 2, q ? h : w, q ? w : h); g.restore();
    if (sel) { const [x0, y0, x1, y1] = sel; g.fillStyle = shade; g.globalAlpha = 0.6;
      g.fillRect(0, 0, w, y0 * h); g.fillRect(0, y1 * h, w, h - y1 * h); g.fillRect(0, y0 * h, x0 * w, (y1 - y0) * h); g.fillRect(x1 * w, y0 * h, w - x1 * w, (y1 - y0) * h);
      g.globalAlpha = 1; g.strokeStyle = accent; g.lineWidth = 2; g.strokeRect(x0 * w, y0 * h, (x1 - x0) * w, (y1 - y0) * h); } };
  img.onload = () => { const q = p.turn % 180 !== 0, iw = q ? img.naturalHeight : img.naturalWidth, ih = q ? img.naturalWidth : img.naturalHeight,
    k = Math.min(1, 900 / iw, 900 / ih); cv.width = Math.round(iw * k); cv.height = Math.round(ih * k); draw(); };
  img.src = url;
  const at = e => { const r = cv.getBoundingClientRect(); return [Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), Math.min(1, Math.max(0, (e.clientY - r.top) / r.height))]; };
  cv.onpointerdown = e => { from = at(e); cv.setPointerCapture(e.pointerId); };
  cv.onpointermove = e => { if (!from) return; const [x, y] = at(e); sel = [Math.min(from[0], x), Math.min(from[1], y), Math.max(from[0], x), Math.max(from[1], y)]; draw(); };
  cv.onpointerup = () => { from = null; if (sel && (sel[2] - sel[0] < 0.05 || sel[3] - sel[1] < 0.05)) { sel = null; draw(); } };
  const r = el('div', 'row');
  r.append(button('Use this crop', () => { if (!sel) { out.textContent = 'Drag over the part to keep first.'; return; } p.crop = sel.map(v => Math.round(v * 10000) / 10000); box.remove(); done(); }, 'primary'),
    button('No crop', () => { p.crop = null; box.remove(); done(); }), button('Cancel', () => box.remove()), out);
  box.append(cv, r); wrap.prepend(box);
}

async function pagesView(m, box) {
  const old = box.querySelector('.pages'); if (old) { old.remove(); return; }
  const wrap = el('div', 'pages'), strip = el('div', 'thumbs'), out = el('span', 'dim small');
  const pages = []; for (let i = 0; i < m.n_parts; i++) pages.push({ n: i, turn: 0, gone: false, crop: null });
  const urls = await Promise.all(pages.map(async p => { const r = await fetch('/v1/inbox/messages/' + m.id + '/attachments/' + p.n, { headers: { Authorization: 'Bearer ' + tok.value } }); return r.ok ? URL.createObjectURL(await r.blob()) : ''; }));
  const paint = () => { strip.replaceChildren(...pages.map((p, i) => { const f = el('figure', p.gone ? 'gone' : null), img = el('img'); img.src = urls[p.n]; img.alt = 'page ' + (p.n + 1); img.style.transform = 'rotate(' + p.turn + 'deg)';
    const b = el('div', 'row'); b.append(button('↻', () => { p.turn = (p.turn + 90) % 360; p.crop = null; paint(); }),
      button(p.crop ? 'Cropped' : 'Crop', () => cropView(wrap, urls[p.n], p, paint)), button('←', () => { if (i) { [pages[i - 1], pages[i]] = [pages[i], pages[i - 1]]; paint(); } }),
      button(p.gone ? 'Keep' : '✕', () => { p.gone = !p.gone; paint(); }));
    f.append(img, el('span', null, 'Page ' + (p.n + 1)), b);
    if (i) f.append(button('Split here', async () => { if (!confirm('Make two documents: pages before this one, and this one on?')) return; try { await api('POST', '/v1/scans/' + m.id + '/split', { at: i }); load(); } catch (e) { out.textContent = e.message; } }));
    return f; })); };
  paint();
  const acts = el('div', 'row');
  acts.append(button('Save the pages', async () => { const keep = pages.filter(p => !p.gone); if (!keep.length) { out.textContent = 'Keep at least one page (or Remove the document).'; return; }
    try { await api('POST', '/v1/scans/' + m.id + '/pages', { order: keep.map(p => p.n), turn: Object.fromEntries(keep.filter(p => p.turn).map(p => [p.n, p.turn])),
      crop: Object.fromEntries(keep.filter(p => p.crop).map(p => [p.n, p.crop])) }); out.textContent = 'Saved: reading it again.'; setTimeout(load, 1200); } catch (e) { out.textContent = e.message; } }, 'primary'));
  const others = D.messages.filter(x => x.scanned && x.kept && x.id !== m.id);
  if (others.length) { const sel = el('select'); others.forEach(x => sel.append(Object.assign(el('option', null, 'Post scanned ' + when(x.collected_at) + ' (' + x.n_parts + ' page' + (x.n_parts === 1 ? '' : 's') + ')'), { value: x.id })));
    acts.append(el('span', 'dim small', 'Add the pages of'), sel, button('Join', async () => { try { await api('POST', '/v1/scans/' + m.id + '/join', { other: Number(sel.value) }); load(); } catch (e) { out.textContent = e.message; } })); }
  acts.append(out); wrap.append(strip, acts); box.append(wrap);
}

function paintScanner(s) {
  const b = $('scan'), set = $('scanset'); b.replaceChildren(); set.replaceChildren();
  if (!s.installed) { b.append(el('div', 'dim', 'The scanner is not set up: run scripts/setup.sh on the server and answer yes to "The scanner" (docs/records.md).')); set.append(b.firstChild.cloneNode(true)); return; }
  b.append(el('div', s.subscribed ? 'ok' : 'err', s.subscribed ? '✓ On the printer\'s panel as "' + (s.name || 'World Assistant') + '": Scan, then Computer (WSD).' : 'Not on the printer\'s panel yet' + (s.error ? ': ' + s.error : '') + '. Is the printer on, and at ' + (s.printer || 'the address in its settings') + '?'));
  // the printer's address: changing it moves the listener to the new printer within seconds
  const pr = el('div', 'row'), addr = el('input'), said = el('span', 'dim small');
  addr.value = s.chosen || s.printer || ''; addr.placeholder = 'e.g. 192.168.1.40'; addr.size = 18; addr.setAttribute('aria-label', 'The printer\'s address');
  pr.append(el('span', null, 'Printer address'), addr, button('Save', async () => { try {
      const r = await api('PUT', '/v1/scans/printer', { address: addr.value }); said.textContent = 'Saved: World Assistant moves to ' + ((r.scanner && r.scanner.chosen) || addr.value.trim()) + ' within a few seconds.'; setTimeout(load, 8000);
    } catch (e) { said.textContent = e.message; } }), said);
  set.append(pr, el('div', 'dim small', 'Give the printer a fixed address on your router, and switch on WSD in its Web Config.'));
  // the ways to scan: each is a name on the printer's panel, chosen here
  const name = s.name || 'World Assistant', ways = el('div', 'ways'), can = WA.admin !== false, said2 = el('div', 'dim small');
  const way = (box, title, what) => { const r = el('div', 'way'), t = el('div'); t.append(el('b', null, title), el('div', 'dim small', what)); r.append(box, t); ways.append(r); return t; };
  const tick = (on, label, fn) => { const c = el('input'); c.type = 'checkbox'; c.checked = on; c.disabled = !fn || !can; c.setAttribute('aria-label', label); if (fn) c.onchange = () => fn(c); return c; };
  const save = async (body, words) => { try { await api('PUT', '/v1/scans/settings', body); said2.textContent = words; setTimeout(load, 8000); } catch (e) { said2.textContent = e.message; load(); } };
  way(tick(true, 'Standard', null), 'Standard: ' + name, (s.dpi || 300) + ' dpi. For letters and everyday post: read, with events and things to do suggested.');
  if (WA.has('recipes')) way(tick(!!s.recipe, 'Recipe', c => save({ recipe: c.checked }, c.checked ? 'Saved: on the printer\u2019s panel within a few seconds.' : 'Saved: off the printer\u2019s panel.')),
    'Recipe: ' + name + ' (recipe)', 'Goes straight to the Recipes page, not read as post.');
  const offered = [...new Set(Object.values(s.resolutions || {}).flat())].filter(d => d >= 300 && d <= 1200).sort((x, y) => x - y), best = offered.includes(600) ? 600 : offered[offered.length - 1] || 300;
  const at = way(tick(!!s.high_dpi, 'Archive', c => save({ high_dpi: c.checked ? best : 0 }, c.checked ? 'Saved: on the printer\u2019s panel within a few seconds, at ' + best + ' dpi.' : 'Saved: off the printer\u2019s panel.')),
    'Archive: ' + name + ' (archive)', 'For certificates, deeds and keepsakes: filed at the higher resolution and kept for good, and read from a 300 dpi copy.');
  const ar = el('div', 'row');
  if (s.high_dpi) { const sel = el('select'); sel.disabled = !can; sel.setAttribute('aria-label', 'Archive resolution');
    [...new Set([...(offered.length ? offered : [300]), s.high_dpi])].sort((x, y) => x - y).forEach(d => { const o = el('option', null, d + ' dpi'); o.value = d; o.selected = d === s.high_dpi; sel.append(o); });
    sel.onchange = () => save({ high_dpi: Number(sel.value) }, 'Saved: the next archive scan is at ' + sel.value + ' dpi.'); ar.append(sel); }
  if (can) ar.append(button('Check the printer\u2019s resolutions', async () => { try { await api('POST', '/v1/scans/look'); said2.textContent = 'Asking the printer\u2026'; setTimeout(load, 8000); } catch (e) { said2.textContent = e.message; } }));
  at.append(ar, el('div', 'dim small', offered.length ? 'Your printer offers ' + offered.join(', ') + ' dpi' + (s.looked ? ' (checked ' + when(s.looked) + ')' : '') + '.' : 'The printer has not said which resolutions it offers.'));
  b.append(ways, said2);
  b.append(el('div', 'dim', 'Put one page on the glass at a time; pages scanned within three minutes of each other are one document.' + (s.last_scan ? ' Last scan ' + when(s.last_scan) + '.' : '')));
  if (s.waiting_pages) { const r = el('div', 'row'); r.append(el('span', '', s.waiting_pages + ' page' + (s.waiting_pages === 1 ? '' : 's') + ' waiting' + (s.closes_in_s ? ' (put together in ' + Math.ceil(s.closes_in_s / 60) + ' min)' : '') + '. '),
    button('Finish now', async () => { try { await api('POST', '/v1/scans/finish'); load(); } catch (e) { msg.textContent = e.message; } })); b.append(r); }
}

async function paintRecords() {
  if (!WA.has('archive')) { $('recs').replaceChildren(el('p', 'dim', 'The Archive module is off: turn it on under Modules.')); return; }
  let R; try { R = await api('GET', '/v1/records?limit=40'); msg.textContent = ''; } catch (e) { msg.textContent = e.message; return; }
  D = { ...(D || {}), archive: R.archive }; $('selfemp').checked = !!R.self_employed;
  if (!R.archive.configured) { $('recs').replaceChildren(el('p', 'dim', 'The archive is not set up: run scripts/setup.sh on the server and answer yes to "Add the archive" (docs/records.md).')); return; }
  $('ndue').textContent = R.due.length ? '(' + R.due.length + ' due for review)' : '';
  const box = $('recs'); box.replaceChildren();
  if (D.archive.url) { const a = el('a', '', 'Open the archive'); a.href = D.archive.url; a.target = '_blank'; a.rel = 'noopener noreferrer'; box.append(a); }
  const line = (r, due) => { const d = el('div', 'prop'), h = el('div', 'h');
    h.append(el('span', 'k', r.type_label), el('span', 's', r.title), el('span', 'dim small', (r.correspondent ? r.correspondent + ' · ' : '') + (r.doc_date ? day(r.doc_date) : '') + (r.review_on ? ' · review ' + day(r.review_on) : r.state === 'filed' ? ' · kept for good' : '') + (r.hold ? ' · on hold' : '')));
    (r.links || []).forEach((u, i) => { const a = el('a', 'small', i ? '(' + (i + 1) + ')' : 'open'); a.href = u; a.target = '_blank'; a.rel = 'noopener noreferrer'; h.append(a); });
    d.append(h); if (r.state !== 'filed') d.append(el('div', 'dim small', ({ queued: 'Waiting to be filed', uploading: 'Being filed', failed: 'Not filed' }[r.state] || r.state) + (r.error ? ': ' + r.error : '')));
    if (r.state === 'filed') { const acts = el('div', 'row small'), out = el('span', 'dim');
      const go = (action, extra) => async () => { if (action === 'destroy' && !confirm('Destroy "' + r.title + '"? It is deleted from the archive for good.')) return;
        try { await api('POST', '/v1/records/' + r.id + '/review', { action, ...(extra || {}) }); paintRecords(); } catch (e) { out.textContent = e.message; } };
      if (due) acts.append(button('Keep another year', go('extend')), button('Keep for good', go('keep')));
      acts.append(button(r.hold ? 'Release hold' : 'Hold', go(r.hold ? 'release' : 'hold')));
      if (!r.hold) acts.append(button('Destroy', go('destroy')));
      acts.append(out); d.append(acts); }
    return d; };
  if (R.due.length) { box.append(el('h3', null, 'Due for review')); R.due.forEach(r => box.append(line(r, true))); }
  box.append(el('h3', null, 'Latest')); if (!R.recent.length) box.append(el('p', 'dim', 'Nothing filed yet.')); R.recent.forEach(r => box.append(line(r, false)));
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
  c.append(el('h4', null, d.scanned ? 'Scanner note' : 'The email'), el('pre', 'doc', d.body_text || '(no longer kept)'));
  c.append(howView(d));
  box.append(c); box.scrollIntoView({ behavior: 'smooth' });
}

// How it was read: each step, what did it, and a thumbs up or down so methods and models can be compared
const STAGE = { text: 'Getting the text', vision: 'Reading pictures', reading: 'Reading it' };
function howView(d) {
  const box = el('div', 'how');
  box.append(el('h4', null, 'How it was read'));
  if (!(d.how || []).length) { box.append(el('p', 'dim small', 'Not read yet.')); return box; }
  d.how.forEach(s => {
    const line = el('div', 'small row'), r = (d.ratings || {})[s.step + '|' + s.method] || {}, note = el('input');
    note.placeholder = 'what was wrong or right (optional)'; note.value = r.note || ''; note.maxLength = 500;
    const send = async score => { try { const got = await api('POST', '/v1/inbox/messages/' + d.id + '/rate', { step: s.step, score, note: note.value });
      d.ratings = got.ratings; box.replaceWith(howView(d)); } catch (e) { msg.textContent = e.message; } };
    const up = button('👍', () => send(r.score === 1 ? 0 : 1)), down = button('👎', () => send(r.score === -1 ? 0 : -1));
    up.title = 'Read well'; down.title = 'Read badly'; if (r.score === 1) up.classList.add('on'); if (r.score === -1) down.classList.add('on');
    line.append(el('span', 'k', STAGE[s.stage] || s.stage), el('span', null, s.label + ': ' + s.detail + (s.seconds != null ? ' (' + s.seconds + ' s)' : '') + ' '), up, down, note);
    note.onchange = () => { if (r.score) send(r.score); };
    box.append(line); });
  box.append(retryView(d), earlierView(d));
  const all = el('div', 'small');
  all.append(button('How each method has been rated', async () => { try { const R = await api('GET', '/v1/inbox/ratings');
    all.replaceChildren(); if (!R.methods.length) { all.append(el('p', 'dim', 'Nothing rated yet.')); return; }
    const t = el('table', 'small'); const hr = el('tr'); ['Step', 'Done by', '👍', '👎', 'Latest notes'].forEach(h => hr.append(el('th', null, h))); t.append(hr);
    R.methods.forEach(x => { const tr = el('tr'); [x.stage_label, x.method, String(x.up), String(x.down), (x.notes || []).join(' · ')].forEach(v => tr.append(el('td', null, v))); t.append(tr); });
    all.append(t); } catch (e) { all.append(el('span', 'err', e.message)); } }));
  box.append(all);
  return box;
}

// Read it again with other models of the Ollama in use (it waits its turn: a page can take minutes on a CPU)
function retryView(d) {
  const box = el('div', 'small row');
  box.append(button('Read it again with another model…', async () => {
    box.replaceChildren(el('span', 'dim', 'Asking Ollama which models it has…'));
    let R; try { R = await api('GET', '/v1/inbox/installed'); } catch (e) { box.replaceChildren(el('span', 'err', e.message)); return; }
    if (!R.models.length) { box.replaceChildren(el('span', 'dim', R.error || 'Ollama has no models (choose one in the Inbox\'s settings).')); return; }
    const gb = n => n ? ' (' + (n / 1e9).toFixed(1) + ' GB)' : '';
    const t = el('select'), v = el('select'), all = el('input'), lab = el('label');
    [['', 'the one chosen in the settings']].concat(R.models.filter(m => m.text).map(m => [m.name, m.name + gb(m.size)])).forEach(([k, n]) => { const o = el('option', null, n); o.value = k; t.append(o); });
    [['', 'none: keep the text as read']].concat(R.models.filter(m => m.vision).map(m => [m.name, m.name + gb(m.size)])).forEach(([k, n]) => { const o = el('option', null, n); o.value = k; v.append(o); });
    all.type = 'checkbox'; lab.append(all, ' every page, not only the hard ones');
    const out = el('span', 'dim');
    box.replaceChildren(el('span', null, 'Read with'), t, el('span', null, 'pictures first with'), v, lab,
      button('Read it again', async () => { try { await api('POST', '/v1/inbox/messages/' + d.id + '/retry', { text: t.value, vision: v.value, all_pages: all.checked });
        out.textContent = 'Queued: it is read when its turn comes (a page can take minutes). What it found before is kept below to compare.'; load(); }
        catch (e) { out.textContent = e.message; } }), out);
  }));
  return box;
}

// What earlier readings found, newest first, to compare with the current one
function earlierView(d) {
  const box = el('div', 'small'), list = ((d.extracted || {}).attempts || []).slice().reverse();
  if (!list.length) return box;
  box.append(el('h4', null, 'Earlier readings'));
  const t = el('table', 'small'), hr = el('tr');
  ['Read by', 'Pictures by', 'Took', 'What it said', 'Filing', 'Found'].forEach(h => hr.append(el('th', null, h))); t.append(hr);
  list.forEach(a => { const tr = el('tr'), doc = a.document || {}, c = a.counts || {};
    const filing = [doc.kind, doc.sender, doc.title, (doc.signed_by || []).length ? 'signed by ' + doc.signed_by.join(', ') : ''].filter(Boolean).join(' · ');
    const found = Object.entries(c).filter(([, n]) => n).map(([k, n]) => n + ' ' + k + (n === 1 ? '' : 's')).join(', ') || 'nothing';
    [a.by || '', a.vision || '', a.seconds != null ? a.seconds + ' s' : '', a.info || (a.error ? 'failed: ' + a.error : ''), filing, found].forEach(x => tr.append(el('td', null, String(x))));
    t.append(tr); });
  box.append(t);
  return box;
}
async function openAtt(id, n, name) {
  const r = await fetch('/v1/inbox/messages/' + id + '/attachments/' + n, { headers: { Authorization: 'Bearer ' + tok.value } });
  if (!r.ok) { msg.textContent = 'Not kept any more.'; return; }
  const url = URL.createObjectURL(await r.blob()); const a = el('a'); a.href = url; a.target = '_blank'; a.rel = 'noopener'; if (!/\.(pdf|png|jpe?g|txt)$/i.test(name)) a.download = name; a.click(); setTimeout(() => URL.revokeObjectURL(url), 60000);
}

const VKINDS = { none: 'The bundled one (if setup added it)', off: 'Off: mark hard pages only', ollama: 'Ollama (yours, or the bundled one)',
  openai: 'An OpenAI-compatible server', anthropic: 'Claude (Anthropic API)' };
function shownVision() { const k = $('vkind').value, v = D ? D.vision : {};
  $('lvurl').hidden = !(k === 'ollama' || k === 'openai'); $('lvmodel').hidden = !(k === 'ollama' || k === 'openai' || k === 'anthropic');
  $('lvhosted').hidden = k !== 'openai'; $('lvok').hidden = !(k === 'anthropic' || (k === 'openai' && $('vhosted').checked));
  $('vmodel').placeholder = (v && v.defaults && v.defaults[k]) || '';
  $('vbund').textContent = k === 'none' ? (v && v.bundled_model ? 'The bundled Ollama has ' + v.bundled_model + ': hard pages go to it.' : 'The bundled Ollama has no vision model yet: choose one under "The bundled Ollama\'s models" above. Until then hard pages are only marked.')
    : k === 'ollama' ? 'Leave the address blank for the bundled Ollama. granite3.2-vision:2b (2.4 GB) is made for documents; qwen2.5vl:7b (6 GB) reads more, more slowly.'
    : k === 'anthropic' || k === 'openai' ? 'Uses the key under Reading the text.' : ''; }
async function paintModels() {
  if (!D.bundled_ollama) { $('bmodels').hidden = true; return; }
  let M; try { M = await api('GET', '/v1/inbox/models'); } catch (e) { return; }
  $('bmodels').hidden = false;
  if (document.activeElement !== $('btext')) $('btext').value = M.text || ''; if (document.activeElement !== $('bvision')) $('bvision').value = M.vision || '';
  $('btexts').replaceChildren(...M.suggested.text.map(n => Object.assign(el('option'), { value: n })));
  $('bvisions').replaceChildren(...M.suggested.vision.map(n => Object.assign(el('option'), { value: n })));
  const j = M.job; $('blog').hidden = !(j && j.log);
  if (j) { $('blog').textContent = j.log || '';
    $('bmsg').textContent = { waiting: 'Waiting for the updater (within a minute)…', running: 'Downloading and checking ' + j.text + (j.vision ? ' and ' + j.vision : '') + '…', done: '✓ ' + j.text + (j.vision ? ' and ' + j.vision : '') + ' are in use.', failed: '✗ Not changed: see below.' }[j.state] || j.state;
    if (j.state === 'waiting' || j.state === 'running') setTimeout(paintModels, 15000); }
}
$('bgo').onclick = async () => { try { await api('POST', '/v1/inbox/models', { text: $('btext').value.trim(), vision: $('bvision').value.trim() }); paintModels(); } catch (e) { $('bmsg').textContent = e.message; } };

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
  $('on').checked = st.enabled; $('self').checked = st.invite_self; $('asst').checked = st.assistant; $('dig').checked = st.digest; $('appinv').checked = st.apple_invites === 'offer';
  $('pw').placeholder = D.keys.app_password ? '(saved: leave blank to keep)' : 'not set'; $('feed').placeholder = D.keys.calendar_feed ? '(saved: leave blank to keep)' : 'not set';
  $('key').placeholder = D.keys.model_key ? '(saved: leave blank to keep)' : 'not set';
  $('kind').replaceChildren(...Object.entries(D.models).map(([k, v]) => Object.assign(el('option', null, v), { value: k })));
  const vi = st.ai.vision || {}; $('vkind').replaceChildren(...Object.entries(VKINDS).map(([k, v]) => Object.assign(el('option', null, v), { value: k })));
  $('vkind').value = vi.kind || 'none'; $('vurl').value = vi.url || ''; $('vmodel').value = vi.model || ''; $('vpages').value = vi.pages || 4; $('vhosted').checked = !!vi.hosted; $('vhostedok').checked = !!vi.hosted_ok; shownVision();
  $('kind').value = st.ai.kind; $('url').value = st.ai.url; $('model').value = st.ai.model; $('threads').value = st.ai.threads; $('hosted').checked = st.ai.hosted; $('hostedok').checked = st.ai.hosted_ok;
  $('dinv').replaceChildren(peopleBoxes(st.default_invitees));
  $('aperson').replaceChildren(...D.people.map(p => Object.assign(el('option', null, p.name), { value: p.id })));
  aliases = { ...st.aliases }; paintAliases();
  $('sites').value = st.link_sites.join(', ');
  $('auto').replaceChildren(...Object.entries(D.categories).filter(([k]) => k !== 'shopping').map(([k, v]) => { const l = el('label'), c = el('input'); c.type = 'checkbox'; c.value = k; c.checked = !!st.auto[k]; l.append(c, v); return l; }));
  $('who').textContent = D.senders.length ? 'May email Home and life: ' + D.senders.join(', ') + '. Change this on the People page.' : 'Nobody may email Home and life yet: on the People page, add each person\'s address and tick "May email Home and life".';
  if ((!st.enabled || !D.keys.app_password) && !D.messages.length && window.waSetup) waSetup(true);
  shownKind();
}
function paintAliases() { $('aliases').replaceChildren(...Object.entries(aliases).map(([a, pid]) => { const p = D.people.find(x => x.id === pid), r = el('div', 'small');
  r.append(el('span', '', a + ' → ' + (p ? p.name : '?') + ' '), button('Remove', () => { delete aliases[a]; paintAliases(); })); return r; })); }

async function save() {
  const st0 = D.settings || {};
  const body = { enabled: $('on').checked, address: $('addr').value.trim(), imap_host: $('imap').value.trim(), smtp_host: $('smtp').value.trim(), folder: $('folder').value.trim() || 'INBOX',
    retention_days: Number($('keep').value) || 30, link_sites: $('sites').value.split(',').map(s => s.trim()).filter(Boolean), aliases, invite_self: $('self').checked,
    default_invitees: [...$('dinv').querySelectorAll('input:checked')].map(c => c.value), auto: Object.fromEntries([...$('auto').querySelectorAll('input')].map(c => [c.value, c.checked])),
    assistant: $('asst').checked, digest: $('dig').checked, self_employed: !!st0.self_employed, apple_invites: $('appinv').checked ? 'offer' : 'note',
    ai: { kind: $('kind').value, url: $('url').value.trim(), model: $('model').value.trim(), threads: Number($('threads').value) || 6, hosted: $('hosted').checked, hosted_ok: $('hostedok').checked,
      vision: { kind: $('vkind').value, url: $('vurl').value.trim(), model: $('vmodel').value.trim(), pages: Number($('vpages').value) || 4, hosted: $('vhosted').checked, hosted_ok: $('vhostedok').checked } } };
  try {
    for (const [id, name] of [['pw', 'inbox_app_password'], ['feed', 'inbox_ical_url'], ['key', 'inbox_llm_api_key']]) {
      const v = $(id).value.replace(/\s+/g, id === 'pw' ? '' : ' ').trim(); if (v) { await api('PUT', '/v1/settings/keys/' + name, { value: v }); $(id).value = ''; } }
    await api('PUT', '/v1/inbox/settings', body); $('smsg').textContent = 'Saved.'; await load();
  } catch (e) { $('smsg').textContent = e.message; }
}

let RECIPE = {}, PROP = { of: {}, all: [] }, BILLS = {};
async function compareBill(mid, out) {  // the bill's own house compared in Tariff Compare: its use, its tariffs and region
  out.replaceChildren(el('span', 'dim', 'Comparing in Tariff Compare...'));
  try { const r = await api('POST', '/v1/tariffs/bill/' + mid);
    BILLS[mid] = r; paintBill(r, out);
  } catch (e) { out.replaceChildren(el('span', 'err', e.message)); } }
function paintBill(r, out) {
  const gbp = n => '£' + Math.round(n).toLocaleString('en-GB');
  out.replaceChildren(el('div', null, (r.supplier || 'This bill') + (r.region ? ', region ' + r.region : '') + (r.now_pounds != null ? ': about ' + gbp(r.now_pounds) + ' a year now.' : '.')
    + (r.at ? ' Compared ' + when(r.at) + '.' : '')));
  if (!(r.best || []).length) out.append(el('div', 'dim', 'No tariffs to compare it with were found.'));
  const ul = el('ul'); for (const b of r.best || []) ul.append(el('li', null, [b.electricity, b.gas].filter(Boolean).join(' with ') + ': ' + gbp(b.pounds)
    + (b.saving != null ? (b.saving > 0 ? ', saves ' + gbp(b.saving) : b.saving < 0 ? ', ' + gbp(-b.saving) + ' more' : '') : '')));
  out.append(ul); for (const w of (r.warnings || []).concat(r.assumptions || [])) out.append(el('div', 'dim', w)); }
async function load() {
  if (MODE === 'archive') return paintRecords();
  if (MODE === 'scans' && !WA.has('scans')) { msg.textContent = 'The Scanned post module is off: turn it on under Modules.'; return; }
  try { D = await api('GET', MODE === 'scans' ? '/v1/scans' : '/v1/inbox'); msg.textContent = ''; } catch (e) { msg.textContent = e.message; return; }
  BILLS = {}; if (WA.has('tariffs') && D.messages.some(x => x.energy_bill)) try {
    for (const b of (await api('GET', '/v1/tariffs/bills')).bills || []) if (!(b.message_id in BILLS)) BILLS[b.message_id] = b; } catch (e) {}
  PROP = { of: {}, all: [] }; if (WA.has('properties') && D.messages.length) try {
    PROP.of = (await api('GET', '/v1/properties/of?ids=' + D.messages.map(x => x.id).join(','))).of; PROP.all = (await api('GET', '/v1/properties')).properties; } catch (e) {}
  RECIPE = {}; if (MODE === 'scans' && WA.has('recipes')) try { for (const d of (await api('GET', '/v1/recipes')).drafts) if (d.message_id && d.state !== 'failed' && !RECIPE[d.message_id]) RECIPE[d.message_id] = d; } catch (e) {}
  const groups = D.messages.map(m => [m, m.proposals.filter(p => p.state === 'proposed')]).filter(([, ps]) => ps.length), n = groups.reduce((t, [, ps]) => t + ps.length, 0);
  const what = MODE === 'scans' ? ' document' : ' email';
  $('nwait').textContent = n ? '(' + n + ' from ' + groups.length + what + (groups.length === 1 ? '' : 's') + ')' : '';
  $('props').replaceChildren(...(n ? groups.map(([m, ps], i) => groupView(m, ps, groups.length <= 3 || i === 0))
    : [el('p', 'dim', D.queued ? D.queued + what + (D.queued === 1 ? ' is' : 's are') + ' waiting to be read.' : 'Nothing to review.')]));
  // what still has something to review is above, with the same buttons under More
  const rest = D.messages.filter(m => !m.proposals.some(p => p.state === 'proposed')), busy = rest.filter(m => ['queued', 'reading', 'looking'].includes(m.status)).length, bad = rest.filter(m => m.error).length;
  $('nmail').textContent = [String(rest.length), busy ? busy + ' being read' : '', bad ? bad + ' could not be read' : ''].filter(Boolean).join(' · ');
  $('mails').replaceChildren(...(rest.length ? rest.map(mailView) : [el('p', 'dim', D.messages.length ? 'All of them are under To review.' : MODE === 'scans' ? 'Nothing scanned yet.' : 'None yet.')]));
  if (MODE === 'scans') { paintScanner(D.scanner || {}); return; }
  $('qcard').hidden = !D.quarantined.length && !$('quarmsg').textContent;
  $('quar').replaceChildren(...D.quarantined.map(q => { const said = el('span', 'dim small');
    // the row goes as soon as the server has done it, not when the rest of the page has been fetched again
    const done = (b, words) => { b.closest('#quar > div').remove(); D.quarantined = D.quarantined.filter(x => x.id !== q.id); $('quarmsg').textContent = words; load(); }; const d = el('div', null, when(q.collected_at) + ' · ' + (q.from_addr || '?') + ' · ' + (q.subject || '') + ' · ' + q.why + ' ');
    d.append(button('Read it', async () => { if (!confirm('Read this email? You vouch for it, as if you had pasted it.')) return; d.querySelectorAll('button').forEach(x => x.disabled = true); said.textContent = ' Reading…';
      try { await api('POST', '/v1/inbox/messages/' + q.id + '/approve'); done(said, 'Taken in: "' + (q.subject || 'no subject') + '". What it suggests appears under To review within a few minutes; the email is under Processed emails.'); } catch (e) { said.textContent = ' ' + e.message; d.querySelectorAll('button').forEach(x => x.disabled = false); } }), ' ');
    d.append(button('Remove', async () => { d.querySelectorAll('button').forEach(x => x.disabled = true);
      try { await api('DELETE', '/v1/inbox/messages/' + q.id); done(said, 'Removed: "' + (q.subject || 'no subject') + '".'); } catch (e) { said.textContent = ' ' + e.message; d.querySelectorAll('button').forEach(x => x.disabled = false); } }), said); return d; }));
  paintSettings(D.settings); paintModel(D.model); paintModels();
  try { const c = await api('GET', '/v1/inbox/calendar?days=30'); const box = $('cal'); box.replaceChildren();
    if (!c.added.length && !c.shared.length) box.append(el('p', 'dim', 'Nothing in the next 30 days.'));
    c.added.forEach(i => box.append(el('div', null, day(i.when) + (i.time ? ' ' + i.time : '') + ' · ' + i.what + (i.kind === 'action' ? ' (to do)' : '') + (i.where ? ' · ' + i.where : ''))));
    if (c.shared.length) { box.append(el('h4', null, 'The shared calendar')); c.shared.forEach(i => box.append(el('div', 'dim', (i.all_day ? day(i.when) : when(i.when)) + ' · ' + i.what + (i.repeats ? ' (repeats)' : '')))); }
    if (c.shared_note) box.append(el('p', 'err', c.shared_note)); } catch (e) {}
  try { const r = await api('GET', '/v1/inbox/rules'); $('rules').replaceChildren(...(r.rules.length ? r.rules.map(x => { const d = el('div'); d.append(x.match + ' → ' + D.categories[x.category] + ' ', button('Remove', async () => { await api('DELETE', '/v1/inbox/rules/' + x.id); load(); })); return d; }) : [el('p', 'dim', 'Emails are sorted by who sent them. ' + r.known + ' school, club and shop services (ParentPay, for one) are recognised already; set Kind of sender on an email from anyone else and it is remembered here.')])); } catch (e) {}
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
if (!WA.has('recipes')) $('pkind').querySelector('[value=recipe]').remove();
$('peml').onchange = () => { addFiles($('peml').files); $('peml').value = ''; };
$('pgo').onclick = async () => {
  const t = $('paste').value, emails = dropped.filter(isEmail), others = dropped.filter(f => !isEmail(f));
  if (!t.trim() && !dropped.length) { $('pmsg').textContent = 'Paste an email first, or drop emails or files here.'; return; }
  if (others.reduce((n, f) => n + f.size, 0) > 30e6 || emails.some(f => f.size > 5e6)) { $('pmsg').textContent = 'Too large: 30 MB of files, and 5 MB an email, at most.'; return; }
  $('pmsg').textContent = 'Reading…';
  let read = 0, queued = 0; const errs = [];
  const one = async body => { try { const r = await api('POST', '/v1/inbox/paste', body); r.status === 'queued' ? queued++ : read++; } catch (e) { errs.push(e.message); } };
  const kind = $('pkind').value || null;
  for (const f of emails) await one({ text: '', eml: await b64(f), kind });
  if (others.length || t.trim()) await one({ kind, text: t, files: await Promise.all(others.map(async f => ({ name: f.name, type: f.type || 'application/octet-stream', data: await b64(f) }))) });
  if (!errs.length) { $('paste').value = ''; dropped = []; showFiles(); }
  $('pmsg').textContent = (read ? read + ' read: see what it suggests below. ' : '') + (queued ? queued + ' waiting for the model. ' : '') + (errs.length ? 'Not taken: ' + errs.join('; ') : '');
  load();
};
$('vkind').onchange = shownVision; $('vhosted').onchange = shownVision;
$('kind').onchange = shownKind; $('hosted').onchange = shownKind;
$('aadd').onclick = () => { const a = $('aname').value.trim(); if (!a) return; aliases[a] = $('aperson').value; $('aname').value = ''; paintAliases(); };
$('save').onclick = save;
$('rsave').onclick = async () => { try { await api('PUT', '/v1/records/settings', { self_employed: $('selfemp').checked }); $('rmsg').textContent = 'Saved: new filing suggestions use it.'; } catch (e) { $('rmsg').textContent = e.message; } };
$('mhead').textContent = MODE === 'scans' ? 'Processed documents' : 'Processed emails';
$('test').onclick = async () => { $('tmsg').textContent = 'Signing in…'; try { const r = await api('POST', '/v1/inbox/test'); $('tmsg').textContent = Object.values(r).map(x => (x.ok ? '✓ ' : '✗ ') + x.detail).join(' · '); } catch (e) { $('tmsg').textContent = e.message; } };
$('now').onclick = async () => { $('tmsg').textContent = 'Collecting…'; try { const r = await api('POST', '/v1/inbox/collect'); $('tmsg').textContent = r.skipped || ((r.admitted || 0) + ' taken in, ' + (r.quarantined || 0) + ' set aside.'); load(); } catch (e) { $('tmsg').textContent = e.message; } };
$('mtest').onclick = async () => { $('mmsg').textContent = 'Asking the model (a local one can take a minute or two)…'; try { const r = await api('POST', '/v1/inbox/model/test');
  $('mmsg').textContent = r.ok ? '✓ It found: ' + [...r.answer.events.map(e => e.what + ' ' + e.date), ...r.answer.actions.map(a => a.what + (a.due ? ' by ' + a.due : ''))].join('; ') : '✗ ' + (r.error || 'it answered, but found nothing'); } catch (e) { $('mmsg').textContent = e.message; } };
$('auth').onsubmit = ev => { ev.preventDefault(); try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {} load(); };
load();
</script></main></body></html>"""

MODES = {"inbox": "Shared inbox", "scans": "Scanned post", "archive": "Archive"}


def page(mode: str) -> str:
    return PAGE.replace("/*MODE*/", mode).replace("/*TITLE*/", MODES[mode])


page_router = APIRouter()  # the Scans and Archive tabs use page() from their own modules


@page_router.get("/inbox", response_class=HTMLResponse, include_in_schema=False)
async def inbox_page(request: Request) -> str:
    """The page holds no data itself; it asks for the token and calls /v1/inbox."""
    return themed(page("inbox"), "inbox", request)

