"""What the schools module adds to Here (the extension point "here.parts"): the schools around the point."""

from __future__ import annotations

# (part, title, path, extra query): Here adds lat and lon
PARTS: list[tuple[str, str, str, dict[str, object]]] = [
    ("schools", "Schools", "/v1/schools/near", {}),
]
