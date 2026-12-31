"""The scan listener (docker-compose.scanner.yml): makes World Assistant a destination on the printer's own panel, under
Scan > Computer (WSD), with no Epson (or other) software.

It speaks WS-Scan, the standard "Web Services for Devices" scan protocol most network printers offer:

    1. Subscribe   it subscribes to the printer's ScanAvailableEvent (WS-Eventing), giving the name to show on the panel
                   and the address the printer calls back (WA_SCAN_NOTIFY: this server's LAN address and the published
                   port). The printer grants at most 15 minutes, so the subscription is renewed every 10, and made again
                   if the printer restarted.
    2. Event       when someone picks it on the panel and presses Start, the printer posts a ScanAvailableEvent here.
                   Only posts from the printer's own address are listened to.
    3. Scan        it asks the printer for the job (CreateScanJob, A4 from the glass at WA_SCAN_DPI) and fetches the image
                   (RetrieveImage, which comes back as MTOM multipart), then saves it in WA_SCANS_DIR/incoming. The worker
                   joins pages scanned within a few minutes of each other into one letter and reads it (app/modules/inbox/
                   scans.py).

It holds no keys and runs as an unprivileged user with a read-only file system; it reaches only the printer. The
protocol's shape follows Microsoft's WS-Scan specification and what Epson printers answer, as recorded by the MIT-licensed
epson-scan-to-mac project (Sigma-Snaken).

    python -m app.modules.scans.listener
"""

from __future__ import annotations

import email.parser
import email.policy
import http.server
import ipaddress
import json
import logging
import os
import socket
import threading
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from xml.etree import (
    ElementTree as ET,  # nosec B405 - short replies from the printer only, size-capped below
)
from xml.sax.saxutils import escape

import httpx

log = logging.getLogger("wa.scanner")
NS = {
    "soap": "http://www.w3.org/2003/05/soap-envelope",
    "wsa": "http://schemas.xmlsoap.org/ws/2004/08/addressing",
    "wse": "http://schemas.xmlsoap.org/ws/2004/08/eventing",
    "wscn": "http://schemas.microsoft.com/windows/2006/08/wdp/scan",
}
SCAN = NS["wscn"]
ANON = "http://schemas.xmlsoap.org/ws/2004/08/addressing/role/anonymous"
PORT = 6390
RENEW_S = 600
LOOK_S = 5  # how often the printer chosen on the Scans page is looked at
PRINTER_FILE = "printer.json"  # {"address": ...}: written by the Scans page, read here; WA_SCAN_PRINTER until there is one


SETTINGS_FILE = "scan-settings.json"  # {"high_dpi": 600, "recipe": true}: the extra names on the panel (0 or none: not offered)
MOST_DPI = 1200  # beyond this a page is too big to put together comfortably (an A4 page at 1200 dpi is 140 megapixels)


def recipe_offered(out: Path) -> bool:
    """Whether "World Assistant (recipe)" is on the printer's panel (set on the Scans page)."""
    try:
        return bool(json.loads((out / SETTINGS_FILE).read_text()).get("recipe"))
    except (OSError, ValueError, AttributeError, TypeError):
        return False


def look_asked(out: Path) -> str:
    """When "Check the printer" was last pressed on the Scans page ("" if never)."""
    try:
        return str(json.loads((out / SETTINGS_FILE).read_text()).get("look") or "")
    except (OSError, ValueError, AttributeError, TypeError):
        return ""


def high_dpi(out: Path) -> int:
    """The high-resolution choice set on the Scans page (0: not offered on the panel)."""
    try:
        v = int(json.loads((out / SETTINGS_FILE).read_text()).get("high_dpi") or 0)
    except (OSError, ValueError, AttributeError, TypeError):
        return 0
    return v if 0 < v <= MOST_DPI else 0


def chosen_printer(out: Path, default: str = "") -> str:
    """The printer's address chosen on the Scans page, else WA_SCAN_PRINTER's (from setup)."""
    try:
        a = str(json.loads((out / PRINTER_FILE).read_text()).get("address") or "").strip()
    except (OSError, ValueError, AttributeError):
        a = ""
    return a or default
RETRY_S = 60
MAX_EVENT = 256_000
MAX_IMAGE = 60_000_000
MAX_XML = 2_000_000
A4_W, A4_H = 8267, 11692  # thousandths of an inch
SOURCES = {"glass": ("Platen", "", 1), "feeder": ("ADF", " (feeder)", 0)}  # 0: the whole stack in the feeder
CLIENT_ID = f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_DNS, 'world-assistant-scan-listener')}"


def envelope(to: str, action: str, body: str, header: str = "") -> bytes:
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        f'<soap:Envelope xmlns:soap="{NS["soap"]}" xmlns:wsa="{NS["wsa"]}" xmlns:wse="{NS["wse"]}" xmlns:wscn="{SCAN}">'
        f"<soap:Header><wsa:To>{escape(to)}</wsa:To><wsa:Action>{action}</wsa:Action>"
        f"<wsa:MessageID>urn:uuid:{uuid.uuid4()}</wsa:MessageID>"
        f"<wsa:ReplyTo><wsa:Address>{ANON}</wsa:Address></wsa:ReplyTo>"
        f"<wsa:From><wsa:Address>{CLIENT_ID}</wsa:Address></wsa:From>{header}</soap:Header>"
        f"<soap:Body>{body}</soap:Body></soap:Envelope>"
    ).encode()


def parse(xml: bytes) -> ET.Element:
    if len(xml) > MAX_XML or b"<!DOCTYPE" in xml[:2000] or b"<!ENTITY" in xml[:20000]:
        raise ValueError("not a reply a printer sends")
    return ET.fromstring(xml)  # nosec B314 - no DTDs or entities (refused above), size-capped


def find(xml: bytes, path: str) -> str | None:
    try:
        el = parse(xml).find(path, NS)
    except (ET.ParseError, ValueError):
        return None
    return el.text.strip() if el is not None and el.text else None


HIGH = ":archive"  # a destination's context ends with this when it is to archive: scanned at the high resolution
RECIPE = ":recipe"  # ... and this when what it scans is a recipe (straight to the Recipes page, not read as post)


def source_of(ctx: str) -> str:
    return ctx.removesuffix(HIGH).removesuffix(RECIPE)


def destinations(sources: list[str], high: bool, recipe: bool = False) -> list[str]:
    """The names on the printer's panel, as their contexts: each source, and its high-resolution and recipe twins when
    offered."""
    return [d for s in sources for d in [s] + ([s + HIGH] if high else []) + ([s + RECIPE] if recipe else [])]


def display_name(name: str, ctx: str) -> str:
    extra = " (archive)" if ctx.endswith(HIGH) else " (recipe)" if ctx.endswith(RECIPE) else ""
    return (name + SOURCES[source_of(ctx)][1] + extra)[:40]


def subscribe_body(notify: str, name: str, sources: list[str], high: bool = False, recipe: bool = False) -> str:
    dests = "".join(
        f"<wscn:ScanDestination><wscn:ClientDisplayName>{escape(display_name(name, d))}</wscn:ClientDisplayName>"
        f"<wscn:ClientContext>{d}</wscn:ClientContext></wscn:ScanDestination>"
        for d in destinations(sources, high, recipe)
    )
    ref = f"<wsa:ReferenceParameters><wse:Identifier>{CLIENT_ID}</wse:Identifier></wsa:ReferenceParameters>"
    return (
        f"<wse:Subscribe><wse:EndTo><wsa:Address>{escape(notify)}</wsa:Address>{ref}</wse:EndTo>"
        '<wse:Delivery Mode="http://schemas.xmlsoap.org/ws/2004/08/eventing/DeliveryModes/Push">'
        f"<wse:NotifyTo><wsa:Address>{escape(notify)}</wsa:Address>{ref}</wse:NotifyTo></wse:Delivery>"
        "<wse:Expires>PT1H</wse:Expires>"
        '<wse:Filter Dialect="http://schemas.xmlsoap.org/ws/2006/02/devprof/Action">'
        f"{SCAN}/ScanAvailableEvent</wse:Filter><wscn:ScanDestinations>{dests}</wscn:ScanDestinations></wse:Subscribe>"
    )


def ticket(source: str, dpi: int, name: str, high: bool = False) -> str:
    """What to scan: the whole A4 glass (or the feeder's stack) in colour at `dpi`. A high-resolution scan is kept for
    the archive, so it is compressed less and marked as mixed text and pictures."""
    src, _, images = SOURCES[source]
    region = (
        "<wscn:ScanRegion><wscn:ScanRegionXOffset>0</wscn:ScanRegionXOffset><wscn:ScanRegionYOffset>0</wscn:ScanRegionYOffset>"
        f"<wscn:ScanRegionWidth>{A4_W}</wscn:ScanRegionWidth><wscn:ScanRegionHeight>{A4_H}</wscn:ScanRegionHeight></wscn:ScanRegion>"
        "<wscn:ColorProcessing>RGB24</wscn:ColorProcessing>"
        f"<wscn:Resolution><wscn:Width>{dpi}</wscn:Width><wscn:Height>{dpi}</wscn:Height></wscn:Resolution>"
    )
    return (
        "<wscn:ScanTicket><wscn:JobDescription><wscn:JobName>post</wscn:JobName>"
        f"<wscn:JobOriginatingUserName>{escape(name)}</wscn:JobOriginatingUserName></wscn:JobDescription>"
        f"<wscn:DocumentParameters><wscn:Format>exif</wscn:Format><wscn:CompressionQualityFactor>{85 if high else 50}</wscn:CompressionQualityFactor>"
        f"<wscn:ImagesToTransfer>{images}</wscn:ImagesToTransfer><wscn:InputSource>{src}</wscn:InputSource>"
        f"<wscn:ContentType>{'Mixed' if high else 'Text'}</wscn:ContentType>"
        f"<wscn:InputSize><wscn:InputMediaSize><wscn:Width>{A4_W}</wscn:Width><wscn:Height>{A4_H}</wscn:Height></wscn:InputMediaSize></wscn:InputSize>"
        "<wscn:Exposure><wscn:ExposureSettings><wscn:Contrast>0</wscn:Contrast><wscn:Brightness>0</wscn:Brightness>"
        "<wscn:Sharpness>0</wscn:Sharpness></wscn:ExposureSettings></wscn:Exposure>"
        "<wscn:Scaling><wscn:ScalingWidth>100</wscn:ScalingWidth><wscn:ScalingHeight>100</wscn:ScalingHeight></wscn:Scaling>"
        f"<wscn:Rotation>0</wscn:Rotation><wscn:MediaSides><wscn:MediaFront>{region}</wscn:MediaFront></wscn:MediaSides>"
        "</wscn:DocumentParameters></wscn:ScanTicket>"
    )


def image_of(ctype: str, body: bytes) -> bytes | None:
    """RetrieveImage answers with MTOM (multipart/related): the image is the part that is not XML."""
    if "multipart" not in ctype.lower() or len(body) > MAX_IMAGE:
        return None
    msg = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(f"Content-Type: {ctype}\r\n\r\n".encode() + body)
    for part in msg.iter_parts():
        if "xml" not in part.get_content_type():
            data = part.get_payload(decode=True)
            return data if isinstance(data, bytes) and data else None
    return None


class Listener:
    def __init__(self, printer: str, notify: str, out: Path, name: str = "World Assistant", dpi: int = 300,
                 sources: list[str] | None = None, url: str | None = None, client: httpx.Client | None = None) -> None:  # fmt: skip
        self.printer, self.notify, self.out, self.name, self.dpi = printer, notify, out, name, dpi
        self._fixed_url = url
        self.url = url or f"http://{printer}:80/WDP/SCAN"
        self.default = printer
        self.sources = sources or ["glass"]
        self.http = client or httpx.Client(timeout=90)
        self.sub_id: str | None = None
        self.tokens: dict[str, str] = {}
        self.lock = threading.Lock()
        self.state: dict[str, Any] = {"name": name, "printer": printer, "subscribed": False, "error": None, "since": None,
                                      "renewed": None, "last_scan": None, "scans": 0}  # fmt: skip
        self.printer_ips = _addresses(printer)
        self.check_peer = True
        self.high_dpi = high_dpi(out)
        self.state.update(high_dpi=self.high_dpi or None, dpi=dpi)
        self.recipe = recipe_offered(out)
        self.state["recipe"] = self.recipe
        self.looked = look_asked(out)

    def post(self, action: str, body: str, header: str = "") -> tuple[str, bytes]:
        r = self.http.post(self.url, content=envelope(self.url, action, body, header),
                           headers={"Content-Type": "application/soap+xml; charset=utf-8"})  # fmt: skip
        return r.headers.get("content-type", ""), r.content

    def subscribe(self) -> None:
        _, resp = self.post(f"{NS['wse']}/Subscribe", subscribe_body(self.notify, self.name, self.sources, bool(self.high_dpi), self.recipe))
        root = parse(resp)
        sub = root.find(".//wse:Identifier", NS)
        if sub is None or not sub.text:
            fault = root.find(".//soap:Reason/soap:Text", NS)
            raise RuntimeError("the printer did not take the subscription" + (": " + fault.text if fault is not None and fault.text else ""))
        tokens = {d.findtext("wscn:ClientContext", namespaces=NS) or "": d.findtext("wscn:DestinationToken", namespaces=NS) or ""
                  for d in root.iterfind(".//wscn:DestinationResponse", NS)}  # fmt: skip
        with self.lock:
            self.sub_id, self.tokens = sub.text.strip(), {k: v for k, v in tokens.items() if k and v}
        now = _now()
        self.state.update(subscribed=True, error=None, since=now, renewed=now)
        self.save_state()
        log.info("on the printer's panel as %s", ", ".join(display_name(self.name, d) for d in self.tokens
                                                           if source_of(d) in SOURCES))  # fmt: skip
        self.capabilities()

    def capabilities(self) -> None:
        """The resolutions the printer's scanner offers (from the glass, and the feeder if it has one), for the Scans page.
        A printer that does not say leaves the list empty; scanning is not affected."""
        body = ("<wscn:GetScannerElementsRequest><wscn:RequestedElements><wscn:Name>wscn:ScannerConfiguration</wscn:Name>"
                "</wscn:RequestedElements></wscn:GetScannerElementsRequest>")  # fmt: skip
        try:
            _, resp = self.post(f"{SCAN}/GetScannerElements", body)
            root = parse(resp)
        except (httpx.HTTPError, ValueError, ET.ParseError):
            return
        found = {}
        for src, path in (("glass", ".//wscn:Platen/wscn:PlatenResolutions"), ("feeder", ".//wscn:ADF/wscn:ADFFront/wscn:ADFResolutions")):
            el = root.find(path, NS)
            if el is None:
                continue
            w = {int(x.text) for x in el.iterfind("wscn:Widths/wscn:Width", NS) if x.text and x.text.strip().isdigit()}
            h = {int(x.text) for x in el.iterfind("wscn:Heights/wscn:Height", NS) if x.text and x.text.strip().isdigit()}
            dpis = sorted((w & h) if h else w)
            if dpis:
                found[src] = dpis
        if found:
            self.state.update(resolutions=found, looked=_now())
            self.save_state()

    def renew(self) -> bool:
        if not self.sub_id:
            return False
        try:
            _, resp = self.post(f"{NS['wse']}/Renew", "<wse:Renew><wse:Expires>PT1H</wse:Expires></wse:Renew>",
                                f"<wse:Identifier>{escape(self.sub_id)}</wse:Identifier>")  # fmt: skip
        except httpx.HTTPError:
            return False
        if b"RenewResponse" in resp:
            self.state.update(renewed=_now())
            self.save_state()
            return True
        return False

    def unsubscribe(self) -> None:
        if self.sub_id:
            try:
                self.post(f"{NS['wse']}/Unsubscribe", "<wse:Unsubscribe/>", f"<wse:Identifier>{escape(self.sub_id)}</wse:Identifier>")
            except httpx.HTTPError:
                pass

    def set_printer(self, printer: str) -> None:
        """Another printer (its address changed on the Scans page): off the old one's panel, onto the new one's."""
        self.unsubscribe()
        with self.lock:
            self.printer, self.sub_id, self.tokens = printer, None, {}
            self.url = self._fixed_url or f"http://{printer}:80/WDP/SCAN"
        self.printer_ips = _addresses(printer)
        self.state.update(printer=printer, subscribed=False, error=None if printer else "no printer chosen yet: set its address on the Scans page",
                          since=None, renewed=None)  # fmt: skip
        self.save_state()
        log.info("the printer is now %s", printer or "(none)")

    def _wait(self, stop: threading.Event, seconds: float) -> bool:
        """Wait, but not past a change of printer on the Scans page (then switch to it). True if it changed."""
        end = time.monotonic() + seconds
        while not stop.is_set() and time.monotonic() < end:
            now = chosen_printer(self.out, self.default)
            if now != self.printer:
                self.set_printer(now)
                return True
            hi = high_dpi(self.out)
            if hi != self.high_dpi:  # offered, changed or taken off: the panel's names are set again
                was = bool(self.high_dpi)
                self.high_dpi = hi
                self.state["high_dpi"] = hi or None
                if was != bool(hi):
                    self.unsubscribe()
                    with self.lock:
                        self.sub_id, self.tokens = None, {}
                    return True
                self.save_state()
            ask = look_asked(self.out)
            if ask != self.looked:  # "Check the printer" on the Scans page: what its scanner offers is asked again
                self.looked = ask
                self.capabilities()
            rec = recipe_offered(self.out)
            if rec != self.recipe:  # "World Assistant (recipe)" offered or taken off: the panel's names are set again
                self.recipe = rec
                self.state["recipe"] = rec
                self.unsubscribe()
                with self.lock:
                    self.sub_id, self.tokens = None, {}
                return True
            stop.wait(min(LOOK_S, max(0.0, end - time.monotonic())))
        return False

    def keep_subscribed(self, stop: threading.Event) -> None:
        while not stop.is_set():
            if not self.printer:
                self._wait(stop, RENEW_S)
                continue
            if not self.renew():
                try:
                    self.subscribe()
                except (httpx.HTTPError, RuntimeError, ValueError, ET.ParseError) as exc:
                    self.state.update(subscribed=False, error=_why(exc))
                    self.save_state()
                    log.warning("the printer could not be subscribed to (%s); trying again in a minute", _why(exc))
                    self._wait(stop, RETRY_S)
                    continue
            self._wait(stop, RENEW_S)

    def allowed(self, peer: str) -> bool:
        return not self.check_peer or not self.printer_ips or peer in self.printer_ips

    def refused(self, peer: str) -> None:
        self._failed(f"a scan event came from {peer}, not the printer ({', '.join(sorted(self.printer_ips))}); if Docker "
                     "hides the printer's address, set WA_SCAN_CHECK_PEER=false", None)  # fmt: skip

    def on_event(self, body: bytes) -> str | None:
        """A ScanAvailableEvent from the panel: returns the destination it was for (None if it was not one)."""
        if b"ScanAvailableEvent" not in body:
            return None
        ctx, scan_id = find(body, ".//wscn:ClientContext"), find(body, ".//wscn:ScanIdentifier")
        if not ctx or not scan_id:
            return None
        threading.Thread(target=self.scan, args=(ctx, scan_id), daemon=True).start()
        return ctx

    def scan(self, ctx: str, scan_id: str) -> list[Path]:
        with self.lock:
            token = self.tokens.get(ctx)
        source, high, recipe = source_of(ctx), ctx.endswith(HIGH), ctx.endswith(RECIPE)
        if source not in SOURCES or not token or (high and not self.high_dpi) or (recipe and not self.recipe):
            log.warning("a scan for a destination this listener did not register (%s)", ctx[:40])
            return []
        dpi = self.high_dpi if high else self.dpi
        body = (f"<wscn:CreateScanJobRequest><wscn:ScanIdentifier>{escape(scan_id)}</wscn:ScanIdentifier>"
                f"<wscn:DestinationToken>{escape(token)}</wscn:DestinationToken>{ticket(source, dpi, self.name, high)}</wscn:CreateScanJobRequest>")  # fmt: skip
        try:
            _, resp = self.post(f"{SCAN}/CreateScanJob", body)
        except httpx.HTTPError as exc:
            self._failed("the printer did not start the scan", exc)
            return []
        job, job_token = find(resp, ".//wscn:JobId"), find(resp, ".//wscn:JobToken")
        if not job or not job_token:
            self._failed("the printer did not start the scan: " + (find(resp, ".//soap:Reason/soap:Text") or "no job"), None)
            return []
        stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
        saved: list[Path] = []
        for n in range(1, 101):
            req = (f"<wscn:RetrieveImageRequest><wscn:JobId>{escape(job)}</wscn:JobId><wscn:JobToken>{escape(job_token)}</wscn:JobToken>"
                   f"<wscn:DocumentDescription><wscn:DocumentName>{stamp}-{n}</wscn:DocumentName></wscn:DocumentDescription></wscn:RetrieveImageRequest>")  # fmt: skip
            try:
                ctype, resp = self.post(f"{SCAN}/RetrieveImage", req)
            except httpx.HTTPError as exc:
                self._failed("the page did not arrive", exc)
                break
            img = image_of(ctype, resp)
            if img is None:  # no more pages (the printer answers with a fault)
                break
            saved.append(self.keep(img, f"{stamp}-{n:03d}" + ("-recipe" if recipe else "-archive" if high else "")))
            if SOURCES[source][2] == 1:
                break
        if saved:
            self.state.update(last_scan=_now(), scans=int(self.state.get("scans") or 0) + len(saved), error=None)
            self.save_state()
            log.info("scanned %d page%s%s%s", len(saved), "" if len(saved) == 1 else "s", f" at {dpi} dpi, to archive" if high else "",
                     " (a recipe)" if recipe else "")  # fmt: skip
        return saved

    def keep(self, img: bytes, stem: str) -> Path:
        inc = self.out / "incoming"
        inc.mkdir(parents=True, exist_ok=True)
        tmp = inc / f".{stem}.part"
        tmp.write_bytes(img)
        final = inc / f"{stem}.jpg"
        os.replace(tmp, final)  # whole files only: the worker never sees half a page
        return final

    def _failed(self, what: str, exc: Exception | None) -> None:
        self.state.update(error=what + (f" ({_why(exc)})" if exc else ""))
        self.save_state()
        log.warning("%s", self.state["error"])

    def save_state(self) -> None:
        try:
            self.out.mkdir(parents=True, exist_ok=True)
            tmp = self.out / ".status.json.part"
            tmp.write_text(json.dumps(self.state))
            os.replace(tmp, self.out / "status.json")
            Path("/tmp/scan-listener-alive").touch()  # nosec B108 - the container's own tmpfs, for its health check
        except OSError:
            log.warning("could not write the scan listener's status", exc_info=True)


def handler_for(listener: Listener) -> type[http.server.BaseHTTPRequestHandler]:
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_POST(self) -> None:
            if not listener.allowed(self.client_address[0]):
                listener.refused(self.client_address[0])
                self.send_error(403)
                return
            n = int(self.headers.get("Content-Length") or 0)
            chunked = self.headers.get("Transfer-Encoding", "").lower() == "chunked"
            if n > MAX_EVENT or (not n and not chunked):
                self.send_error(413 if n else 411)
                return
            body = _chunked(self.rfile) if chunked else self.rfile.read(n)
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            listener.on_event(body)

        def do_GET(self) -> None:
            self.send_error(405)

        def log_message(self, fmt: str, *args: Any) -> None:
            pass

    return Handler


def _chunked(f: Any) -> bytes:
    data = b""
    while len(data) <= MAX_EVENT:
        size = int(f.readline().split(b";")[0].strip() or b"0", 16)
        if not size:
            f.readline()
            break
        data += f.read(min(size, MAX_EVENT + 1 - len(data)))
        f.readline()
    return data[:MAX_EVENT]


def _addresses(host: str) -> set[str]:
    try:
        return {str(ipaddress.ip_address(host))}
    except ValueError:
        pass
    try:
        return {a[4][0] for a in socket.getaddrinfo(host, None)}
    except OSError:
        return set()


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _why(exc: BaseException | None) -> str:
    return type(exc).__name__ if exc is not None else ""


def main() -> None:  # pragma: no cover - the container's entry point
    logging.basicConfig(level=os.environ.get("WA_LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    notify = os.environ.get("WA_SCAN_NOTIFY", "").strip()
    out = Path(os.environ.get("WA_SCANS_DIR", "/scans"))
    default = os.environ.get("WA_SCAN_PRINTER", "").strip()
    printer = chosen_printer(out, default)
    if not notify:
        raise SystemExit("set WA_SCAN_NOTIFY in .env (scripts/setup.sh asks)")
    sources = ["glass"] + (["feeder"] if os.environ.get("WA_SCAN_FEEDER", "").lower() in ("1", "true", "yes") else [])
    lis = Listener(printer, notify, out, os.environ.get("WA_SCAN_NAME", "World Assistant")[:40], int(os.environ.get("WA_SCAN_DPI", "300")), sources)
    lis.default = default
    lis.check_peer = os.environ.get("WA_SCAN_CHECK_PEER", "true").lower() not in ("0", "false", "no")
    if not printer:
        lis.state["error"] = "no printer chosen yet: set its address on the Scans page"
    server = http.server.ThreadingHTTPServer(("", PORT), handler_for(lis))  # nosec B104 - the published port the printer calls
    threading.Thread(target=server.serve_forever, daemon=True).start()
    stop = threading.Event()
    import signal

    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    lis.save_state()
    try:
        lis.keep_subscribed(stop)
    finally:
        lis.unsubscribe()
        server.shutdown()


if __name__ == "__main__":  # pragma: no cover
    main()
