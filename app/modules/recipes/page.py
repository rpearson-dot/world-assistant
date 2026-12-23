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
.grid { display: grid; gap: 10px 12px; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); align-items: end; }
.grid > label:not(.tick) { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.grid > label > input, .grid > label > select { width: 100%; box-sizing: border-box; min-width: 0; }
.grid .wide { grid-column: 1 / -1; }
label.tick { display: flex; gap: 8px; align-items: center; justify-content: flex-start; text-align: left; }
label.tick input { width: auto; flex: none; margin: 0; }
.ings { border-collapse: collapse; width: 100%; table-layout: fixed; }
.ings td, .ings th { padding: 3px 4px 3px 0; text-align: left; vertical-align: top; }
.ings th { font-weight: normal; font-size: 13px; }
.ings input:not([type=checkbox]) { width: 100%; box-sizing: border-box; min-width: 0; }
.ings col.q { width: 4.5em; } .ings col.u { width: 4.5em; } .ings col.k { width: 6.5em; } .ings col.o { width: 4.2em; } .ings col.x { width: 2.6em; }
.ings td.o, .ings th.o { text-align: center; } .ings td.o input { margin-top: 12px; } .ings td:last-child button { margin-top: 4px; }
.ings .est { color: var(--bad); font-size: 12px; } .ings .how { font-size: 12px; }
textarea { width: 100%; box-sizing: border-box; min-height: 5em; }
.method li { margin: 4px 0; }
</style></head><body><main>
<!--NAV-->
<h1>Recipes</h1>
<form id="auth" class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button class="primary">Load</button></form>
<p id="msg" class="err"></p>

<div class="card"><h2>Read from scans</h2>
<p class="dim">On the Scans page, choose <b>This is a recipe</b> on a scanned page (tick <b>Handwritten</b> for a card in
someone's hand). It is read by the model chosen on the Inbox page, then every amount becomes grams (liquids too) so
KitchenOwl can scale it, and oven temperatures become °C. Check it here beside the scan, change anything, then send it.</p>
<table class="drafts"><thead><tr><th>Recipe</th><th>Book</th><th>Pages</th><th></th></tr></thead><tbody id="drafts"></tbody></table>
<p id="none" class="dim"></p>
</div>

<div class="card" id="edit" hidden>
<div class="split">
<div class="scan" id="scan"></div>
<div>
<form id="rf">
<div class="grid">
  <label class="wide">Title <input id="title" maxlength="200" required></label>
  <label title="KitchenOwl scales the recipe by this">Serves <input id="servings" type="number" min="0" max="1000"></label>
  <label>Serves, as written <input id="servings_text" maxlength="80" placeholder="Makes 12"></label>
  <label>Preparation (minutes) <input id="prep" type="number" min="0"></label>
  <label>Cooking (minutes) <input id="cook" type="number" min="0"></label>
  <label>Total (minutes) <input id="total" type="number" min="0"></label>
</div>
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
<div id="checks" class="err"></div>
<h3>Ingredients</h3>
<p class="dim">Amount, unit and ingredient as written; <b>KitchenOwl</b> is what is sent, in grams. Type your own there (e.g. 7 g)
to keep it; clear it to convert again. <span class="est">Check</span> marks a weight that is a guess. Tick <b>Optional</b> for
an ingredient the recipe says you can leave out; <b>×</b> removes the line.</p>
<table class="ings"><colgroup><col class="q"><col class="u"><col><col><col class="k"><col class="o"><col class="x"></colgroup>
<thead><tr><th>Amount</th><th>Unit</th><th>Ingredient</th><th>Note</th><th>KitchenOwl</th><th class="o">Optional</th><th></th></tr></thead>
<tbody id="ings"></tbody></table>
<button type="button" id="addi">Add an ingredient</button>
<h3>Method</h3>
<p class="dim">One step a line, as written; oven temperatures are converted on saving.</p>
<textarea id="steps" rows="8"></textarea>
<label>Introduction <textarea id="intro" rows="3"></textarea></label>
<label>Notes <textarea id="notes" rows="3"></textarea></label>
<div class="grid">
  <label class="wide">Tags (commas) <input id="tags" maxlength="400"></label>
  <label class="tick wide"><input type="checkbox" id="says_fan"> The recipe gives a fan oven temperature</label>
</div>
<div class="row"><button class="primary">Save and convert</button>
  <button type="button" id="send">Send to KitchenOwl</button>
  <button type="button" id="again">Read the scan again</button>
  <label class="tick"><input type="checkbox" id="hand"> Handwritten</label>
  <button type="button" id="forget">Forget</button></div>
<p id="emsg" class="err"></p>
</form>
<h3>As KitchenOwl will show it</h3>
<ol class="method" id="method"></ol>
</div></div></div>

<div class="card"><h2>Settings</h2>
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
let all = null, cur = null, timer = null;
const STATE = { queued: 'waiting to be read', reading: 'being read', draft: 'draft', sent: 'sent', failed: 'could not be read' };

async function load() {
  all = await api('GET', '/v1/recipes');
  const tb = $('drafts'); tb.replaceChildren();
  for (const d of all.drafts) {
    const tr = el('tr', cur && cur.id === d.id ? 'on' : null);
    tr.append(el('td', null, d.title || ('Scan ' + (d.message_id || ''))), el('td', null, d.book || ''), el('td', null, d.pages || ''));
    const td = el('td'); td.append(el('span', 'chip ' + d.state, STATE[d.state] || d.state)); tr.append(td);
    tr.onclick = () => guard(() => open(d.id), $('emsg'));
    tb.append(tr);
  }
  $('none').textContent = all.drafts.length ? '' : 'Nothing read yet.';
  const s = all.settings; $('s_measures').value = s.measures; $('s_fan').checked = s.fan; $('s_pills').checked = s.pills;
  const sel = $('book'); sel.replaceChildren(new Option('(no book)', '0'));
  for (const b of all.books) sel.append(new Option(b.title + (b.author ? ', ' + b.author : '') + ' (' + b.measures.toUpperCase() + ')', String(b.id)));
  if (cur) sel.value = String(cur.book_id || 0);
  clearTimeout(timer);
  if (all.drafts.some(d => d.state === 'queued' || d.state === 'reading')) timer = setTimeout(() => guard(refresh, msg), 15000);
}
async function refresh() { await load(); if (cur && ['queued', 'reading'].includes(cur.state)) await open(cur.id); }

async function picture(mid, n, p) {
  const r = await fetch('/v1/inbox/messages/' + mid + '/attachments/' + n + '/pages/' + p, { headers: { Authorization: 'Bearer ' + tok.value } });
  if (!r.ok) return null;
  const img = el('img'); img.alt = 'Page ' + p; img.src = URL.createObjectURL(await r.blob()); return img;
}
function ingRow(i) {
  const tr = el('tr');
  const cell = (k, cls, ph) => { const inp = el('input', cls); inp.value = i[k] || ''; inp.dataset.k = k; if (ph) inp.placeholder = ph; const td = el('td'); td.append(inp); return td; };
  tr.append(cell('quantity', 'n'), cell('unit', 'u'), cell('name'), cell('note'));
  const td = el('td'), a = el('input', 'n'); a.dataset.k = 'amount'; a.value = i.amount_set ? (i.amount || '') : ''; a.placeholder = i.amount || '';
  td.append(a);
  if (i.estimated) td.append(el('div', 'est', 'Check: ' + (i.how || 'a guess')));
  else if (i.how && !['a count', ((i.quantity || '') + ' ' + (i.unit || '')).trim()].includes(i.how)) td.append(el('div', 'how dim', i.how));
  const ot = el('td', 'o'), opt = el('input'); opt.type = 'checkbox'; opt.dataset.k = 'optional'; opt.checked = !!i.optional;
  opt.setAttribute('aria-label', 'Optional'); opt.title = 'Optional: the recipe says it can be left out'; ot.append(opt);
  const rm = button('×', () => tr.remove()); rm.title = 'Remove this ingredient'; rm.setAttribute('aria-label', 'Remove this ingredient');
  const extra = el('td'); extra.append(rm);
  tr.dataset.group = i.group || ''; if (i.grams_estimate != null) tr.dataset.est = i.grams_estimate;
  tr.append(td, ot, extra); return tr;
}
async function open(id) {
  const d = await api('GET', '/v1/recipes/' + id); cur = d; $('edit').hidden = false;
  for (const tr of $('drafts').children) tr.classList.remove('on');
  const sc = $('scan'); sc.replaceChildren();
  if (d.message_id) for (const p of d.scan) for (let n = 1; n <= p.pages; n++) { const img = await picture(d.message_id, p.n, n); if (img) sc.append(img); }
  const r = d.recipe || {};
  $('emsg').textContent = d.state === 'failed' ? (d.error || 'could not be read') : ['queued', 'reading'].includes(d.state) ? 'It is ' + STATE[d.state] + '; this page refreshes.' : '';
  for (const k of ['title', 'servings', 'servings_text', 'prep', 'cook', 'total', 'intro', 'notes']) $(k).value = r[k] == null ? '' : r[k];
  $('steps').value = (r.steps || []).join('\\n'); $('tags').value = (r.tags || []).join(', '); $('says_fan').checked = !!r.says_fan;
  $('book').value = String(d.book_id || 0); $('pages').value = d.pages || ''; $('hand').checked = !!d.handwritten;
  const seen = r.seen || {}; $('seen').textContent = seen.book_title ? 'The page says: ' + seen.book_title + (seen.author ? ', ' + seen.author : '') + (seen.page ? ', p. ' + seen.page : '') : '';
  const b = all.books.find(x => x.id === d.book_id) || { title: seen.book_title || '', author: seen.author || '', measures: all.settings.measures };
  for (const k of ['title', 'author', 'publisher', 'year', 'isbn', 'measures']) $('b_' + k).value = b[k] == null ? '' : b[k];
  $('b_save').disabled = !d.book_id;
  const ck = $('checks'); ck.replaceChildren();
  if ((r.checks || []).length) { ck.append(el('b', null, 'Check: the method and the ingredients differ')); const ul = el('ul'); for (const c of r.checks) ul.append(el('li', null, c)); ck.append(ul); }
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
$('rf').onsubmit = e => { e.preventDefault(); guard(save, $('emsg')); };
$('addi').onclick = () => $('ings').append(ingRow({}));
$('send').onclick = () => guard(async () => { await save(); const r = await api('POST', '/v1/recipes/' + cur.id + '/send');
  await open(cur.id); await load(); $('emsg').textContent = r.updated ? 'Updated in KitchenOwl.' : 'Sent to KitchenOwl.'; }, $('emsg'));
$('again').onclick = () => guard(async () => { if (!confirm('Read the scan again? Your changes to the recipe are replaced.')) return;
  await api('POST', '/v1/recipes/' + cur.id + '/again', { handwritten: $('hand').checked }); await load(); await open(cur.id); }, $('emsg'));
$('forget').onclick = () => guard(async () => { if (!confirm('Forget this draft? The scan, and anything sent to KitchenOwl, stay.')) return;
  await api('DELETE', '/v1/recipes/' + cur.id); cur = null; $('edit').hidden = true; await load(); }, $('emsg'));
$('b_add').onclick = () => guard(async () => { const r = await api('POST', '/v1/recipes/books', book());
  all.books = r.books; $('book').append(new Option($('b_title').value, String(r.id))); $('book').value = String(r.id); await save(); }, $('bmsg'));
$('b_save').onclick = () => guard(async () => { await api('PUT', '/v1/recipes/books/' + cur.book_id, book()); await load(); await open(cur.id); }, $('bmsg'));
$('sf').onsubmit = e => { e.preventDefault(); guard(async () => {
  await api('PUT', '/v1/recipes/settings', { measures: $('s_measures').value, fan: $('s_fan').checked, pills: $('s_pills').checked });
  await load(); if (cur) await open(cur.id); $('smsg').textContent = 'Saved; drafts converted again.'; }, $('smsg')); };
const want = new URLSearchParams(location.search).get('id');
guard(async () => { await load(); if (want) await open(Number(want)); }, msg);
</script></main></body></html>"""
