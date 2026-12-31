"""Google Smart Device Management (SDM): reading a Nest thermostat.

An access token is refreshed from the stored refresh token (the one-time Google Device Access setup mints it), then the
thermostat's traits are read from the devices endpoint. Commands (mode, heat target, Eco) go to :executeCommand.

    POST https://www.googleapis.com/oauth2/v4/token   (grant_type=refresh_token) -> access_token (~1 hour)
    GET  https://smartdevicemanagement.googleapis.com/v1/enterprises/{project}/devices  (Bearer access_token)
    POST https://smartdevicemanagement.googleapis.com/v1/enterprises/{project}/devices/{id}:executeCommand

The reads, trait-parsing and `plan()` (which turns a wish into the ordered commands Google needs) are pure; the network
calls are access_token(), devices() and execute().
"""

from __future__ import annotations

import logging
import time
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlparse

import httpx

log = logging.getLogger("wa.nest")
TOKEN_URL = "https://www.googleapis.com/oauth2/v4/token"
SDM = "https://smartdevicemanagement.googleapis.com/v1"
THERMOSTAT = "sdm.devices.types.THERMOSTAT"


REDIRECT = "https://www.google.com"
AUTH = "https://nestservices.google.com/partnerconnections/{project}/auth"
SCOPE = "https://www.googleapis.com/auth/sdm.service"


class NestError(Exception):
    pass


def auth_url(project_id: str, client_id: str) -> str:
    """The link that sends the user to Google to allow access (the Device Access consent page)."""
    q = urlencode({"redirect_uri": REDIRECT, "access_type": "offline", "prompt": "consent", "client_id": client_id,
                   "response_type": "code", "scope": SCOPE})  # fmt: skip
    return AUTH.format(project=quote(project_id, safe="")) + "?" + q


def parse_code(pasted: str) -> str:
    """The authorisation code from what the user pasted: the whole google.com address they landed on, or just the code."""
    s = pasted.strip()
    if "code=" in s:
        qs = parse_qs(urlparse(s).query) or parse_qs(s.split("?", 1)[-1])
        if qs.get("code"):
            return qs["code"][0].strip()
    if s.startswith("http") or " " in s or not s:
        raise NestError(
            "That address has no code in it. Paste the whole address from the browser after you allow access."
        )
    return s


async def exchange_code(
    client: httpx.AsyncClient, client_id: str, client_secret: str, code: str
) -> str:
    """Trade the one-time code for a refresh token."""
    r = await client.post(TOKEN_URL, params={"client_id": client_id, "client_secret": client_secret, "code": code,
                                             "grant_type": "authorization_code", "redirect_uri": REDIRECT}, timeout=20)  # fmt: skip
    if r.status_code >= 400:
        why = _oauth_error(r)
        if "invalid_grant" in why:  # the pasted code, not the saved sign-in: each works once and for a few minutes
            why = "Google did not accept that address: each one works once, for a few minutes. Open the link again and paste the new one."
        raise NestError(why)
    tok = r.json().get("refresh_token")
    if not tok:
        raise NestError(
            "Google did not return a refresh token. Start again from the link (it must ask you to allow access)."
        )
    return str(tok)


# one cached access token per process; refreshed when it is near expiry
_token: dict[str, Any] = {"value": "", "until": 0.0}


def _oauth_error(r: httpx.Response) -> str:
    try:
        body = r.json()
        err, desc = body.get("error"), body.get("error_description")
    except ValueError:
        err = desc = None
    if err == "invalid_grant":
        return (
            "Google rejected the refresh token (invalid_grant). If the OAuth consent screen is still in 'Testing' "
            "the token expires after 7 days — set it to 'In production', then sign in again on the Heating page."
        )
    return f"Google OAuth error: {err or r.status_code}{': ' + desc if desc else ''}"


async def access_token(
    client: httpx.AsyncClient, client_id: str, client_secret: str, refresh_token: str
) -> str:
    if _token["value"] and time.monotonic() < _token["until"]:
        return str(_token["value"])
    r = await client.post(TOKEN_URL, params={"client_id": client_id, "client_secret": client_secret,
                                             "refresh_token": refresh_token, "grant_type": "refresh_token"}, timeout=20)  # fmt: skip
    if r.status_code >= 400:
        raise NestError(_oauth_error(r))
    body = r.json()
    tok = body.get("access_token")
    if not tok:
        raise NestError("Google did not return an access token")
    _token["value"] = tok
    _token["until"] = time.monotonic() + max(60, int(body.get("expires_in", 3599)) * 0.8)
    return str(tok)


async def devices(client: httpx.AsyncClient, token: str, project_id: str) -> list[dict[str, Any]]:
    r = await client.get(f"{SDM}/enterprises/{project_id}/devices",
                         headers={"Authorization": f"Bearer {token}"}, timeout=20)  # fmt: skip
    if r.status_code == 403:
        raise NestError(
            "Google refused the devices list (403): check the project id, that the Smart Device Management "
            "API is enabled, and that the account has been authorised."
        )
    if r.status_code >= 400:
        raise NestError(f"SDM devices list failed (HTTP {r.status_code})")
    return list(r.json().get("devices") or [])


def _num(v: Any) -> float | None:
    try:
        return round(float(v), 2)
    except (TypeError, ValueError):
        return None


def _room(dev: dict[str, Any]) -> str | None:
    for rel in dev.get("parentRelations") or []:
        if rel.get("displayName"):
            return str(rel["displayName"])
    return None


def thermostat(dev: dict[str, Any]) -> dict[str, Any]:
    """The tracked fields pulled out of one device's traits. Pure."""
    traits = dev.get("traits") or {}

    def trait(name: str, key: str, default: Any = None) -> Any:
        return (traits.get(f"sdm.devices.traits.{name}") or {}).get(key, default)

    dev_id = (dev.get("name") or "").split("/")[-1]
    name = trait("Info", "customName") or _room(dev) or dev_id
    mode = trait("ThermostatMode", "mode")  # HEAT / COOL / HEATCOOL / OFF
    hvac = trait(
        "ThermostatHvac", "status"
    )  # HEATING / COOLING / OFF — whether it is calling for heat
    sp = traits.get("sdm.devices.traits.ThermostatTemperatureSetpoint") or {}
    setpoint = _num(
        sp.get("coolCelsius") if (mode or "").upper() == "COOL" else sp.get("heatCelsius")
    )
    return {
        "device": dev_id,
        "name": name,
        "ambient_c": _num(trait("Temperature", "ambientTemperatureCelsius")),
        "humidity": _num(trait("Humidity", "ambientHumidityPercent")),
        "setpoint_c": setpoint,
        "mode": mode,
        "hvac": hvac,
        "eco": trait("ThermostatEco", "mode"),
        "online": (trait("Connectivity", "status") or "ONLINE") == "ONLINE",
    }


HEAT_MIN, HEAT_MAX = 9.0, 32.0  # Google's limits for a heat target, °C
MODES = ("HEAT", "COOL", "HEATCOOL", "OFF")


def capabilities(dev: dict[str, Any]) -> dict[str, Any]:
    """What this thermostat can do, from which traits it reports. Pure."""
    traits = dev.get("traits") or {}

    def has(name: str) -> bool:
        return f"sdm.devices.traits.{name}" in traits

    def get(name: str, key: str, default: Any = None) -> Any:
        return (traits.get(f"sdm.devices.traits.{name}") or {}).get(key, default)

    eco = traits.get("sdm.devices.traits.ThermostatEco") or {}
    return {
        "modes": list(get("ThermostatMode", "availableModes", []) or []),
        "eco": has("ThermostatEco")
        and "MANUAL_ECO" in (eco.get("availableModes") or ["MANUAL_ECO"]),
        "eco_heat_c": _num(eco.get("heatCelsius")),
        "eco_cool_c": _num(eco.get("coolCelsius")),
        "fan": has("Fan"),
        "humidity": has("Humidity"),
        "scale": get("Settings", "temperatureScale"),
        "target": has("ThermostatTemperatureSetpoint"),
        "heat_min_c": HEAT_MIN,
        "heat_max_c": HEAT_MAX,
    }


CMD = "sdm.devices.commands."


def plan(
    action: str, value: Any, state: dict[str, Any], caps: dict[str, Any] | None = None
) -> list[tuple[str, dict[str, Any]]]:
    """The commands to send, in order, for a wish. `action` is "mode" (HEAT/COOL/HEATCOOL/OFF), "heat" (a target in °C)
    or "eco" (True/False). `state` is the thermostat as last read (mode, eco). Raises NestError with a plain reason when
    the thermostat can't do it. Pure.

    Google rejects a target while Eco is on or the thermostat is Off, and rejects a mode change while Eco is on, so
    those steps are put first."""
    caps = caps or {}
    in_eco = (state.get("eco") or "OFF") not in ("OFF", "")
    mode = (state.get("mode") or "").upper()
    steps: list[tuple[str, dict[str, Any]]] = []
    if action == "eco":
        if value and not caps.get("eco", True):
            raise NestError("This thermostat doesn't offer Eco.")
        if value:
            if in_eco:
                return []
            if mode == "OFF":
                raise NestError(
                    "Eco can't be turned on while the thermostat is Off. Set Heat first."
                )
            return [(CMD + "ThermostatEco.SetMode", {"mode": "MANUAL_ECO"})]
        return [(CMD + "ThermostatEco.SetMode", {"mode": "OFF"})] if in_eco else []
    if action == "mode":
        m = str(value).upper()
        if m not in MODES:
            raise NestError("The mode must be Heat, Cool, Heat/Cool or Off.")
        if caps.get("modes") and m not in caps["modes"]:
            raise NestError(f"This thermostat doesn't offer {m.title()}.")
        if in_eco:
            steps.append((CMD + "ThermostatEco.SetMode", {"mode": "OFF"}))
        if m != mode or in_eco:
            steps.append((CMD + "ThermostatMode.SetMode", {"mode": m}))
        return steps
    if action == "heat":
        try:
            c = round(float(value), 1)
        except (TypeError, ValueError):
            raise NestError("The target must be a number of degrees.") from None
        if not HEAT_MIN <= c <= HEAT_MAX:
            raise NestError(f"The target must be between {HEAT_MIN:.0f} and {HEAT_MAX:.0f} °C.")
        if in_eco:
            steps.append((CMD + "ThermostatEco.SetMode", {"mode": "OFF"}))
        if mode not in ("HEAT", "HEATCOOL") or in_eco:
            steps.append((CMD + "ThermostatMode.SetMode", {"mode": "HEAT"}))
        steps.append((CMD + "ThermostatTemperatureSetpoint.SetHeat", {"heatCelsius": c}))
        return steps
    raise NestError("Unknown action.")


async def execute(
    client: httpx.AsyncClient,
    token: str,
    project_id: str,
    device: str,
    command: str,
    params: dict[str, Any],
) -> None:
    """Send one command. Raises NestError with Google's reason when it is refused."""
    r = await client.post(f"{SDM}/enterprises/{project_id}/devices/{device}:executeCommand",
                          headers={"Authorization": f"Bearer {token}"}, json={"command": command, "params": params},
                          timeout=20)  # fmt: skip
    if r.status_code >= 400:
        try:
            why = (r.json().get("error") or {}).get("message") or ""
        except ValueError:
            why = ""
        raise NestError(f"Google refused it (HTTP {r.status_code}){': ' + why if why else ''}")


async def read_all(
    client: httpx.AsyncClient,
    project_id: str,
    client_id: str,
    client_secret: str,
    refresh_token: str,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Every thermostat as tracked-field dicts, and what each can do, by device id."""
    token = await access_token(client, client_id, client_secret, refresh_token)
    devs = [d for d in await devices(client, token, project_id) if d.get("type") == THERMOSTAT]
    readings = [thermostat(d) for d in devs]
    return readings, {r["device"]: capabilities(d) for r, d in zip(readings, devs, strict=True)}


async def read(
    client: httpx.AsyncClient,
    project_id: str,
    client_id: str,
    client_secret: str,
    refresh_token: str,
) -> list[dict[str, Any]]:
    """Every thermostat the account exposes, as tracked-field dicts."""
    token = await access_token(client, client_id, client_secret, refresh_token)
    return [
        thermostat(d)
        for d in await devices(client, token, project_id)
        if d.get("type") == THERMOSTAT
    ]
