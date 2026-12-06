"""What the gazette module adds to Here (the extension point "here.parts"): the notices around the point."""

from __future__ import annotations

# (part, title, path, extra query): Here adds lat and lon, and {pc} is the point's postcode
PARTS: list[tuple[str, str, str, dict[str, object]]] = [
    ("gazette", "The Gazette", "/v1/gazette/near", {"postcode": "{pc}"}),
]
