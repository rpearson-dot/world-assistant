"""The Notifications page (/notifications, Admin → Modules → System → Notifications): the ntfy topic on World Assistant's own server, which
kinds are sent, quiet hours, and what was sent lately. It was a tab of Settings; it holds no data and calls /v1/notify."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

page_router = APIRouter(include_in_schema=False)

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant Notifications</title>
<style>
/*BASE_CSS*/
  label.switch { display: flex; gap: 10px; align-items: flex-start; font-weight: 400; cursor: pointer; }
  label.switch input { width: 40px; height: 22px; appearance: none; -webkit-appearance: none; border-radius: 999px; background: var(--line);
    position: relative; padding: 0; flex: none; margin-top: 2px; transition: background .15s; }
  label.switch input::after { content: ""; position: absolute; top: 2px; left: 2px; width: 18px; height: 18px; border-radius: 50%;
    background: var(--knob); box-shadow: 0 1px 2px var(--shadow); transition: left .15s; }
  label.switch input:checked { background: var(--good); } label.switch input:checked::after { left: 20px; }
  .note { background: var(--warn-bg); color: var(--warn); border-radius: 10px; padding: 10px 12px; font-size: 14px; }
</style></head><body><main>
<!--NAV-->
<h1>Notifications</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary" type="button">Load</button></div>
<p id="msg" class="err"></p>
  <div class="card"><h2>Notifications</h2>
    <p class="dim">Alerts on your phone through World Assistant's own ntfy server, reached over your tailnet. Nothing is sent
    through a third party except, for an iPhone, a wake-up via ntfy.sh that carries no message.</p>
    <div id="nfstate" class="dim"></div>
    <ol id="nfhow" class="small"></ol>
    <label class="row" style="font-weight:600"><input id="nfon" type="checkbox" style="width:auto"> Send notifications</label>
    <div id="nfkinds"></div>
    <div id="nfpeople" class="small"></div>
    <div class="row"><label>Quiet from <input id="nfqf" type="time"></label><label>until <input id="nfqt" type="time"></label></div>
    <p class="dim small">In quiet hours notifications wait until they end (a severe flood warning does not). Each is sent once.</p>
    <div class="row"><button id="nfsave" class="primary" type="button">Save</button><button id="nftest" type="button">Send a test</button><button id="nfcheck" type="button">Check each step</button>
    <button id="nfnew" type="button">New topic</button></div>
    <p id="nfmsg" class="dim"></p><ol id="nfsteps" class="small"></ol></div>
  <div class="card"><h2>Sent lately</h2><div id="nflog" class="small dim">Nothing yet.</div></div>
<script>
const $ = id => document.getElementById(id), tok = $('t');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
const hdr = (json) => Object.assign({ Authorization: 'Bearer ' + tok.value }, json ? { 'Content-Type': 'application/json' } : {});
async function api(path, opts) {
  const r = await fetch(path, Object.assign({ headers: hdr(opts && opts.body) }, opts || {}));
  if (!r.ok) { let d = WA.words(r.status); try { d = (await r.json()).detail || d; } catch (e) {} throw new Error(WA.said(d, r.status)); }
  return r.status === 204 ? null : r.json();
}
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
function ago(iso) {
  if (!iso) return '';
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  return m < 1 ? 'just now' : m < 120 ? m + ' min ago' : m < 2880 ? Math.round(m / 60) + ' h ago' : Math.round(m / 1440) + ' days ago';
}
// --- notifications: an ntfy topic on World Assistant's own server ----------------------------------------
let nf = null;
function nfShow(d) {
  nf = d; $('nfon').checked = d.enabled; $('nfqf').value = d.quiet_from; $('nfqt').value = d.quiet_to;
  $('nfstate').textContent = d.connected ? 'The ntfy server is part of this install.' : 'No ntfy server: add docker-compose.tailscale.yml (see docs/notifications.md).';
  const how = $('nfhow'); how.replaceChildren();
  if (d.server) for (const [t, code] of [['Install the ntfy app (App Store or Google Play) on a phone that is on your tailnet.', null],
      ['In the app: Settings, Default server: ', d.server], ['Subscribe to the topic: ', d.topic], ['Or open on the phone: ', d.subscribe], ['Then press "Send a test" here.', null]]) {
    const li = el('li', null, t); if (code) li.append(el('code', null, code)); how.append(li); }
  const pp = $('nfpeople'); pp.replaceChildren();
  if ((d.people || []).length) {  // what is meant for one person (a household job) goes to their own topic
    pp.append(el('p', 'dim', 'Each person\'s own topic, for what is meant for them alone (their household jobs). Subscribe on their own phone:'));
    for (const p of d.people) { const r = el('div'); r.append(el('b', null, p.name + ': '), el('code', null, p.subscribe || p.topic)); pp.append(r); }
  }
  $('nfkinds').replaceChildren(...Object.entries(d.kind_names).map(([k, name]) => { const l = el('label', 'row'), c = el('input'); c.type = 'checkbox'; c.style.width = 'auto';
    c.checked = !!d.kinds[k]; c.dataset.kind = k; l.append(c, document.createTextNode(' ' + name)); return l; }));
}
async function nfLoad() {
  try { nfShow(await api('/v1/notify/settings'));
    const lg = (await api('/v1/notify/log')).sent; if (lg.length) $('nflog').replaceChildren(...lg.map(x => el('div', x.ok ? null : 'err',
      new Date(x.at).toLocaleString('en-GB') + ' · ' + x.title + (x.ok ? '' : ' (not sent: ' + x.error + ')')))); }
  catch (e) { $('nfmsg').textContent = e.message; }
}
async function nfPut(extra) {
  const kinds = {}; document.querySelectorAll('#nfkinds input').forEach(c => { kinds[c.dataset.kind] = c.checked; });
  nfShow(await api('/v1/notify/settings', { method: 'PUT', body: JSON.stringify(Object.assign({ enabled: $('nfon').checked, kinds, quiet_from: $('nfqf').value, quiet_to: $('nfqt').value }, extra || {})) }));
}
$('nfcheck').onclick = async () => {
  const box = $('nfsteps'); box.replaceChildren(); $('nfmsg').textContent = 'Checking…';
  try {
    const r = await api('/v1/notify/check', { method: 'POST' });
    for (const s of r.steps) {
      const li = el('li', s.ok === false ? 'bad' : s.ok ? 'good' : 'dim');
      li.append(el('b', null, (s.ok === false ? '✗ ' : s.ok ? '✓ ' : '? ') + s.step + ': '), document.createTextNode(s.detail)); box.append(li);
    }
    const bad = r.steps.find(s => s.ok === false);
    $('nfmsg').textContent = (bad ? 'The first thing to fix: ' + bad.step + '.' : 'Everything World Assistant can check works.') +
      (r.subscribe ? ' The phone subscribes to ' + r.subscribe : '');
  } catch (e) { $('nfmsg').textContent = e.message; }
};
$('nfsave').onclick = async () => { try { await nfPut(); $('nfmsg').textContent = 'Saved.'; } catch (e) { $('nfmsg').textContent = e.message; } };
$('nftest').onclick = async () => { $('nfmsg').textContent = 'Sending…'; try { await api('/v1/notify/test', { method: 'POST' }); $('nfmsg').textContent = 'Sent: it should be on your phone now.'; nfLoad(); }
  catch (e) { $('nfmsg').textContent = 'Not sent: ' + e.message; } };
$('nfnew').onclick = async () => { if (!confirm('Make a new topic? The phone must subscribe to the new one.')) return;
  try { await nfPut({ new_topic: true }); $('nfmsg').textContent = 'New topic made: subscribe to it on the phone.'; } catch (e) { $('nfmsg').textContent = e.message; } };

async function load() {
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  $('msg').textContent = '';
  nfLoad();
}
$('go').onclick = load;
if (tok.value) load();
</script></main></body></html>"""


@page_router.get("/notifications", response_class=HTMLResponse)
async def notifications_page(request: Request) -> str:
    return themed(PAGE, "notifications", request)
