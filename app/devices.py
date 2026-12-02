"""Devices: what a device is and what can be done with it, described once for everything (module SDK 8).

A module declares its devices at the extension point `device.describe` (async (engine) -> list of Device) and acts on them
at `device.control` (async (engine, identifier, capability, value, who) -> dict). The core merges the descriptions
(`describe_all`) and checks every request (`control`) before it reaches the module, so Rooms, the planner or the assistant
can ask for "set the level to 16 A" without knowing which module owns the charger.

The vocabulary is short and fixed, because automations rely on it: a misspelt capability must fail a test, not silently turn
an automation off. Kinds are open: a module may add one, and says so on the device (`kind_label`).

Whether a load may be moved in time is not here: that is a judgement the planner holds as its load declarations. A device
is movable when it has `switch` or `set_level` and a module declares a load for it (docs/module-sdk.md).
"""

from __future__ import annotations

import inspect
import logging
from dataclasses import dataclass, field
from typing import Any

from app.modules import registry

log = logging.getLogger("wa.devices")

READS = ("read_temperature", "read_power", "read_energy", "read_battery_level")
# switch: on or off, nothing between. set_level: anything from 0 to a maximum (a charger's amps, an output in per cent).
# set_target: a temperature to hold. set_mode: one of a short list of named modes.
CONTROLS = ("switch", "set_level", "set_target", "set_mode")
CAPABILITIES = READS + CONTROLS
# Facts that should make an automation careful. noisy: it makes noise when it runs, so quiet hours apply.
WARNINGS = ("noisy",)
KINDS = (
    "air_conditioner", "heat_pump", "water_heater", "thermostat", "radiator_valve", "ev_charger", "battery", "inverter",
    "temperature_sensor", "plug", "light",
)  # fmt: skip


@dataclass(frozen=True)
class Range:
    """What a level or a target can be set to: the unit, the least and most, and the step. `zero_off`: 0 also means off
    (a charger set to 0 A stops), even though the least it can run at is higher."""

    unit: str
    minimum: float
    maximum: float
    step: float = 1.0
    zero_off: bool = False


@dataclass(frozen=True)
class Device:
    identifier: str  # the Home Assistant/MQTT device identifier, the key Rooms already uses
    name: str
    kind: str
    capabilities: tuple[str, ...] = ()
    ranges: dict[str, Range] = field(default_factory=dict, compare=False)  # set_level and set_target need one
    modes: tuple[str, ...] = ()  # set_mode needs at least two
    warnings: tuple[str, ...] = ()
    serves: tuple[str, ...] = ()  # identifiers of the devices this one supplies (a heat pump: space heating, the water store)
    kind_label: str = ""  # a kind outside KINDS needs one, shown as the module's own
    module: str = ""  # filled in by the core: which module reported it
    sure: bool = True  # False for a guess (Discovery's): it has no capabilities, and a person may correct its kind or name


def problems(d: Device) -> list[str]:
    """Why a description is not acceptable, in words ([] when it is)."""
    out = []
    if not d.identifier or not d.name or not d.kind:
        out.append("needs an identifier, a name and a kind")
    if d.kind not in KINDS and not d.kind_label:
        out.append(f"kind {d.kind!r} is not one of the shared kinds, so it needs a kind_label")
    for c in d.capabilities:
        if c not in CAPABILITIES:
            out.append(f"unknown capability {c!r}")
    for w in d.warnings:
        if w not in WARNINGS:
            out.append(f"unknown warning {w!r}")
    for c in ("set_level", "set_target"):
        if c in d.capabilities:
            r = d.ranges.get(c)
            if r is None:
                out.append(f"{c} needs its range (unit, minimum, maximum, step)")
            elif not r.unit or r.maximum <= r.minimum or r.step <= 0:
                out.append(f"{c} has a range that makes no sense")
    if "set_mode" in d.capabilities and len(d.modes) < 2:
        out.append("set_mode needs the modes it can be set to")
    if d.identifier in d.serves:
        out.append("a device cannot serve itself")
    return out


async def _provided(point: str, *args: Any) -> list[tuple[str, Any]]:
    out = []
    for mid, fn in registry.provided(point):
        try:
            got = fn(*args)
            out.append((mid, await got if inspect.isawaitable(got) else got))
        except Exception:
            log.warning("module %s: %s failed", mid, point, exc_info=True)
    return out


async def describe_all(engine: Any) -> list[Device]:
    """Every module's devices, each marked with its module. An unacceptable description is left out and logged, so one
    module's mistake cannot hide the others; the first module to report an identifier keeps it."""
    seen: dict[str, Device] = {}
    fixes = await overrides(engine)
    for mid, got in await _provided("device.describe", engine):
        for d in got or []:
            bad = problems(d)
            if bad:
                log.warning("module %s: device %s left out: %s", mid, getattr(d, "identifier", "?"), "; ".join(bad))
                continue
            if d.identifier in seen:
                log.warning("module %s: device %s is already reported by %s", mid, d.identifier, seen[d.identifier].module)
                continue
            fix = fixes.get(d.identifier) if not d.sure else None  # only a guess may be corrected
            seen[d.identifier] = Device(**{**d.__dict__, "module": mid, **(fix or {})})
    return list(seen.values())


OVERRIDES = "devices.overrides"


async def overrides(engine: Any) -> dict[str, dict[str, str]]:
    """What a person corrected about a guessed device: {identifier: {kind, kind_label?, name?}}."""
    import json

    from sqlalchemy import text

    try:
        async with engine.connect() as conn:
            v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": OVERRIDES})).scalar()
    except Exception:  # noqa: BLE001 - no database (a test): nothing corrected
        return {}
    v = json.loads(v) if isinstance(v, str) else v
    return {k: x for k, x in (v or {}).items() if isinstance(x, dict) and x.get("kind")}


async def set_override(engine: Any, identifier: str, fix: dict[str, str] | None) -> None:
    """Correct (or, with None, stop correcting) a guessed device. The caller has checked it is a guess."""
    import json

    from sqlalchemy import text

    cur = await overrides(engine)
    if fix is None:
        cur.pop(identifier, None)
    else:
        cur[identifier] = fix
    async with engine.begin() as conn:
        await conn.execute(text(
            "INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"), {"k": OVERRIDES, "v": json.dumps(cur)})  # fmt: skip


def check_value(d: Device, capability: str, value: Any) -> Any:
    """The value a request asks for, made exact, or ValueError saying what is allowed."""
    if capability not in d.capabilities or capability not in CONTROLS:
        raise ValueError(f"{d.name} cannot {capability}")
    if capability == "switch":
        if not isinstance(value, bool):
            raise ValueError("switch is true or false")
        return value
    if capability == "set_mode":
        if value not in d.modes:
            raise ValueError("mode is one of " + ", ".join(d.modes))
        return value
    r = d.ranges[capability]
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{capability} is a number in {r.unit}") from None
    if r.zero_off and v == 0:
        return 0.0
    if not r.minimum <= v <= r.maximum:
        raise ValueError(f"{capability} is {r.minimum:g} to {r.maximum:g} {r.unit}" + (" (or 0 for off)" if r.zero_off else ""))
    steps = round((v - r.minimum) / r.step)
    return round(r.minimum + steps * r.step, 6)


class Refused(Exception):
    """A request the core will not pass on (the device is off limits to automation, or it is quiet hours)."""


async def control(
    engine: Any, identifier: str, capability: str, value: Any, who: str = "page", automatic: bool = False, quiet_ok: bool = False
) -> dict[str, Any]:
    """Ask the module that owns a device to do something. `automatic` is for World Assistant acting on its own (the planner,
    a look-ahead), which respects the Automation switch and, for a noisy device, quiet hours; a person's request (a page,
    the assistant) is always passed on. LookupError: no such device; ValueError: not something it can do; Refused."""
    devs = await describe_all(engine)
    d = next((x for x in devs if x.identifier == identifier), None)
    if d is None:
        raise LookupError("no such device")
    v = check_value(d, capability, value)
    if automatic:
        from app import rooms
        from app.clock import local_now
        from app.loads import quiet_now

        if identifier in await rooms.automation_off_by_device(engine):
            raise Refused(f"{d.name}: Automation is off")
        if "noisy" in d.warnings and not quiet_ok:
            windows = (await rooms.quiet_by_device(engine)).get(identifier)
            if windows and quiet_now(windows, local_now()):
                raise Refused(f"{d.name}: quiet hours")
    fn = dict(registry.provided("device.control")).get(d.module)
    if fn is None:
        raise LookupError(f"{d.module} cannot be asked to control devices")
    got = fn(engine, identifier, capability, v, who)
    return await got if inspect.isawaitable(got) else got


def view(d: Device) -> dict[str, Any]:
    """A device as the API shows it."""
    return {
        "identifier": d.identifier, "name": d.name, "kind": d.kind, "kind_label": d.kind_label, "module": d.module,
        "capabilities": list(d.capabilities),
        "ranges": {k: {"unit": r.unit, "minimum": r.minimum, "maximum": r.maximum, "step": r.step, "zero_off": r.zero_off}
                   for k, r in d.ranges.items()},
        "modes": list(d.modes), "warnings": list(d.warnings), "serves": list(d.serves), "sure": d.sure,
    }  # fmt: skip
