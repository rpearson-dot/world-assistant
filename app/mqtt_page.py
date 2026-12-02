"""The MQTT page (/mqtt, Settings → MQTT): the broker World Assistant sends its sensors to for Home Assistant. It was a tab of
Settings; it holds no data and calls /v1/settings/mqtt."""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse

from app.pagestyle import themed

page_router = APIRouter(include_in_schema=False)

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant MQTT</title>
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
<h1>MQTT</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary" type="button">Load</button></div>
<p id="msg" class="err"></p>
  <div class="card"><h2>MQTT broker</h2>
  <p class="dim">Where World Assistant sends its sensors for Home Assistant. Leave the server empty to send nothing.</p>
  <p id="mqnow"></p>
  <div class="form">
    <label>Server<span class="hint">A host name or IP address. With encryption on, use the name the certificate is for.</span>
      <input id="mqhost" autocomplete="off" placeholder="192.168.1.10 or mqtt.example.com"></label>
    <div class="row">
      <label>Port<input id="mqport" type="number" min="1" max="65535" style="width:110px"></label>
      <label>User<input id="mquser" autocomplete="off" style="width:180px"></label>
      <label>Password<input id="mqpw" type="password" autocomplete="new-password" placeholder="Leave empty to keep"></label>
    </div>
    <label class="switch"><input id="mqtls" type="checkbox"> <span><b>Encrypted (TLS)</b><br>
      <span class="hint" id="mqtlshint">The broker's certificate is checked against the server name. Your own certificate
      authority (scripts/mqtt-ca.sh) is trusted automatically.</span></span></label>
  </div>
  <p id="mqbundled" class="note" hidden>This is the broker bundled with World Assistant. Its password is managed by the stack
  (mqtt_password.txt), and inside the stack the connection never leaves this server, so encryption is not needed here.
  To encrypt connections from outside (a car's OVMS module), add certificates to the broker (docs/mqtt-tls.md).</p>
  <div class="row" style="margin-top:12px"><button id="mqtest" type="button">Test connection</button>
    <button id="mqsave" class="primary" type="button">Save</button><button id="mqreset" type="button">Use .env</button>
    <button id="mqca" type="button" hidden>Download ca.pem</button>
    <span id="mqmsg" class="dim"></span></div></div>
<script>
const $ = id => document.getElementById(id), tok = $('t');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
const hdr = (json) => Object.assign({ Authorization: 'Bearer ' + tok.value }, json ? { 'Content-Type': 'application/json' } : {});
async function api(path, opts) {
  const r = await fetch(path, Object.assign({ headers: hdr(opts && opts.body) }, opts || {}));
  if (!r.ok) { let d = r.status; try { d = (await r.json()).detail || d; } catch (e) {} throw new Error(d); }
  return r.status === 204 ? null : r.json();
}
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };
function ago(iso) {
  if (!iso) return '';
  const m = Math.round((Date.now() - new Date(iso)) / 60000);
  return m < 1 ? 'just now' : m < 120 ? m + ' min ago' : m < 2880 ? Math.round(m / 60) + ' h ago' : Math.round(m / 1440) + ' days ago';
}
// --- MQTT --------------------------------------------------------------------------------------------------
let mq = null;
function mqForm() {
  return { host: $('mqhost').value.trim(), port: parseInt($('mqport').value, 10) || ($('mqtls').checked ? 8883 : 1883),
    user: $('mquser').value.trim(), tls: $('mqtls').checked, password: $('mqpw').value || null };
}
function mqShow(d) {
  mq = d;
  $('mqhost').value = d.host; $('mqport').value = d.port; $('mquser').value = d.user; $('mqtls').checked = d.tls; $('mqpw').value = '';
  const WHERE = { settings: 'saved here', file: 'in mqtt_password.txt', env: 'in the environment' };
  $('mqpw').placeholder = d.password_set ? 'Set ' + (WHERE[d.password_source] || 'in the ' + d.password_source) + ': leave empty to keep' : 'None set';
  $('mqbundled').hidden = !d.bundled; $('mqpw').disabled = d.bundled;
  const lp = d.last_publish, where = d.host ? d.host + ':' + d.port : 'nowhere';
  const state = !d.active ? 'Not publishing: no server set.'
    : lp && lp.ok ? 'Publishing to ' + where + (d.tls ? ', encrypted' : ', not encrypted') + '. Last sent ' + ago(lp.at) + '.'
    : lp ? 'Could not publish to ' + where + ': ' + lp.error : 'Publishing to ' + where + '; the first send is due within a few minutes.';
  $('mqnow').textContent = state + (d.source === 'settings' ? ' (Settings here, which override .env.)' : ' (From .env.)');
  $('mqnow').className = lp && !lp.ok && d.active ? 'err' : 'dim';
  $('mqreset').disabled = d.source !== 'settings';
  $('mqca').hidden = !d.ca_available;
}
// the CA certificate made by scripts/mqtt-ca.sh, for the OVMS module and Home Assistant to trust
$('mqca').onclick = async () => {
  const r = await fetch('/v1/settings/mqtt/ca', { headers: hdr() });
  if (!r.ok) { $('mqmsg').textContent = 'No CA certificate: ' + r.status; return; }
  const url = URL.createObjectURL(await r.blob()), a = document.createElement('a');
  a.href = url; a.download = 'world-assistant-mqtt-ca.pem'; document.body.append(a); a.click(); a.remove(); URL.revokeObjectURL(url);
};
// switching encryption moves the port between the usual pair, unless a custom one was chosen
$('mqtls').onchange = () => {
  const p = $('mqport').value;
  if ($('mqtls').checked && (p === '' || p === '1883')) $('mqport').value = 8883;
  if (!$('mqtls').checked && (p === '' || p === '8883')) $('mqport').value = 1883;
};
async function mqLoad() { try { mqShow(await api('/v1/settings/mqtt')); } catch (e) { $('mqmsg').textContent = e.message; } }
$('mqtest').onclick = async () => {
  $('mqmsg').textContent = 'Connecting...';
  try { const r = await api('/v1/settings/mqtt/test', { method: 'POST', body: JSON.stringify(mqForm()) });
    $('mqmsg').textContent = r.ok ? 'Connected.' : 'Could not connect: ' + r.error; $('mqmsg').className = r.ok ? 'ok' : 'err'; }
  catch (e) { $('mqmsg').textContent = e.message; $('mqmsg').className = 'err'; }
};
$('mqsave').onclick = async () => {
  try { mqShow(await api('/v1/settings/mqtt', { method: 'PUT', body: JSON.stringify(mqForm()) }));
    $('mqmsg').textContent = 'Saved. The worker uses it from its next send (every few minutes).'; $('mqmsg').className = 'dim'; }
  catch (e) { $('mqmsg').textContent = e.message; $('mqmsg').className = 'err'; }
};
$('mqreset').onclick = async () => {
  try { mqShow(await api('/v1/settings/mqtt', { method: 'DELETE' })); $('mqmsg').textContent = 'Back to the settings in .env.'; $('mqmsg').className = 'dim'; }
  catch (e) { $('mqmsg').textContent = e.message; }
};

async function load() {
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  $('msg').textContent = '';
  mqLoad();
}
$('go').onclick = load;
if (tok.value) load();
</script></main></body></html>"""


@page_router.get("/mqtt", response_class=HTMLResponse)
async def mqtt_page(request: Request) -> str:
    return themed(PAGE, "mqtt", request)
