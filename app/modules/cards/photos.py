"""Pictures for a card from your own PhotoPrism: found by who is in them (the names given to faces there), or by any words.

Only reads, with an app password made in PhotoPrism for this (key photoprism_token) and its address (photoprism_url). The
browser never talks to PhotoPrism: small pictures come through World Assistant, so its password and picture token stay here.
A photo library is private, so whoever may only look at World Assistant is not shown it (app/auth.py, PRIVATE).
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.config import get_settings, read_secret

URL, TOKEN = "photoprism_url", "photoprism_token"  # nosec B105 - the names of the keys
HASH = re.compile(r"^[0-9a-f]{40}$")
PAGE = 48
BIG = ("fit_3840", "fit_2560", "fit_2048", "fit_1920", "fit_1280")  # the largest it will make; a card needs about 1900 dots
MOST_BYTES = 40_000_000
_token: dict[str, str] = {}  # its picture token, as the last answer gave it


class PhotosError(ValueError):
    """What went wrong, in words."""


def address(raw: str) -> str:
    """PhotoPrism's address as pasted from a browser, without the page it was on; "" if it is not one."""
    u = urlsplit(raw.strip() if "://" in raw else "http://" + raw.strip())
    if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password:
        return ""
    return f"{u.scheme}://{u.netloc}{u.path.split('/library')[0].rstrip('/')}"


def configured() -> bool:
    return bool(address(read_secret(URL)) and read_secret(TOKEN))


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(40, connect=8), follow_redirects=False)


async def _get(c: httpx.AsyncClient, path: str, params: dict[str, Any] | None = None, url: str = "", token: str = "") -> httpx.Response:
    base, token = address(url or read_secret(URL)), token or read_secret(TOKEN)
    if not base or not token:
        raise PhotosError("PhotoPrism is not set up yet: give its address and an app password in the Cards settings")
    try:
        r = await c.get(f"{base}/api/v1{path}", params=params, headers={"Authorization": f"Bearer {token}"})
    except httpx.TimeoutException as exc:
        raise PhotosError("PhotoPrism took too long to answer: try again in a minute") from exc
    except httpx.HTTPError as exc:
        raise PhotosError("PhotoPrism could not be reached: check its address in the Cards settings, and that it is running") from exc
    if r.status_code in (401, 403):
        raise PhotosError("PhotoPrism did not accept the app password: make a new one there (Settings, Account, Apps and Devices) and save it in the Cards settings")
    if r.status_code == 429:
        raise PhotosError("PhotoPrism wants a rest: try again in a few minutes")
    if r.headers.get("x-preview-token"):
        _token[base] = r.headers["x-preview-token"]
    return r


def _rows(r: httpx.Response) -> list[dict[str, Any]]:
    try:
        v = r.json() if r.status_code == 200 else None
    except ValueError:
        v = None
    if not isinstance(v, list):
        raise PhotosError("that address answered, but not as PhotoPrism does: check it in the Cards settings")
    return [x for x in v if isinstance(x, dict)]


async def people(c: httpx.AsyncClient) -> list[str]:
    """The names given to faces in PhotoPrism, those in most pictures first. [] when it will not say: words still work."""
    try:
        rows = _rows(await _get(c, "/subjects", {"type": "person", "count": 1000, "order": "count"}))
    except PhotosError:
        return []
    rows = [x for x in rows if x.get("Name") and not x.get("Hidden") and not x.get("Private")]
    return [str(x["Name"]) for x in sorted(rows, key=lambda x: -int(x.get("FileCount") or 0))]


def match(name: str, names: list[str]) -> list[str]:
    """Who in PhotoPrism a card's name could be: the same name, else those with every word of it ("Ann" is Ann Example)."""
    want = name.casefold().split()
    if not want:
        return []
    same = [n for n in names if n.casefold().split() == want]
    return same or [n for n in names if set(want) <= set(n.casefold().split())][:6]


def _clean(v: str) -> str:
    return re.sub(r'["|&]+', " ", v).strip()[:100]


async def search(c: httpx.AsyncClient, person: str = "", words: str = "", offset: int = 0) -> dict[str, Any]:
    """Photos, newest first: of a person (by the exact name there), or matching some words. Not videos, and none marked private."""
    who = " & ".join(x for x in (_clean(p) for p in re.split(r"\s(?:and|&)\s", person)) if x)
    q = f'person:"{who}"' if who else _clean(words).replace(":", " ")
    r = await _get(c, "/photos", {"q": f"{q} type:image|raw|live public:yes".strip(), "count": PAGE, "offset": max(0, offset), "merged": "true", "primary": "true", "order": "newest"})
    found = [{"hash": x["Hash"], "title": str(x.get("Title") or "")[:120], "taken": str(x.get("TakenAtLocal") or x.get("TakenAt") or "")[:10], "wide": int(x.get("Width") or 0) > int(x.get("Height") or 0)}
             for x in _rows(r) if HASH.match(str(x.get("Hash") or "")) and str(x.get("Type") or "image") in ("image", "raw", "live")]  # fmt: skip
    return {"photos": found, "next": offset + PAGE if len(found) >= PAGE else None}


async def _picture(c: httpx.AsyncClient, hash_: str, sizes: tuple[str, ...]) -> tuple[bytes, str]:
    if not HASH.match(hash_):
        raise PhotosError("that is not a photo in PhotoPrism")
    base = address(read_secret(URL))
    if base not in _token:  # it comes with any search
        await _get(c, "/photos", {"count": 1})
    for size in sizes:  # one it is set not to make is refused, or answered with a drawing: the next size down
        r = await _get(c, f"/t/{hash_}/{_token.get(base, 'public')}/{size}")
        kind = r.headers.get("content-type", "").split(";")[0]
        if r.status_code == 200 and kind in ("image/jpeg", "image/png", "image/webp") and len(r.content) <= MOST_BYTES:
            return r.content, kind
    _token.pop(base, None)  # perhaps it has changed: asked for afresh next time
    raise PhotosError("PhotoPrism could not give that picture: try another")


async def small(c: httpx.AsyncClient, hash_: str) -> tuple[bytes, str]:
    return await _picture(c, hash_, ("tile_224",))


async def large(c: httpx.AsyncClient, hash_: str) -> bytes:
    return (await _picture(c, hash_, BIG))[0]


async def test(s: Any = None) -> tuple[bool, str]:
    """For the key's own row, and the Cards settings: does it answer, and does it know people?"""
    get_settings()
    async with client() as c:
        try:
            got = await search(c)
            names = await people(c)
        except PhotosError as exc:
            return False, str(exc)
    if not got["photos"]:
        return True, "PhotoPrism answers, but shows no photos to this app password"
    return True, f"PhotoPrism answers, and knows {len(names)} people by name" if names else "PhotoPrism answers. It gave no names, so search by words"
