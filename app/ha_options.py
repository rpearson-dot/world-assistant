"""What World Assistant sends to Home Assistant, beyond the essentials: chosen on the Home Assistant page.

fuel: every station in the UK with a price, two fuels, as map-tile sensors with the stations in their attributes (for
the Fuel dashboard and package to filter by your own zones). It is a lot of sensors and a large answer every half
hour, so it is off unless chosen; switching it off removes the fuel sensors from Home Assistant at the next publish.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text

KEY = "ha_publish_options"
DEFAULTS: dict[str, bool] = {"fuel": False}
DOMAINS = {"fuel": "fuel"}  # option -> the publisher's domain (and device id) it switches


async def load(engine: Any) -> dict[str, bool]:
    """The saved choices, with the defaults for anything not chosen. The defaults when they cannot be read."""
    try:
        async with engine.connect() as conn:
            v = (await conn.execute(text("SELECT value FROM app_setting WHERE key = :k"), {"k": KEY})).scalar()
    except Exception:  # noqa: BLE001 - no database yet: the defaults
        return dict(DEFAULTS)
    saved = json.loads(v) if isinstance(v, str) else v
    saved = saved if isinstance(saved, dict) else {}
    return {k: bool(saved.get(k, d)) for k, d in DEFAULTS.items()}


async def save(engine: Any, changes: dict[str, bool]) -> dict[str, bool]:
    current = await load(engine)
    current.update({k: bool(v) for k, v in changes.items() if k in DEFAULTS})
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO app_setting (key, value, updated_at) VALUES (:k, CAST(:v AS jsonb), now()) "
                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"
            ),
            {"k": KEY, "v": json.dumps(current)},
        )
    return current


def off_domains(options: dict[str, bool]) -> set[str]:
    """The publisher's domains switched off by these choices."""
    return {DOMAINS[k] for k, on in options.items() if not on and k in DOMAINS}
