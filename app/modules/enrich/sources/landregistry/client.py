"""HM Land Registry's "Use land and property data" API: the monthly company-ownership files without downloading them by hand.

The key (an account on use-land-property-data.service.gov.uk, with the dataset licences agreed there) is sent in the
Authorization header and is never in a URL or an error. Every call is a GET. A file is asked for by name and the answer is a
signed download link that is valid for ten seconds, so the file is fetched at once, from the address the link gives, with NO
key sent (the link is signed and the key is not for the storage service). See docs/enrich.md.

    GET /api/v1/datasets                                  the datasets
    GET /api/v1/datasets/{dataset}                        its metadata and its files (resources)
    GET /api/v1/datasets/{dataset}/{file_name}            a signed download link for a current file
"""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Any, Self
from urllib.parse import urlparse

import httpx

BASE = "https://use-land-property-data.service.gov.uk/api/v1"
MAX_ZIP = 3_000_000_000
MAX_CSV = 8_000_000_000


class LandRegistryError(Exception):
    pass


def full_file(meta: dict[str, Any]) -> str | None:
    """The name of a dataset's full file (CCOD_FULL_2026_11.zip) from its metadata; None when it lists none."""
    for r in (meta.get("result") or {}).get("resources") or []:
        name = str(r.get("file_name") or "")
        if "_FULL_" in name.upper() and name.lower().endswith((".zip", ".csv")):
            return name
    return None


class LandRegistry:
    def __init__(self, key: str, *, base: str = BASE, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport
        self._c = httpx.AsyncClient(base_url=base, timeout=30.0, transport=transport, headers={"Authorization": key, "Accept": "application/json"})

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self._c.aclose()

    async def _get(self, path: str) -> dict[str, Any]:
        try:
            r = await self._c.get(path)
        except httpx.HTTPError as exc:
            raise LandRegistryError(f"Land Registry could not be reached ({type(exc).__name__})") from exc
        if r.status_code == 403:
            raise LandRegistryError("Land Registry refused the request: the key is missing or wrong, or the dataset's licence has not been agreed on your account")
        if r.status_code == 404:
            raise LandRegistryError("Land Registry did not know that (a wrong or expired key looks like this too)")
        if r.status_code >= 400:
            raise LandRegistryError(f"Land Registry answered HTTP {r.status_code}")
        try:
            d = r.json()
        except ValueError as exc:
            raise LandRegistryError("Land Registry sent something that was not JSON") from exc
        if not isinstance(d, dict):
            raise LandRegistryError("Land Registry sent an unexpected answer")
        return d

    async def datasets(self) -> list[str]:
        return [str(x.get("name")) for x in (await self._get("/datasets")).get("result") or [] if x.get("name")]

    async def dataset(self, name: str) -> dict[str, Any]:
        return await self._get(f"/datasets/{name}")

    async def link(self, dataset: str, file_name: str) -> str:
        """A signed link that works for ten seconds: use it at once."""
        url = str(((await self._get(f"/datasets/{dataset}/{file_name}")).get("result") or {}).get("download_url") or "")
        if urlparse(url).scheme != "https":
            raise LandRegistryError("Land Registry gave no usable download link")
        return url

    async def download(self, url: str, dest: Path, limit: int = MAX_ZIP) -> int:
        """Fetch a signed link to a file, with no key. Returns the bytes written; a file over `limit` is refused."""
        size = 0
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(60.0, read=300.0), transport=self._transport) as c, c.stream("GET", url) as r:
                if r.status_code != 200:
                    raise LandRegistryError(f"the download link answered HTTP {r.status_code}")
                with dest.open("wb") as f:
                    async for chunk in r.aiter_bytes(1 << 20):
                        size += len(chunk)
                        if size > limit:
                            raise LandRegistryError("the file is larger than expected: not loaded")
                        f.write(chunk)
        except httpx.HTTPError as exc:
            raise LandRegistryError(f"the download failed ({type(exc).__name__})") from exc
        return size


def unzip_csv(zip_path: Path, dest: Path) -> Path:
    """The one CSV inside a zip, written to `dest` under a name of ours (the zip's own names are never used as paths)."""
    try:
        with zipfile.ZipFile(zip_path) as z:
            members = [i for i in z.infolist() if i.filename.lower().endswith(".csv") and not i.is_dir()]
            if not members:
                raise LandRegistryError("the zip holds no CSV file")
            m = max(members, key=lambda i: i.file_size)
            if m.file_size > MAX_CSV:
                raise LandRegistryError("the CSV inside is larger than expected: not loaded")
            written = 0
            with z.open(m) as src, dest.open("wb") as out:
                while chunk := src.read(1 << 20):
                    written += len(chunk)
                    if written > MAX_CSV:
                        raise LandRegistryError("the CSV inside is larger than expected: not loaded")
                    out.write(chunk)
    except zipfile.BadZipFile as exc:
        raise LandRegistryError("the download was not a zip file") from exc
    return dest
