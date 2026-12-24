"""The Menus page (Home and life), laid out like KitchenOwl: a menu's courses as rows of dish cards, each a KitchenOwl
recipe at the servings the guests need; and its menu card and cooking schedule, to print or save as PDF. The pages
hold no data; they call /v1/menus. What comes from KitchenOwl is put on the page as text."""

_HEAD = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant menus</title>
<style>
/*BASE_CSS*/
.tiles { display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); }
.tile { border-radius: 14px; padding: 12px; background: var(--good); color: var(--card); min-height: 92px; display: flex;
  flex-direction: column; justify-content: space-between; gap: 6px; }
.tile.side { background: var(--chip); color: var(--ink); }
.tile .n { font-weight: 600; } .tile .s { font-size: 13px; opacity: .9; }
.tile select, .tile input:not([type=checkbox]), .tile button { font-size: 12px; padding: 2px 6px; max-width: 100%; color: var(--ink);
  background: var(--card); border-radius: 8px; }
.tile label { display: inline-flex; gap: 4px; align-items: center; } label.tick { display: inline-flex; gap: 6px; align-items: center; }
.tile .acts { display: flex; flex-wrap: wrap; gap: 4px; align-items: center; }
.course { margin: 14px 0; } .course h3 { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin: 6px 0; }
.course h3 input.name { font-size: 16px; font-weight: 600; width: 12em; }
.grid { display: grid; gap: 10px 12px; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); align-items: end; }
.grid > label { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.grid > label > input, .grid > label > select { width: 100%; box-sizing: border-box; }
.pick { max-height: 320px; overflow: auto; } .pick .tile { cursor: pointer; min-height: 60px; }
.warn li { color: var(--bad); }
.menus td, .menus th { padding: 4px 10px 4px 0; text-align: left; } .menus tr { cursor: pointer; }
@media print { .app nav, .noprint, #auth { display: none !important; } body { background: none; } .card { box-shadow: none; border: 0; } }
</style></head><body><main>
<!--NAV-->
"""

PAGE = (
    _HEAD
    + """<h1>Menus</h1>
<form id="auth" class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button class="primary">Load</button></form>
<p id="msg" class="err"></p>

<div class="card" id="list"><h2>Your menus</h2>
<table class="menus"><thead><tr><th>Menu</th><th>Date</th><th>Guests</th><th>Dishes</th></tr></thead><tbody id="menus"></tbody></table>
<form id="new" class="row"><input id="ntitle" placeholder="New menu, e.g. New Year's Eve" maxlength="200" required>
<button class="primary">Make a menu</button></form></div>

<div class="card" id="edit" hidden>
<form id="mf" class="grid">
  <label>Menu <input id="title" maxlength="200" required></label>
  <label>Date <input id="on_date" type="date"></label>
  <label>First course served at <input id="serve_at" type="time" required></label>
  <label>Guests <input id="guests" type="number" min="1" max="200" required></label>
</form>
<div class="row noprint"><button id="msave" class="primary" type="button">Save</button>
  <a id="cardlink" target="_blank" rel="noopener">Menu card</a> · <a id="schedlink" target="_blank" rel="noopener">Cooking schedule</a>
  <button id="ko" type="button">Put on KitchenOwl</button> <button id="mdel" type="button">Forget this menu</button></div>
<p id="emsg" class="err"></p>
<div id="courses"></div>
<div class="card noprint"><h3>Add a dish</h3>
<div class="row"><input id="q" placeholder="Search your KitchenOwl recipes" aria-label="Search recipes">
<label>to <select id="to"></select></label> <input id="cname" placeholder="new course's name (e.g. Starter)" maxlength="80">
<label class="tick"><input type="checkbox" id="asside"> as a side (half a portion)</label></div>
<div class="tiles pick" id="pick"></div></div>
<h3>On the day</h3><div id="when" class="small"></div><ul id="warn" class="warn"></ul>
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
const PORTIONS = [[0.25, '¼'], [1 / 3, '⅓'], [0.5, '½'], [2 / 3, '⅔'], [0.75, '¾'], [1, '1'], [1.5, '1½'], [2, '2']];
let M = null, R = [];

async function loadList() {
  const tb = $('menus'); tb.replaceChildren();
  for (const m of (await api('GET', '/v1/menus')).menus) {
    const tr = el('tr'); tr.append(el('td', null, m.title), el('td', null, m.on_date || ''), el('td', null, String(m.guests)), el('td', null, String(m.dishes)));
    tr.onclick = () => guard(() => open(m.id), msg); tb.append(tr);
  }
}
function paint() {
  $('edit').hidden = false;
  for (const k of ['title', 'on_date', 'guests']) $(k).value = M[k] == null ? '' : M[k];
  $('serve_at').value = (M.serve_at || '19:30').slice(0, 5);
  $('cardlink').href = '/menus/' + M.id + '/card'; $('schedlink').href = '/menus/' + M.id + '/schedule';
  const box = $('courses'); box.replaceChildren();
  const to = $('to'); to.replaceChildren(new Option('a new course', ''));
  M.courses.forEach((c, i) => {
    to.append(new Option(c.label, String(c.id)));
    const sec = el('div', 'course'), h = el('h3'), name = el('input', 'name'); name.value = c.name || ''; name.placeholder = c.label; name.setAttribute('aria-label', 'Course name');
    name.onchange = () => guard(async () => { M = await api('PUT', '/v1/menus/' + M.id + '/courses/' + c.id, { name: name.value }); paint(); }, $('emsg'));
    const eat = el('input'); eat.type = 'number'; eat.min = 0; eat.max = 600; eat.style.width = '5em'; eat.value = c.eat_minutes; eat.setAttribute('aria-label', 'Minutes to eat it');
    eat.onchange = () => guard(async () => { M = await api('PUT', '/v1/menus/' + M.id + '/courses/' + c.id, { eat_minutes: Number(eat.value) }); paint(); }, $('emsg'));
    const served = (M.schedule.serve.find(s => s.course === c.label) || {}).at;
    h.append(name, el('span', 'dim small', (served ? 'served ' + served + ', ' : '') + 'eaten in'), eat, el('span', 'dim small', 'min'));
    if (i > 0) h.append(button('↑', () => guard(async () => { M = await api('PUT', '/v1/menus/' + M.id + '/courses/' + c.id, { move: -1 }); paint(); }, $('emsg'))));
    if (i < M.courses.length - 1) h.append(button('↓', () => guard(async () => { M = await api('PUT', '/v1/menus/' + M.id + '/courses/' + c.id, { move: 1 }); paint(); }, $('emsg'))));
    const tiles = el('div', 'tiles');
    for (const d of c.dishes) tiles.append(dishTile(d, c));
    sec.append(h, tiles); box.append(sec);
  });
  if (!M.courses.length) box.append(el('p', 'dim', 'No dishes yet: search your KitchenOwl recipes below and add one. Each new course appears as you add to it.'));
  const s = M.schedule;
  $('when').textContent = s.start ? 'Prepare ahead: ' + (s.ahead.length ? s.ahead.map(a => a.dish + ' (' + a.minutes + ' min)').join(', ') : 'nothing') + '. On the day, start at ' + s.start + '.' : '';
  const w = $('warn'); w.replaceChildren(); for (const x of s.warnings) w.append(el('li', null, x));
}
const change = (d, body) => guard(async () => { M = await api('PUT', '/v1/menus/' + M.id + '/dishes/' + d.id, body); paint(); }, $('emsg'));
function dishTile(d, c) {
  const t = el('div', 'tile' + (d.side ? ' side' : ''));
  t.append(el('div', 'n', d.name), el('div', 's', (d.side ? 'Side · ' : '') + d.servings + ' serving' + (d.servings === 1 ? '' : 's')
    + (d.prep_minutes ? ' · prep ' + d.prep_minutes + ' min' : '') + (d.cook_minutes ? ' · cook ' + d.cook_minutes + ' min' : '') + (d.oven_c ? ' · ' + d.oven_c + '°C' : '')));
  const a = el('div', 'acts');
  const p = el('select'); p.setAttribute('aria-label', 'Portion'); PORTIONS.forEach(([v, n]) => { const o = new Option(n + ' portion', String(v)); if (Math.abs(v - d.portion) < 0.01) o.selected = true; p.append(o); });
  p.onchange = () => change(d, { portion: Number(p.value) });
  const ah = el('input'); ah.type = 'checkbox'; ah.checked = d.ahead; ah.title = 'Can be prepared ahead (mise en place)'; ah.setAttribute('aria-label', 'Can be prepared ahead');
  ah.onchange = () => change(d, { ahead: ah.checked });
  const al = el('label', 'small'); al.append(ah, ' ahead');
  const oven = el('input'); oven.type = 'number'; oven.min = 0; oven.max = 300; oven.style.width = '4.5em'; oven.value = d.oven_c || ''; oven.placeholder = '°C'; oven.title = 'Oven temperature, °C';
  oven.onchange = () => change(d, { oven_c: Number(oven.value) || 0 });
  const mv = el('select'); mv.setAttribute('aria-label', 'Course'); M.courses.forEach(x => { const o = new Option(x.label, String(x.id)); if (x.id === c.id) o.selected = true; mv.append(o); });
  mv.onchange = () => change(d, { course_id: Number(mv.value) });
  a.append(p, al, oven, mv, button(d.side ? 'Make a main' : 'Make a side', () => change(d, { side: !d.side })),
    button('×', () => guard(async () => { M = await api('DELETE', '/v1/menus/' + M.id + '/dishes/' + d.id); paint(); }, $('emsg'))));
  a.lastChild.title = 'Take it off the menu'; t.append(a); return t;
}
async function open(id) { M = await api('GET', '/v1/menus/' + id); paint(); if (!R.length) await search(); history.replaceState(null, '', '/menus?id=' + id); }
async function search() {
  R = (await api('GET', '/v1/menus/recipes?q=' + encodeURIComponent($('q').value))).recipes;
  const p = $('pick'); p.replaceChildren();
  for (const r of R) { const t = el('div', 'tile'); t.append(el('div', 'n', r.name), el('div', 's', (r.yields ? 'serves ' + r.yields : '') + (r.time ? ' · ' + r.time + ' min' : '')));
    t.tabIndex = 0; t.onclick = t.onkeydown = e => { if (e.type === 'keydown' && e.key !== 'Enter') return; guard(async () => {
      const r2 = await api('POST', '/v1/menus/' + M.id + '/dishes', { recipe_id: r.id, course_id: $('to').value ? Number($('to').value) : null, course_name: $('cname').value, side: $('asside').checked });
      M = r2.menu; $('cname').value = ''; paint(); }, $('emsg')); };
    p.append(t); }
  if (!R.length) p.append(el('p', 'dim', 'No recipes found in KitchenOwl.'));
}
let timer = null; $('q').oninput = () => { clearTimeout(timer); timer = setTimeout(() => guard(search, $('emsg')), 300); };
$('auth').onsubmit = e => { e.preventDefault(); try { sessionStorage.setItem('wa_token', tok.value); } catch (x) {} guard(loadList, msg); };
$('new').onsubmit = e => { e.preventDefault(); guard(async () => { const r = await api('POST', '/v1/menus', { title: $('ntitle').value, guests: 4 }); $('ntitle').value = ''; await loadList(); await open(r.id); }, msg); };
$('msave').onclick = () => guard(async () => { M = await api('PUT', '/v1/menus/' + M.id, { title: $('title').value, on_date: $('on_date').value || null,
  serve_at: $('serve_at').value, guests: Number($('guests').value), notes: M.notes || '' }); paint(); await loadList(); }, $('emsg'));
$('ko').onclick = () => guard(async () => { if (!confirm('Put every dish on KitchenOwl\\u2019s planner for ' + (M.on_date || 'the menu\\u2019s day') + ', and their ingredients on the shopping list?')) return;
  const r = await api('POST', '/v1/menus/' + M.id + '/kitchenowl'); $('emsg').textContent = 'On KitchenOwl: ' + r.planned + ' dishes planned, ' + r.items + ' ingredients on the list.'; }, $('emsg'));
$('mdel').onclick = () => guard(async () => { if (!confirm('Forget this menu? Anything put on KitchenOwl stays.')) return; await api('DELETE', '/v1/menus/' + M.id); M = null; $('edit').hidden = true; await loadList(); }, $('emsg'));
const want = new URLSearchParams(location.search).get('id');
guard(async () => { await loadList(); if (want) await open(Number(want)); }, msg);
</script></main></body></html>"""
)

_PRINT_JS = """
const tok = (() => { try { return sessionStorage.getItem('wa_token') || ''; } catch (e) { return ''; } })();
const id = location.pathname.split('/')[2];
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
async function get() {
  const r = await fetch('/v1/menus/' + id, { headers: tok ? { Authorization: 'Bearer ' + tok } : {} });
  if (!r.ok) throw new Error('Open the Menus page first (HTTP ' + r.status + ')');
  return r.json();
}
const day = d => d ? new Date(d + 'T12:00:00').toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }) : '';
"""

CARD = (
    _HEAD.replace("<title>World Assistant menus</title>", "<title>Menu</title>")
    + """<div class="noprint row"><button class="primary" onclick="print()">Print or save as PDF</button></div>
<article class="menucard"><p id="err" class="err"></p><h1 id="title"></h1><p id="when" class="dim"></p><div id="body"></div></article>
<style>.menucard { max-width: 34em; margin: 1em auto; text-align: center; font-family: Georgia, 'Times New Roman', serif; }
.menucard h1 { font-weight: normal; font-size: 2.2em; margin-bottom: .2em; } .menucard h2 { font-variant: small-caps; letter-spacing: .12em;
font-weight: normal; margin: 1.6em 0 .4em; font-size: 1.05em; } .menucard p.dish { margin: .2em 0; font-size: 1.15em; } .menucard p.side { font-style: italic; font-size: 1em; }</style>
<script>""" + _PRINT_JS + """
get().then(m => {
  document.getElementById('title').textContent = m.title; document.getElementById('when').textContent = day(m.on_date);
  const b = document.getElementById('body');
  for (const c of m.courses) { b.append(el('h2', null, c.label)); for (const d of c.dishes) b.append(el('p', 'dish' + (d.side ? ' side' : ''), d.name)); }
}).catch(e => { document.getElementById('err').textContent = e.message; });
</script></main></body></html>"""
)

SCHEDULE = (
    _HEAD.replace("<title>World Assistant menus</title>", "<title>Cooking schedule</title>")
    + """<div class="noprint row"><button class="primary" onclick="print()">Print or save as PDF</button></div>
<p id="err" class="err"></p><h1 id="title"></h1><p id="when"></p>
<h2>Ahead (the day before, or that morning)</h2><ul id="ahead"></ul>
<h2>On the day</h2><table class="sched"><thead><tr><th>Time</th><th>Until</th><th>What</th><th>Dish</th><th>Course</th></tr></thead><tbody id="tl"></tbody></table>
<h2 id="wh">Look out for</h2><ul id="warn" class="warn"></ul>
<h2>Shopping, for the guests</h2><div id="shop" class="small"></div>
<style>.sched { border-collapse: collapse; width: 100%; } .sched td, .sched th { padding: 4px 10px 4px 0; text-align: left; border-bottom: 1px solid var(--line); }
.sched tr.serve td { font-weight: 600; } .warn li { color: var(--bad); }</style>
<script>""" + _PRINT_JS + """
get().then(m => {
  const s = m.schedule;
  document.getElementById('title').textContent = m.title + ': cooking schedule';
  document.getElementById('when').textContent = day(m.on_date) + ', ' + m.guests + ' guests. First course served ' + (s.serve[0] ? s.serve[0].at : '') + (s.start ? '; start at ' + s.start + '.' : '.');
  const a = document.getElementById('ahead');
  for (const x of s.ahead) a.append(el('li', null, x.dish + ' (' + x.course + '): ' + x.minutes + ' min of preparation'));
  if (!s.ahead.length) a.append(el('li', null, 'Nothing.'));
  const tl = document.getElementById('tl');
  for (const t of s.timeline) { const tr = el('tr', t.what === 'Serve' ? 'serve' : null);
    tr.append(el('td', null, t.at), el('td', null, t.until), el('td', null, t.what + (t.oven ? ' (' + t.oven + '°C)' : '') + (t.minutes ? ', ' + t.minutes + ' min' : '')), el('td', null, t.dish), el('td', null, t.course)); tl.append(tr); }
  const w = document.getElementById('warn'); for (const x of s.warnings) w.append(el('li', null, x));
  if (!s.warnings.length) document.getElementById('wh').hidden = true;
  const sh = document.getElementById('shop');
  for (const c of m.courses) for (const d of c.dishes) { sh.append(el('h3', null, d.name + ' (' + d.servings + ')'));
    const ul = el('ul'); for (const i of d.scaled) ul.append(el('li', null, (i.amount ? i.amount + ' ' : '') + i.name + (i.optional ? ' (optional)' : ''))); sh.append(ul); }
}).catch(e => { document.getElementById('err').textContent = e.message; });
</script></main></body></html>"""
)
