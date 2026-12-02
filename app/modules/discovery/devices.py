"""Devices Discovery has guessed at (`device.describe`; module SDK 8): a network device that looks like something a module
could look after, and that no module does yet, so it is not already described. A guess has no capabilities (only the module
that would look after it knows those) and is marked not sure; a person may correct its kind or name (`/v1/devices`)."""

from __future__ import annotations

from typing import Any

from app.devices import Device

# Discovery's kinds that are a kind of device, and the shared kind each is
KIND_OF = {"airstage": "air_conditioner", "charger": "ev_charger", "inverter": "inverter", "hue": "light"}


def guesses(scanned: list[Any], confirmed: dict[str, str] | None = None) -> list[Device]:
    """The guessed devices from a scan: (device, found, looked-after) triples. Pure."""
    out = []
    for d, found, cared in scanned:
        kind = KIND_OF.get(found.get("kind") or "")
        if not kind or found.get("sure") is None:
            continue
        mod = found.get("module")
        if mod and (d.get("ip") in cared.get(mod, set()) or d["mac"] in cared.get(mod, set())):
            continue  # a module already looks after it, and describes it itself
        label = d.get("alias") or d.get("name") or d.get("ip") or d["mac"]
        out.append(Device(identifier="network_" + d["mac"].replace(":", "").lower(), name=label, kind=kind, sure=False))
    return out


async def describe(engine: Any) -> list[Device]:
    from app.modules.discovery.api import scan

    scanned, _ = await scan(engine)
    return guesses(scanned)
