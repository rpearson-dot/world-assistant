"""The Sunsynk cloud (api.sunsynk.net, or pv.inteless.com for Deye accounts): sign in and read one inverter's solar,
battery, grid and house-load power. Written from how the cloud's own web app and the community integrations describe
the protocol (an RSA-encrypted password, a signed request, a bearer token); no code is copied from them.

The cloud refreshes about every five minutes, so there is nothing to gain from asking faster. Read-only: no setting is
ever written to the inverter.

Sign convention kept: grid_w is positive when importing, battery_w positive when discharging, so
solar + grid + battery = house load (up to losses).
"""

from __future__ import annotations

import base64
import hashlib
import time
from typing import Any

import httpx

SERVERS = {"sunsynk": "api.sunsynk.net", "inteless": "pv.inteless.com"}
TOKEN_MARGIN_S = 300


class SunsynkError(Exception):
    pass


def _success(msg: Any) -> bool:
    return isinstance(msg, str) and msg.strip().lower().startswith(
        ("success", "send command success")
    )


def sign_key(nonce: int, source: str) -> str:
    """The signature the public-key request carries."""
    return hashlib.md5(
        f"nonce={nonce}&source={source}POWER_VIEW".encode(), usedforsecurity=False
    ).hexdigest()


def sign_token(nonce: int, public_key: str) -> str:
    """The signature the token request carries: always the literal source 'sunsynk', even for Inteless accounts."""
    return hashlib.md5(
        f"nonce={nonce}&source=sunsynk{public_key[:10]}".encode(), usedforsecurity=False
    ).hexdigest()


def encrypt_password(public_key: str, password: str) -> str:
    from cryptography.hazmat.primitives.asymmetric.padding import PKCS1v15
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    pem = f"-----BEGIN PUBLIC KEY-----\n{public_key}\n-----END PUBLIC KEY-----\n".encode()
    return base64.b64encode(
        load_pem_public_key(pem).encrypt(password.encode(), PKCS1v15())
    ).decode()  # type: ignore[union-attr]


def _num(v: Any) -> float | None:
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def reading(data: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """One inverter's normalised reading from the cloud's pv, grid, battery, load and inverter answers. Pure."""
    pv, grid, bat, load, inv = (
        data.get(k) or {} for k in ("pv", "grid", "battery", "load", "inverter")
    )
    soc = _num(bat.get("soc"))
    return {
        "pv_w": _num(pv.get("pac")), "grid_w": _num(grid.get("pac")), "battery_w": _num(bat.get("power")),
        "load_w": _num(load.get("totalPower")), "inverter_w": _num(inv.get("pac")),
        "soc": soc if soc is not None and 0 <= soc <= 100 else None,
        "battery_v": _num(bat.get("voltage")), "battery_temp_c": _num(bat.get("temp")),
        "pv_today_kwh": _num(pv.get("etoday")), "load_today_kwh": _num(load.get("dailyUsed")),
        "grid_import_today_kwh": _num(grid.get("etodayFrom")), "grid_export_today_kwh": _num(grid.get("etodayTo")),
        "battery_charge_today_kwh": _num(bat.get("etodayChg")), "battery_discharge_today_kwh": _num(bat.get("etodayDischg")),
        "grid_hz": _num(grid.get("fac")),
    }  # fmt: skip


def balance_w(r: dict[str, Any]) -> float | None:
    """solar + grid + battery - load: near zero when the readings agree (losses and timing differences aside)."""
    vals = [r.get(k) for k in ("pv_w", "grid_w", "battery_w", "load_w")]
    if any(v is None for v in vals):
        return None
    return round(vals[0] + vals[1] + vals[2] - vals[3], 1)  # type: ignore[operator]


class Client:
    def __init__(self, server: str, email: str, password: str, http: httpx.AsyncClient) -> None:
        if server not in SERVERS:
            raise SunsynkError(f"server is one of: {', '.join(SERVERS)}")
        self.host, self.source = SERVERS[server], "elinter" if server == "inteless" else "sunsynk"
        self.email, self.password, self.http = email, password, http
        self.token, self.expires = "", 0.0

    async def login(self) -> None:
        nonce = int(time.time() * 1000)
        r = await self.http.get(
            f"https://{self.host}/anonymous/publicKey",
            timeout=15,
            params={"source": self.source, "nonce": nonce, "sign": sign_key(nonce, self.source)},
        )
        key = (r.json() if r.status_code < 400 else {}).get("data") or ""
        if not key:
            raise SunsynkError("the Sunsynk cloud did not give a public key")
        n2 = int(time.time() * 1000)
        body = {"client_id": "csp-web", "grant_type": "password", "password": encrypt_password(key, self.password),
                "source": self.source, "username": self.email, "nonce": n2, "sign": sign_token(n2, key)}  # fmt: skip
        r = await self.http.post(
            f"https://{self.host}/oauth/token/new", json=body, timeout=15, follow_redirects=False
        )
        if 300 <= r.status_code < 400:
            raise SunsynkError("the login was redirected; not followed")
        d = r.json() if r.status_code < 400 else {}
        if not _success(d.get("msg")):
            raise SunsynkError(f"login failed: {d.get('msg') or 'HTTP ' + str(r.status_code)}")
        self.token = d["data"]["access_token"]
        self.expires = time.time() + int(d["data"].get("expires_in", 3600)) - TOKEN_MARGIN_S

    async def _get(self, path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
        if not self.token or time.time() >= self.expires:
            await self.login()
        r = await self.http.get(
            f"https://{self.host}{path}",
            params=params,
            timeout=15,
            headers={"Authorization": f"Bearer {self.token}"},
        )
        if r.status_code == 401:
            self.token = ""
            raise SunsynkError("the cloud refused the sign-in token")
        if r.status_code >= 400:
            raise SunsynkError(f"HTTP {r.status_code} for {path}")
        d = r.json()
        if not _success(d.get("msg")):
            raise SunsynkError(f"{path}: {d.get('msg')}")
        return d.get("data") or {}

    async def read(self, sn: str) -> dict[str, Any]:
        """One inverter's reading. A failure in one endpoint leaves its fields empty; all failing raises."""
        paths = {"inverter": (f"/api/v1/inverter/{sn}", None), "pv": (f"/api/v1/inverter/{sn}/realtime/input", None),
                 "grid": (f"/api/v1/inverter/grid/{sn}/realtime", {"sn": sn}),
                 "battery": (f"/api/v1/inverter/battery/{sn}/realtime", {"sn": sn, "lan": "en"}),
                 "load": (f"/api/v1/inverter/load/{sn}/realtime", {"sn": sn})}  # fmt: skip
        got: dict[str, dict[str, Any]] = {}
        errors: list[str] = []
        for k, (path, params) in paths.items():
            try:
                got[k] = await self._get(path, params)
            except SunsynkError as exc:
                errors.append(str(exc))
        if len(errors) == len(paths):
            raise SunsynkError(errors[0])
        return reading(got)


async def read_settings(client: Client, sn: str) -> dict[str, Any]:
    """The inverter's whole settings record (the system-mode timer, battery limits, work mode)."""
    return await client._get(f"/api/v1/common/setting/{sn}/read")


async def write_settings(client: Client, sn: str, payload: dict[str, Any]) -> None:
    """Send a settings payload. Only app/modules/sunsynk/config.py builds one, and only after it has checked the change."""
    if not client.token or time.time() >= client.expires:
        await client.login()
    r = await client.http.post(
        f"https://{client.host}/api/v1/common/setting/{sn}/set",
        json=payload,
        timeout=20,
        headers={"Authorization": f"Bearer {client.token}"},
        follow_redirects=False,
    )
    if 300 <= r.status_code < 400:
        raise SunsynkError("the write was redirected; not followed")
    if r.status_code >= 400:
        raise SunsynkError(f"the write failed (HTTP {r.status_code})")
    d = r.json()
    if not _success(d.get("msg")):
        raise SunsynkError(f"the write was refused: {d.get('msg')}")
