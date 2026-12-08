"""The e-paper screen: a picture of what matters now, 800 by 480 in black and white, for a screen that wakes, fetches it
and sleeps (a TRMNL, or a SwitchBot Weather Station given open firmware).

    GET  /v1/epaper/screen.png   the picture (also .bmp, for older firmware); with a token, from the home network, or
                                 with the short-lived signature /api/display hands out
    GET  /v1/epaper/settings     which panels and how often; PUT to change
    GET  /v1/epaper/panels       what can be a panel: every question the assistant answers without being told more
    GET  /api/display            TRMNL's "bring your own server" call: where the picture is and when to wake next
    GET  /api/setup              TRMNL's first call; answered on the home network only

Each panel is an assistant tool's answer (the weather, trains home, jobs due ...), so anything the assistant can tell
you can be on the screen. A panel that fails or takes over 8 seconds shows that, and the rest still draw. The picture is
kept a minute, so a screen asking twice costs nothing."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import logging
import secrets
import time
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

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
DEFAULTS: dict[str, Any] = {"panels": ["weather", "trains_home", "household_due", "solar_battery", "bus", "bank_holidays"],
                            "refresh_min": 15, "heading": ""}  # fmt: skip
PANEL_S = 8.0
KEEP_S = 60
SIG_S = 15 * 60
_KEY = secrets.token_bytes(32)  # only when no api_token is set (signatures then last until a restart)
TZ = ZoneInfo("Europe/London")
# read-only, no required argument, but each needs to be told what (a subject, a postcode, a station) or answers at length
NOT_PANELS = {"tell_me_about", "postcode", "station", "list_options", "price_list", "watch_trip", "wishlist_check", "outdoors_check"}


class SettingsIn(BaseModel):
    panels: list[str] = Field(default_factory=lambda: list(DEFAULTS["panels"]), max_length=6)
    refresh_min: int = Field(15, ge=5, le=240)
    heading: str = Field("", max_length=40)


async def settings(engine: Any) -> dict[str, Any]:
    try:
        async with engine.connect() as conn:
            v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": SETTINGS_KEY})).scalar()
    except Exception as exc:  # noqa: BLE001 - the defaults draw a screen
        log.info("epaper: settings not read: %s", exc)
        v = None
    got = v if isinstance(v, dict) else json.loads(v) if isinstance(v, str) else {}
    return {**DEFAULTS, **{k: got[k] for k in DEFAULTS if k in got}}


def _key() -> bytes:
    from app.config import get_settings

    tok = get_settings().api_token
    return hmac.new(tok.encode(), b"wa-epaper picture links", hashlib.sha256).digest() if tok else _KEY  # a key of its own, from the token


def sign(expires: int) -> str:
    return hmac.new(_key(), f"epaper:{expires}".encode(), hashlib.sha256).hexdigest()[:32]


def signed_ok(expires: str | None, sig: str | None, now: float | None = None) -> bool:
    if not expires or not sig or not expires.isdigit():
        return False
    if int(expires) < (now or time.time()):
        return False
    return hmac.compare_digest(sign(int(expires)), sig)


async def _allowed(request: Request, token: str | None) -> None:
    """The home network, the main token or a client's token (as Authorization or TRMNL's Access-Token header)."""
    from app.auth import _check

    auth = request.headers.get("authorization") or (f"Bearer {token}" if token else None)
    await _check(request, auth)


async def panels_available(request: Request) -> list[dict[str, str]]:
    """Questions that need nothing more to answer: assistant tools that only read and have no required arguments."""
    from app.assistant import TOOLS, _available

    on = await _available(request)
    out = []
    for t in TOOLS.values():
        if t.kind != "query" or t.name not in on or t.name in NOT_PANELS or (t.schema or {}).get("required"):
            continue
        out.append({"name": t.name, "title": t.title or t.name.replace("_", " ").capitalize(), "summary": t.summary})
    return sorted(out, key=lambda x: x["title"].lower())


async def _panel(request: Request, name: str) -> dict[str, str]:
    from app.assistant import TOOLS, run_tool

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


async def picture(request: Request, kind: str = "png") -> bytes:
    """The screen now, kept a minute."""
    redis = getattr(request.app.state, "redis", None)
    key = f"wa:epaper:{kind}"
    if redis is not None:
        try:
            if hit := await redis.get(key):
                return bytes(hit)
        except Exception as exc:  # noqa: BLE001 - no cache is no problem
            log.info("epaper: cache not read: %s", exc)
    st = await settings(request.app.state.engine)
    panels = await asyncio.gather(*(_panel(request, n) for n in st["panels"][:6]))
    data = R.encode(R.draw(list(panels), datetime.now(TZ), st.get("heading") or ""), kind)
    if redis is not None:
        try:
            await redis.set(key, data, ex=KEEP_S)
        except Exception as exc:  # noqa: BLE001 - no cache is no problem
            log.info("epaper: cache not written: %s", exc)
    return data


@router.get("/screen.{kind}", response_model=None)
async def get_screen(request: Request, kind: str, expires: str | None = None, sig: str | None = None,
                     access_token: str | None = Header(default=None)) -> Response:  # fmt: skip
    if kind not in ("png", "bmp"):
        raise HTTPException(404, "png or bmp")
    if not signed_ok(expires, sig):
        await _allowed(request, access_token)
    return Response(await picture(request, kind), media_type="image/bmp" if kind == "bmp" else "image/png",
                    headers={"Cache-Control": "no-store"})  # fmt: skip


@router.get("/settings", dependencies=[Depends(require_token)])
async def get_settings_(request: Request) -> dict[str, Any]:
    return await settings(request.app.state.engine)


@router.put("/settings", dependencies=[Depends(require_token)])
async def put_settings(request: Request, body: SettingsIn) -> dict[str, Any]:
    from app.assistant import TOOLS

    unknown = [p for p in body.panels if p not in TOOLS]
    if unknown:
        raise HTTPException(422, "Not a panel: " + ", ".join(unknown))
    st = {**DEFAULTS, **body.model_dump()}
    async with request.app.state.engine.begin() as conn:
        await conn.execute(text("INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
                                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
                           {"k": SETTINGS_KEY, "v": json.dumps(st)})  # fmt: skip
    redis = getattr(request.app.state, "redis", None)
    if redis is not None:
        try:
            await redis.delete("wa:epaper:png", "wa:epaper:bmp")
        except Exception as exc:  # noqa: BLE001 - it expires in a minute anyway
            log.info("epaper: cache not cleared: %s", exc)
    return st


@router.get("/panels", dependencies=[Depends(require_token)])
async def get_panels(request: Request) -> dict[str, Any]:
    return {"panels": await panels_available(request)}


def _image_url(request: Request, kind: str) -> str:
    exp = int(time.time()) + SIG_S
    return str(request.url_for("get_screen", kind=kind).include_query_params(expires=exp, sig=sign(exp)))


@device_router.get("/api/display")
async def trmnl_display(request: Request, access_token: str | None = Header(default=None)) -> dict[str, Any]:
    """TRMNL's call (and any screen's): where to fetch the picture, and how long to sleep."""
    await _allowed(request, access_token)
    st = await settings(request.app.state.engine)
    kind = "bmp" if request.query_params.get("format") == "bmp" else "png"
    return {"status": 0, "image_url": _image_url(request, kind), "filename": datetime.now(TZ).strftime("wa-%Y%m%d-%H%M"),
            "refresh_rate": int(st["refresh_min"]) * 60, "update_firmware": False, "firmware_url": None,
            "reset_firmware": False, "special_function": "sleep"}  # fmt: skip


@device_router.get("/api/setup", response_model=None)
async def trmnl_setup(request: Request, device_id: str | None = Header(default=None, alias="ID")) -> Any:
    """TRMNL's first call. Only from the home network, where no token is needed: the screen is told to carry on with none."""
    from app.localnet import is_local

    if not is_local(request, "GET"):
        return JSONResponse({"status": 404, "api_key": None, "friendly_id": None, "image_url": None, "filename": None}, status_code=404)
    friendly = hashlib.sha256((device_id or "screen").encode()).hexdigest()[:6].upper()
    return {"status": 200, "api_key": "home-network", "friendly_id": friendly, "image_url": _image_url(request, "png"), "filename": "setup"}
