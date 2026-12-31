"""The Nutrition page (Food): the week's planned meals a day at a time, and one recipe with how each ingredient was
counted. The page holds no data; it calls /v1/nutrition. Names from KitchenOwl are put on the page as text."""

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant nutrition</title>
<style>
/*BASE_CSS*/
.days { display: grid; gap: 8px; grid-template-columns: repeat(7, minmax(0, 1fr)); }
.day { border: 1px solid var(--line); border-radius: 10px; padding: 8px; min-width: 0; font-size: 14px; }
.day h3 { margin: 0 0 4px; font-size: 13px; color: var(--dim); } .day .n { font-size: 16px; font-weight: 600; } .day.none { opacity: .65; }
.day button.link { display: block; text-align: left; padding: 3px 0; overflow-wrap: anywhere; white-space: normal; }
@media (max-width: 900px) { .days { grid-template-columns: 1fr; } .day { display: grid; grid-template-columns: 7em 1fr auto; gap: 2px 10px; align-items: baseline; }
  .day h3 { margin: 0; } .day .meals { grid-column: 2; grid-row: 1; } .day .n { grid-column: 3; grid-row: 1; font-size: 15px; } }
.nut { width: 100%; border-collapse: collapse; } .nut th, .nut td { text-align: right; padding: 5px 0 5px 10px; border-bottom: 1px solid var(--line); font-variant-numeric: tabular-nums; }
.nut th:first-child, .nut td:first-child { text-align: left; padding-left: 0; } .nut .sub td:first-child { padding-left: 14px; color: var(--dim); }
.nut .pct { width: 30%; } .nut .pct span { display: block; height: 8px; border-radius: 4px; background: var(--accent); max-width: 100%; }
.nut thead th { font-size: 13px; color: var(--dim); font-weight: 400; }
.ingr { list-style: none; margin: 0; padding: 0; } .ingr > li { padding: 8px 0; border-bottom: 1px solid var(--line); }
.ingr .top { display: flex; gap: 8px; justify-content: space-between; align-items: baseline; flex-wrap: wrap; } .ingr .need { color: var(--bad); }
.fix { margin: 8px 0; padding: 10px; border: 1px solid var(--line); border-radius: 10px; } .fix h4 { margin: 10px 0 4px; } .fix h4:first-child { margin-top: 0; }
.found button { display: block; width: 100%; text-align: left; margin: 4px 0; white-space: normal; }
.own { display: grid; gap: 8px; grid-template-columns: repeat(auto-fill, minmax(100px, 1fr)); } .own label { font-size: 13px; display: grid; gap: 2px; } .own input { width: 100%; box-sizing: border-box; }
</style></head><body><main>
<!--NAV-->
<h1>Nutrition</h1>
<form id="auth" class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button class="primary">Load</button></form>
<p id="msg" class="err"></p>
<div class="card" id="wait" hidden><p id="waitsay"></p><button type="button" id="loadnow">Get the food tables now</button></div>

<div class="card" id="week" hidden><h2>Planned meals</h2>
<p class="dim">One serving of each meal on KitchenOwl's planner. Breakfasts, packed lunches and snacks are not in it.</p>
<div class="row"><button type="button" id="prev">Earlier</button> <b id="range"></b> <button type="button" id="next">Later</button>
  <a id="planner" target="_blank" rel="noopener" hidden>Plan in KitchenOwl</a></div>
<p id="wmsg" class="err"></p>
<div class="days" id="days"></div>
<div id="avg"></div></div>

<div class="card" id="rcard" hidden><h2>A recipe</h2>
<div class="row"><input id="q" list="names" placeholder="Search your recipes" aria-label="Search your recipes" autocomplete="off"><datalist id="names"></datalist></div>
<p id="rmsg" class="err"></p>
<div id="recipe"></div></div>

<details class="dim"><summary>Where the figures come from</summary>
<p>McCance and Widdowson's The Composition of Foods Integrated Dataset, kept on your own server: contains public sector information licensed under the
<a href="https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/" target="_blank" rel="noopener">Open Government Licence v3.0</a>.
They are estimates: foods vary, some fat stays in the pan, and carbohydrate reads a little higher than on a packet. The guide is an
adult's daily reference intake, as on food labels (fibre: the UK's 30 g). It is not a target, and does not suit children.</p></details>
</main>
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
const ROWS = [['kcal', 'Energy', 'kcal'], ['fat', 'Fat', 'g'], ['saturates', 'of which saturates', 'g'], ['carbs', 'Carbohydrate', 'g'], ['sugars', 'of which sugars', 'g'],
  ['fibre', 'Fibre', 'g'], ['protein', 'Protein', 'g'], ['salt', 'Salt', 'g']];
let all = null, cur = null, from = new Date(), fixing = null;
const iso = d => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const day = (s, o) => new Date(s + 'T12:00').toLocaleDateString('en-GB', o || { weekday: 'short', day: 'numeric', month: 'short' });
const show = (v, u) => v.toLocaleString('en-GB') + ' ' + u;

function table(cols, guide, unknown) {
  const t = el('table', 'nut'), h = el('tr'); h.append(el('th', null, ''), ...cols.map(c => el('th', null, c[0])), el('th', 'pct', 'of an adult\\u2019s day'));
  const th = el('thead'), tb = el('tbody'); th.append(h);
  for (const [k, label, u] of ROWS) {
    const tr = el('tr', label.startsWith('of') ? 'sub' : ''); tr.append(el('td', null, label + (unknown && unknown[k] ? ' *' : '')));
    cols.forEach(c => tr.append(el('td', null, show(c[1][k], u))));
    const pc = Math.round(cols[0][1][k] / guide[k] * 100), td = el('td', 'pct'), b = el('span'); b.style.width = Math.min(100, pc) + '%'; td.append(pc + '%', b); tr.append(td); tb.append(tr);
  }
  t.append(th, tb); return t;
}

async function load() {
  all = await api('GET', '/v1/nutrition'); try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  const ready = all.foods > 0; $('wait').hidden = ready; $('week').hidden = $('rcard').hidden = !ready;
  if (!ready) { $('waitsay').textContent = all.error ? 'The food tables could not be fetched: ' + all.error + '. It tries again every hour.' : 'The UK food tables are being fetched from GOV.UK. This takes a few minutes the first time.'; return; }
  if (all.kitchenowl) { msg.textContent = all.kitchenowl; $('week').hidden = $('rcard').hidden = true; return; }
  $('names').replaceChildren(...all.recipes.map(r => { const o = el('option'); o.value = r.name; return o; }));
  await guard(week, $('wmsg'));
}

async function week() {
  const w = await api('GET', '/v1/nutrition/week?start=' + iso(from));
  $('range').textContent = day(w.days[0].date) + ' to ' + day(w.days[w.days.length - 1].date);
  $('planner').hidden = !w.planner; if (w.planner) $('planner').href = w.planner;
  $('days').replaceChildren(...w.days.map(d => {
    const c = el('div', 'day' + (d.meals.length ? '' : ' none')), ms = el('div', 'meals'); c.append(el('h3', null, day(d.date)));
    if (!d.meals.length) ms.append(el('span', 'dim', 'nothing planned'));
    for (const m of d.meals) { ms.append(button(m.name, () => openRecipe(m.id), 'link')); if (m.why) ms.append(el('div', 'dim', m.why)); }
    c.append(ms, el('div', 'n', d.total ? (d.short ? 'at least ' : '') + show(d.total.kcal, 'kcal') : '')); return c;
  }));
  const a = $('avg'); a.replaceChildren(); if (!w.average) return;
  a.append(el('h3', null, 'Average of the ' + (w.days_with_meals === 1 ? 'one day' : w.days_with_meals + ' days') + ' with a meal planned'), table([['a day', w.average]], w.guide));
  if (w.short) a.append(el('p', 'dim', 'Some ingredients are not counted, so the true figures are higher. Open a meal to fix them.'));
}

async function openRecipe(id) { await guard(async () => { fixing = null; draw(await api('GET', '/v1/nutrition/recipe/' + id)); $('rcard').scrollIntoView({ behavior: 'smooth' }); }, $('rmsg')); }
const NEED = { food: 'Which food is it?', weight: 'What does one weigh?', amount: 'No amount in the recipe' };
function draw(r) {
  cur = r; $('q').value = r.name; const box = $('recipe'); box.replaceChildren(el('h3', null, r.name));
  box.append(el('p', null, 'Covers ' + r.counted + ' of ' + r.of + ' ingredients.' + (r.missing.length ? ' Not counted: ' + r.missing.join(', ') + '.' : '')));
  if (r.serving) box.append(table([['a serving', r.serving], ['all ' + r.servings, r.total]], all.guide, r.unknown));
  else if (!r.servings) box.append(el('p', 'err', 'KitchenOwl has no number of servings for this recipe: set it there to see a serving.'), ...(r.counted ? [table([['the whole recipe', r.total]], all.guide, r.unknown)] : []));
  const un = Object.entries(r.unknown); if (un.length) box.append(el('p', 'dim', '* Not known for some: ' + un.map(([k, v]) => ROWS.find(x => x[0] === k)[1].replace('of which ', '') + ' of ' + v.join(', ')).join('; ') + '.'));
  if (r.to_confirm) { const p = el('div', 'row'); p.append(button('These matches are right', () => guard(async () => { draw(await api('POST', '/v1/nutrition/recipe/' + r.id + '/confirm')); }, $('rmsg'))),
    el('span', 'dim', r.to_confirm + (r.to_confirm === 1 ? ' food was' : ' foods were') + ' matched by name. Tap one to change it.')); box.append(p); }
  const ul = el('ul', 'ingr'), order = i => i.state in NEED ? 0 : 1;
  for (const i of [...r.ingredients].sort((a, b) => order(a) - order(b))) {
    const li = el('li'), top = el('div', 'top'); top.append(button(i.name, () => { fixing = fixing === i.name ? null : i.name; draw(cur); }, 'link'), el('span', 'dim', i.amount + (i.grams != null && i.how !== i.amount ? ' = ' + i.grams + ' g' : '')));
    li.append(top);
    const say = i.state in NEED ? (i.state === 'weight' && !i.food ? 'What does one weigh, and which food is it?' : NEED[i.state]) + (i.note ? ' (' + i.note + ')' : '') : i.state === 'small' ? 'too little to matter' : i.state === 'left out' ? 'left out' + (i.note ? ' (' + i.note + ')' : '')
      : i.food.name + (i.sure ? '' : ' (matched by name)') + (i.typical ? ', at a typical weight' : '') + ': ' + show(Math.round(i.values.kcal), 'kcal');
    li.append(el('div', i.state in NEED ? 'need' : 'dim', say)); if (fixing === i.name) li.append(fixer(i)); ul.append(li);
  }
  box.append(ul);
}

// what an ingredient is: a food in the tables, the packet's figures, what one weighs, or left out; kept for every recipe
function fixer(i) {
  const box = el('div', 'fix'), out = el('p', 'err'), each = el('input'); each.type = 'number'; each.min = 0.1; each.step = 'any'; each.value = i.grams_each || ''; each.placeholder = 'grams'; each.setAttribute('aria-label', 'What one weighs, in grams');
  const put = b => guard(async () => { await api('PUT', '/v1/nutrition/choice', { name: i.name, grams_each: each.value ? Number(each.value) : null, ...b }); fixing = null; draw(await api('GET', '/v1/nutrition/recipe/' + cur.id)); guard(week, $('wmsg')); }, out);
  const count = i.state === 'weight' || i.grams_each || i.typical;
  if (count) { const row = el('div', 'row'); row.append(each, button('Save', () => put(i.sure && i.food && i.food.code ? { code: i.food.code } : {}))); box.append(el('h4', null, 'What one weighs (' + i.amount + ')'), row); }
  const s = el('input'), found = el('div', 'found'); s.value = i.name; s.setAttribute('aria-label', 'Search the food tables');
  const look = () => guard(async () => { const r = await api('GET', '/v1/nutrition/foods?q=' + encodeURIComponent(s.value)); found.replaceChildren(...r.foods.map(f => button(f.name + (f.kcal == null ? ' (energy not known)' : ' (' + show(Math.round(f.kcal), 'kcal per 100 g') + ')'), () => put({ code: f.code }))));
    if (!r.foods.length) found.append(el('p', 'dim', 'Nothing like that in the tables.')); }, out);
  s.onkeydown = e => { if (e.key === 'Enter') { e.preventDefault(); look(); } };
  const row = el('div', 'row'); row.append(s, button('Search', look)); box.append(el('h4', null, 'Choose the food'), row, found);
  const det = el('details'), g = el('div', 'own'), inp = {}; det.append(el('summary', null, 'Or type the packet\\u2019s figures, per 100 g'));
  for (const [k, label, u] of ROWS) { const l = el('label', null, label.replace('of which ', '') + ' (' + u + ')'); inp[k] = el('input'); inp[k].type = 'number'; inp[k].min = 0; inp[k].step = 'any'; l.append(inp[k]); g.append(l); }
  det.append(g, button('Save these', () => { const own = {}; for (const k in inp) own[k] = inp[k].value === '' ? null : Number(inp[k].value); if (own.kcal == null) { out.textContent = 'Give at least the energy (kcal).'; return; } put({ own }); }, 'primary')); box.append(det);
  const last = el('div', 'row'); last.append(button('Leave it out', () => put({ leave_out: true })));
  if (i.sure || i.grams_each) last.append(button('Forget my choice', () => guard(async () => { await api('DELETE', '/v1/nutrition/choice?name=' + encodeURIComponent(i.name)); fixing = null; draw(await api('GET', '/v1/nutrition/recipe/' + cur.id)); guard(week, $('wmsg')); }, out)));
  box.append(last, el('p', 'dim', 'Kept for every recipe with ' + i.name + '.'), out); if (i.state === 'food') look(); return box;
}

$('q').onchange = () => { const r = all.recipes.find(x => x.name.toLowerCase() === $('q').value.trim().toLowerCase()) || all.recipes.find(x => x.name.toLowerCase().includes($('q').value.trim().toLowerCase())); if (r) openRecipe(r.id); else $('rmsg').textContent = 'No recipe like that in KitchenOwl.'; };
$('q').onfocus = () => $('q').select();
const move = n => () => { from = new Date(from.getTime() + n * 86400000); guard(week, $('wmsg')); };
$('prev').onclick = move(-7); $('next').onclick = move(7);
$('loadnow').onclick = () => guard(async () => { $('waitsay').textContent = 'Fetching the food tables\\u2026'; await api('POST', '/v1/nutrition/load'); await load(); }, msg);
$('auth').onsubmit = e => { e.preventDefault(); guard(load, msg); };
guard(async () => { await load(); const want = new URLSearchParams(location.search).get('recipe'); if (want && all.foods) await openRecipe(Number(want)); }, msg);
</script></body></html>"""
