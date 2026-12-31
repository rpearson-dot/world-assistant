"""The Recipes page (Home and life): recipes read from scans, kept as drafts to check beside the scan and change, then
sent to KitchenOwl. The page holds no data itself; it calls /v1/recipes. What was read is put on the page as text."""

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant recipes</title>
<style>
/*BASE_CSS*/
.drafts { border-collapse: collapse; width: 100%; } .drafts td, .drafts th { padding: 5px 10px 5px 0; text-align: left; }
.drafts tr.on { background: var(--chip); } .drafts tr { cursor: pointer; }
.chip { font-size: 12px; padding: 1px 8px; border-radius: 9px; background: var(--chip); white-space: nowrap; }
.chip.sent { background: var(--good-bg); color: var(--good); } .chip.failed { color: var(--bad); }
.split { display: grid; gap: 16px; grid-template-columns: minmax(0, 1fr) minmax(0, 1.2fr); }
@media (max-width: 900px) { .split { grid-template-columns: 1fr; } }
.scan img { width: 100%; border: 1px solid var(--line); border-radius: 6px; margin-bottom: 8px; }
.grid { display: grid; gap: 10px 12px; grid-template-columns: repeat(auto-fill, minmax(140px, 1fr)); align-items: end; }
.grid > label:not(.tick) { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.grid > label > input, .grid > label > select { width: 100%; box-sizing: border-box; min-width: 0; }
.grid .wide { grid-column: 1 / -1; }
label.tick { display: flex; gap: 8px; align-items: center; justify-content: flex-start; text-align: left; }
label.tick input { width: auto; flex: none; margin: 0; }
#ings { container-type: inline-size; }
.ing { display: grid; gap: 6px 8px; align-items: start; padding: 10px 0; border-bottom: 1px solid var(--line);
  grid-template: "n n n x" auto "q u k k" auto "t t o o" auto / minmax(0, 1fr) minmax(0, 1fr) minmax(0, 1.2fr) auto; }
@container (min-width: 620px) { .ing { grid-template: "q u n k x" auto "t t t o o" auto / 4.6em 5em minmax(0, 1fr) 7.5em auto; } }
.ing input:not([type=checkbox]) { width: 100%; box-sizing: border-box; min-width: 0; }
.ing .q { grid-area: q; } .ing .u { grid-area: u; } .ing .n { grid-area: n; } .ing .t { grid-area: t; } .ing .k { grid-area: k; }
.ing .o { grid-area: o; font-size: 14px; } .ing .x { grid-area: x; }
.ing .est { color: var(--bad); font-size: 13px; } .ing .how { font-size: 13px; }
textarea { width: 100%; box-sizing: border-box; min-height: 5em; }
.method li { margin: 4px 0; }
.steps { display: flex; gap: 6px; list-style: none; margin: 0 0 14px; padding: 0; }
.steps li { flex: 1; text-align: center; font-size: 14px; padding: 6px 4px; border-bottom: 3px solid var(--line); color: var(--dim); }
.steps li.on { border-color: var(--accent); color: var(--ink); font-weight: 600; } .steps li.done { border-color: var(--good); }
.thumbs { display: flex; gap: 8px; margin: 12px 0; overflow-x: auto; } .thumbs img { height: 170px; border: 1px solid var(--line); border-radius: 6px; }
a.openin { background: var(--accent); color: var(--on-accent); font-weight: 600; text-decoration: none; padding: 9px 14px; border-radius: 8px; }
.look { border-left: 3px solid var(--warn); padding: 4px 0 4px 12px; margin: 10px 0; } .look ul { margin: 4px 0; padding-left: 18px; }
</style></head><body><main>
<!--NAV-->
<h1>Recipes</h1>
<form id="auth" class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button class="primary">Load</button></form>
<p id="msg" class="err"></p>

<div class="card" id="listcard"><h2>Your scanned recipes</h2>
<table class="drafts"><tbody id="drafts"></tbody></table>
<p id="none" class="dim" hidden>None yet. At the printer choose Scan, Computer (WSD), then <b>World Assistant (recipe)</b>, one page
after another. Or, on the Scans or Inbox page, set <b>What is this?</b> to <b>A recipe</b>.</p>
</div>

<div class="card" id="edit" hidden>
<ol class="steps" id="steps_"><li>1. Reading</li><li>2. Check</li><li>3. Send</li></ol>

<div id="reading" hidden>
<h2 id="rhead"></h2>
<p id="rsay"></p>
<div class="thumbs" id="thumbs"></div>
<div class="row"><button type="button" class="primary" id="retry">Try again</button> <button type="button" id="byhand">Type it in myself</button>
  <button type="button" id="forget2">Not a recipe</button></div>
<label class="tick" id="handrow"><input type="checkbox" id="hand2"> It is handwritten</label>
<p id="rmsg" class="err"></p>
</div>

<div id="done" hidden>
<h2 id="dhead"></h2>
<p id="dsay"></p>
<div class="row"><a class="openin" id="dopen" target="_blank" rel="noopener">Open in KitchenOwl</a> <button type="button" id="dchange">Change it</button>
  <button type="button" id="dforget">Remove from this list</button></div>
<p id="dmsg" class="err"></p>
</div>

<div class="split" id="check" hidden>
<details class="scan" id="scand"><summary>The scan</summary><div id="scan"></div></details>
<div>
<div id="checks" class="look" hidden></div>
<form id="rf">
<div class="grid">
  <label class="wide">Title <input id="title" maxlength="200" required></label>
  <label title="KitchenOwl scales the recipe by this">Serves <input id="servings" type="number" min="0" max="1000"></label>
  <label>Serves, as written <input id="servings_text" maxlength="80" placeholder="Makes 12"></label>
  <label>Preparation (minutes) <input id="prep" type="number" min="0"></label>
  <label>Cooking (minutes) <input id="cook" type="number" min="0"></label>
  <label>Total (minutes) <input id="total" type="number" min="0"></label>
</div>
<h3>Ingredients</h3>
<p class="dim">As written, then what KitchenOwl gets. Type your own amount there (e.g. 7 g) to keep it.</p>
<div id="ings"></div>
<button type="button" id="addi">Add an ingredient</button>
<h3>Method</h3>
<p class="dim">One step a line.</p>
<textarea id="steps" rows="8"></textarea>
<details><summary>Book, introduction, notes and tags</summary>
<h3>Where it is from</h3>
<div class="grid">
  <label>Book <select id="book"></select></label>
  <label>Pages <input id="pages" maxlength="40" placeholder="e.g. 42-43"></label>
  <span class="dim wide" id="seen"></span>
</div>
<details id="bookd"><summary class="dim">Add a book, or change this one</summary>
<div class="grid">
  <label>Title <input id="b_title" maxlength="200"></label>
  <label>Author <input id="b_author" maxlength="200"></label>
  <label>Publisher <input id="b_publisher" maxlength="200"></label>
  <label>Year <input id="b_year" type="number" min="1500" max="2100"></label>
  <label>ISBN <input id="b_isbn" maxlength="20"></label>
  <label>Measures <select id="b_measures"><option value="uk">UK (pint 568 ml, cup 250 ml)</option>
    <option value="us">US (pint 473 ml, cup 237 ml)</option><option value="metric">Metric (cup 250 ml)</option></select></label>
</div>
<div class="row"><button type="button" id="b_add">Add as a new book</button> <button type="button" id="b_save">Save changes to this book</button></div>
<p class="dim">A book's measures decide what its cups, pints and spoons weigh; changing them converts its recipes again.</p>
<p id="bmsg" class="err"></p>
</details>
<label>Introduction <textarea id="intro" rows="3"></textarea></label>
<label>Notes <textarea id="notes" rows="3"></textarea></label>
<div class="grid">
  <label class="wide">Tags (commas) <input id="tags" maxlength="400"></label>
  <label class="tick wide"><input type="checkbox" id="says_fan"> The recipe gives a fan oven temperature</label>
</div></details>
<details><summary>As KitchenOwl will show the method</summary><ol class="method" id="method"></ol></details>
<div class="row"><button type="button" class="primary" id="send">Send to KitchenOwl</button> <button>Save for later</button></div>
<p id="emsg" class="err"></p>
<details id="wrong"><summary class="dim">It was read badly</summary>
<div class="row"><button type="button" id="again">Read the scan again</button>
  <label class="tick"><input type="checkbox" id="hand"> Handwritten</label>
  <button type="button" id="forget">Not a recipe</button></div></details>
</form>
</div></div></div>

<div class="card" data-setup><h2>Converting amounts</h2>
<form id="sf" class="grid">
  <label>Measures for a recipe from no book <select id="s_measures"><option value="uk">UK</option><option value="us">US</option><option value="metric">Metric</option></select></label>
  <label class="tick wide"><input type="checkbox" id="s_fan"> Fan oven: take 20 °C off where the recipe does not give a fan temperature</label>
  <label class="tick wide"><input type="checkbox" id="s_pills"> Link ingredients in the method (KitchenOwl shows their scaled amounts there)</label>
  <button class="primary">Save</button>
</form>
<p class="dim">Grams are to 0.1 g below 10 g (yeast, citric acid, rennet), to 1 g below 100 g, then to 5 g. Eggs, onions and other
things counted stay counts. Saving converts every draft again.</p>
<p id="smsg" class="err"></p>
</div>

<script>
const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg');
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
function button(text, onclick, cls) { const b = el('button', cls || null, text); b.type = 'button'; b.onclick = onclick; return b; }
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
async function api(method, path, body) {
  const r = await fetch(path, { method, headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined });
  let d = null; try { d = await r.json(); } catch (e) {}
  if (!r.ok) { let m = d && d.detail; if (Array.isArray(m)) m = m.map(x => x.msg).join('; '); throw new Error(m || ('HTTP ' + r.status)); }
  return d;
}
async function guard(fn, out) { out.textContent = ''; try { await fn(); } catch (e) { out.textContent = e.message; } }
let all = null, cur = null, timer = null, change = false;
const STATE = { queued: 'waiting to be read', reading: 'being read', draft: 'to check', sent: 'in KitchenOwl', failed: 'could not be read' };

async function load() {
  all = await api('GET', '/v1/recipes');
  const tb = $('drafts'); tb.replaceChildren();
  for (const d of all.drafts) {
    const tr = el('tr', cur && cur.id === d.id ? 'on' : null);
    tr.append(el('td', null, d.title || ('Scan ' + (d.message_id || ''))));
    const td = el('td'); td.append(el('span', 'chip ' + d.state, STATE[d.state] || d.state)); tr.append(td);
    tr.onclick = () => guard(async () => { change = false; await open(d.id); $('edit').scrollIntoView({ behavior: 'smooth' }); }, msg);
    tb.append(tr);
  }
  $('none').hidden = !!all.drafts.length;
  const s = all.settings; $('s_measures').value = s.measures; $('s_fan').checked = s.fan; $('s_pills').checked = s.pills;
  const sel = $('book'); sel.replaceChildren(new Option('(no book)', '0'));
  for (const b of all.books) sel.append(new Option(b.title + (b.author ? ', ' + b.author : '') + ' (' + b.measures.toUpperCase() + ')', String(b.id)));
  if (cur) sel.value = String(cur.book_id || 0);
  clearTimeout(timer);
  if (all.drafts.some(d => d.state === 'queued' || d.state === 'reading')) timer = setTimeout(() => guard(refresh, msg), 15000);
}
async function refresh() { await load(); if (cur && busy(cur)) await open(cur.id); }
const busy = d => d.state === 'queued' || d.state === 'reading';

async function picture(mid, n, p) {
  const r = await fetch('/v1/inbox/messages/' + mid + '/attachments/' + n + '/pages/' + p, { headers: { Authorization: 'Bearer ' + tok.value } });
  if (!r.ok) return null;
  const img = el('img'); img.alt = 'Page ' + p; img.src = URL.createObjectURL(await r.blob()); return img;
}
function ingRow(i) {
  const tr = el('div', 'ing');
  const cell = (k, area, label) => { const inp = el('input'); inp.value = i[k] || ''; inp.dataset.k = k; inp.placeholder = label; inp.setAttribute('aria-label', label); const td = el('div', area); td.append(inp); return td; };
  tr.append(cell('quantity', 'q', 'Amount'), cell('unit', 'u', 'Unit'), cell('name', 'n', 'Ingredient'), cell('note', 't', 'Note'));
  const td = el('div', 'k'), a = el('input'); a.dataset.k = 'amount'; a.value = i.amount_set ? (i.amount || '') : ''; a.placeholder = i.amount ? '→ ' + i.amount : '→ grams';
  a.setAttribute('aria-label', 'What KitchenOwl gets'); a.title = 'What KitchenOwl gets. Type here to set it yourself'; td.append(a);
  if (i.estimated) td.append(el('div', 'est', 'Check: ' + (i.how || 'a guess')));
  else if (i.how && !['a count', ((i.quantity || '') + ' ' + (i.unit || '')).trim()].includes(i.how)) td.append(el('div', 'how dim', i.how));
  const ot = el('label', 'tick o'), opt = el('input'); opt.type = 'checkbox'; opt.dataset.k = 'optional'; opt.checked = !!i.optional; ot.append(opt, ' Optional');
  const rm = button('×', () => tr.remove(), 'x'); rm.title = 'Remove this ingredient'; rm.setAttribute('aria-label', 'Remove this ingredient');
  tr.dataset.group = i.group || ''; if (i.grams_estimate != null) tr.dataset.est = i.grams_estimate;
  tr.append(td, ot, rm); return tr;
}
async function pictures(d, into) {
  if (into.dataset.of === String(d.id)) return; into.dataset.of = d.id; into.replaceChildren();
  if (d.message_id) for (const p of d.scan) for (let n = 1; n <= p.pages; n++) { const img = await picture(d.message_id, p.n, n); if (img && into.dataset.of === String(d.id)) into.append(img); }
}
const mins = s => s < 90 ? 'a minute' : Math.round(s / 60) + ' minutes';
// one step at a time: being read (or not read), to check, sent
async function open(id) {
  const d = await api('GET', '/v1/recipes/' + id); cur = d; $('edit').hidden = false;
  const step = busy(d) || d.state === 'failed' ? 0 : d.state === 'sent' && !change ? 2 : 1;
  [...$('steps_').children].forEach((li, i) => { li.className = i === step ? 'on' : i < step ? 'done' : ''; });
  $('reading').hidden = step !== 0; $('check').hidden = step !== 1; $('done').hidden = step !== 2;
  const pages = d.scan.reduce((n, p) => n + p.pages, 0), name = (d.recipe || {}).title;
  if (step === 0) {
    const failed = d.state === 'failed', of = pages ? pages + ' page' + (pages === 1 ? '' : 's') : 'the recipe';
    $('rhead').textContent = failed ? 'It could not be read' : d.state === 'queued' ? 'Waiting to be read' : 'Reading ' + of;
    $('rsay').textContent = failed ? (d.error || '') : d.state === 'queued' ? 'It starts within a minute, or when the one before it is done. ' + (d.tries ? 'The last try was cut off, so it is being read again.' : '')
      : 'Started ' + mins(d.seconds || 0) + ' ago. A few pages can take ten minutes or more. You can leave this page: you get a notification when it is ready to check.';
    $('retry').hidden = $('handrow').hidden = !failed; $('hand2').checked = !!d.handwritten; $('rmsg').textContent = '';
    await pictures(d, $('thumbs')); return;
  }
  if (step === 2) {
    $('dhead').textContent = (name || 'The recipe') + ' is in KitchenOwl'; $('dmsg').textContent = '';
    $('dsay').textContent = ((d.recipe || {}).ingredients || []).length + ' ingredients, ' + ((d.recipe || {}).steps || []).length + ' steps' + (d.recipe && d.recipe.servings ? ', makes ' + d.recipe.servings : '') + '.';
    const go = all.kitchenowl && d.kitchenowl_id; $('dopen').hidden = !go; if (go) $('dopen').href = all.kitchenowl + d.kitchenowl_id; return;
  }
  $('scand').open = matchMedia('(min-width: 901px)').matches; $('scand').hidden = !pages; pictures(d, $('scan'));
  const r = d.recipe || {};
  $('emsg').textContent = '';
  for (const k of ['title', 'servings', 'servings_text', 'prep', 'cook', 'total', 'intro', 'notes']) $(k).value = r[k] == null ? '' : r[k];
  $('steps').value = (r.steps || []).join('\\n'); $('tags').value = (r.tags || []).join(', '); $('says_fan').checked = !!r.says_fan;
  $('book').value = String(d.book_id || 0); $('pages').value = d.pages || ''; $('hand').checked = !!d.handwritten;
  const seen = r.seen || {}; $('seen').textContent = seen.book_title ? 'The page says: ' + seen.book_title + (seen.author ? ', ' + seen.author : '') + (seen.page ? ', p. ' + seen.page : '') : '';
  const b = all.books.find(x => x.id === d.book_id) || { title: seen.book_title || '', author: seen.author || '', measures: all.settings.measures };
  for (const k of ['title', 'author', 'publisher', 'year', 'isbn', 'measures']) $('b_' + k).value = b[k] == null ? '' : b[k];
  $('b_save').disabled = !d.book_id;
  const ck = $('checks'), look = []; ck.replaceChildren();
  if ((r.ingredients || []).length || (r.steps || []).length) {
    if (!r.servings) look.push('How many it makes was not found: KitchenOwl needs it to scale the recipe.');
    if (!(r.ingredients || []).length) look.push('No ingredients were found.');
    if (!(r.steps || []).length) look.push('No method was found.');
    for (const i of r.ingredients || []) if (i.estimated) look.push(i.name + ': ' + (i.flag || !i.grams ? i.how : i.amount + ' is a guess (' + i.how + ')'));
    look.push(...(r.checks || []));
  }
  ck.hidden = !look.length;
  if (look.length) { ck.append(el('b', null, look.length === 1 ? 'One thing to check' : look.length + ' things to check')); const ul = el('ul'); for (const c of look) ul.append(el('li', null, c)); ck.append(ul); }
  const tb = $('ings'); tb.replaceChildren(); for (const i of r.ingredients || []) tb.append(ingRow(i));
  const m = $('method'); m.replaceChildren(); for (const s of r.method || []) m.append(el('li', null, s));
  $('send').textContent = d.kitchenowl_id ? 'Update in KitchenOwl' : 'Send to KitchenOwl';
}
function gather() {
  const ings = [...$('ings').children].map(tr => {
    const v = k => tr.querySelector('[data-k="' + k + '"]');
    const o = { group: tr.dataset.group || '', quantity: v('quantity').value.trim(), unit: v('unit').value.trim(), name: v('name').value.trim(),
      note: v('note').value.trim(), amount: v('amount').value.trim(), optional: v('optional').checked };
    if (tr.dataset.est) o.grams_estimate = Number(tr.dataset.est);
    return o;
  }).filter(i => i.name);
  const num = k => $(k).value === '' ? null : Number($(k).value);
  return { recipe: { title: $('title').value.trim(), servings: num('servings'), servings_text: $('servings_text').value.trim(), prep: num('prep'),
    cook: num('cook'), total: num('total'), intro: $('intro').value, notes: $('notes').value, steps: $('steps').value.split('\\n'),
    tags: $('tags').value.split(',').map(s => s.trim()).filter(Boolean), says_fan: $('says_fan').checked, ingredients: ings },
    book_id: Number($('book').value), pages: $('pages').value };
}
async function save() { await api('PUT', '/v1/recipes/' + cur.id, gather()); await open(cur.id); await load(); }
const book = () => ({ title: $('b_title').value.trim(), author: $('b_author').value.trim(), publisher: $('b_publisher').value.trim(),
  year: $('b_year').value ? Number($('b_year').value) : null, isbn: $('b_isbn').value.trim(), measures: $('b_measures').value });

$('auth').onsubmit = e => { e.preventDefault(); try { sessionStorage.setItem('wa_token', tok.value); } catch (x) {} guard(load, msg); };
$('rf').onsubmit = e => { e.preventDefault(); guard(async () => { await save(); $('emsg').textContent = 'Saved.'; }, $('emsg')); };
$('addi').onclick = () => $('ings').append(ingRow({}));
$('send').onclick = () => guard(async () => { if (!$('rf').reportValidity()) return; await save(); const r = await api('POST', '/v1/recipes/' + cur.id + '/send');
  change = false; await load(); await open(cur.id); $('edit').scrollIntoView({ behavior: 'smooth' }); if (r.updated) $('dmsg').textContent = 'Updated.'; }, $('emsg'));
$('again').onclick = () => guard(async () => { if (!confirm('Read the scan again? Your changes to the recipe are replaced.')) return;
  await api('POST', '/v1/recipes/' + cur.id + '/again', { handwritten: $('hand').checked }); await load(); await open(cur.id); }, $('emsg'));
async function drop(say) { if (!confirm(say)) return; await api('DELETE', '/v1/recipes/' + cur.id); cur = null; $('edit').hidden = true; await load(); }
$('forget').onclick = () => guard(() => drop('Not a recipe? What was read is dropped, and the scan goes back to the Scans page.'), $('emsg'));
$('forget2').onclick = () => guard(() => drop('Not a recipe? The scan goes back to the Scans page.'), $('rmsg'));
$('dforget').onclick = () => guard(() => drop('Remove it from this list? It stays in KitchenOwl, and the scan goes back to the Scans page.'), $('dmsg'));
$('dchange').onclick = () => guard(async () => { change = true; await open(cur.id); }, $('dmsg'));
$('retry').onclick = () => guard(async () => { await api('POST', '/v1/recipes/' + cur.id + '/again', { handwritten: $('hand2').checked }); await load(); await open(cur.id); }, $('rmsg'));
$('byhand').onclick = () => guard(async () => { await api('POST', '/v1/recipes/' + cur.id + '/by-hand'); await load(); await open(cur.id); $('title').focus(); }, $('rmsg'));
$('b_add').onclick = () => guard(async () => { const r = await api('POST', '/v1/recipes/books', book());
  all.books = r.books; $('book').append(new Option($('b_title').value, String(r.id))); $('book').value = String(r.id); await save(); }, $('bmsg'));
$('b_save').onclick = () => guard(async () => { await api('PUT', '/v1/recipes/books/' + cur.book_id, book()); await load(); await open(cur.id); }, $('bmsg'));
$('sf').onsubmit = e => { e.preventDefault(); guard(async () => {
  await api('PUT', '/v1/recipes/settings', { measures: $('s_measures').value, fan: $('s_fan').checked, pills: $('s_pills').checked });
  await load(); if (cur) await open(cur.id); $('smsg').textContent = 'Saved; drafts converted again.'; }, $('smsg')); };
const want = new URLSearchParams(location.search).get('id');
guard(async () => { await load(); const next = all.drafts.find(d => d.state !== 'sent');  // the one asked for, else the newest not sent
  if (want) await open(Number(want)); else if (next) await open(next.id); }, msg);
</script></main></body></html>"""
