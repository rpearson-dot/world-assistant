"""The archive: Paperless-ngx (docker-compose.paperless.yml), reached on the stack's internal network.

World Assistant signs in as the archive's admin user (its password is the paperless_admin_password secret, made by
scripts/init-secrets.sh and given to Paperless on its first start), asks for a token, and uses Paperless's REST API
(version 10): upload a document, wait for Paperless to take it in, then set its details. Correspondents, document types,
tags and the custom fields World Assistant uses ("Review on", "Legal hold", "Reference", "World Assistant record") are
made the first time they are needed. Destroying a record deletes the document and empties it from Paperless's trash.
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any, Self

import httpx

from app.config import get_settings, read_secret

API = "application/json; version=10"
ADMIN_KEY = "paperless_admin_password"  # nosec B105 - the secret's name, not its value
FIELDS = {"Review on": "date", "Legal hold": "boolean", "Reference": "string", "World Assistant record": "integer"}
WAIT_S = 240


class ArchiveError(Exception):
    pass


def configured() -> bool:
    return bool(get_settings().paperless_url)


def public_url() -> str:
    return get_settings().paperless_public_url


class Client:
    def __init__(self, url: str | None = None, user: str | None = None, password: str | None = None,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:  # fmt: skip
        cfg = get_settings()
        self.url = (url or cfg.paperless_url).rstrip("/")
        self.user = user or cfg.paperless_user
        self._pw = password
        self._transport = transport
        self._c: httpx.AsyncClient | None = None
        self._ids: dict[tuple[str, str], int] = {}

    async def __aenter__(self) -> Self:
        if not self.url:
            raise ArchiveError("the archive (Paperless-ngx) is not set up: run scripts/setup.sh and add it")
        self._c = httpx.AsyncClient(base_url=self.url, timeout=60, follow_redirects=False, transport=self._transport,
                                    headers={"Accept": API})  # fmt: skip
        pw = self._pw if self._pw is not None else (read_secret(ADMIN_KEY) or "").strip()
        if not pw:
            raise ArchiveError("the archive's password (paperless_admin_password) is missing")
        try:
            r = await self._c.post("/api/token/", data={"username": self.user, "password": pw})
        except httpx.HTTPError as exc:
            raise ArchiveError(f"the archive did not answer ({type(exc).__name__})") from exc
        if r.status_code != 200 or "token" not in (r.json() if _is_json(r) else {}):
            raise ArchiveError(f"the archive refused World Assistant's sign-in (HTTP {r.status_code})")
        self._c.headers["Authorization"] = "Token " + r.json()["token"]
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._c is not None:
            await self._c.aclose()

    @property
    def c(self) -> httpx.AsyncClient:
        assert self._c is not None  # nosec B101 - only used inside "async with"
        return self._c

    async def _ok(self, r: httpx.Response, what: str) -> Any:
        if r.status_code >= 400:
            raise ArchiveError(f"the archive would not {what} (HTTP {r.status_code})")
        return r.json() if _is_json(r) else None

    async def status(self) -> dict[str, Any]:
        r = await self.c.get("/api/documents/", params={"page_size": 1})
        d = await self._ok(r, "list documents")
        return {"ok": True, "documents": int((d or {}).get("count") or 0)}

    async def id_of(self, kind: str, name: str, extra: dict[str, Any] | None = None) -> int:
        """The id of a correspondent, document type, tag or custom field, made if it is not there yet."""
        key = (kind, name.lower())
        if key in self._ids:
            return self._ids[key]
        d = await self._ok(await self.c.get(f"/api/{kind}/", params={"name__iexact": name, "page_size": 5}), "look up " + kind)
        hits = [x for x in (d or {}).get("results", []) if str(x.get("name", "")).lower() == name.lower()]
        if hits:
            self._ids[key] = int(hits[0]["id"])
        else:
            body = {"name": name, **(extra or {})}
            if kind != "custom_fields":
                body.setdefault("matching_algorithm", 0)  # none: only World Assistant assigns it
            made = await self._ok(await self.c.post(f"/api/{kind}/", json=body), "add a " + kind.rstrip("s"))
            self._ids[key] = int(made["id"])
        return self._ids[key]

    async def upload(self, name: str, ctype: str, data: bytes, title: str, created: str | None, correspondent: str | None,
                     doc_type: str | None, tags: list[str]) -> str:  # fmt: skip
        form: dict[str, Any] = {"title": title[:120]}
        if created:
            form["created"] = created
        if correspondent:
            form["correspondent"] = str(await self.id_of("correspondents", correspondent[:120]))
        if doc_type:
            form["document_type"] = str(await self.id_of("document_types", doc_type))
        if tags:
            form["tags"] = [str(await self.id_of("tags", t[:100])) for t in tags]
        safe = re.sub(r"[^\w.\- ]", "_", name)[:120] or "document"
        r = await self.c.post("/api/documents/post_document/", data=form, files={"document": (safe, data, ctype)})
        got = await self._ok(r, "take the document")
        if not isinstance(got, str) or not got:
            raise ArchiveError("the archive did not say how it is taking the document")
        return got

    async def wait(self, task: str, timeout: float = WAIT_S, poll: float = 3.0) -> tuple[int, bool]:
        """(document id, whether it was there already) once Paperless has taken the upload in."""
        end = time.monotonic() + timeout
        while True:
            d = await self._ok(await self.c.get("/api/tasks/", params={"task_id": task}), "say how the document is going")
            rows = d if isinstance(d, list) else (d or {}).get("results", [])
            t = rows[0] if rows else {}
            status = str(t.get("status") or "").upper()
            msg = str(t.get("result") or t.get("result_message") or "")
            if status == "SUCCESS":
                doc = t.get("related_document") or _number(msg)
                if doc:
                    return int(doc), False
                raise ArchiveError("the archive took the document but did not say its number")
            if status in ("FAILURE", "REVOKED"):
                if "duplicate" in msg.lower() and _number(msg):
                    return int(_number(msg) or 0), True  # the same file is in the archive already
                raise ArchiveError("the archive could not take the document: " + msg[:200])
            if time.monotonic() > end:
                raise ArchiveError("the archive is still working on the document; it is checked again next time")
            await asyncio.sleep(poll)

    async def search(self, words: str, limit: int = 25) -> list[int]:
        """Paperless's full-text search: the ids of the documents that match, best first."""
        d = await self._ok(await self.c.get("/api/documents/", params={"query": words[:200], "page_size": limit, "fields": "id"}),
                           "search")  # fmt: skip
        return [int(x["id"]) for x in (d or {}).get("results", []) if "id" in x]

    async def set_fields(self, doc: int, values: dict[str, Any]) -> None:
        """Set World Assistant's custom fields on a document, keeping any others it has."""
        cur = await self._ok(await self.c.get(f"/api/documents/{doc}/"), "read the document")
        fields = {int(f["field"]): f.get("value") for f in (cur or {}).get("custom_fields") or []}
        for name, v in values.items():
            fields[await self.id_of("custom_fields", name, {"data_type": FIELDS[name]})] = v
        body = {"custom_fields": [{"field": k, "value": v} for k, v in fields.items()]}
        await self._ok(await self.c.patch(f"/api/documents/{doc}/", json=body), "set the document's details")

    async def destroy(self, doc: int) -> None:
        r = await self.c.delete(f"/api/documents/{doc}/")
        if r.status_code not in (204, 404):
            await self._ok(r, "delete the document")
        r = await self.c.post("/api/trash/", json={"documents": [doc], "action": "empty"})
        if r.status_code not in (200, 204, 400, 404):  # 400/404: it was not in the trash (deleted already, or no trash)
            await self._ok(r, "empty the document from its trash")



def link(doc: int) -> str:
    """Where a person opens a document in the archive (on the tailnet)."""
    base = public_url()
    return f"{base.rstrip('/')}/documents/{int(doc)}/details" if base else ""


def _number(msg: str) -> int | None:
    m = re.search(r"#(\d+)\)?|document id (\d+)", msg)
    return int(m.group(1) or m.group(2)) if m else None


def _is_json(r: httpx.Response) -> bool:
    if "json" not in r.headers.get("content-type", ""):
        return False
    try:
        json.loads(r.content or b"null")
    except ValueError:
        return False
    return True
