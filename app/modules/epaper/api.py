"""The e-paper screen: a picture of what matters now, 800 by 480 in black and white, for a screen that wakes, fetches it
and sleeps (a TRMNL, or a SwitchBot Weather Station given open firmware).

    GET  /v1/epaper/screen.png   the picture of a screen's current page (also .bmp); with a token, from the home
                                 network, or with the short-lived signature /api/display hands out
    GET  /v1/epaper/settings     the pages, their panels, what each button does, how often to wake; PUT to change
    GET  /v1/epaper/panels       what can be a panel: every question the assistant answers without being told more,
                                 and the screen's own sensors
    GET  /v1/epaper/devices      each screen seen: its page, battery, signal and readings
    POST /v1/epaper/report       a screen sends what its own sensors read (indoor, its outdoor sensor, battery)
    POST /v1/epaper/button       a screen says a button was pressed; the answer is the picture to show now
    GET  /api/display            TRMNL's "bring your own server" call: where the picture is and when to wake next
    GET  /api/setup              TRMNL's first call; answered on the home network only

Each panel is an assistant tool's answer (the weather, trains home, jobs due ...), so anything the assistant can tell
you can be on the screen. A panel that fails or takes over 8 seconds says so, and the rest still draw. A picture is
kept a minute. A screen's readings go to Home Assistant as a device of their own (when MQTT is set up), so replacing a
screen's firmware does not lose its thermometer or its outdoor sensor."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.auth import require_token
from app.modules.epaper import render as R

log = logging.getLogger("wa.epaper")
router = APIRouter(prefix="/v1/epaper", tags=["epaper"])
device_router = APIRouter(tags=["epaper"])
SETTINGS_KEY = "epaper"
DEVICES_KEY = "epaper.devices"
READINGS = "screen_readings"  # the panel of the screen's own sensors (not an assistant tool)
DEFAULTS: dict[str, Any] = {
    "pages": [{"name": "Today", "panels": ["weather", "trains_home", "household_due", "solar_battery", "bus", "bank_holidays"]}],
    "refresh_min": 15, "heading": "",
    "buttons": {"1": "previous_page", "2": "next_page", "3": "refresh"},
}  # fmt: skip
PAGE_ACTIONS = ("next_page", "previous_page", "first_page", "refresh")
HA_DOMAINS = {"scene": "turn_on", "script": "turn_on", "button": "press", "input_button": "press", "switch": "toggle",
              "light": "toggle", "fan": "toggle", "automation": "trigger"}  # fmt: skip
MAX_PAGES, MAX_PANELS, MAX_BUTTONS = 5, 6, 8
PANEL_S = 8.0
KEEP_S = 60
SIG_S = 15 * 60
_KEY = secrets.token_bytes(32)  # only when no api_token is set (signatures then last until a restart)
TZ = ZoneInfo("Europe/London")
# read-only, no required argument, but each needs to be told what (a subject, a postcode, a station) or answers at length
NOT_PANELS = {"tell_me_about", "postcode", "station", "list_options", "price_list", "watch_trip", "wishlist_check", "outdoors_check"}


class PageIn(BaseModel):
    name: str = Field("Page", min_length=1, max_length=24)
    panels: list[str] = Field(default_factory=list, max_length=MAX_PANELS)


class SettingsIn(BaseModel):
    pages: list[PageIn] = Field(default_factory=lambda: [PageIn(**p) for p in DEFAULTS["pages"]], min_length=1, max_length=MAX_PAGES)
    refresh_min: int = Field(15, ge=5, le=240)
    heading: str = Field("", max_length=40)
    buttons: dict[str, str] = Field(default_factory=lambda: dict(DEFAULTS["buttons"]))


class ReportIn(BaseModel):
    device: str | None = Field(None, max_length=40)
    temperature: float | None = Field(None, ge=-40, le=85)
    humidity: float | None = Field(None, ge=0, le=100)
    outdoor_temperature: float | None = Field(None, ge=-60, le=85)
    outdoor_humidity: float | None = Field(None, ge=0, le=100)
    outdoor_battery: int | None = Field(None, ge=0, le=100)
    battery_v: float | None = Field(None, ge=0, le=10)
    battery_pct: int | None = Field(None, ge=0, le=100)
    rssi: int | None = Field(None, ge=-130, le=0)


class ButtonIn(BaseModel):
    device: str | None = Field(None, max_length=40)
    button: str = Field(..., min_length=1, max_length=8)
    long: bool = False


def device_id(raw: str | None) -> str:
    """A screen's own id (TRMNL sends its MAC address), made safe for keys and Home Assistant: lower-case letters and
    digits. "screen" when it gives none."""
    v = re.sub(r"[^a-z0-9]", "", (raw or "").lower())[:24]
    return v or "screen"


def valid_action(a: str) -> bool:
    if a in ("", *PAGE_ACTIONS):
        return True
    m = re.fullmatch(r"ha:([a-z_]+)\.[a-z0-9_]+", a)
    return bool(m and m[1] in HA_DOMAINS)


def normalise(got: dict[str, Any]) -> dict[str, Any]:
    """Saved settings in today's shape (a single list of panels, from before pages, becomes the first page)."""
    st = {**DEFAULTS, **{k: got[k] for k in DEFAULTS if k in got}}
    if "pages" not in got and isinstance(got.get("panels"), list):
        st["pages"] = [{"name": "Today", "panels": list(got["panels"])[:MAX_PANELS]}]
    st["buttons"] = {str(k): str(v) for k, v in (st.get("buttons") or {}).items() if valid_action(str(v))}
    return st


async def _get(engine: Any, key: str) -> Any:
    try:
        async with engine.connect() as conn:
            v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": key})).scalar()
    except Exception as exc:  # noqa: BLE001 - the defaults draw a screen
        log.info("epaper: %s not read: %s", key, exc)
        return None
    return json.loads(v) if isinstance(v, str) else v


async def _put(engine: Any, key: str, value: Any) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
                                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
                           {"k": key, "v": json.dumps(value, default=str)})  # fmt: skip


async def settings(engine: Any) -> dict[str, Any]:
    got = await _get(engine, SETTINGS_KEY)
    return normalise(got if isinstance(got, dict) else {})


async def devices(engine: Any) -> dict[str, dict[str, Any]]:
    got = await _get(engine, DEVICES_KEY)
    return got if isinstance(got, dict) else {}


async def _device_update(engine: Any, dev: str, **fields: Any) -> dict[str, Any]:
    """Merge what a screen said or did into what is kept about it, and give back the whole record."""
    all_ = await devices(engine)
    d = {**all_.get(dev, {}), **{k: v for k, v in fields.items() if v is not None}, "seen": datetime.now(UTC).isoformat()}
    all_[dev] = d
    try:
        await _put(engine, DEVICES_KEY, dict(list(all_.items())[-12:]))  # a dozen screens is plenty
    except Exception as exc:  # noqa: BLE001 - the picture still draws
        log.info("epaper: screen %s not kept: %s", dev, exc)
    return d


def _key() -> bytes:
    from app.config import get_settings

    tok = get_settings().api_token
    return hmac.new(tok.encode(), b"wa-epaper picture links", hashlib.sha256).digest() if tok else _KEY  # a key of its own, from the token


def sign(expires: int, dev: str = "screen") -> str:
    return hmac.new(_key(), f"epaper:{dev}:{expires}".encode(), hashlib.sha256).hexdigest()[:32]


def signed_ok(expires: str | None, sig: str | None, now: float | None = None, dev: str = "screen") -> bool:
    if not expires or not sig or not expires.isdigit():
        return False
    if int(expires) < (now or time.time()):
        return False
    return hmac.compare_digest(sign(int(expires), dev), sig)


async def _allowed(request: Request, token: str | None) -> None:
    """The home network, the main token or a client's token (as Authorization or TRMNL's Access-Token header)."""
    from app.auth import _check

    auth = request.headers.get("authorization") or (f"Bearer {token}" if token else None)
    await _check(request, auth)


async def panels_available(request: Request) -> list[dict[str, str]]:
    """Questions that need nothing more to answer (assistant tools that only read and have no required arguments), and
    the screen's own sensors."""
    from app.assistant import TOOLS, _available

    on = await _available(request)
    out = [{"name": READINGS, "title": "This screen's sensors", "summary": "Indoor and outdoor temperature and humidity, as the screen reads them"}]
    for t in TOOLS.values():
        if t.kind != "query" or t.name not in on or t.name in NOT_PANELS or (t.schema or {}).get("required"):
            continue
        out.append({"name": t.name, "title": t.title or t.name.replace("_", " ").capitalize(), "summary": t.summary})
    return sorted(out, key=lambda x: x["title"].lower())


def readings_text(d: dict[str, Any]) -> str:
    """The screen's own sensors in words: "Indoors 19.5°C, 48%. Outdoors 6.1°C, 83%. Battery 87%."."""
    parts = []
    if d.get("temperature") is not None:
        parts.append(f"Indoors {d['temperature']:.1f}°C" + (f", {d['humidity']:.0f}%" if d.get("humidity") is not None else ""))
    if d.get("outdoor_temperature") is not None:
        parts.append(f"Outdoors {d['outdoor_temperature']:.1f}°C" + (f", {d['outdoor_humidity']:.0f}%" if d.get("outdoor_humidity") is not None else "")
                     + (f" (sensor battery {d['outdoor_battery']}%)" if d.get("outdoor_battery") is not None and d["outdoor_battery"] < 20 else ""))  # fmt: skip
    if d.get("battery_pct") is not None:
        parts.append(f"Battery {d['battery_pct']}%")
    return ". ".join(parts) + "." if parts else "No readings from this screen yet."


async def _panel(request: Request, name: str, dev: dict[str, Any]) -> dict[str, str]:
    from app.assistant import TOOLS, run_tool

    if name == READINGS:
        return {"title": "Here and outside", "text": readings_text(dev)}
    t = TOOLS.get(name)
    title = (t.title if t and t.title else name.replace("_", " ").capitalize()) if t else name
    try:
        out = await asyncio.wait_for(run_tool(request, name, {}), PANEL_S)
        return {"title": title, "text": str(out.get("text") or "")}
    except TimeoutError:
        return {"title": title, "text": "No answer in time; tried again at the next refresh."}
    except Exception as exc:  # noqa: BLE001 - one panel failing must not blank the screen
        log.info("epaper: panel %s failed: %s", name, exc)
        return {"title": title, "text": str(exc)[:160] or "Not available."}


def page_of(st: dict[str, Any], dev: dict[str, Any]) -> int:
    return int(dev.get("page") or 0) % max(1, len(st["pages"]))


async def picture(request: Request, kind: str = "png", dev_id: str = "screen") -> bytes:
    """A screen's current page now, kept a minute."""
    engine = request.app.state.engine
    st = await settings(engine)
    dev = (await devices(engine)).get(dev_id, {})
    n = page_of(st, dev)
    redis = getattr(request.app.state, "redis", None)
    key = f"wa:epaper:{dev_id}:{n}:{kind}"
    if redis is not None:
        try:
            if hit := await redis.get(key):
                return bytes(hit)
        except Exception as exc:  # noqa: BLE001 - no cache is no problem
            log.info("epaper: cache not read: %s", exc)
    page = st["pages"][n]
    panels = await asyncio.gather(*(_panel(request, p, dev) for p in page["panels"][:MAX_PANELS]))
    pages = [p["name"] for p in st["pages"]]
    data = R.encode(R.draw(list(panels), datetime.now(TZ), st.get("heading") or "", page=(n, pages) if len(pages) > 1 else None), kind)
    if redis is not None:
        try:
            await redis.set(key, data, ex=KEEP_S)
        except Exception as exc:  # noqa: BLE001 - no cache is no problem
            log.info("epaper: cache not written: %s", exc)
    return data


async def _forget_pictures(request: Request) -> None:
    redis = getattr(request.app.state, "redis", None)
    if redis is None:
        return
    try:
        keys = [k async for k in redis.scan_iter("wa:epaper:*")]
        if keys:
            await redis.delete(*keys)
    except Exception as exc:  # noqa: BLE001 - they expire in a minute anyway
        log.info("epaper: cache not cleared: %s", exc)


@router.get("/screen.{kind}", response_model=None)
async def get_screen(request: Request, kind: str, expires: str | None = None, sig: str | None = None, device: str | None = None,
                     access_token: str | None = Header(default=None)) -> Response:  # fmt: skip
    if kind not in ("png", "bmp"):
        raise HTTPException(404, "png or bmp")
    dev = device_id(device)
    if not signed_ok(expires, sig, dev=dev):
        await _allowed(request, access_token)
    return Response(await picture(request, kind, dev), media_type="image/bmp" if kind == "bmp" else "image/png",
                    headers={"Cache-Control": "no-store"})  # fmt: skip


@router.get("/settings", dependencies=[Depends(require_token)])
async def get_settings_(request: Request) -> dict[str, Any]:
    return await settings(request.app.state.engine)


@router.put("/settings", dependencies=[Depends(require_token)])
async def put_settings(request: Request, body: SettingsIn) -> dict[str, Any]:
    from app.assistant import TOOLS

    unknown = sorted({p for pg in body.pages for p in pg.panels if p not in TOOLS and p != READINGS})
    if unknown:
        raise HTTPException(422, "Not a panel: " + ", ".join(unknown))
    bad = [f"button {k}" for k, v in body.buttons.items() if not re.fullmatch(r"[0-9a-z]{1,8}(:long)?", k) or not valid_action(v)]
    if bad:
        raise HTTPException(422, "Not something a button can do: " + ", ".join(bad))
    if len(body.buttons) > MAX_BUTTONS * 2:
        raise HTTPException(422, f"At most {MAX_BUTTONS} buttons, each with a short and a long press.")
    st = normalise({**body.model_dump(), "buttons": {k: v for k, v in body.buttons.items() if v}})
    await _put(request.app.state.engine, SETTINGS_KEY, st)
    await _forget_pictures(request)
    return st


@router.get("/panels", dependencies=[Depends(require_token)])
async def get_panels(request: Request) -> dict[str, Any]:
    return {"panels": await panels_available(request)}


@router.get("/devices", dependencies=[Depends(require_token)])
async def get_devices(request: Request) -> dict[str, Any]:
    st = await settings(request.app.state.engine)
    out = []
    for k, d in (await devices(request.app.state.engine)).items():
        out.append({"id": k, **d, "page_name": st["pages"][page_of(st, d)]["name"], "words": readings_text(d)})
    return {"devices": out}


async def publish_readings(engine: Any, dev: str, d: dict[str, Any], refresh_min: int) -> bool:
    """The screen's readings as a Home Assistant device of its own (MQTT discovery), when MQTT is set up."""
    from app.config import get_settings
    from app.ha import Device, Sensor, discovery, states
    from app.mqtt import publish
    from app.mqtt_config import load

    sensors = [Sensor(k, name, d.get(k), unit=unit, device_class=dc, state_class="measurement")
               for k, name, unit, dc in (("temperature", "Temperature", "°C", "temperature"), ("humidity", "Humidity", "%", "humidity"),
                                         ("outdoor_temperature", "Outdoor temperature", "°C", "temperature"),
                                         ("outdoor_humidity", "Outdoor humidity", "%", "humidity"),
                                         ("outdoor_battery", "Outdoor sensor battery", "%", "battery"),
                                         ("battery_pct", "Battery", "%", "battery"), ("battery_v", "Battery voltage", "V", "voltage"),
                                         ("rssi", "Wi-Fi signal", "dBm", "signal_strength"))
               if d.get(k) is not None]  # fmt: skip
    if not sensors:
        return False
    try:
        conf, _ = await load(engine)
        if not conf.active:
            return False
        s = get_settings()
        device = Device(f"epaper_{dev}", f"E-paper screen {dev}" if dev != "screen" else "E-paper screen", sensors)
        expire = max(3600, refresh_min * 60 * 3)  # unknown after three missed wakes
        return await publish(discovery(s.mqtt_topic_prefix, s.mqtt_discovery_prefix, device, expire) + states(s.mqtt_topic_prefix, device), conf)
    except Exception as exc:  # noqa: BLE001 - Home Assistant being away must not lose the reading
        log.info("epaper: readings not sent to Home Assistant: %s", exc)
        return False


@router.post("/report")
async def post_report(request: Request, body: ReportIn, access_token: str | None = Header(default=None),
                      screen_id: str | None = Header(default=None, alias="ID")) -> dict[str, Any]:  # fmt: skip
    """What a screen's own sensors read: indoors, its outdoor sensor (heard over Bluetooth), its battery and signal."""
    await _allowed(request, access_token)
    dev = device_id(body.device or screen_id)
    d = await _device_update(request.app.state.engine, dev, **body.model_dump(exclude={"device"}))
    st = await settings(request.app.state.engine)
    sent = await publish_readings(request.app.state.engine, dev, d, int(st["refresh_min"]))
    return {"device": dev, "kept": True, "home_assistant": sent}


async def run_ha(engine: Any, entity: str, transport: httpx.AsyncBaseTransport | None = None) -> str:
    """Ask Home Assistant to run a scene, script or button (or toggle a switch or light). Words for the log."""
    from app.ha_discover import ha_api

    domain = entity.split(".", 1)[0]
    service = HA_DOMAINS.get(domain)
    if not service:
        return f"{entity} is not something a button can run"
    api = await ha_api(engine)
    if not api:
        return "Home Assistant's address and token are not set"
    url, token = api
    try:
        async with httpx.AsyncClient(base_url=url.rstrip("/"), timeout=10.0, transport=transport,
                                     headers={"Authorization": f"Bearer {token}"}) as c:  # fmt: skip
            r = await c.post(f"/api/services/{domain}/{service}", json={"entity_id": entity})
    except httpx.HTTPError as exc:
        return f"Home Assistant could not be reached ({type(exc).__name__})"
    return f"ran {entity}" if r.status_code < 300 else f"Home Assistant answered HTTP {r.status_code}"


def _display(request: Request, st: dict[str, Any], dev: str, refresh_s: int | None = None) -> dict[str, Any]:
    kind = "bmp" if request.query_params.get("format") == "bmp" else "png"
    exp = int(time.time()) + SIG_S
    url = str(request.url_for("get_screen", kind=kind).include_query_params(expires=exp, sig=sign(exp, dev), device=dev))
    return {"status": 0, "image_url": url, "filename": datetime.now(TZ).strftime(f"wa-{dev}-%Y%m%d-%H%M%S"),
            "refresh_rate": refresh_s or int(st["refresh_min"]) * 60, "update_firmware": False, "firmware_url": None,
            "reset_firmware": False, "special_function": "sleep"}  # fmt: skip


@router.post("/button")
async def post_button(request: Request, body: ButtonIn, access_token: str | None = Header(default=None),
                      screen_id: str | None = Header(default=None, alias="ID")) -> dict[str, Any]:  # fmt: skip
    """A button was pressed: change page, draw again, or run what Home Assistant was set to. The answer is TRMNL's
    display answer, so the screen shows the result straight away."""
    await _allowed(request, access_token)
    engine = request.app.state.engine
    dev = device_id(body.device or screen_id)
    st = await settings(engine)
    key = body.button.lower() + (":long" if body.long else "")
    action = st["buttons"].get(key, "")
    d = (await devices(engine)).get(dev, {})
    n, count = page_of(st, d), len(st["pages"])
    did = "nothing (no job for that button)"
    if action == "next_page":
        n, did = (n + 1) % count, "next page"
    elif action == "previous_page":
        n, did = (n - 1) % count, "previous page"
    elif action == "first_page":
        n, did = 0, "first page"
    elif action == "refresh":
        did = "drawn again"
        await _forget_pictures(request)
    elif action.startswith("ha:"):
        did = await run_ha(engine, action[3:])
        await _forget_pictures(request)
    await _device_update(engine, dev, page=n, last_button=key, last_action=did)
    log.info("epaper: %s button %s: %s", dev, key, did)
    return {**_display(request, st, dev), "action": did, "page": st["pages"][n]["name"]}


@device_router.get("/api/display")
async def trmnl_display(request: Request, access_token: str | None = Header(default=None),
                        screen_id: str | None = Header(default=None, alias="ID"), battery_voltage: str | None = Header(default=None),
                        rssi: str | None = Header(default=None)) -> dict[str, Any]:  # fmt: skip
    """TRMNL's call (and any screen's): where to fetch the picture, and how long to sleep. Its battery and signal,
    sent as headers, are kept."""
    await _allowed(request, access_token)
    engine = request.app.state.engine
    st = await settings(engine)
    dev = device_id(screen_id or request.query_params.get("device"))

    def num(v: str | None) -> float | None:
        try:
            return float(v) if v not in (None, "") else None
        except ValueError:
            return None

    bv, sig = num(battery_voltage), num(rssi)
    await _device_update(engine, dev, battery_v=bv if bv is not None and 0 < bv < 10 else None,
                         rssi=int(sig) if sig is not None and -130 <= sig <= 0 else None)  # fmt: skip
    return _display(request, st, dev)


@device_router.get("/api/setup", response_model=None)
async def trmnl_setup(request: Request, screen_id: str | None = Header(default=None, alias="ID")) -> Any:
    """TRMNL's first call. Only from the home network, where no token is needed: the screen is told to carry on with none."""
    from app.localnet import is_local

    if not is_local(request, "GET"):
        return JSONResponse({"status": 404, "api_key": None, "friendly_id": None, "image_url": None, "filename": None}, status_code=404)
    dev = device_id(screen_id)
    st = await settings(request.app.state.engine)
    return {"status": 200, "api_key": "home-network", "friendly_id": dev[-6:].upper().rjust(6, "0"),
            "image_url": _display(request, st, dev)["image_url"], "filename": "setup"}  # fmt: skip
