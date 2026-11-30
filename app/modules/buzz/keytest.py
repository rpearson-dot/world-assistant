"""Does the Bluesky login work? Signs in once and reads one post: nothing is changed and nothing is returned."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.config import Settings


async def test_key(s: Settings) -> tuple[bool, str]:
    from app.modules.buzz.sources.bluesky.client import Bluesky, BlueskyError

    if not (s.bluesky_handle and s.bluesky_app_password):
        return False, "Add bluesky_handle and bluesky_app_password (an app password from bsky.app/settings/app-passwords, not your main one)."
    try:
        async with Bluesky(s.bluesky_handle, s.bluesky_app_password) as b:
            got = await b.search("london", datetime.now(UTC) - timedelta(hours=1), 1)
    except BlueskyError as exc:
        return False, str(exc)
    return True, f"Bluesky answered ({len(got)} post read)."
