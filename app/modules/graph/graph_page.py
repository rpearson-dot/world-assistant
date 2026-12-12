"""The Graph page: the knowledge graph as nodes and edges you can search, expand and query.

Drawn on a canvas with a small force layout written here (no library, nothing loaded from outside). Tap a node
for its details, double-tap (or Expand) to bring in what it connects to, drag to move, pinch or scroll to zoom.
"""

from __future__ import annotations

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Graph</title>
<style>
/*BASE_CSS*/
  .tools { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin-bottom: 10px; }
  .tools input[type=search] { flex: 1 1 180px; min-width: 0; } .tools select { flex: 1 1 200px; min-width: 0; }
  .stage { display: grid; grid-template-columns: 250px minmax(0, 1fr) 280px; gap: 12px; align-items: start; }
  .stage.nopane { grid-template-columns: minmax(0, 1fr) 280px; } .stage.nopane #pane { display: none; }
  main { max-width: min(1800px, 100%); }  /* the graph uses the window's width, not the reading width */
  #pane #vLabels, #pane #vTypes { display: grid; grid-template-columns: 1fr 1fr; gap: 2px 8px; }
  #pane #vLabels { grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); }  /* the things' names are long: no cutting off */
  #pane #vLabels label, #pane #vTypes label { min-width: 0; overflow-wrap: anywhere; }
  .fit { position: absolute; right: 10px; bottom: 8px; padding: 3px 10px; font-size: 13px; }
  #pane { padding: 12px 14px; max-height: min(68vh, 680px); overflow-y: auto; position: relative; }
  #pane h2 { display: flex; align-items: center; margin: 0 0 4px; }
  #pane .view .grp:not(#vLabels):not(#vTypes) { flex-direction: column; align-items: stretch; gap: 4px; }
  #pane .view select, #pane .view input[type=range] { width: 100%; }
  .canvaswrap { position: relative; background: var(--card); border: 1px solid var(--line); border-radius: 14px; overflow: hidden;
    height: min(68vh, 680px); touch-action: none; }
  canvas { display: block; width: 100%; height: 100%; cursor: grab; }
  .hint { position: absolute; left: 10px; bottom: 8px; font-size: 12px; color: var(--dim); pointer-events: none; }
  .legend { display: flex; flex-wrap: wrap; gap: 6px; margin: 8px 0 0; }
  .legend span { display: inline-flex; align-items: center; gap: 5px; font-size: 12px; color: var(--dim); }
  .legend i { width: 10px; height: 10px; border-radius: 50%; display: inline-block; }
  #detail table td { font-size: 13px; vertical-align: top; word-break: break-word; } #detail table td:first-child { color: var(--dim); white-space: nowrap; }
  .view { display: grid; gap: 10px; margin-top: 8px; }
  .view .grp { display: flex; flex-wrap: wrap; gap: 6px 14px; align-items: center; }
  .view label { display: inline-flex; align-items: center; gap: 5px; font-size: 13px; }
  .view input[type=color] { width: 22px; height: 22px; padding: 0; border: 0; background: none; }
  .view .k { font-size: 12px; color: var(--dim); min-width: 78px; }
  .found { display: grid; gap: 4px; margin-top: 6px; } .found button { text-align: left; }
  @media (max-width: 1100px) { .stage, .stage.nopane { grid-template-columns: 230px minmax(0, 1fr); }
    .stage.nopane { grid-template-columns: minmax(0, 1fr); } #detail { grid-column: 1 / -1; } }
  @media (max-width: 760px) { .stage, .stage.nopane { grid-template-columns: 1fr; } .canvaswrap { height: 58vh; }
    #pane { max-height: none; order: 3; } }
</style></head><body><main>
<!--NAV-->
<h1>Graph</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary">Load</button></div>
<p id="msg" class="err"></p>
<div id="off" class="card" hidden><h2>The knowledge graph is off</h2>
  <p>The graph view reads the optional Neo4j knowledge graph, which World Assistant fills from its own data.</p>
  <ol><li>Add <code>docker-compose.graph.yml</code> to <code>COMPOSE_FILE</code> in <code>.env</code> (or run <code>scripts/setup.sh</code>).</li>
  <li>Set <code>WA_GRAPH_ENABLED=true</code>; <code>scripts/init-secrets.sh</code> makes its password.</li>
  <li><code>docker compose up -d</code>. The graph is built twice an hour, or press Rebuild below.</li></ol>
  <p class="dim" id="offwhy"></p><button id="rebuild" type="button">Rebuild now</button></div>
<div id="ui">
<div class="tools">
  <input id="q" type="search" placeholder="Find a place, trip, road, station..." autocomplete="off">
  <select id="preset"><option value="">Ready-made questions...</option></select>
  <button id="overview" type="button">Overview</button><button id="clear" type="button">Clear</button>
  <button id="paneOpen" type="button">Customise</button>
</div>
<div class="tools" id="aboutRow" hidden>
  <input id="about" type="search" placeholder="Tell me about... a place, an organisation, a public figure, a website" autocomplete="off">
  <button id="aboutGo" type="button">Tell me about</button>
  <a href="/subject/email" title="Did an email really come from who it says?">Check an email</a>
</div>
<div id="found" class="found"></div>
<div class="stage" id="stage">
  <aside class="card" id="pane"><h2>Customise the view <button id="paneClose" class="link push" type="button" title="Hide this panel">Hide</button></h2>
  <div class="view">
    <div><div class="k">Show these things</div><div class="grp" id="vLabels"></div></div>
    <div><div class="k">Show these links</div><div class="grp" id="vTypes"></div></div>
    <div class="grp"><span class="k">Size nodes by</span>
      <select id="vSize"><option value="fixed">All the same</option><option value="degree">How connected they are</option></select>
      <span class="k">Names</span>
      <select id="vNames"><option value="zoom">When zoomed in</option><option value="always">Always</option><option value="never">Never</option></select>
      <label><input type="checkbox" id="vEdgeNames" checked> Link names</label></div>
    <div class="grp"><span class="k">Node size</span><input type="range" id="vScale" min="0.5" max="2" step="0.1" value="1">
      <span class="k">Spread</span><input type="range" id="vSpread" min="0.5" max="2.5" step="0.1" value="1"></div>
    <div class="grp"><button id="vReset" type="button">Reset the view</button><span class="dim">Saved in this browser.</span></div>
  </div></aside>
  <div><div class="canvaswrap"><canvas id="cv"></canvas><div class="hint">Tap: details. Double-tap: expand. Drag, pinch or scroll to move and zoom.</div>
    <button id="fit" class="fit" type="button" title="Bring everything into view">Fit</button></div>
    <div class="legend" id="legend"></div></div>
  <div class="card" id="detail"><h2>Details</h2><p class="dim">Tap a node to see what it is.</p></div>
</div>
<details class="card" style="margin-top:12px"><summary>Ask with Cypher</summary>
  <p class="dim">Read-only: anything that would change the graph is refused. Return nodes, relationships or paths to see them drawn,
  or values to see a table. Labels: <span id="labels"></span>.</p>
  <textarea id="cy" spellcheck="false">MATCH path = (p:Place)<-[:FROM|TO]-(t:Trip)-[:USES]->(c:Corridor)
RETURN path LIMIT 50</textarea>
  <div class="row" style="margin-top:8px"><button id="run" class="primary" type="button">Run</button><span id="cymsg" class="dim"></span></div>
  <div class="scroll"><table id="rows"></table></div></details>
</div>
<script>
const $ = id => document.getElementById(id), tok = $('t');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
const hdr = j => Object.assign({ Authorization: 'Bearer ' + tok.value }, j ? { 'Content-Type': 'application/json' } : {});
async function api(path, opts) {
  const r = await fetch(path, Object.assign({ headers: hdr(opts && opts.body) }, opts || {}));
  let d = null; try { d = await r.json(); } catch (e) {}
  if (!r.ok) { const err = new Error((d && d.detail) || r.status); err.status = r.status; throw err; }
  return d;
}
// each kind of node's colour: a token of the theme (a colour chosen in View settings wins)
const COLORS = { Place: 'series-4', Trip: 'series-1', Corridor: 'series-2', RoadEvent: 'bad', Station: 'series-5', Location: 'series-8',
  Vehicle: 'series-11', BusTracker: 'series-9', BusStop: 'series-6', FloodWarning: 'series-3',
  Area: 'series-10', Disruption: 'series-7', LocalEvent: 'series-12', Venue: 'series-1', RailStation: 'series-9', Entrance: 'dim', Line: 'bad', StationClosure: 'bad', PowerCut: 'severe', StreetWork: 'warn', Substation: 'series-2', ChargeSite: 'good', Subject: 'accent', Finding: 'series-3', Person: 'series-6', Topic: 'dim' };
const shade = n => getComputedStyle(document.documentElement).getPropertyValue('--' + n).trim();
const DEFAULT_VIEW = { hiddenLabels: [], hiddenTypes: [], colors: {}, size: 'fixed', names: 'zoom', edgeNames: true, scale: 1, spread: 1 };
let V = Object.assign({}, DEFAULT_VIEW);
try { Object.assign(V, JSON.parse(localStorage.getItem('wa_graph_view') || '{}')); } catch (e) {}
function saveView() { try { localStorage.setItem('wa_graph_view', JSON.stringify(V)); } catch (e) {} }
const color = l => V.colors[l] || shade(COLORS[l] || 'dim');
const shown = n => !V.hiddenLabels.includes(n.label);
const linkShown = e => !V.hiddenTypes.includes(e.type);

// --- the graph and its layout --------------------------------------------------------------------------
const cv = $('cv'), ctx = cv.getContext('2d');
let nodes = new Map(), edges = new Map(), sel = null, alpha = 0;
let view = { x: 0, y: 0, k: 1 }, dpr = window.devicePixelRatio || 1;
function size() { const r = cv.getBoundingClientRect(); cv.width = r.width * dpr; cv.height = r.height * dpr; draw(); }
window.addEventListener('resize', size);
function showPane(on) {  // the Customise panel beside the graph; hidden gives the graph the room
  $('stage').classList.toggle('nopane', !on); $('paneOpen').style.display = on ? 'none' : '';
  try { localStorage.setItem('wa_graph_pane', on ? '1' : '0'); } catch (e) {}
  requestAnimationFrame(size);
}
$('paneClose').onclick = () => showPane(false); $('paneOpen').onclick = () => showPane(true);
{ let on = true; try { on = localStorage.getItem('wa_graph_pane') !== '0'; } catch (e) {} showPane(on); }
// what a heading lists (each lease under "Registered leases here") waits until the heading is selected: Show the N listed
const held = new Map();  // heading key -> { nodes, edges }
function merge(g, around, all) {
  const c = around || { x: 0, y: 0 };
  if (!all) {
    const lists = g.edges.filter(e => e.type === 'LISTS'), kids = new Set(lists.map(e => e.to));
    for (const e of lists) {
      const h = held.get(e.from) || { nodes: [], edges: [] }; held.set(e.from, h);
      const kid = g.nodes.find(n => n.key === e.to); if (kid && !h.nodes.includes(kid)) h.nodes.push(kid); h.edges.push(e);
    }
    g = { nodes: g.nodes.filter(n => !kids.has(n.key)), edges: g.edges.filter(e => e.type !== 'LISTS') };
  }
  for (const n of g.nodes) {
    if (!nodes.has(n.key)) { const a = Math.random() * 6.283, d = 40 + Math.random() * 60;
      nodes.set(n.key, Object.assign({ x: c.x + Math.cos(a) * d, y: c.y + Math.sin(a) * d, vx: 0, vy: 0 }, n)); }
  }
  for (const e of g.edges) if (nodes.has(e.from) && nodes.has(e.to)) edges.set(e.key, e);
  degrees(); alpha = 1; legend(); loop();
}
function degrees() {
  for (const n of nodes.values()) n.deg = 0;
  for (const e of edges.values()) { const a = nodes.get(e.from), b = nodes.get(e.to); if (a && b) { a.deg++; b.deg++; } }
}
function tick() {
  const list = [...nodes.values()].filter(shown), k = alpha, sp = V.spread;
  for (let i = 0; i < list.length; i++) for (let j = i + 1; j < list.length; j++) {
    const a = list[i], b = list[j]; let dx = b.x - a.x, dy = b.y - a.y, d2 = dx * dx + dy * dy || 0.01;
    if (d2 > 160000 * sp) continue;
    const f = 1800 * sp / d2 * k, d = Math.sqrt(d2); dx /= d; dy /= d;
    a.vx -= dx * f; a.vy -= dy * f; b.vx += dx * f; b.vy += dy * f;
  }
  for (const e of edges.values()) {
    const a = nodes.get(e.from), b = nodes.get(e.to); if (!a || !b || !shown(a) || !shown(b) || !linkShown(e)) continue;
    const dx = b.x - a.x, dy = b.y - a.y, d = Math.sqrt(dx * dx + dy * dy) || 0.01, f = (d - 90 * sp) * 0.04 * k;
    a.vx += dx / d * f; a.vy += dy / d * f; b.vx -= dx / d * f; b.vy -= dy / d * f;
  }
  for (const n of list) {
    n.vx -= n.x * 0.004 * k; n.vy -= n.y * 0.004 * k;
    if (n === drag.node) { n.vx = n.vy = 0; continue; }
    n.vx *= 0.82; n.vy *= 0.82; n.x += n.vx; n.y += n.vy;
  }
  alpha *= 0.985;
}
let running = false, fitLater = false;
function loop() {
  if (running) return; running = true;
  const step = () => { tick(); draw(); if (alpha > 0.02 || drag.node) requestAnimationFrame(step); else { running = false; settled(); } };
  requestAnimationFrame(step);
}
// Everything in view: on a fresh "Tell me about" (the view may have been moved far off exploring the last one), with the
// Fit button, and whenever the layout settles with nothing shown on screen at all.
function fit() {
  const list = [...nodes.values()].filter(shown); if (!list.length || !cv.width) return;
  const xs = list.map(n => n.x), ys = list.map(n => n.y), W = cv.width / dpr, H = cv.height / dpr;
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  view.k = Math.max(0.2, Math.min(1.5, (W - 120) / Math.max(x1 - x0, 1), (H - 90) / Math.max(y1 - y0, 1)));
  view.x = -(x0 + x1) / 2 * view.k; view.y = -(y0 + y1) / 2 * view.k; draw();
}
function onScreen(n) { const [x, y] = toScreen(n.x, n.y); return x >= 0 && y >= 0 && x <= cv.width && y <= cv.height; }
function settled() {
  if (fitLater || ([...nodes.values()].some(shown) && ![...nodes.values()].some(n => shown(n) && onScreen(n)))) fit();
  fitLater = false;
}
$('fit').onclick = fit;
function toScreen(x, y) { return [(x * view.k + view.x) * dpr + cv.width / 2, (y * view.k + view.y) * dpr + cv.height / 2]; }
function toWorld(px, py) { return [((px * dpr - cv.width / 2) / dpr - view.x) / view.k, ((py * dpr - cv.height / 2) / dpr - view.y) / view.k]; }
function draw() {
  const ink = shade('ink'), dim = shade('dim'), edge = shade('edge');
  ctx.clearRect(0, 0, cv.width, cv.height);
  ctx.lineWidth = 1.2 * dpr; ctx.font = (11 * dpr) + 'px system-ui, sans-serif';
  for (const e of edges.values()) {
    const a = nodes.get(e.from), b = nodes.get(e.to); if (!a || !b || !shown(a) || !shown(b) || !linkShown(e)) continue;
    const [x1, y1] = toScreen(a.x, a.y), [x2, y2] = toScreen(b.x, b.y);
    const hot = sel && (sel.key === a.key || sel.key === b.key);
    ctx.strokeStyle = hot ? dim : edge; ctx.setLineDash(e.props && e.props.level && e.props.level !== 'high' ? [5 * dpr, 4 * dpr] : []); ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke(); ctx.setLineDash([]);
    if (V.edgeNames && (view.k > 0.9 || hot)) { ctx.fillStyle = dim; ctx.textAlign = 'center'; ctx.fillText((e.props && e.props.label) || e.type, (x1 + x2) / 2, (y1 + y2) / 2 - 3 * dpr); }
  }
  for (const n of nodes.values()) {
    if (!shown(n)) continue;
    const base = V.size === 'degree' ? 6 + Math.min(14, Math.sqrt(n.deg || 0) * 3) : 8;
    const [x, y] = toScreen(n.x, n.y), r = (n === sel ? base + 3 : base) * V.scale * dpr * Math.max(0.7, Math.min(1.4, view.k));
    ctx.beginPath(); ctx.arc(x, y, r, 0, 6.283); ctx.fillStyle = color(n.label); ctx.fill();
    if (n === sel) { ctx.lineWidth = 3 * dpr; ctx.strokeStyle = ink; ctx.stroke(); ctx.lineWidth = 1.2 * dpr; }
    if (n === sel || V.names === 'always' || (V.names === 'zoom' && view.k > 0.55)) {
      ctx.fillStyle = ink; ctx.textAlign = 'left'; const name = String(n.name || '');
      ctx.fillText(name.length > 28 ? name.slice(0, 27) + '...' : name, x + r + 4 * dpr, y + 4 * dpr);
    }
  }
}
function hit(px, py) {
  const [wx, wy] = toWorld(px, py); let best = null, bd = (16 / view.k) ** 2;
  for (const n of nodes.values()) { if (!shown(n)) continue; const d = (n.x - wx) ** 2 + (n.y - wy) ** 2; if (d < bd) { bd = d; best = n; } }
  return best;
}

// --- touch and mouse -----------------------------------------------------------------------------------
const pointers = new Map(), drag = { node: null, pan: false, moved: false, pinch: 0, lastTap: 0 };
cv.addEventListener('pointerdown', ev => {
  cv.setPointerCapture(ev.pointerId); const r = cv.getBoundingClientRect(), px = ev.clientX - r.left, py = ev.clientY - r.top;
  pointers.set(ev.pointerId, { x: px, y: py });
  if (pointers.size === 2) { const [a, b] = [...pointers.values()]; drag.pinch = Math.hypot(a.x - b.x, a.y - b.y); drag.node = null; return; }
  drag.node = hit(px, py); drag.pan = !drag.node; drag.moved = false; drag.sx = px; drag.sy = py;
  if (drag.node) { alpha = Math.max(alpha, 0.3); loop(); }
});
cv.addEventListener('pointermove', ev => {
  if (!pointers.has(ev.pointerId)) return;
  const r = cv.getBoundingClientRect(), px = ev.clientX - r.left, py = ev.clientY - r.top, prev = pointers.get(ev.pointerId);
  pointers.set(ev.pointerId, { x: px, y: py });
  if (pointers.size === 2) {
    const [a, b] = [...pointers.values()], d = Math.hypot(a.x - b.x, a.y - b.y);
    if (drag.pinch) zoomAt((a.x + b.x) / 2, (a.y + b.y) / 2, d / drag.pinch); drag.pinch = d; drag.moved = true; return;
  }
  if (Math.abs(px - drag.sx) + Math.abs(py - drag.sy) > 4) drag.moved = true;
  if (drag.node) { const [wx, wy] = toWorld(px, py); drag.node.x = wx; drag.node.y = wy; draw(); }
  else if (drag.pan) { view.x += px - prev.x; view.y += py - prev.y; draw(); }
});
function up(ev) {
  if (!pointers.has(ev.pointerId)) return;
  const r = cv.getBoundingClientRect(), px = ev.clientX - r.left, py = ev.clientY - r.top;
  pointers.delete(ev.pointerId); if (pointers.size) return; drag.pinch = 0;
  if (!drag.moved) {
    const n = hit(px, py), now = Date.now();
    if (n && sel === n && now - drag.lastTap < 350) expand(n); else select(n);
    drag.lastTap = now;
  }
  drag.node = null; drag.pan = false;
}
cv.addEventListener('pointerup', up); cv.addEventListener('pointercancel', up);
cv.addEventListener('wheel', ev => { ev.preventDefault(); const r = cv.getBoundingClientRect(); zoomAt(ev.clientX - r.left, ev.clientY - r.top, Math.exp(-ev.deltaY * 0.0015)); }, { passive: false });
function zoomAt(px, py, f) {
  const [wx, wy] = toWorld(px, py); view.k = Math.max(0.2, Math.min(4, view.k * f));
  const [sx, sy] = toScreen(wx, wy); view.x -= (sx - px * dpr) / dpr; view.y -= (sy - py * dpr) / dpr; draw();
}

// --- details, search, presets, Cypher ------------------------------------------------------------------
function linkify(cell, text) {  // web addresses (and a /here? link to a place) become links; everything else stays plain text
  const re = /(https?:\\/\\/[^\\s<>"')]+|\\/here\\?lat=-?[\\d.]+&lon=-?[\\d.]+)/g;
  let last = 0, m;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) cell.append(document.createTextNode(text.slice(last, m.index)));
    const a = document.createElement('a'); a.textContent = m[0].length > 60 ? m[0].slice(0, 57) + '...' : m[0]; a.href = m[0];
    if (m[0][0] !== '/') { a.target = '_blank'; a.rel = 'noopener noreferrer'; }
    cell.append(a); last = m.index + m[0].length;
  }
  if (last < text.length) cell.append(document.createTextNode(text.slice(last)));
}
function select(n) {
  sel = n; draw(); const d = $('detail'); d.replaceChildren();
  const h = document.createElement('h2'); h.textContent = 'Details'; d.append(h);
  if (!n) { const p = document.createElement('p'); p.className = 'dim'; p.textContent = 'Tap a node to see what it is.'; d.append(p); return; }
  const t = document.createElement('div'); t.innerHTML = '<span class="badge"></span> <b></b>';
  t.querySelector('.badge').textContent = n.label; t.querySelector('.badge').style.background = color(n.label); t.querySelector('.badge').style.color = shade('on-accent');
  t.querySelector('b').textContent = n.name; d.append(t);
  const tbl = document.createElement('table');
  for (const [k, v] of Object.entries(n.props || {})) {
    if (v == null || v === '') continue; const tr = tbl.insertRow(); tr.insertCell().textContent = k;
    linkify(tr.insertCell(), typeof v === 'object' ? JSON.stringify(v) : String(v));
  }
  const links = [...edges.values()].filter(e => e.from === n.key || e.to === n.key).length;
  const p = document.createElement('p'); p.className = 'dim'; p.textContent = links + ' connection(s) shown.';
  const row = document.createElement('div'); row.className = 'row';
  const ex = document.createElement('button'); ex.className = 'primary'; ex.type = 'button'; ex.textContent = 'Expand'; ex.onclick = () => expand(n); ex.hidden = ANSWER.includes(n.label);
  const sid = n.label === 'Subject' ? n.id : (n.subject && n.told ? n.subject : null);
  if (sid) { const rp = document.createElement('a'); rp.href = '/subject/report?id=' + encodeURIComponent(sid); rp.target = '_blank'; rp.rel = 'noopener';
    rp.textContent = 'Summary report'; rp.style.marginLeft = '8px'; row.append(rp); }
  if (n.subject && !n.told && n.failed) { const w = document.createElement('p'); w.className = 'err'; w.textContent = 'Could not look into it: ' + n.failed;
    const b = document.createElement('button'); b.type = 'button'; b.textContent = 'Try again'; b.onclick = () => { n.failed = null; tellAbout(n); }; d.append(w, b); }
  else if (n.subject && !n.told) {  // a business or company of its own: tell about it here, or offer a fresh start beyond two steps
    if ((n.step || 1) <= MAX_STEPS) { const w = document.createElement('p'); w.className = 'dim'; w.textContent = n.telling ? 'Looking into it...' : 'Adding what is known about it...'; d.append(w); if (!n.telling) setTimeout(() => tellAbout(n), 0); }
    else { const w = document.createElement('p'); w.className = 'dim'; w.textContent = 'More than two steps from what you asked about, so not looked into here.';
      const b = document.createElement('button'); b.type = 'button'; b.textContent = 'Tell me about this instead'; b.onclick = () => aboutPick({ id: n.subject, label: n.name }); d.append(w, b); }
  }
  const kids = held.get(n.key);
  if (kids && kids.nodes.length) {  // a heading's own items, each a node to select
    ex.hidden = false; ex.textContent = 'Show the ' + kids.nodes.length + ' listed';
    ex.onclick = () => { held.delete(n.key); merge(kids, n, true); select(nodes.get(n.key)); };
  }
  const hide = document.createElement('button'); hide.type = 'button'; hide.textContent = 'Hide'; hide.onclick = () => remove(n);
  row.append(ex, hide); d.append(tbl, p, row);
}
function remove(n) {
  nodes.delete(n.key); for (const [k, e] of edges) if (e.from === n.key || e.to === n.key) edges.delete(k);
  select(null); degrees(); legend();
}
async function show(promise, around) {
  $('msg').textContent = '';
  try { const g = await promise; merge(g, around); if (!g.nodes.length) $('msg').textContent = 'Nothing found.'; return g; }
  catch (e) {
    if (e.status === 503) { $('off').hidden = false; $('ui').hidden = true; $('offwhy').textContent = e.message; }
    else $('msg').textContent = e.message;
  }
}
// What "Tell me about" builds on the page is not in the graph database, so there is nothing more to open on it
const ANSWER = ['Subject', 'Finding'];
async function expand(n) {
  if (ANSWER.includes(n.label)) { $('msg').textContent = 'This is part of the answer to "Tell me about": there is nothing more joined to it.'; return; }
  await show(api('/v1/graph/expand?' + new URLSearchParams({ id: n.id, label: n.label })), n);
  select(nodes.get(n.key));
}
function legend() {
  const seen = new Set([...nodes.values()].filter(shown).map(n => n.label));
  $('legend').replaceChildren(...[...seen].sort().map(l => { const s = document.createElement('span'); s.innerHTML = '<i></i>';
    s.querySelector('i').style.background = color(l); s.append(l); return s; }));
}
// --- the view settings: what is shown, how it looks ---------------------------------------------------
const TYPES_LIST = ['ABOUT', 'LISTS', 'IS', 'FROM', 'TO', 'USES', 'AFFECTS', 'ALONG', 'NEAR', 'DRIVES', 'CALLS_AT', 'COVERS', 'CROSSES', 'IN'];
function toggle(list, v, on) { const i = list.indexOf(v); if (on && i >= 0) list.splice(i, 1); else if (!on && i < 0) list.push(v); }
function buildView(labels) {
  $('vLabels').replaceChildren(...labels.map(l => {
    const w = document.createElement('label'), c = document.createElement('input'), col = document.createElement('input');
    c.type = 'checkbox'; c.checked = !V.hiddenLabels.includes(l);
    c.onchange = () => { toggle(V.hiddenLabels, l, c.checked); saveView(); alpha = 0.5; legend(); loop(); };
    col.type = 'color'; col.value = color(l);
    col.oninput = () => { V.colors[l] = col.value; saveView(); legend(); draw(); };
    w.append(c, col, l); return w; }));
  $('vTypes').replaceChildren(...TYPES_LIST.map(t => {
    const w = document.createElement('label'), c = document.createElement('input');
    c.type = 'checkbox'; c.checked = !V.hiddenTypes.includes(t);
    c.onchange = () => { toggle(V.hiddenTypes, t, c.checked); saveView(); alpha = 0.5; loop(); };
    w.append(c, t); return w; }));
  $('vSize').value = V.size; $('vNames').value = V.names; $('vEdgeNames').checked = V.edgeNames;
  $('vScale').value = V.scale; $('vSpread').value = V.spread;
}
$('vSize').onchange = () => { V.size = $('vSize').value; saveView(); draw(); };
$('vNames').onchange = () => { V.names = $('vNames').value; saveView(); draw(); };
$('vEdgeNames').onchange = () => { V.edgeNames = $('vEdgeNames').checked; saveView(); draw(); };
$('vScale').oninput = () => { V.scale = +$('vScale').value; saveView(); draw(); };
$('vSpread').oninput = () => { V.spread = +$('vSpread').value; saveView(); alpha = 0.6; loop(); };
addEventListener('wa-theme', () => { if (typeof cv !== 'undefined' && cv) { legend(); draw(); } });
$('vReset').onclick = () => { V = Object.assign({}, DEFAULT_VIEW, { hiddenLabels: [], hiddenTypes: [], colors: {} }); saveView(); buildView(knownLabels); legend(); alpha = 0.6; loop(); };
let knownLabels = Object.keys(COLORS);

let searchTimer = 0;
$('q').oninput = () => {
  clearTimeout(searchTimer); const q = $('q').value.trim();
  if (!q) { $('found').replaceChildren(); return; }
  searchTimer = setTimeout(async () => {
    try {
      const g = await api('/v1/graph/search?q=' + encodeURIComponent(q));
      $('found').replaceChildren(...g.nodes.slice(0, 8).map(n => { const b = document.createElement('button'); b.type = 'button';
        b.textContent = n.label + ': ' + n.name; b.onclick = () => { merge({ nodes: [n], edges: [] }); expand(nodes.get(n.key)); $('found').replaceChildren(); $('q').value = ''; }; return b; }));
    } catch (e) { $('msg').textContent = e.message; }
  }, 250);
};

// --- tell me about: choose what is meant, then see what is known as a small graph -----------------------
let aboutOn = true;
// A node that is a subject itself (a business near the place, a company that owns land there) is told about when it is
// selected: its findings join it on the graph. What you asked about is step 0; its direct connections are gathered in the
// background as soon as they appear (step 1), so they open at once; their connections (step 2) are gathered when selected;
// nothing further out is looked into, only offered as a fresh start.
const MAX_STEPS = 2, PREFETCH = 12;
const told = new Map();  // subject id -> the answer, or the request for it
let telling = 0; const waiting = [];
function pump() {
  while (telling < 2 && waiting.length) {
    const [id, res, rej] = waiting.shift(); telling++;
    api('/v1/subject/graph?id=' + encodeURIComponent(id)).then(res, e => { told.delete(id); rej(e); }).finally(() => { telling--; pump(); });
  }
}
function about(id) {
  if (!told.has(id)) told.set(id, new Promise((res, rej) => { waiting.push([id, res, rej]); pump(); }));
  return told.get(id);
}
function tag(g, step) { for (const n of g.nodes) if (n.subject && n.step == null) n.step = step; return g; }
function gather(g) {  // the direct connections, in the background (two at a time, at most PREFETCH)
  let n = 0;
  for (const x of g.nodes) if (x.subject && x.step === 1 && n++ < PREFETCH) about(x.subject).catch(() => {});
}
async function tellAbout(n) {
  if (n.told || n.telling) return; n.telling = true; $('msg').textContent = 'Looking into ' + n.name + '...';
  try {
    const g = await about(n.subject), top = 's:' + g.id;
    const mapped = tag({  // its findings join the node itself, not a second copy of it
      nodes: g.nodes.filter(x => x.key !== top && !nodes.has(x.key)),
      edges: g.edges.map(e => Object.assign({}, e, { from: e.from === top ? n.key : e.from, to: e.to === top ? n.key : e.to })),
    }, (n.step || 0) + 1);
    n.told = true; n.props = Object.assign({}, n.props, { 'told about': g.text });
    merge(mapped, n); $('msg').textContent = '';
  } catch (e) { n.failed = e.message; $('msg').textContent = e.message; }
  finally { n.telling = false; if (sel === n) select(n); }
}
async function aboutPick(c) {
  $('found').replaceChildren(); $('msg').textContent = 'Looking up ' + c.label + '...';
  try {
    const g = await api('/v1/subject/graph?id=' + encodeURIComponent(c.id));
    if (!g.nodes.length) { $('msg').textContent = g.text; return; }
    nodes.clear(); edges.clear(); held.clear(); told.clear(); told.set(g.id, Promise.resolve(g));
    view = { x: 0, y: 0, k: 1 }; fitLater = true;
    tag(g, 1); merge(g); $('msg').textContent = ''; gather(g);
    const top = nodes.get('s:' + g.id); top.step = 0; top.told = true; select(top);
    const d = $('detail'), p = document.createElement('p'); p.textContent = g.text; d.append(p);
    const note = document.createElement('p'); note.className = 'dim';
    note.textContent = 'Dashed links are lower confidence. Tap a finding to see where it came from and why.'; d.append(note);
  } catch (e) { $('msg').textContent = e.message; }
}
async function aboutAsk() {
  const q = $('about').value.trim(); if (q.length < 2) return;
  $('msg').textContent = 'Finding what that could be...';
  try {
    const r = await api('/v1/subject/resolve?q=' + encodeURIComponent(q));
    $('msg').textContent = r.text;
    $('found').replaceChildren(...r.candidates.map(c => { const b = document.createElement('button'); b.type = 'button';
      b.textContent = c.label + ' (' + c.kind + (c.detail ? ', ' + c.detail : '') + ')'; b.title = c.source; b.onclick = () => aboutPick(c); return b; }));
  } catch (e) { $('msg').textContent = e.message; }
}
$('aboutGo').onclick = aboutAsk;
$('about').onkeydown = ev => { if (ev.key === 'Enter') aboutAsk(); };
if (WA.has('subject')) api('/v1/subject/resolve?q=').then(() => { $('aboutRow').hidden = false; }, e => { if (e.status !== 404) $('aboutRow').hidden = false; });
{ const a = new URLSearchParams(location.search).get('about');  // opened from elsewhere (the email check) with a subject to tell about
  if (a && /^[a-z]{2,6}:/.test(a) && WA.has('subject')) aboutPick({ id: a, label: a.replace(/^[a-z]+:/, '') }); }
$('preset').onchange = () => { const v = $('preset').value; if (v) show(api('/v1/graph/query', { method: 'POST', body: JSON.stringify({ preset: v }) })); };
$('overview').onclick = () => show(api('/v1/graph/overview'));
$('clear').onclick = () => { nodes.clear(); edges.clear(); held.clear(); told.clear(); view = { x: 0, y: 0, k: 1 }; select(null); legend(); draw(); };
$('run').onclick = async () => {
  $('cymsg').textContent = 'Running...';
  try {
    const g = await api('/v1/graph/query', { method: 'POST', body: JSON.stringify({ cypher: $('cy').value }) });
    merge(g); const tbl = $('rows'); tbl.replaceChildren();
    if (g.columns.length) { const h = tbl.insertRow(); for (const c of g.columns) { const th = document.createElement('th'); th.textContent = c; h.append(th); } }
    for (const r of g.rows.slice(0, 100)) { const tr = tbl.insertRow(); for (const v of r) tr.insertCell().textContent = typeof v === 'object' ? JSON.stringify(v) : String(v); }
    $('cymsg').textContent = g.rows.length + ' row(s), ' + g.nodes.length + ' node(s)' + (g.truncated ? ' (cut short)' : '') + '.';
  } catch (e) { $('cymsg').textContent = e.message; if (e.status === 503) { $('off').hidden = false; $('ui').hidden = true; } }
};
$('rebuild').onclick = async () => {
  $('offwhy').textContent = 'Rebuilding...';
  try { const r = await api('/v1/graph/rebuild', { method: 'POST' }); $('offwhy').textContent = 'Built: ' + JSON.stringify(r); $('off').hidden = true; $('ui').hidden = false; load(); }
  catch (e) { $('offwhy').textContent = e.message; }
};
async function load() {
  $('msg').textContent = '';
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  size();
  try {
    const p = await api('/v1/graph/presets');
    $('preset').replaceChildren(new Option('Ready-made questions...', ''), ...p.presets.map(x => new Option(x.title, x.id)));
    $('labels').textContent = p.labels.join(', ');
    knownLabels = p.labels; buildView(knownLabels);
  } catch (e) { $('msg').textContent = e.message; return; }
  show(api('/v1/graph/overview'));
}
$('go').onclick = load;
buildView(knownLabels);
if (tok.value) load(); else size();
</script></main></body></html>"""
