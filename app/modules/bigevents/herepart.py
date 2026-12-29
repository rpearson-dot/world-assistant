"""What Big events and parking adds to Here (the extension point "here.parts")."""

from __future__ import annotations

# (part, title, path, extra query): Here adds lat and lon
PARTS: list[tuple[str, str, str, dict[str, object]]] = [
    ("big_events", "Big events nearby", "/v1/bigevents/near", {"days": 3, "km": 20}),
    ("parking", "Parking", "/v1/bigevents/parking", {"radius_m": 600, "limit": 5}),
]
