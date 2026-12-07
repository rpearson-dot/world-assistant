"""The summary report page (/subject/report?id=...): one Tell me about answer laid out to read, print or save as a PDF,
or copy as text. Holds no data and builds no HTML from it (every value is set as text)."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

page_router = APIRouter()

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant report</title>
<style>
/*BASE_CSS*/
.rep { max-width: 860px; }
.rep h1 { margin-bottom: 2px; }
.rep .meta { color: var(--dim); font-size: 13px; margin: 0 0 12px; }
.rep .summary { font-size: 16px; line-height: 1.55; margin: 0 0 18px; }
.rep h2 { font-size: 17px; margin: 20px 0 6px; border-bottom: 1px solid var(--line); padding-bottom: 4px; }
.rep ul { margin: 0; padding-left: 18px; } .rep li { margin: 4px 0; line-height: 1.45; }
.rep li.sub { margin-left: 18px; list-style: circle; }
.rep .conf { font-size: 12px; color: var(--dim); margin-left: 4px; }
.rep .src { font-size: 13px; word-break: break-all; }
.tools { display: flex; gap: 8px; flex-wrap: wrap; margin: 0 0 14px; }
@media print { nav, .bar, .tools, #msg { display: none !important; } body, main { background: none !important; } .rep { max-width: none; } a { color: inherit; } }
</style></head><body><main>
<!--NAV-->
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary" type="button">Load</button></div>
<p id="msg" class="err"></p>
<div class="tools"><button id="print" type="button">Print or save as PDF</button><button id="copy" type="button">Copy as text</button>
<a id="graph" href="/graph">Back to the graph</a></div>
<article class="rep" id="rep"><p class="dim">Making the report…</p></article>
<script>
const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
const id = new URLSearchParams(location.search).get('id') || '';
let R = null;
function el(tag, cls, text) { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
async function load() {
  msg.textContent = ''; try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  if (!id) { $('rep').replaceChildren(el('p', 'dim', 'Open a report from Tell me about on the Graph page.')); return; }
  try { const r = await fetch('/v1/subject/report?id=' + encodeURIComponent(id), { headers: { Authorization: 'Bearer ' + tok.value } });
    const d = await r.json(); if (!r.ok) throw new Error(d.detail || ('HTTP ' + r.status)); R = d; }
  catch (e) { msg.textContent = e.message; return; }
  const a = $('rep'); a.replaceChildren(el('h1', null, R.name),
    el('p', 'meta', (R.kind || '') + ' · report made ' + R.generated.replace('T', ' ') + ' by World Assistant'), el('p', 'summary', R.summary));
  document.title = R.name + ' · World Assistant report';
  for (const s of R.sections) { a.append(el('h2', null, s.title)); const ul = el('ul');
    for (const f of s.findings) { const li = el('li', f.under ? 'sub' : ''); li.append(el('b', null, f.title));
      if (f.text) li.append(document.createTextNode(' ' + f.text));
      li.append(el('span', 'conf', '(' + f.confidence + (f.confirmed_by ? ', confirmed by ' + f.confirmed_by.join(', ') : '') + ')'));
      if (f.url && /^https?:/.test(f.url)) { const k = el('a', null, ' link'); k.href = f.url; k.rel = 'noopener noreferrer'; k.target = '_blank'; li.append(k); }
      ul.append(li); }
    a.append(ul); }
  if (R.problems.length) { a.append(el('h2', null, 'Not available')); const ul = el('ul'); R.problems.forEach(p => ul.append(el('li', null, p))); a.append(ul); }
  if (R.sources.length) { a.append(el('h2', null, 'Sources')); const ul = el('ul', 'src');
    R.sources.forEach(u => { const li = el('li'); if (/^https?:/.test(u)) { const k = el('a', null, u); k.href = u; k.rel = 'noopener noreferrer'; li.append(k); } else li.textContent = u; ul.append(li); }); a.append(ul); }
  a.append(el('p', 'meta', 'Confidence: high, medium, low or unrated, from where each finding came from and whether others agree.'));
}
$('print').onclick = () => print();
$('copy').onclick = async () => { if (!R) return; try { await navigator.clipboard.writeText(R.markdown); $('copy').textContent = 'Copied'; } catch (e) { msg.textContent = 'Could not copy: ' + e.message; } };
$('go').onclick = load;
load();
</script></main></body></html>"""


@page_router.get("/subject/report", response_class=HTMLResponse, include_in_schema=False)
async def report_page(request: Request) -> str:
    return themed(PAGE, "graph", request)
