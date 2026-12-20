"""The Wishlist page: the family's KitchenOwl "Wishlist" list, looked for in Aldi's Specialbuys and the Middle of
Lidl, with when each was last seen.

The page holds no data itself; it calls /v1/wishlist. Everything from KitchenOwl and the retailers is put on the page
as text.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant wishlist</title>
<style>
/*BASE_CSS*/
.wish { border-top: 1px solid var(--line); padding: 10px 0; }
.wish:first-child { border-top: 0; }
.wish h3 { margin: 0 0 4px; font-size: 16px; display: flex; gap: 8px; align-items: baseline; flex-wrap: wrap; }
.chip { font-size: 12px; padding: 1px 8px; border-radius: 9px; background: var(--chip); white-space: nowrap; font-weight: normal; }
.chip.coming, .chip.on { background: var(--good-bg); color: var(--good); }
.seen { margin: 4px 0 0; padding: 0; list-style: none; font-size: 14px; }
.seen li { margin: 3px 0; }
.wish .row { margin-top: 6px; }
details summary { cursor: pointer; }
form.add { display: grid; gap: 8px; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); align-items: end; }
.prices { border-collapse: collapse; } .prices th, .prices td { padding: 4px 10px 4px 0; text-align: left; vertical-align: middle; }
.prices .up { color: var(--bad); } .prices .down { color: var(--good); }
.spark polyline { fill: none; stroke: var(--accent); stroke-width: 1.5; }
</style></head><body><main>
<!--NAV-->
<h1>Wishlist</h1>
<form id="auth" class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button class="primary">Load</button></form>
<p id="msg" class="err"></p>

<div class="card"><h2>Add something to look out for</h2>
<p class="dim" id="listline">The wishes are a KitchenOwl list, so anyone can add one in the KitchenOwl app, or here.</p>
<form id="add" class="add">
  <label>What <input id="name" placeholder="Kamado BBQ" maxlength="120" required></label>
  <label>Must have these words <input id="must" placeholder="kamado (optional)" maxlength="80"></label>
  <label>Up to £ <input id="max" type="number" min="1" step="0.01" placeholder="optional"></label>
  <button class="primary">Add</button>
</form>
<p class="dim">Aldi's Specialbuys and the Middle of Lidl are searched on Wednesday and Saturday evenings, before each
week's new range goes on sale, or now with <b>Check now</b>. A product counts when its name has every word of the item
(bbq also finds barbecue and grill). In KitchenOwl, an item's description can say <b>under £300</b> or
<b>must: kamado</b>, or hold a link to the product at a shop (paste it in): its price is read every morning. A price at or under yours, or the lowest yet, is a notification. Tick an item off in KitchenOwl once it is
bought. Nothing is ever bought here.</p>
<p id="amsg" class="err"></p>
<details><summary class="dim">Which KitchenOwl list</summary>
<form id="listform" class="bar"><select id="listsel"></select><button>Use this list</button></form>
<p id="lmsg" class="err"></p></details>
</div>

<div class="card"><h2>Looking out for</h2>
<div class="row"><button id="check" type="button" class="primary">Check now</button><span id="last" class="dim"></span></div>
<p id="cmsg" class="err"></p>
<div id="prices"></div>
<div id="list"><p class="dim">Loading...</p></div>
</div>

<script>
const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg');
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
function button(text, onclick, cls) { const b = el('button', cls || null, text); b.type = 'button'; b.onclick = onclick; return b; }
const money = v => v == null ? '' : '£' + Number(v).toFixed(2);
const day = s => s ? new Date(s.length === 10 ? s + 'T12:00:00' : s).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }) : '';
const shop = r => ({ aldi: 'Aldi', lidl: 'Lidl', johnlewis: 'John Lewis', pricespy: 'PriceSpy', ee: 'EE', cartridgesave: 'Cartridge Save', epson: 'Epson UK' }[r] || r);
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
async function api(method, path, body) {
  const r = await fetch(path, { method, headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined });
  if (r.status === 204) return null;
  let d = null; try { d = await r.json(); } catch (e) {}
  if (!r.ok) { let m = d && d.detail; if (Array.isArray(m)) m = m.map(x => x.msg).join('; '); throw new Error(m || ('HTTP ' + r.status)); }
  return d;
}
async function guard(fn, out) { out.textContent = ''; try { await fn(); } catch (e) { out.textContent = e.message; } }

function sighting(s) {
  const li = el('li');
  const name = s.url ? Object.assign(el('a', null, s.name), { href: s.url, target: '_blank', rel: 'noopener noreferrer' }) : el('span', null, s.name);
  li.append(el('b', null, shop(s.retailer) + ': '), name);
  if (s.price != null) li.append(' ' + money(s.price) + (s.offers ? ' (lowest of ' + s.offers + ' shops' + (s.high ? ', up to ' + money(s.high) : '') + ')' : ''));
  const when = s.status === 'coming' ? 'in store ' + day(s.on_sale) : s.status === 'on sale' ? 'on sale' + (s.on_sale ? ' since ' + day(s.on_sale) : '')
    : s.status === 'sold out' ? 'sold out' + (s.on_sale ? ' (on sale ' + day(s.on_sale) + ')' : '') : s.status === 'unavailable' ? 'out of stock' : (s.on_sale ? 'on sale ' + day(s.on_sale) : 'listed');
  li.append(el('span', 'dim', ' · ' + when + ' · seen ' + day(s.last_seen)));
  return li;
}

function wish(it) {
  const d = el('div', 'wish'), h = el('h3', null, it.name);
  if (it.now.length) h.append(el('span', 'chip ' + (it.now.some(s => s.status === 'coming') ? 'coming' : 'on'),
    it.now.some(s => s.status === 'coming') ? 'coming soon' : 'on sale now'));
  if (it.max_price) h.append(el('span', 'chip', 'up to ' + money(it.max_price)));
  if (it.best) h.append(el('span', 'chip on', 'best ' + money(it.best.price) + ' at ' + shop(it.best.retailer)));
  d.append(h);
  d.append(el('p', 'dim', it.times_seen ? 'Last seen ' + day(it.last_seen.last_seen) + ' at ' + shop(it.last_seen.retailer)
    + (it.last_on_sale ? '; last on sale ' + day(it.last_on_sale.on_sale) + (it.last_on_sale.price != null ? ' at ' + money(it.last_on_sale.price) : '') : '') + '.'
    : 'Not seen yet.'));
  if (it.now.length) { const ul = el('ul', 'seen'); it.now.forEach(s => ul.append(sighting(s))); d.append(ul); }
  if ((it.suggest || []).length) {
    const box = el('div', 'suggest'); box.append(el('p', 'dim', 'It may be one of these (from the shops’ product lists). Track one to read its price every day:'));
    it.suggest.forEach(sg => { const li = el('div', 'row'), m = el('span', 'err');
      li.append(el('b', null, sg.shop + ':'), Object.assign(el('a', null, sg.name), { href: sg.url, target: '_blank', rel: 'noopener noreferrer' }),
        button('Track this', () => guard(async () => { const r = await api('POST', '/v1/wishlist/share', { url: sg.url, name: it.name }); m.textContent = r.text; await load(); }, m)), m);
      box.append(li); });
    d.append(box);
  }
  if (it.times_seen) {
    const det = el('details'); det.append(el('summary', 'dim', 'Every time it was seen (' + it.times_seen + ')'));
    const ul = el('ul', 'seen'); det.append(ul);
    det.ontoggle = () => { if (det.open && !ul.childElementCount) guard(async () => {
      (await api('GET', '/v1/wishlist/' + encodeURIComponent(it.key) + '/seen')).seen.forEach(s => ul.append(sighting(s))); }, $('cmsg')); };
    d.append(det);
  }
  const row = el('div', 'row'), m = el('span', 'err');
  row.append(button('Check now', () => guard(async () => { show(await api('POST', '/v1/wishlist/check', { item: it.key })); }, m)),
    button('Tick off', () => { if (confirm('Tick ' + it.name + ' off the wishlist in KitchenOwl? What was seen is kept.'))
      guard(async () => { await api('DELETE', '/v1/wishlist/items/' + encodeURIComponent(it.key)); await load(); }, m); }), m);
  d.append(el('p', 'dim', 'Searches for "' + it.query + '"' + (it.must.length ? ', must have: ' + it.must.join(', ') : '')
    + (it.links && it.links.length ? ' · reads the price at ' + it.links.length + ' link' + (it.links.length > 1 ? 's' : '') : '')
    + (it.description ? ' · KitchenOwl note: ' + it.description : '')), row);
  return d;
}

function show(data) {
  const list = $('list'); list.replaceChildren();
  const sl = Object.values(data.shop_lists || {});
  if (sl.length) {
    const p = el('p', 'dim small');
    p.append('Shops’ product lists, for suggestions: ' + sl.filter(x => x.products).map(x => x.name + ' ' + x.products.toLocaleString() + ' (' + day(x.ok_at) + ')').join(', ') + '. ');
    sl.filter(x => x.error).forEach(x => p.append(el('span', x.stale || !x.ok_at ? 'err' : 'dim', x.name + ': last refresh failed: ' + x.error + '. ')));
    list.append(p);
  }
  if (!data.items.length) list.append(el('p', 'dim', 'Nothing on the wishlist yet.'));
  data.items.forEach(it => list.append(wish(it)));
  $('listline').textContent = 'The wishes are the "' + data.list.name + '" list in KitchenOwl, so anyone can add one in the KitchenOwl app, or here.';
  const l = data.last_check;
  $('last').textContent = l ? ' Last checked ' + day(l.at) + (l.errors ? ' (' + Object.values(l.errors).join('; ') + ')' : '') : ' Not checked yet.';
}
async function load() {
  try { show(await api('GET', '/v1/wishlist')); prices(await api('GET', '/v1/wishlist/prices')); } finally { await lists(); }
}

// Prices at the shops: now, the change over a week, the lowest seen, and the last 30 days as a small line
function spark(h) {
  if (!h || h.length < 2) return el('span', 'dim', '');
  const ns = 'http://www.w3.org/2000/svg', w = 90, ht = 22, ps = h.map(x => x[1]);
  const lo = Math.min(...ps), hi = Math.max(...ps), t0 = Date.parse(h[0][0]), t1 = Date.parse(h[h.length - 1][0]) || t0 + 1;
  const svg = document.createElementNS(ns, 'svg'); svg.setAttribute('width', w); svg.setAttribute('height', ht); svg.setAttribute('class', 'spark');
  const pl = document.createElementNS(ns, 'polyline');
  pl.setAttribute('points', h.map(x => ((Date.parse(x[0]) - t0) / ((t1 - t0) || 1) * (w - 2) + 1).toFixed(1) + ',' + (hi === lo ? ht / 2 : (ht - 2) - (x[1] - lo) / (hi - lo) * (ht - 4)).toFixed(1)).join(' '));
  svg.append(pl); svg.setAttribute('aria-label', '30 days: ' + money(lo) + ' to ' + money(hi));
  return svg;
}
function prices(d) {
  const box = $('prices'); box.replaceChildren();
  if (!d.rows.length) return;
  box.append(el('h2', null, 'Prices at the shops'));
  const t = el('table', 'prices'), hr = el('tr');
  ['Wish', 'Shop', 'Now', 'Week', 'Lowest', '30 days'].forEach(h => hr.append(el('th', null, h))); t.append(hr);
  d.rows.forEach(r => { const tr = el('tr');
    tr.append(el('td', null, r.wish));
    const at = el('td'); at.append(Object.assign(el('a', null, shop(r.retailer)), { href: r.url, target: '_blank', rel: 'noopener noreferrer', title: r.name }));
    if (r.offers) at.append(el('span', 'dim', ' (' + r.offers + ' shops)'));
    tr.append(at);
    const now = el('td', r.in_stock ? '' : 'dim', r.price == null ? '' : money(r.price)); if (!r.in_stock) now.append(' out of stock'); tr.append(now);
    tr.append(el('td', r.change == null ? 'dim' : r.change < 0 ? 'down' : r.change > 0 ? 'up' : 'dim',
      r.change == null ? 'new' : r.change < 0 ? '▼ ' + money(-r.change) : r.change > 0 ? '▲ ' + money(r.change) : 'no change'));
    tr.append(el('td', r.lowest != null && r.price != null && r.price <= r.lowest ? 'down' : '', r.lowest == null ? '' : money(r.lowest) + ' · ' + day(r.lowest_on)));
    const sp = el('td'); sp.append(spark(r.history)); tr.append(sp);
    t.append(tr); });
  const wrap = el('div', 'scroll'); wrap.append(t); box.append(wrap);
}
async function lists() {
  const st = await api('GET', '/v1/wishlist/settings'), sel = $('listsel'); sel.replaceChildren();
  const def = el('option', null, 'the list called "' + st.default_name + '"'); def.value = ''; sel.append(def);
  st.lists.forEach(x => { const o = el('option', null, x.name + ' (' + x.items + ')'); o.value = x.id; if (x.id === st.list_id) o.selected = true; sel.append(o); });
  if (st.problem) $('lmsg').textContent = st.problem;
}

$('auth').onsubmit = e => { e.preventDefault(); try { sessionStorage.setItem('wa_token', tok.value); } catch (x) {} guard(load, msg); };
$('add').onsubmit = e => { e.preventDefault(); guard(async () => {
  const rules = [];
  if ($('max').value) rules.push('under £' + Number($('max').value));
  if ($('must').value.trim()) rules.push('must: ' + $('must').value.trim());
  const r = await api('POST', '/v1/wishlist/items', { name: $('name').value.trim(), description: rules.join('; ') });
  $('name').value = $('must').value = $('max').value = '';
  show(r);
}, $('amsg')); };
$('check').onclick = () => guard(async () => { $('check').disabled = true;
  try { show(await api('POST', '/v1/wishlist/check')); } finally { $('check').disabled = false; } }, $('cmsg'));
$('listform').onsubmit = e => { e.preventDefault(); guard(async () => {
  await api('PUT', '/v1/wishlist/settings', { list_id: $('listsel').value ? Number($('listsel').value) : null }); await load();
}, $('lmsg')); };
guard(load, msg);
</script></main></body></html>"""

page_router = APIRouter()


@page_router.get("/wishlist", response_class=HTMLResponse, include_in_schema=False)
async def wishlist_page(request: Request) -> str:
    """The page holds no data itself; it asks for the token and calls /v1/wishlist."""
    return themed(PAGE, "wishlist", request)
