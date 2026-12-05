"""Change markers shared by every process: a job that has just stored new data says so, and a cache that depends on it
notices and throws its copy away.

A marker is a counter in Redis per topic. Nothing here raises: without Redis a cache just keeps to its own time limit.
"""

from __future__ import annotations

import logging
from typing import Any

log = logging.getLogger("wa.changes")


def _key(topic: str) -> str:
    return f"wa:changed:{topic}"


async def mark(redis: Any, topic: str) -> None:
    """Say that `topic`'s data has changed (a poll stored something new)."""
    if redis is None:
        return
    try:
        await redis.incr(_key(topic))
    except Exception:
        log.debug("could not mark %s as changed", topic, exc_info=True)


async def version(redis: Any, topic: str) -> str:
    """The current marker for `topic`: use it as part of a cache key. "" when it cannot be read."""
    if redis is None:
        return ""
    try:
        v = await redis.get(_key(topic))
    except Exception:  # noqa: BLE001
        return ""
    return str(v or 0)
