"""What buzz adds to Here: one part, "Social chatter", shown when an area has unusual incident talk or enough posts to read."""

from __future__ import annotations

PARTS: list[tuple[str, str, str, dict[str, object]]] = [
    ("buzz", "Social chatter", "/v1/buzz/here", {}),
]
