"""The Logs page: one list of everything, filtered by where it came from and how serious it is, and where to send the logs.
It holds no data and never builds HTML from it; everything is fetched from /v1/logs in the browser."""

from __future__ import annotations

from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from app.pagestyle import themed

page_router = APIRouter()

_HEAD = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant logs</title>
<style>
/*BASE_CSS*/
.feed { display: grid; gap: 2px; }
.line { display: grid; grid-template-columns: max-content max-content 1fr; gap: 10px; align-items: baseline;
  padding: 4px 6px; border-bottom: 1px solid var(--line); font-size: 13px; }
.line:last-child { border-bottom: 0; }
.line .at { color: var(--dim); white-space: nowrap; font-variant-numeric: tabular-nums; }
.line .msg { overflow-wrap: anywhere; font-family: ui-monospace, monospace; }
.line.block .msg, .line.sev-err .msg { color: var(--bad); }
.tag { font-size: 11px; font-weight: 600; padding: 1px 7px; border-radius: 6px; background: var(--chip); color: var(--dim); white-space: nowrap; }
.tag.bad { background: var(--bad-bg); color: var(--bad); } .tag.warn { background: var(--warn-bg); color: var(--warn); }
.tag.good { background: var(--good-bg); color: var(--good); } .tag.in { background: var(--good-bg); color: var(--good); }
.tag.out { background: var(--chip); }
.controls { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; margin-bottom: 10px; }
.controls select { padding: 6px 8px; }
.logcard { display: grid; gap: 4px; }
.logcard a { text-decoration: none; }
.loglink { display: flex; justify-content: space-between; gap: 12px; padding: 12px 14px; border-radius: var(--radius);
  background: var(--card); border: 1px solid var(--chip); align-items: center; }
.loglink .t { font-weight: 650; } .loglink .d { color: var(--dim); font-size: 13px; }
@media (max-width: 760px) {
  .line { grid-template-columns: max-content 1fr; gap: 2px 10px; padding: 8px 2px; } .line .tag { justify-self: start; } .line .msg { grid-column: 1 / -1; }
  .controls { display: grid; grid-template-columns: 1fr 1fr; } .controls label { display: grid; gap: 2px; font-size: 13px; } .controls select, .controls input { width: 100%; }
}
</style></head><body><main>
<!--NAV-->
"""
_TOKENBAR = """<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary" type="button">Load</button></div><p id="msg" class="err"></p>"""

_API = """
const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
async function api(path, method, body) {
  const opts = { headers: { Authorization: 'Bearer ' + tok.value } };
  if (method) { opts.method = method; opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body || {}); }
  const r = await fetch(path, opts);
  if (!r.ok) { let d = r.status; try { d = (await r.json()).detail; } catch (e) {} throw new Error(typeof d === 'string' ? d : JSON.stringify(d)); }
  return r.json();
}
const el = (tag, text, cls) => { const e = document.createElement(tag); if (text != null) e.textContent = text; if (cls) e.className = cls; return e; };
const when = s => new Date(s).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit' });
"""

LOGS = (
    _HEAD
    + """<h1>Logs</h1>
"""
    + _TOKENBAR
    + """
<div class="controls">
  <label>Show <select id="level"><option value="error">errors</option><option value="warning" selected>warnings and errors</option><option value="info">everything that happened</option><option value="raw">everything, with raw messages</option></select></label>
  <label>From <select id="module"><option value="">everywhere</option></select></label>
  <label>Last <select id="hours"><option value="1">hour</option><option value="6">6 hours</option><option value="24">day</option><option value="72" selected>3 days</option><option value="168">week</option><option value="720">30 days</option></select></label>
  <label>Find <input id="q" type="search" size="14" maxlength="80"></label>
</div>
<div class="card"><div class="feed" id="feed"></div><p id="empty" class="dim" hidden></p>
  <p><button id="more" type="button" hidden>Show more</button></p></div>
<p class="dim small"><a href="/logs/forwarding">Send the logs to a syslog server</a>. The charger's own lines need it pointed at this
server (UDP 5514, WA_SYSLOG_PORT); network lines need the UniFi gateway log.</p>
<script>"""
    + _API
    + """
let next = null, paged = false, run = 0;
const url = new URLSearchParams(location.search);
function row(l) {
  const bad = l.level === 'error', r = el('div', null, 'line' + (bad ? ' sev-err' : ''));
  r.append(el('div', when(l.at), 'at'), el('div', l.name, 'tag' + (bad ? ' bad' : l.level === 'warning' ? ' warn' : '')));
  const m = el('div', l.text + (l.repeats > 1 ? '  (x' + l.repeats + ')' : ''), 'msg');
  if (l.detail) { const d = el('details'); d.append(el('summary', 'details'), el('pre', l.detail, 'msg')); m.append(d); }
  r.append(m); return r;
}
function pick(sel, value, name) { if (![...sel.options].some(o => o.value === value)) { const o = el('option', name || value); o.value = value; sel.append(o); } sel.value = value; }
async function mods() {
  try {
    const d = await api('/v1/logs/from?hours=' + $('hours').value), sel = $('module'), keep = sel.value;
    const all = el('option', 'everywhere'); all.value = ''; sel.replaceChildren(all);
    d.from.forEach(x => { const n = x.errors + x.warnings, o = el('option', x.name + (n ? ' (' + n + ')' : '')); o.value = x.id; sel.append(o); });
    pick(sel, keep, keep);
  } catch (e) { /* the list is a convenience */ }
}
function query() {
  const p = new URLSearchParams({ level: $('level').value, hours: $('hours').value });
  if ($('module').value) p.set('module', $('module').value); if ($('q').value.trim()) p.set('q', $('q').value.trim());
  return p;
}
async function load(append) {
  const me = ++run; msg.textContent = '';
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  const p = query(); if (append && next) p.set('before', next);
  try {
    const d = await api('/v1/logs?' + p); if (me !== run) return;  // a newer choice was made meanwhile
    const feed = $('feed'); paged = !!append; if (!append) feed.replaceChildren();
    d.lines.forEach(l => feed.append(row(l))); next = d.next; $('more').hidden = !next;
    $('empty').hidden = feed.childElementCount > 0;
    $('empty').textContent = $('level').value === 'raw' || $('level').value === 'info' ? 'Nothing here in this time.' : 'No problems in this time.';
  } catch (e) { msg.textContent = e.message; }
}
function changed() { const p = query(); try { history.replaceState(null, '', '/logs?' + p); } catch (e) {} load(false); }
if (url.get('level')) $('level').value = url.get('level'); if (!$('level').value) $('level').value = 'warning';
if (url.get('hours')) $('hours').value = url.get('hours'); if (!$('hours').value) $('hours').value = '72';
$('q').value = url.get('q') || ''; if (url.get('module')) pick($('module'), url.get('module'));
['level', 'module', 'q'].forEach(id => $(id).onchange = changed);
$('hours').onchange = () => { mods(); changed(); };
$('go').onclick = () => { mods(); load(false); }; $('more').onclick = () => load(true);
mods(); load(false);
// keeps itself up to date only while you are at the top, with nothing opened: it must not move what you are reading
setInterval(() => { if (!document.hidden && !paged && scrollY < 80 && !document.querySelector('#feed details[open]')) load(false); }, 20000);
</script></main></body></html>"""
)


FORWARDING = (
    _HEAD
    + """<h1>Send logs to a syslog server</h1>
<p class="dim">Every World Assistant process (the api, the worker, the listeners and the network listener) can send its
log, from every module, to a syslog server. The Logs page keeps working either way.</p>
"""
    + _TOKENBAR
    + """
<div class="card">
  <h2>Where</h2>
  <label><input type="radio" name="mode" value="off"> <b>Nowhere</b>: logs stay in each container's output and on the Logs page.</label><br>
  <label><input type="radio" name="mode" value="bundled"> <b>The provided server</b> (<code>wa-logs</code>): daily files in your
  data folder (<code>logs/</code>), kept for <code>WA_LOG_KEEP_DAYS</code> days (30 unless set).</label><br>
  <label><input type="radio" name="mode" value="external"> <b>A server you already have</b> (rsyslog, syslog-ng, Graylog, a NAS's own, ...)</label>
  <div id="ext" class="row" hidden>
    <label>Address <input id="host" size="24" placeholder="e.g. 192.168.1.20 or logs.example.lan" autocomplete="off"></label>
    <label>Port <input id="port" type="number" min="1" max="65535" size="6" value="514"></label>
    <label>Protocol <select id="protocol"><option value="udp">UDP</option><option value="tcp">TCP</option><option value="tls">TLS</option></select></label>
    <label id="cabox" hidden>CA file (optional) <input id="ca" size="24" placeholder="/keys/syslog-ca.pem"></label>
  </div>
  <div class="row"><label><input type="checkbox" id="containers"> <b>Also the database, Redis and the front door</b>
  (their own output, through the provided server)</label></div>
  <p class="dim small" id="contnote">Saving a change here restarts those three for a few seconds; the updater does it
  (Settings, Updates), within a minute.</p>
  <div class="row"><label>Send <select id="level"><option value="DEBUG">everything, including debug</option><option value="INFO" selected>information and worse</option><option value="WARNING">warnings and errors</option><option value="ERROR">errors only</option></select></label></div>
  <p class="dim small">Logs include postcodes, addresses and device names. UDP sends them as they are and cannot say whether
  they arrived; for a server on another machine, TCP or TLS is better. The provided server is reached inside the stack
  only.</p>
  <div class="row"><button id="save" class="primary" type="button">Save</button>
    <button id="test" type="button">Send a test line</button><span id="out" class="dim"></span></div>
</div>
<div class="card"><h2>How it is going (this page's process)</h2><p id="stats" class="dim">Load to see.</p></div>
<script>"""
    + _API
    + """
const mode = () => (document.querySelector('input[name=mode]:checked') || {}).value || 'off';
let savedContainers = false;
function show() {
  $('ext').hidden = mode() !== 'external'; $('cabox').hidden = $('protocol').value !== 'tls';
  $('containers').disabled = mode() === 'off'; if (mode() === 'off') $('containers').checked = false;
}
document.querySelectorAll('input[name=mode]').forEach(r => r.onchange = show); $('protocol').onchange = show;
function body() { return { mode: mode(), host: $('host').value.trim(), port: Number($('port').value || 514), protocol: $('protocol').value, level: $('level').value, ca_file: $('ca').value.trim(), containers: $('containers').checked }; }
async function load() {
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  msg.textContent = '';
  try {
    const d = await api('/v1/logs/forwarding'), s = d.settings;
    document.querySelectorAll('input[name=mode]').forEach(r => { r.checked = r.value === s.mode; });
    $('host').value = s.host; $('port').value = s.port; $('protocol').value = s.protocol; $('level').value = s.level; $('ca').value = s.ca_file;
    $('containers').checked = !!s.containers; savedContainers = !!s.containers;
    const t = d.stats;
    $('stats').textContent = t.target ? 'Sending to ' + t.target + ': ' + t.sent + ' lines sent, ' + t.dropped + ' dropped, ' + t.failed + ' failed' + (t.last_error ? ' (last problem: ' + t.last_error + ')' : '') + '.' : 'Not sending.';
    show();
  } catch (e) { msg.textContent = e.message; }
}
$('save').onclick = async () => {
  $('out').textContent = ' Saving...';
  try {
    const saved = (await api('/v1/logs/forwarding', 'PUT', body())).settings;
    let note = ' Saved. Every process follows within a minute.';
    if (!!saved.containers !== savedContainers) {
      try {
        await api('/v1/auto-deploy/request', 'POST', { kind: 'apply' });
        note += ' The updater switches the other containers ' + (saved.containers ? 'on' : 'off') + ' within a minute: follow it under Settings, Updates.';
      } catch (e) {
        note += ' The other containers could not be switched yet (' + e.message + '): save again once that has finished.';
      }
      savedContainers = !!saved.containers;
    }
    $('out').textContent = note;
  }
  catch (e) { $('out').textContent = ' ' + e.message; }
};
$('test').onclick = async () => {
  $('out').textContent = ' Sending...';
  try { const r = await api('/v1/logs/forwarding/test', 'POST', body()); $('out').textContent = ' ' + (r.ok ? 'Sent: ' : 'Not sent: ') + r.message.replace(/^(sent|not sent): ?/, ''); }
  catch (e) { $('out').textContent = ' ' + e.message; }
};
$('go').onclick = load;
if (tok.value) load();
</script></main></body></html>"""
)


@page_router.get("/logs/forwarding", response_class=HTMLResponse, include_in_schema=False)
async def logs_forwarding(request: Request) -> str:
    return themed(FORWARDING, "logs", request)


@page_router.get("/logs", response_class=HTMLResponse, include_in_schema=False)
async def logs_page(request: Request) -> str:
    return themed(LOGS, "logs", request)


# The separate log pages from before there was one list: links and bookmarks still work
_OLD = {"problems": {}, "charger": {"module": "ocpp", "level": "raw"}, "ocpp": {"module": "ocpp", "level": "raw"},
        "network": {"module": "network", "level": "raw"}}  # fmt: skip


@page_router.get("/logs/{old}", include_in_schema=False)
async def old_logs(old: str, request: Request) -> RedirectResponse:
    if old not in _OLD:
        raise HTTPException(404)
    q = urlencode({**_OLD[old], **request.query_params})
    return RedirectResponse("/logs" + ("?" + q if q else ""), status_code=308)
