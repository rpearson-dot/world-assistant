"""Transport for West Midlands (TfWM) open data: the GTFS timetable and the GTFS-Realtime trip updates.

    GET {base}/gtfs/trip_updates?app_id=ID&app_key=KEY        predicted times for every vehicle, protobuf
    GET {base}/gtfs/tfwm_gtfs.zip?app_id=ID&app_key=KEY       the whole schedule, GTFS zip

The portal documents the base as plain `http://api.tfwm.org.uk`, and the key travels in the query string.
This sends it over HTTPS by default and does not fall back: if HTTPS does not work, set `WA_TFWM_BASE_URL`
yourself, knowing the key is then readable on the way. The key lives in the `tfwm_app_id` and `tfwm_app_key`
secrets.

Not run against the live service from where this was written: the decoder is tested on a feed built to the
published protobuf layout. `python -m app.modules.tfwm.sources.tfwm.probe` checks it.
"""

from __future__ import annotations

from typing import IO, Any

import httpx

from app.modules.tfwm.sources.tfwm.gtfsrt import FeedError, parse_trip_updates

DEFAULT_BASE = "https://api.tfwm.org.uk"
MAX_FEED = 40 * 1024 * 1024  # a whole region's predictions; more means something is wrong


class TfwmError(Exception):
    """The feed could not be read, or no key is set."""


class TfwmClient:
    def __init__(self, app_id: str, app_key: str, base: str = "") -> None:
        if not app_id or not app_key:
            raise TfwmError("the tfwm_app_id and tfwm_app_key secrets are not both set")
        self._params = {"app_id": app_id, "app_key": app_key}
        self._base = (base or DEFAULT_BASE).rstrip("/")

    @property
    def secure(self) -> bool:
        return self._base.startswith("https://")

    async def _get(self, path: str) -> bytes:
        try:
            async with httpx.AsyncClient(timeout=60.0, follow_redirects=False) as client:
                r = await client.get(f"{self._base}{path}", params=self._params)
        except httpx.HTTPError as exc:
            detail = str(exc) or type(exc).__name__
            if "CERTIFICATE_VERIFY_FAILED" in detail or "certificate" in detail.lower():
                detail += (" (TfWM's HTTPS address presents another company's certificate; set"
                           " WA_TFWM_BASE_URL=http://api.tfwm.org.uk in .env to use plain HTTP)")  # fmt: skip
            raise TfwmError(
                f"TfWM could not be reached: {type(exc).__name__}: {detail}"[:400]
            ) from exc
        if r.status_code in (401, 403):
            raise TfwmError("TfWM refused the key (check tfwm_app_id and tfwm_app_key)")
        if r.status_code != 200:
            raise TfwmError(f"TfWM answered HTTP {r.status_code}")
        if len(r.content) > MAX_FEED:
            raise TfwmError("the TfWM feed was larger than expected")
        return r.content

    async def trip_updates(self) -> tuple[int | None, list[dict[str, Any]]]:
        body = await self._get("/gtfs/trip_updates")
        try:
            return parse_trip_updates(body)
        except FeedError as exc:
            raise TfwmError(f"the TfWM feed could not be read: {exc}") from exc

    async def schedule_zip(self) -> bytes:
        return await self._get("/gtfs/tfwm_gtfs.zip")

    async def download(self, path: str, out: IO[bytes]) -> int:
        """Stream a large file (the GTFS timetable) into `out`, with no size limit. Returns the bytes written."""
        return await stream_to(f"{self._base}{path}", out, self._params)


async def stream_to(url: str, out: IO[bytes], params: dict[str, str] | None = None) -> int:
    """GET url into an open file. Raises TfwmError with the reason when it cannot."""
    n = 0
    try:
        async with (
            httpx.AsyncClient(
                timeout=httpx.Timeout(60.0, read=600.0), follow_redirects=True
            ) as client,
            client.stream("GET", url, params=params) as r,
        ):
            if r.status_code in (401, 403):
                raise TfwmError(f"HTTP {r.status_code}: refused (key, or sign-in needed)")
            if r.status_code != 200:
                raise TfwmError(f"HTTP {r.status_code}")
            async for chunk in r.aiter_bytes(1 << 20):
                out.write(chunk)
                n += len(chunk)
    except httpx.HTTPError as exc:
        raise TfwmError(f"could not be reached: {type(exc).__name__}: {exc}"[:300]) from exc
    return n
