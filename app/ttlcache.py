"""Small caches that cannot grow without limit.

Several modules keep answers for a few minutes in a module-level dict keyed by place, route or area. Nothing
removed an old key, so a long-running process only ever held more. These two keep the same behaviour with a ceiling.
"""

from __future__ import annotations

import time
from typing import Any


class BoundedDict(dict):  # type: ignore[type-arg]
    """A dict that drops its oldest entries once it holds more than `limit`.

    A drop-in for the `_cache: dict[...] = {}` pattern: the modules still read and write it as a dict and still
    check the age stored beside each value. Only the size is capped.
    """

    def __init__(self, limit: int = 512) -> None:
        super().__init__()
        self.limit = limit

    def __setitem__(self, key: Any, value: Any) -> None:
        if key in self:
            del self[key]  # a refreshed key moves to the newest end
        super().__setitem__(key, value)
        while len(self) > self.limit:
            del self[next(iter(self))]


class TTLCache:
    """Values that expire after `ttl` seconds, at most `limit` of them."""

    def __init__(self, ttl: float, limit: int = 128) -> None:
        self.ttl = ttl
        self.limit = limit
        self._items: BoundedDict = BoundedDict(limit)

    def get(self, key: Any) -> Any | None:
        hit = self._items.get(key)
        if hit is None:
            return None
        stored, value = hit
        if time.monotonic() - stored > self.ttl:
            self._items.pop(key, None)
            return None
        return value

    def put(self, key: Any, value: Any) -> None:
        self._items[key] = (time.monotonic(), value)

    def clear(self) -> None:
        self._items.clear()

    def __len__(self) -> int:
        return len(self._items)
