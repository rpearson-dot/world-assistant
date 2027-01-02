"""The Cards page (Tasks): what is coming up, and one card at a time: its front, its inside, then printing it a side at a
time with how to turn the paper. The page holds no data; it calls /v1/cards. Everything is put on the page as text."""

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant cards</title>
<style>
/*BASE_CSS*/
.it { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; padding: 10px 0; border-top: 1px solid var(--line); } .it:first-child { border-top: 0; } .it > div { flex: 1 1 180px; min-width: 0; }
.make { display: grid; gap: 18px; grid-template-columns: minmax(0, 300px) minmax(0, 1fr); align-items: start; } @media (max-width: 760px) { .make { grid-template-columns: minmax(0, 1fr); } }
#one.over .card:first-of-type { outline: 3px dashed var(--accent); } .see { text-align: center; } .see img { max-width: 100%; max-height: 52vh; box-shadow: 0 2px 14px var(--shadow); } .see .seg { justify-content: center; margin-bottom: 10px; }
.seg { display: flex; gap: 6px; flex-wrap: wrap; } .seg button[aria-pressed=true] { background: var(--accent); color: var(--on-accent); }
.ed { display: grid; gap: 12px; grid-template-columns: minmax(0, 1fr); min-width: 0; } .ed label.f { display: grid; gap: 4px; font-weight: 600; font-size: 14px; min-width: 0; } .ed textarea, .ed input[type=range] { width: 100%; box-sizing: border-box; } .ed textarea { min-height: 84px; }
.pair { display: grid; gap: 10px; grid-template-columns: repeat(auto-fit, minmax(128px, 1fr)); } .pair > * { min-width: 0; align-content: end; } .pair input:not([type=color]):not([type=range]) { width: 100%; min-width: 0; box-sizing: border-box; } .pair select { width: 100%; min-width: 0; } .pair input[type=color] { width: 100%; height: 42px; padding: 3px; box-sizing: border-box; }
.cutby { display: grid; gap: 4px; margin: 10px 0; font-weight: 600; font-size: 14px; } .cutby select { width: 100%; max-width: 420px; }
.how { display: flex; gap: 10px; align-items: flex-start; padding: 8px 0; } .how input { margin-top: 4px; flex: none; }
ol.steps { padding-left: 1.3em; display: grid; gap: 14px; margin: 10px 0; } .turn { display: block; margin: 8px 0; max-width: 100%; }
.pick { display: grid; gap: 6px; grid-template-columns: repeat(auto-fill, minmax(92px, 1fr)); margin: 10px 0; } .pick button { padding: 0; border-radius: 8px; overflow: hidden; aspect-ratio: 1; } .pick img { width: 100%; height: 100%; object-fit: cover; display: block; }
.find { border: 1px solid var(--line); border-radius: 10px; padding: 10px; } .find form { display: flex; gap: 8px; } .find input { flex: 1 1 0; width: 0; min-width: 0; }
#cset label { display: grid; gap: 4px; font-size: 14px; margin: 8px 0; } #cset input[type=number] { width: 6em; }
</style></head><body><main>
<!--NAV-->
<h1>Cards</h1>
<form id="auth" class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password"><button class="primary">Load</button></form>
<p id="msg" class="err" role="status"></p>

<div id="list" hidden>
  <div class="card"><h2>Coming up</h2><div id="coming"></div><div class="row" style="margin-top:10px"><button id="blank" type="button">Make another card</button></div></div>
  <div class="card" id="madecard" hidden><h2>Your cards</h2><div id="made"></div></div>
</div>

<div id="one" hidden>
  <p><button class="link" id="back" type="button">All cards</button></p>
  <div class="card"><div class="make">
    <div class="see"><div class="seg" id="faces"></div><img id="pic" alt="The card so far"><p id="left" class="dim small" role="status"></p></div>
    <div class="ed" id="ed"></div>
  </div></div>
  <div class="card"><h2>Print it</h2><div id="print"></div></div>
</div>

<div class="card" id="cset" data-setup>
  <h3>Cards</h3>
  <label>Offer a card this many days before <input id="days" type="number" min="1" max="60"></label>
  <label>Size <select id="size"></select></label>
  <label>Printer's address (empty: the one on the Scans page) <input id="printer" placeholder="192.168.1.40" maxlength="63" autocapitalize="off" autocorrect="off"></label>
  <div class="row"><button id="ssave" class="primary" type="button">Save</button><button id="ptest" type="button">Ask the printer</button><span id="smsg" class="dim" role="status"></span></div>
  <h4>PhotoPrism</h4>
  <p class="dim small">To choose photos from your own PhotoPrism. In PhotoPrism, make an app password under Settings, Account, Apps and Devices. World Assistant only reads, and keeps the password on your server.</p>
  <label>Its address <input id="ppurl" placeholder="http://192.168.1.10:2342" autocapitalize="off" autocorrect="off" autocomplete="off"></label>
  <label>App password <input id="pptok" type="password" autocomplete="off"></label>
  <div class="row"><button id="ppsave" type="button">Save and test</button><span id="ppmsg" class="dim" role="status"></span></div>
</div>
</main>
<script>
const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg');
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
function button(text, onclick, cls) { const b = el('button', cls || null, text); b.type = 'button'; b.onclick = onclick; return b; }
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
const auth = () => ({ Authorization: 'Bearer ' + tok.value });
async function raw(method, path, body, type) {
  const r = await fetch(path, { method, headers: { ...auth(), ...(type ? { 'Content-Type': type } : {}) }, body });
  if (!r.ok) { let m = null; try { m = (await r.json()).detail; } catch (e) {} if (Array.isArray(m)) m = m.map(x => x.msg).join('; '); throw new Error(m || WA.words(r.status)); }
  return r;
}
const api = async (method, path, body) => (await raw(method, path, body ? JSON.stringify(body) : undefined, 'application/json')).json();
const day = s => new Date(s + 'T12:00').toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' });
let D = null, C = null, face = 'front', P = null, timer = null, shown = 0, saving = Promise.resolve();

async function load() {
  msg.textContent = ''; try { D = await api('GET', '/v1/cards'); } catch (e) { msg.textContent = e.message; return; }
  const c = $('coming'); c.replaceChildren();
  for (const o of D.coming) { const r = el('div', 'it'), t = el('div'); t.append(el('b', null, o.what), el('div', 'dim small', day(o.on_date) + (o.in_days === 0 ? ', today' : o.in_days === 1 ? ', tomorrow' : ', in ' + o.in_days + ' days')));
    r.append(t, button(o.card ? 'Finish the card' : 'Make a card', () => start(o.key), 'primary'), button('Not this one', async () => { try { await api('POST', '/v1/cards/occasion', { key: o.key }); load(); } catch (e) { msg.textContent = e.message; } })); c.append(r); }
  if (!D.coming.length) c.append(el('p', 'dim', 'Nothing in the next ' + D.settings.days + ' days. Birthdays come from the People page, the shared calendar and events you accept in the Inbox.'));
  $('madecard').hidden = !D.cards.length;
  $('made').replaceChildren(...D.cards.map(x => { const r = el('div', 'it'), t = el('div'); t.append(el('b', null, x.title), el('div', 'dim small', [x.on_date && day(x.on_date), x.printed_at ? 'printed' : 'not printed yet'].filter(Boolean).join(' · ')));
    r.append(t, button('Open', () => open_(x.id)), button('Remove', async () => { if (!confirm('Remove this card and its picture?')) return; try { await api('DELETE', '/v1/cards/' + x.id); load(); } catch (e) { msg.textContent = e.message; } })); return r; }));
  $('days').value = D.settings.days; $('printer').value = D.settings.printer;
  $('size').replaceChildren(...Object.entries(D.sizes).map(([k, v]) => new Option(v, k))); $('size').value = D.settings.size;
  $('one').hidden = true; $('list').hidden = false;
}
async function start(key) { msg.textContent = ''; try { const c = await api('POST', '/v1/cards', key ? { occasion: key } : {}); await open_(c.id); } catch (e) { msg.textContent = e.message; } }
async function open_(id) {
  msg.textContent = ''; try { if (!D) await load(); C = await api('GET', '/v1/cards/' + id); } catch (e) { msg.textContent = e.message; return; }
  $('list').hidden = true; $('one').hidden = false; P = null; history.replaceState(null, '', '/cards?id=' + id); pick('front'); paintPrint(); window.scrollTo(0, 0);
}
function pick(f) { face = f;
  $('faces').replaceChildren(...[['front', 'Front'], ['inside', 'Inside'], ['back', 'Back'], ['envelope', 'Envelope']].map(([k, w]) => { const b = button(w, () => pick(k)); b.setAttribute('aria-pressed', String(k === f)); return b; }));
  paintEditor(); look(); }
async function look() { const n = ++shown;
  try { const r = await raw('GET', '/v1/cards/' + C.id + '/preview?face=' + face), u = URL.createObjectURL(await r.blob()); if (n !== shown) { URL.revokeObjectURL(u); return; }
    const old = $('pic').src; $('pic').src = u; if (old.startsWith('blob:')) URL.revokeObjectURL(old);
  } catch (e) { msg.textContent = e.message; } }
function change() { clearTimeout(timer); timer = setTimeout(save, 350); }
// each save waits for the one before, so an older one can never land last; printing waits for them all
function save() { clearTimeout(timer); timer = null; const id = C.id;
  saving = saving.then(async () => { const c = await api('PUT', '/v1/cards/' + id, { title: C.title, design: C.design }); if (C && C.id === id) { C.left_out = c.left_out; say(); msg.textContent = ''; } }).catch(e => { msg.textContent = 'Not saved: ' + e.message; });
  return saving.then(look); }
const settle = () => timer ? save() : saving;
const say = () => { $('left').textContent = (C.left_out || []).length ? 'These cannot be printed in this lettering, so they are left out: ' + C.left_out.join(' ') + ' Put them in the picture instead.' : ''; };

function field(label, input) { const l = el('label', 'f', label); l.append(input); return l; }
function area(o, k, label, max) { const t = el('textarea'); t.value = o[k]; t.maxLength = max; t.oninput = () => { o[k] = t.value; change(); }; return field(label, t); }
function choose(o, k, label, opts, then) { const s = el('select'); for (const [v, w] of opts) s.append(new Option(w, v)); s.value = o[k]; s.onchange = () => { o[k] = s.value; change(); if (then) then(); }; return field(label, s); }
function colour(o, k, label) { const i = el('input'); i.type = 'color'; i.value = o[k]; i.oninput = () => { o[k] = i.value; change(); }; return field(label, i); }
function slide(o, k, label, min, max) { const i = el('input'); i.type = 'range'; i.min = min; i.max = max; i.step = 0.02; i.value = o[k]; i.oninput = () => { o[k] = Number(i.value); change(); }; return field(label, i); }
const SIZES = [['small', 'Small'], ['medium', 'Medium'], ['large', 'Large']], pair = (...x) => { const d = el('div', 'pair'); d.append(...x); return d; };
function paintEditor() { const e = $('ed'), d = C.design, fonts = Object.entries(D.fonts); e.replaceChildren(); say();
  if (face === 'front') {
    const f = el('input'); f.type = 'file'; f.accept = 'image/jpeg,image/png,image/webp,image/heic,image/heif,.heic,.heif'; f.hidden = true;
    f.onchange = () => { const x = f.files[0]; f.value = ''; addPicture(x); };
    const r = el('div', 'row'); r.append(f, button(C.has_picture ? 'Another picture' : 'Choose a picture', () => f.click(), C.has_picture ? null : 'primary'));
    if (C.has_picture) r.append(button('Take it off', async () => { try { await settle(); await api('DELETE', '/v1/cards/' + C.id + '/picture'); C.has_picture = false; paintEditor(); look(); } catch (er) { msg.textContent = er.message; } }));
    const found = el('div'); if (D.photos) r.append(button('From PhotoPrism', () => photoprism(found)));
    e.append(r, found, el('p', 'dim small', 'Or drop a picture here, or paste one. An iPhone\u2019s photos (HEIC) are fine.'));
    if (C.has_picture) e.append(choose(d.picture, 'fill', 'The picture', [['full', 'Fills the front'], ['frame', 'White border, words beneath']], paintEditor), pair(slide(d.picture, 'zoom', 'Closer', 1, 4), slide(d.picture, 'x', 'Left or right', -1, 1), slide(d.picture, 'y', 'Up or down', -1, 1)));
    else e.append(colour(d, 'background', 'Colour of the front'));
    e.append(area(d.front, 'text', 'Words on the front', 300), pair(choose(d.front, 'font', 'Lettering', fonts), choose(d.front, 'size', 'Size', SIZES), colour(d.front, 'colour', 'Colour')));
    if (!(C.has_picture && d.picture.fill === 'frame')) { const p = [choose(d.front, 'where', 'Where', [['top', 'Top'], ['middle', 'Middle'], ['bottom', 'Bottom']])];
      if (C.has_picture) p.push(choose(d.front, 'look', 'Stand out from the picture', [['outline', 'With an outline'], ['panel', 'On a panel'], ['plain', 'Just the words']])); e.append(pair(...p)); }
  } else if (face === 'inside') { const i = d.inside;
    const set = el('div'); for (const [v, t, w] of [['blank', 'Leave it blank', 'To write in by hand.'], ['insert', 'Plain-paper insert', 'Words printed on plain paper, cut a little smaller and glued in at the fold. Works with any photo paper.'],
      ['print', 'Print on the back', 'Needs paper made for printing on both sides, such as double-sided matte. Glossy photo paper takes ink on one side only.']]) {
      const l = el('label', 'how'), r = el('input'), b = el('div'); r.type = 'radio'; r.name = 'how'; r.checked = i.how === v; r.onchange = () => { i.how = v; change(); paintEditor(); paintPrint(); }; b.append(el('b', null, t), el('div', 'dim small', w)); l.append(r, b); set.append(l); }
    e.append(set);
    if (i.how !== 'blank') e.append(area(i, 'right', 'Words on the right', 1500), area(i, 'left', 'Words on the left (optional)', 1500), pair(choose(i, 'font', 'Lettering', fonts), choose(i, 'size', 'Size', SIZES), colour(i, 'colour', 'Colour')));
  } else if (face === 'envelope') { const v = d.envelope, l = el('label', 'how'), c = el('input'), t = el('div'); c.type = 'checkbox'; c.checked = v.want; c.onchange = () => { v.want = c.checked; change(); paintPrint(); };
    t.append(el('b', null, 'Print an envelope too'), el('div', 'dim small', 'One sheet of ordinary A4 paper, cut, folded and glued to fit this card.')); l.append(c, t);
    e.append(l, area(v, 'to', 'Name and address (empty: to write by hand)', 300), area(v, 'sender', 'From, small on the back (optional)', 200), pair(choose(v, 'font', 'Lettering', fonts), colour(v, 'colour', 'Colour')));
  } else e.append(area(d, 'back', 'A few small words on the back (optional)', 200));
  if (face === 'front') { const t = el('input'); t.value = C.title; t.maxLength = 120; t.oninput = () => { if (t.value.trim()) { C.title = t.value; change(); } }; e.append(pair(field('Name of this card', t), choose(d, 'size', 'Card size', Object.entries(D.sizes)))); }
}

// photos from PhotoPrism: of whoever's card it is to start with, then of anyone, or by any words
async function photoprism(box) { const id = C.id, w = el('div', 'find'), f = el('form'), q = el('input'), dl = el('datalist'), say = el('p', 'dim small'), pick_ = el('div', 'pick'), more = el('div', 'row');
  let people = [], person = '', words = '', next = 0, n = 0;
  q.placeholder = 'A name, or words such as beach'; q.setAttribute('aria-label', 'Search PhotoPrism'); q.setAttribute('list', 'ppeople'); q.autocomplete = 'off'; dl.id = 'ppeople'; say.setAttribute('role', 'status');
  const b = el('button', null, 'Search'); f.append(q, b, dl); w.append(f, say, pick_, more); box.replaceChildren(w);
  f.onsubmit = e => { e.preventDefault(); const t = q.value.trim(); person = people.find(p => p.toLowerCase() === t.toLowerCase()) || ''; words = person ? '' : t; go(0, false); };
  async function go(offset, first) { const mine = ++n; say.textContent = 'Looking in PhotoPrism…'; if (!offset) pick_.replaceChildren(); more.replaceChildren();
    let r; try { r = await api('GET', '/v1/cards/photos?offset=' + offset + '&person=' + encodeURIComponent(person) + '&words=' + encodeURIComponent(words) + (first ? '&card=' + id : '')); } catch (e) { if (mine === n) say.textContent = e.message; return; }
    if (mine !== n || !C || C.id !== id) return;
    if (r.people.length) { people = r.people; dl.replaceChildren(...people.map(p => { const o = el('option'); o.value = p; return o; })); }
    if (first) { person = r.person; if (person) q.value = person; }
    if (r.maybe.length) { say.textContent = 'Which ' + r.name + '?'; const c = el('div', 'row'); c.append(...r.maybe.map(p => button(p, () => { c.remove(); person = p; words = ''; q.value = p; go(0, false); }))); say.after(c); return; }
    for (const p of r.photos) { const t = el('button'), i = el('img'); t.type = 'button'; t.title = [p.title, p.taken].filter(Boolean).join(', '); i.alt = t.title || 'A photo'; t.append(i); t.onclick = () => take(p, t); pick_.append(t); thumb(p.hash, i); }
    say.textContent = pick_.children.length ? (person ? 'Photos of ' + person + ', newest first. ' : 'Newest first. ') + 'Choose one.' : person || words ? 'Nothing found. PhotoPrism knows people only by the names given to their faces there.'
      : first && r.name ? 'PhotoPrism has nobody called ' + r.name + '. Search for another name or some words.' : 'Nothing found.';
    next = r.next; if (next != null) more.append(button('More', () => go(next, false))); }
  async function thumb(h, i) { try { const u = URL.createObjectURL(await (await raw('GET', '/v1/cards/photos/' + h)).blob()); i.onload = () => URL.revokeObjectURL(u); i.src = u; } catch (e) { i.parentNode.remove(); } }
  async function take(p, t) { t.disabled = true; say.textContent = 'Adding it…'; try { await settle(); const c = await api('POST', '/v1/cards/' + id + '/photo', { hash: p.hash, person }); if (!C || C.id !== id) return; C.has_picture = c.has_picture; Object.assign(C.design.picture, { zoom: 1, x: 0, y: 0 }); await save(); pick('front'); } catch (e) { t.disabled = false; say.textContent = e.message; } }
  go(0, true); }
async function addPicture(x) { if (!x || !C) return; msg.textContent = 'Adding the picture…'; let data;
  try { data = await x.arrayBuffer(); if (!data.byteLength) throw new Error(); } catch (e) { msg.textContent = 'That file could not be opened. If it is kept in OneDrive or iCloud, open it once so it is on this computer, then try again.'; return; }
  try { await settle(); const c = await (await raw('POST', '/v1/cards/' + C.id + '/picture', data, 'application/octet-stream')).json(); C.has_picture = c.has_picture; Object.assign(C.design.picture, { zoom: 1, x: 0, y: 0 }); await save(); msg.textContent = ''; pick('front'); } catch (e) { msg.textContent = e.message; } }
const hasFile = e => e.dataTransfer && [...e.dataTransfer.types].includes('Files');
document.addEventListener('dragover', e => { if (C && hasFile(e)) { e.preventDefault(); $('one').classList.add('over'); } });
document.addEventListener('dragleave', e => { if (!e.relatedTarget) $('one').classList.remove('over'); });
document.addEventListener('drop', e => { if (C && hasFile(e)) { e.preventDefault(); $('one').classList.remove('over'); addPicture(e.dataTransfer.files[0]); } });
document.addEventListener('paste', e => { const f = C && e.clipboardData && e.clipboardData.files[0]; if (f) { e.preventDefault(); addPicture(f); } });

/* ---- printing ---- */
function turning() { // the sheet turned over like a page of a book
  const n = 'http://www.w3.org/2000/svg', s = document.createElementNS(n, 'svg'); s.setAttribute('viewBox', '0 0 300 92'); s.setAttribute('class', 'turn'); s.setAttribute('width', '300'); s.setAttribute('role', 'img'); s.setAttribute('aria-label', 'Turn the sheet over sideways, like a page of a book: the top stays at the top');
  const add = (t, a, w) => { const x = document.createElementNS(n, t); for (const k in a) x.setAttribute(k, a[k]); if (w) x.textContent = w; s.append(x); };
  const ink = { stroke: 'currentColor', fill: 'none', 'stroke-width': 1.6 }, txt = { fill: 'currentColor', 'font-size': 11, 'text-anchor': 'middle' };
  for (const [x, w] of [[4, 'outside'], [196, 'blank side']]) { add('rect', { x, y: 12, width: 100, height: 70, rx: 2, ...ink }); add('text', { x: x + 50, y: 26, ...txt }, 'top'); add('text', { x: x + 50, y: 54, ...txt }, w); }
  add('path', { d: 'M114 58 C 130 26, 168 26, 184 54', ...ink }); add('path', { d: 'M185 42 L185 56 L172 52', ...ink }); return s; }
async function pdf(path, name, out) {
  out.textContent = 'Making the PDF…';
  try { await settle(); const b = await (await raw('GET', path)).blob(), f = new File([b], name + '.pdf', { type: 'application/pdf' });
    if (/iPhone|iPad|Android/.test(navigator.userAgent) && navigator.canShare && navigator.canShare({ files: [f] })) {
      const go = button('Share or print the PDF', async () => { try { await navigator.share({ files: [f] }); } catch (e) {} }, 'primary'); out.replaceChildren('Ready. ', go); return; }
    const u = URL.createObjectURL(b), a = el('a'); a.href = u; a.download = f.name; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(u), 60000); out.textContent = 'Saved. Print it at actual size (100%), not "fit to page".';
  } catch (e) { out.textContent = e.message; } }
async function send(path, body, out, b) {
  b.disabled = true; out.textContent = 'Sending to the printer…';
  try { await settle(); const r = await api('POST', path, body); out.textContent = 'Sent. Waiting for the printer…';
    for (let i = 0; i < 150; i++) { await new Promise(x => setTimeout(x, 3000)); const s = await api('GET', '/v1/cards/printing/' + r.job); const why = s.why.length ? ' (' + s.why.join(', ') + ')' : '';
      if (s.state === 'printed' || s.state === 'gone') { out.textContent = 'Printed.' + (r.exact ? '' : ' This printer sizes pages itself: check the card with a ruler.'); break; }
      if (s.state === 'failed' || s.state === 'cancelled') { out.textContent = 'It did not print: ' + s.state + why + '.'; break; }
      out.textContent = (s.state === 'printing' ? 'Printing…' : 'The printer says: ' + s.state) + why; }
  } catch (e) { out.textContent = e.message; } b.disabled = false; }
const PAPER = { 'stationery': 'Plain paper', 'photographic': 'Photo paper', 'photographic-glossy': 'Glossy photo paper', 'photographic-high-gloss': 'High gloss photo paper', 'photographic-semi-gloss': 'Semi-gloss photo paper', 'photographic-matte': 'Matte photo paper', 'photographic-satin': 'Satin photo paper', 'cardstock': 'Card', 'auto': 'Whatever is loaded', 'stationery-heavyweight': 'Heavy paper', 'stationery-coated': 'Coated paper', 'stationery-inkjet': 'Inkjet paper' };
const named = (k, m) => m[k] || k.replace(/^com\.epson-/, '').replace(/[-_]/g, ' ').replace(/^./, c => c.toUpperCase());
function keepSet(k, label, opts, names) { const s = el('select'); s.append(new Option('The printer decides', '')); for (const o of opts) s.append(new Option(named(o, names), o)); s.value = opts.includes(D.settings[k]) ? D.settings[k] : '';
  s.onchange = async () => { try { D.settings = (await api('PUT', '/v1/cards/settings', { [k]: s.value })).settings; } catch (e) { msg.textContent = e.message; } }; return field(label, s); }
function paintPrint() { const b = $('print'), how = C.design.inside.how, out = el('div', 'dim small'); b.replaceChildren(); out.setAttribute('role', 'status');
  const r = el('div', 'row'); r.append(button('Get the PDF', () => pdf('/v1/cards/' + C.id + '/pdf', C.title, out), 'primary'));
  if (D.printer) r.append(button('Print from here', async () => { out.textContent = 'Asking the printer…'; try { P = await api('GET', '/v1/cards/printer'); out.textContent = ''; here(); } catch (e) { out.textContent = e.message; } }));
  if (!C.design.envelope.want) r.append(button('Add an envelope', () => { C.design.envelope.want = true; save(); paintPrint(); pick('envelope'); $('one').scrollIntoView(); }));
  const byMachine = D.settings.cut === 'machine', cs = el('select'); cs.append(new Option('By hand: marks to cut along', 'hand'), new Option('By machine: a solid border (ScanNCut and the like)', 'machine')); cs.value = D.settings.cut;
  cs.onchange = async () => { try { D.settings = (await api('PUT', '/v1/cards/settings', { cut: cs.value })).settings; paintPrint(); } catch (e) { msg.textContent = e.message; } };
  const cf = field('How will you cut it?', cs); cf.className = 'f cutby';
  b.append(el('p', 'dim', 'A4, at actual size. ' + (byMachine ? 'A solid border is printed for the machine to scan and cut round (Direct Cut on a ScanNCut). Its outer edge is the size of the card; set the machine to cut slightly inside to lose the line.' : 'The red marks show where to cut; the dashed mark is the fold.')
    + (D.printer ? '' : ' To print from here, give the printer\u2019s address in Settings.')), cf, r, out);
  const h = el('div'); h.id = 'here'; b.append(h); if (P) here();
  function here() { h.replaceChildren(); const why = P.why.length ? ' (' + P.why.join(', ') + ')' : ''; h.append(el('p', null, P.name + ': ' + P.state + why + '.'));
    h.append(pair(keepSet('paper', 'Paper for the card', P.media_types, PAPER), keepSet('source', 'Tray for the card', P.sources, { auto: 'Whichever has it', rear: 'Rear slot', 'by-pass-tray': 'Rear slot', main: 'Main tray', alternate: 'Second tray', 'tray-1': 'Tray 1', 'tray-2': 'Tray 2', photo: 'Photo tray' })));
    const steps = el('ol', 'steps'), step = (words, label, body, pic) => { const l = el('li'), o = el('div', 'dim small'); o.setAttribute('role', 'status'); l.append(el('div', null, words)); if (pic) l.append(turning()); const bt = button(label, () => send(body.side ? '/v1/cards/test' : '/v1/cards/' + C.id + '/print', body, o, bt)); l.append(bt, o); return l; };
    steps.append(step('Load one sheet of the card\u2019s paper, printing side as your printer needs it.', 'Print the outside', { part: 'outside' }));
    if (how === 'insert') steps.append(step('Load a sheet of plain paper.', 'Print the insert', { part: 'insert' }));
    if (how === 'print') steps.append(step('Let the ink dry for a few minutes. Turn the sheet over sideways, like a page of a book, and load it again.', 'Print the inside', { part: 'inside' }, true));
    steps.append(el('li', null, (byMachine ? 'Scan and cut round the solid border. Fold in half, edge to edge, with a blunt edge to crease it.' : 'Cut at the red marks with a ruler and a craft knife, score the fold with a blunt edge, then fold.') + (how === 'insert' ? ' Cut and fold the insert, and glue it in along the fold.' : '')));
    if (C.design.envelope.want) { steps.append(step('For the envelope, load a sheet of plain paper.', 'Print the envelope', { part: 'envelope' }), el('li', null, (byMachine ? 'Scan and cut round the solid line.' : 'Cut along the solid line.') + ' Fold back along the dashes so the words stay outside: the two tabs first, then the back. Glue the tabs to the back. The flap closes it.')); }
    h.append(steps);
    if (how === 'print') h.append(testing(step)); }
}
function testing(step) { // once for a printer: which way up its second side comes out, and how far out
  const d = el('details'), s = D.settings, o = el('p', 'dim small'), st = el('ol', 'steps'); o.setAttribute('role', 'status'); d.append(el('summary', null, 'First time? Try it on plain paper'));
  st.append(step('Load one sheet of plain paper.', 'Print side 1', { side: 1 }), step('Turn it over sideways, like a page of a book, and load it again.', 'Print side 2', { side: 2 }, true));
  const l = el('li'), put = async (v, w) => { try { D.settings = (await api('PUT', '/v1/cards/settings', v)).settings; o.textContent = w; } catch (e) { o.textContent = e.message; } };
  l.append(el('div', null, 'Hold it up to the light. Is "TOP" at the same end on both sides?')); const r = el('div', 'row'); r.append(button('Yes', () => put({ turn: D.settings.turn }, 'Good: nothing to change.')), button('No, opposite ends', () => put({ turn: !D.settings.turn }, 'Saved: the inside is now printed the other way up. Print the two sides again to check.'))); l.append(r); st.append(l);
  const m = el('li'), num = (k, w) => { const i = el('input'); i.type = 'number'; i.step = 0.5; i.min = -10; i.max = 10; i.value = s[k]; i.onchange = () => put({ [k]: Number(i.value) || 0 }, 'Saved.'); return field(w, i); };
  m.append(el('div', null, 'If the small rulers in the middle do not line up, move the inside by the difference (mm).'), pair(num('dx', 'Right'), num('dy', 'Down'))); st.append(m); d.append(st, o); return d; }

$('back').onclick = async () => { await settle(); C = null; history.replaceState(null, '', '/cards'); load(); };
$('blank').onclick = () => start(null);
$('ssave').onclick = async () => { try { D.settings = (await api('PUT', '/v1/cards/settings', { days: Number($('days').value), size: $('size').value, printer: $('printer').value.trim() })).settings; $('smsg').textContent = 'Saved.'; } catch (e) { $('smsg').textContent = e.message; } };
$('ptest').onclick = async () => { $('smsg').textContent = 'Asking…'; try { const p = await api('GET', '/v1/cards/printer'); $('smsg').textContent = p.name + ' at ' + p.address + ': ' + p.state + (p.why.length ? ' (' + p.why.join(', ') + ')' : '') + '.'; } catch (e) { $('smsg').textContent = e.message; } };
$('ppsave').onclick = async () => { const u = $('ppurl').value.trim(), t = $('pptok').value.trim(), m = $('ppmsg'); m.textContent = 'Asking PhotoPrism…';
  try { if (u) await api('PUT', '/v1/settings/keys/photoprism_url', { value: u }); if (t) await api('PUT', '/v1/settings/keys/photoprism_token', { value: t }); $('pptok').value = '';
    const r = await api('GET', '/v1/cards/photoprism'); m.textContent = r.message + '.'; } catch (e) { m.textContent = e.message; } };
$('auth').onsubmit = e => { e.preventDefault(); try { sessionStorage.setItem('wa_token', tok.value); } catch (x) {} go(); };
async function go() { await load(); const id = Number(new URLSearchParams(location.search).get('id')); if (D && id) open_(id); }
go();
</script></body></html>
"""
