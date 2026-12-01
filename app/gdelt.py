"""One way to ask GDELT. It refuses at random (HTTP 429 on a first request, the same one accepted seconds later), so a
single refusal is not a block: try again after a short wait, and only when it keeps refusing tell the caller to pause."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

RETRY_WAITS_S = (6.0, 15.0)  # waits before the second and third tries
PAUSE_S = 300  # still refused after those: nothing asks GDELT again for this long


async def get(client: httpx.AsyncClient, url: str, params: dict[str, Any]) -> httpx.Response:
    """The response, after up to two more tries when GDELT answers 429. Errors from the network pass through."""
    r = await client.get(url, params=params)
    for wait in RETRY_WAITS_S:
        if r.status_code != 429:
            break
        try:
            wait = min(max(float(r.headers.get("retry-after", wait)), 1.0), 30.0)
        except ValueError:
            pass
        await asyncio.sleep(wait)
        r = await client.get(url, params=params)
    return r
