"""The Properties page (Home and life): the houses World Assistant looks after, each with its documents and its bills
compared. The page holds no data; it calls /v1/properties. What was read is put on the page as text."""

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant properties</title>
<style>
/*BASE_CSS*/
.props td, .props th, .docs td, .docs th { padding: 4px 10px 4px 0; text-align: left; }
.props tr { cursor: pointer; } .props tr.on { background: var(--chip); }
.grid { display: grid; gap: 10px 12px; grid-template-columns: repeat(auto-fill, minmax(190px, 1fr)); align-items: end; }
.grid > label { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.grid > label > input, .grid > label > textarea { width: 100%; box-sizing: border-box; }
.grid .wide { grid-column: 1 / -1; } label.tick { display: flex; gap: 6px; align-items: center; flex-direction: row; }
</style></head><body><main>
<!--NAV-->
<h1>Properties</h1>
<form id="auth" class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button class="primary">Load</button></form>
<p id="msg" class="err"></p>

<div class="card"><h2>Your properties</h2>
<p class="dim">The houses whose post and energy World Assistant looks after. Emailed and scanned documents are tied to a
property by its postcode or its meter numbers in their words (never by anyone's name), or by hand on the Inbox and Scans
pages. To add one from a bill, use <b>Add a property from this bill</b> on the bill there.</p>
<table class="props"><thead><tr><th>Property</th><th>Postcode</th><th>Region</th><th>Documents</th></tr></thead><tbody id="list"></tbody></table>
<button id="addnew" type="button">Add a property</button></div>

<div class="card" id="edit" hidden>
<form id="pf" class="grid">
  <label>Name <input id="name" maxlength="120" required placeholder="e.g. Mum's house"></label>
  <label>Postcode <input id="postcode" maxlength="10"></label>
  <label>Electricity meter (MPAN) <input id="mpan" maxlength="40" inputmode="numeric"></label>
  <label>Gas meter point reference (MPRN) <input id="mprn" maxlength="20" inputmode="numeric"></label>
  <label class="wide">Address <input id="address" maxlength="400"></label>
  <label class="wide">Notes <textarea id="notes" rows="2" maxlength="2000"></textarea></label>
  <label class="tick wide"><input type="checkbox" id="home"> This house (where World Assistant is)</label>
</form>
<div class="row"><button id="save" class="primary" type="button">Save</button> <button id="del" type="button">Forget this property</button></div>
<p id="emsg" class="err"></p><p id="region" class="dim"></p>
<h3>Bills compared</h3><div id="bills" class="small"></div>
<h3>Documents</h3>
<table class="docs"><thead><tr><th>Received</th><th>Document</th><th>Tied by</th><th></th></tr></thead><tbody id="docs"></tbody></table>
<p id="nodocs" class="dim"></p>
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
async function guard(fn, out) { out.textContent = ''; try { await fn(); } catch (e) { out.textContent = e.message; } }
const HOW = { postcode: 'its postcode', meter: 'a meter number', you: 'you' };
let P = null, ALL = [];
async function load() {
  ALL = (await api('GET', '/v1/properties')).properties;
  const tb = $('list'); tb.replaceChildren();
  for (const p of ALL) { const tr = el('tr', P && P.id === p.id ? 'on' : null);
    tr.append(el('td', null, p.name + (p.home ? ' (this house)' : '')), el('td', null, p.postcode || ''), el('td', null, p.region || ''), el('td', null, String(p.documents)));
    tr.onclick = () => guard(() => open(p.id), msg); tb.append(tr); }
  if (!ALL.length) tb.append(el('tr', null, el('td', 'dim', 'None yet.')));
}
function fill(p) { for (const k of ['name', 'postcode', 'mpan', 'mprn', 'address', 'notes']) $(k).value = (p && p[k]) || ''; $('home').checked = !!(p && p.home); }
async function open(id) {
  P = await api('GET', '/v1/properties/' + id); $('edit').hidden = false; fill(P); $('del').hidden = false;
  $('region').textContent = P.region ? 'Electricity region ' + P.region + ' (from the meter number).' : '';
  const b = $('bills'); b.replaceChildren();
  const gbp = n => '£' + Math.round(n).toLocaleString('en-GB');
  for (const x of P.bills) { const best = x.best[0];
    b.append(el('div', null, (x.subject || 'A bill') + ': ' + (x.now_pounds != null ? 'about ' + gbp(x.now_pounds) + ' a year now' : '') +
      (best ? '; cheapest ' + [best.electricity, best.gas].filter(Boolean).join(' with ') + ', ' + gbp(best.pounds) + (best.saving > 0 ? ' (saves ' + gbp(best.saving) + ')' : '') : '') + '.')); }
  if (!P.bills.length) b.append(el('span', 'dim', 'None yet: press Compare tariffs on one of its bills on the Inbox or Scans page.'));
  const d = $('docs'); d.replaceChildren();
  for (const x of P.documents) { const tr = el('tr'), a = el('a', null, x.subject || '(no subject)'); a.href = (x.scanned ? '/scans' : '/inbox') + '#m' + x.id;
    const td = el('td'); td.append(a);
    tr.append(el('td', null, x.collected_at.slice(0, 10)), td, el('td', 'dim', HOW[x.how] || x.how),
      el('td', null)); tr.lastChild.append(button('Not this property', () => guard(async () => { await api('PUT', '/v1/properties/docs/' + x.id, { property_id: null }); await open(P.id); await load(); }, $('emsg'))));
    d.append(tr); }
  $('nodocs').textContent = P.documents.length ? '' : 'No documents tied to it yet.';
  await load();
}
const body = () => ({ name: $('name').value, postcode: $('postcode').value, mpan: $('mpan').value, mprn: $('mprn').value, address: $('address').value,
  notes: $('notes').value, home: $('home').checked });
$('auth').onsubmit = e => { e.preventDefault(); try { sessionStorage.setItem('wa_token', tok.value); } catch (x) {} guard(load, msg); };
$('addnew').onclick = () => { P = null; fill(null); $('edit').hidden = false; $('del').hidden = true; $('docs').replaceChildren(); $('bills').replaceChildren(); $('region').textContent = ''; $('nodocs').textContent = ''; $('name').focus(); };
$('save').onclick = () => guard(async () => { if (P) await open((await api('PUT', '/v1/properties/' + P.id, body())).id);
  else await open((await api('POST', '/v1/properties', body())).id); $('emsg').textContent = 'Saved; documents matched again.'; }, $('emsg'));
$('del').onclick = () => guard(async () => { if (!confirm('Forget this property? Its documents stay in the inbox.')) return; await api('DELETE', '/v1/properties/' + P.id);
  P = null; $('edit').hidden = true; await load(); }, $('emsg'));
const want = new URLSearchParams(location.search).get('id');
guard(async () => { await load(); if (want) await open(Number(want)); }, msg);
</script></main></body></html>"""
