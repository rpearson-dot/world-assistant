"""What the enrich module adds to Here (the extension point "here.parts"): one more part, which Here asks for the point
like any other and shows as expandable sections.

A part's answer carries `text` (a sentence or two), `blank` (nothing to show) and `sections`, each
{title, text, items: [{label, text, url?, more?}]}. An item's `more` is an API path the page fetches only when the item is
opened, and the answer has the same shape, so a business expands into its register entry, its premises' owner and the press
without any of them being asked for until they are wanted.
"""

from __future__ import annotations

# (part, title, path, extra query): Here adds lat and lon, and {pc} is the point's postcode
PARTS: list[tuple[str, str, str, dict[str, object]]] = [
    ("enrich", "Who is behind this place", "/v1/enrich/place", {"postcode": "{pc}"}),
]
