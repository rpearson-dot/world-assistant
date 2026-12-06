"""Fetching the monthly company-ownership files from the Land Registry service with a key."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.modules.enrich import landsync
from app.modules.enrich.sources.landregistry import client as LC
from tests.test_enrich_sources import CSV

META = {"result": {"name": "ccod", "resources": [
    {"name": "Change Only File", "file_name": "CCOD_COU_2026_11.zip"}, {"name": "Full File", "file_name": "CCOD_FULL_2026_11.zip"}]}, "success": True}


def zipped(csv: str = CSV, name: str = "CCOD_FULL_2026_11.csv") -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(name, csv)
    return b.getvalue()


def service(seen: list[httpx.Request], *, datasets_status: int = 200, body: bytes | None = None) -> httpx.MockTransport:
    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        p = req.url.path
        if req.url.host == "files.example":
            return httpx.Response(200, content=body if body is not None else zipped())
        if p == "/api/v1/datasets":
            return httpx.Response(datasets_status, json={"result": [{"name": "ccod"}, {"name": "ocod"}], "success": True})
        if p == "/api/v1/datasets/ccod":
            return httpx.Response(200, json=META)
        if p == "/api/v1/datasets/ccod/CCOD_FULL_2026_11.zip":
            return httpx.Response(200, json={"result": {"download_url": "https://files.example/signed?x=1", "valid_for_seconds": 10}, "success": True})
        return httpx.Response(404, json={"success": False})

    return httpx.MockTransport(handler)


def test_the_full_file_is_picked_from_a_datasets_files() -> None:
    assert LC.full_file(META) == "CCOD_FULL_2026_11.zip"
    assert LC.full_file({"result": {"resources": [{"file_name": "CCOD_COU_2026_11.zip"}]}}) is None
    assert LC.full_file({}) is None


async def test_the_key_goes_in_the_authorization_header_only_and_never_to_the_storage_address() -> None:
    seen: list[httpx.Request] = []
    async with LC.LandRegistry("sekret", transport=service(seen)) as lr:
        assert await lr.datasets() == ["ccod", "ocod"]
        url = await lr.link("ccod", "CCOD_FULL_2026_11.zip")
        await lr.download(url, Path("/tmp/wa_lr_test.zip"))
    api = [r for r in seen if r.url.host != "files.example"]
    assert all(r.headers["authorization"] == "sekret" and "sekret" not in str(r.url) for r in api)
    store = [r for r in seen if r.url.host == "files.example"]
    assert store and all("authorization" not in r.headers for r in store)


@pytest.mark.parametrize(("status", "words"), [(403, "refused"), (404, "did not know"), (500, "HTTP 500")])
async def test_a_refused_key_or_a_server_error_is_said_in_words_without_the_key(status: int, words: str) -> None:
    async with LC.LandRegistry("sekret", transport=service([], datasets_status=status)) as lr:
        with pytest.raises(LC.LandRegistryError, match=words) as e:
            await lr.datasets()
    assert "sekret" not in str(e.value)


async def test_a_link_that_is_not_https_is_refused() -> None:
    t = httpx.MockTransport(lambda r: httpx.Response(200, json={"result": {"download_url": "http://insecure.example/x"}}))
    async with LC.LandRegistry("k", transport=t) as lr:
        with pytest.raises(LC.LandRegistryError, match="usable download link"):
            await lr.link("ccod", "f.zip")


def test_a_zip_gives_its_csv_under_our_own_name_and_a_bad_one_is_refused(tmp_path: Path) -> None:
    z = tmp_path / "a.zip"
    z.write_bytes(zipped(name="../../evil.csv"))
    out = LC.unzip_csv(z, tmp_path / "CCOD_FULL.csv")
    assert out == tmp_path / "CCOD_FULL.csv" and out.read_text().startswith("Title Number") and not (tmp_path.parent / "evil.csv").exists()
    (tmp_path / "bad.zip").write_bytes(b"not a zip")
    with pytest.raises(LC.LandRegistryError, match="not a zip"):
        LC.unzip_csv(tmp_path / "bad.zip", tmp_path / "x.csv")
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as zf:
        zf.writestr("readme.txt", "hi")
    (tmp_path / "nocsv.zip").write_bytes(b.getvalue())
    with pytest.raises(LC.LandRegistryError, match="no CSV"):
        LC.unzip_csv(tmp_path / "nocsv.zip", tmp_path / "y.csv")


class FakeEngine:
    pass


async def test_a_new_month_is_fetched_and_loaded_and_the_same_month_is_not_fetched_again(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.enrich import titles as T

    state: dict[str, Any] = {}
    imported: list[tuple[str, str]] = []

    async def loaded(engine: Any) -> dict[str, Any]:
        return state

    async def import_file(engine: Any, path: Any, dataset: str | None = None, source: str | None = None) -> dict[str, Any]:
        assert Path(path).read_text().startswith("Title Number")
        imported.append((dataset or "", source or ""))
        state[dataset or ""] = {"source": source}
        return {"dataset": dataset, "titles": 2, "positioned": 2, "seconds": 0.1}

    monkeypatch.setattr(T, "loaded", loaded)
    monkeypatch.setattr(T, "import_file", import_file)
    seen: list[httpx.Request] = []
    async with LC.LandRegistry("k", transport=service(seen)) as lr:
        first = await landsync.sync(FakeEngine(), lr, ("ccod",))
        again = await landsync.sync(FakeEngine(), lr, ("ccod",))
    assert first["ccod"]["loaded"] == "CCOD_FULL_2026_11.zip" and first["ccod"]["titles"] == 2
    assert again["ccod"] == {"current": "CCOD_FULL_2026_11.zip"} and imported == [("ccod", "CCOD_FULL_2026_11.zip")]
    assert sum(1 for r in seen if r.url.host == "files.example") == 1  # downloaded once


async def test_one_dataset_failing_does_not_stop_the_other(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.enrich import titles as T

    async def loaded(engine: Any) -> dict[str, Any]:
        return {}

    async def import_file(engine: Any, path: Any, dataset: str | None = None, source: str | None = None) -> dict[str, Any]:
        return {"dataset": dataset, "titles": 2, "positioned": 0, "seconds": 0.0}

    monkeypatch.setattr(T, "loaded", loaded)
    monkeypatch.setattr(T, "import_file", import_file)
    async with LC.LandRegistry("k", transport=service([])) as lr:  # ocod is not known to this fake: 404
        got = await landsync.sync(FakeEngine(), lr, ("ocod", "ccod"))
    assert "did not know" in got["ocod"]["problem"] and got["ccod"]["loaded"] == "CCOD_FULL_2026_11.zip"


def test_the_enrich_module_offers_a_fetch_now_button_and_shows_the_last_run() -> None:
    from datetime import UTC, datetime
    from types import SimpleNamespace

    from app.modules import registry
    from app.modules.routes import describe

    m = registry.get("enrich")
    assert m is not None and ("Fetch the Land Registry files now", "/v1/enrich/titles/sync") in m.actions
    at = datetime(2026, 12, 1, 6, 25, tzinfo=UTC)
    run = {"started_at": at, "finished_at": at, "status": "ok", "error": None, "result": {"ccod": {"current": "x.zip"}}}
    d = describe(m, SimpleNamespace(), {"land_registry_sync": run}, {"enrich"}, {})
    assert d["actions"][0]["path"] == "/v1/enrich/titles/sync"
    assert d["runs"][0]["job"] == "land_registry_sync" and "current" in d["runs"][0]["said"]


async def test_a_file_recorded_as_loaded_whose_rows_have_gone_is_loaded_again(monkeypatch: pytest.MonkeyPatch) -> None:
    """6 Dec: the covenants table was empty while the record said this month's file was in, so the morning job skipped it."""
    from contextlib import asynccontextmanager

    from app.modules.enrich import records as RC

    held = {"enrich_covenant": 0, "enrich_lease": 7_800_000}

    async def size_of(conn: Any, table: str) -> int:
        return held[table]

    class Engine:
        @asynccontextmanager
        async def connect(self) -> Any:
            yield object()

    monkeypatch.setattr(RC, "size_of", size_of)
    assert await landsync._gone(Engine(), "res_cov", {"titles": 5_000_000})
    assert not await landsync._gone(Engine(), "leases", {"titles": 7_825_092})
    assert not await landsync._gone(Engine(), "ccod", {"titles": 4_000_000})  # the shared ownership table is not judged
