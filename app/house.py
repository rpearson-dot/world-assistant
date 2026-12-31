"""House settings (module SDK 8): facts about the house that several modules read, declared once here instead of as
separate environment variables and planner settings. Each has a label, a type, a default and its access levels (app/access.py).
A module says which it reads with Module(house=(...)), so the boundary test holds it to them.

Stored in app_setting as `house.<key>`. Setup and the command-line walk will ask them once; for now they are read and
changed through /v1/house. The planner's phase and fuse settings and WA_LOCAL_TZ move here later, one at a time.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import text

from app.auth import require_token


@dataclass(frozen=True)
class HouseSetting:
    key: str
    label: str
    kind: str  # bool | choice | text
    default: Any
    help: str = ""
    choices: tuple[str, ...] = ()
    view: str = "everyone"
    change: str = "configure"


HOUSE: tuple[HouseSetting, ...] = (
    HouseSetting("home_assistant", "Home Assistant is used here", "bool", False,
                 "World Assistant sends it sensors through an MQTT broker, so Setup asks for one."),
    HouseSetting("electric_only", "All-electric house", "bool", False,
                 "There is no gas supply or boiler, so no gas or boiler suggestions are made."),
    HouseSetting("currency", "Currency", "choice", "GBP", "Prices are shown in this currency.", choices=("GBP", "EUR", "USD")),
)  # fmt: skip
BY_KEY = {h.key: h for h in HOUSE}


def clean(h: HouseSetting, value: Any) -> Any:
    """The value in its proper type, or ValueError saying what it can be."""
    if h.kind == "bool":
        if not isinstance(value, bool):
            raise ValueError(f"{h.key} is true or false")
        return value
    if h.kind == "choice":
        if value not in h.choices:
            raise ValueError(f"{h.key} is one of " + ", ".join(h.choices))
        return value
    if not isinstance(value, str) or len(value) > 200:
        raise ValueError(f"{h.key} is text of up to 200 characters")
    return value.strip()


async def get(engine: Any, key: str) -> Any:
    """A house setting's value (its default when never set). KeyError for a setting that is not declared."""
    h = BY_KEY[key]
    async with engine.connect() as conn:
        v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": "house." + key})).scalar()
    if v is None:
        return h.default
    try:  # jsonb arrives decoded: a text answer is the text itself, not JSON to read again
        return clean(h, v)
    except ValueError:
        return h.default


async def answered(engine: Any) -> set[str]:
    """The house settings someone has answered (a stored value), as opposed to ones still at their default."""
    async with engine.connect() as conn:
        rows = (await conn.execute(text("SELECT key FROM app_setting WHERE key LIKE 'house.%'"))).scalars().all()
    return {k.removeprefix("house.") for k in rows} & set(BY_KEY)


async def put(engine: Any, key: str, value: Any) -> Any:
    h = BY_KEY[key]
    v = clean(h, value)
    async with engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"), {"k": "house." + key, "v": json.dumps(v)})  # fmt: skip
    return v


router = APIRouter(prefix="/v1/house", tags=["house"], dependencies=[Depends(require_token)])


class ValueIn(BaseModel):
    value: bool | str


@router.get("")
async def list_house(request: Request) -> dict[str, Any]:
    """The house settings with their values, labels and access levels."""
    done = await answered(request.app.state.engine)
    return {"settings": [{"key": h.key, "answered": h.key in done, "label": h.label, "kind": h.kind, "choices": list(h.choices), "help": h.help,
                          "value": await get(request.app.state.engine, h.key), "default": h.default, "view": h.view, "change": h.change}
                         for h in HOUSE]}  # fmt: skip


@router.put("/{key}")
async def set_house(request: Request, key: str, body: ValueIn) -> dict[str, Any]:
    """Change one house setting."""
    if key not in BY_KEY:
        raise HTTPException(404, "no such house setting")
    try:
        return {"key": key, "value": await put(request.app.state.engine, key, body.value)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


async def adopt_home_assistant(engine: Any) -> None:
    """An install already publishing to a broker when this question arrived uses Home Assistant: answer it once, so nobody is
    asked what is already known. Changing the answer afterwards is kept."""
    from app.config import get_settings
    from app.mqtt_config import load

    try:
        if "home_assistant" in await answered(engine):
            return
        conf, _ = await load(engine)
        if conf.active and get_settings().ha_publish:
            await put(engine, "home_assistant", True)
    except Exception:  # noqa: BLE001 - no tables yet, database down: ask another time
        return
