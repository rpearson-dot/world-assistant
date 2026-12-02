"""Fetching the Price Paid yearly files: which years, when a year is fetched again, and the guards on the download
(the database test needs the test database)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.modules.enrich import sales, salesync
from tests import test_enrich_store as base
from tests.test_enrich_store import PRICE_PAID

postgis, schema, engine = base.postgis, base.schema, base.engine  # the same fixtures: a test database with the module's tables
NOW = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


def test_the_last_ten_years_are_wanted_oldest_first() -> None:
    got = salesync.wanted(NOW)
    assert got[0] == 2017 and got[-1] == 2026 and len(got) == 10


def test_an_old_year_is_fetched_once_and_this_and_last_years_again_when_their_copy_is_old() -> None:
    have = {"2020": "2025-01-01 10:00", "2025": "2026-11-20 10:00", "2026": "2026-10-01 10:00"}
    assert not salesync.due(2020, have, NOW)  # an old year does not change
    assert salesync.due(2019, have, NOW)  # never loaded
    assert not salesync.due(2025, have, NOW)  # last year, copied 12 days ago
    assert salesync.due(2026, have, NOW)  # this year, copied 62 days ago
    assert salesync.due(2026, {"2026": "not a date"}, NOW)


def test_the_address_of_a_year_is_the_price_paid_host_over_https() -> None:
    assert salesync.url_for(2025) == "https://price-paid-data.publicdata.landregistry.gov.uk/pp-2025.csv"


async def test_only_the_price_paid_host_is_fetched_and_only_over_https(tmp_path: Path) -> None:
    for bad in ("http://price-paid-data.publicdata.landregistry.gov.uk/pp-2025.csv", "https://example.com/pp-2025.csv",
                "https://price-paid-data.publicdata.landregistry.gov.uk.evil.test/x.csv"):  # fmt: skip
        with pytest.raises(salesync.PricePaidError, match="only the Land Registry"):
            await salesync.download(bad, tmp_path / "x.csv")


async def test_a_missing_file_a_server_error_and_a_file_that_is_too_large_are_said_in_words(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(status: int, body: bytes = b"") -> httpx.MockTransport:
        return httpx.MockTransport(lambda req: httpx.Response(status, content=body))

    url = salesync.url_for(2026)
    with pytest.raises(salesync.PricePaidError, match="no such file"):
        await salesync.download(url, tmp_path / "a.csv", transport=handler(404))
    with pytest.raises(salesync.PricePaidError, match="answered 503"):
        await salesync.download(url, tmp_path / "b.csv", transport=handler(503))
    monkeypatch.setattr(salesync, "MAX_BYTES", 10)
    with pytest.raises(salesync.PricePaidError, match="larger than expected"):
        await salesync.download(url, tmp_path / "c.csv", transport=handler(200, b"x" * 100))
    ok = await salesync.download(url, tmp_path / "d.csv", transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"abc")))
    assert ok == 3


@base.needs_db
async def test_a_fetch_loads_the_missing_years_skips_the_loaded_ones_and_one_failing_does_not_stop_the_rest(engine: AsyncEngine) -> None:
    asked: list[str] = []

    def serve(req: httpx.Request) -> httpx.Response:
        asked.append(req.url.path)
        if req.url.path.endswith("pp-2025.csv"):
            return httpx.Response(404)
        return httpx.Response(200, content=PRICE_PAID.encode())

    t = httpx.MockTransport(serve)
    first = await salesync.sync(engine, transport=t, now=NOW, years=[2024, 2025, 2026])
    assert first["2024"]["added"] == 4 and first["2026"]["added"] == 4
    assert "no such file" in first["2025"]["problem"]  # a year that is not there is said, and does not stop the others
    asked.clear()
    again = await salesync.sync(engine, transport=t, now=NOW, years=[2024, 2025, 2026])
    assert "pp-2024.csv" not in " ".join(asked)  # 2024 is past last year: not fetched again
    assert again["2024"] == {"current": "pp-2024.csv"} and again["2026"] == {"current": "pp-2026.csv"}  # 2026 was copied just now
    state = await sales.loaded(engine)
    assert set(state["years"]) == {"2024", "2026"} and state["files"]  # the years survive the files list being trimmed


@base.needs_db
async def test_a_second_fetch_while_one_runs_is_refused(engine: AsyncEngine) -> None:
    async with engine.connect() as lock:
        await lock.execute(text("SELECT pg_advisory_lock(hashtext('enrich_load:sales'))"))
        got = await salesync.sync(engine, transport=httpx.MockTransport(lambda r: httpx.Response(404)), now=NOW, years=[2026])
        await lock.execute(text("SELECT pg_advisory_unlock(hashtext('enrich_load:sales'))"))
    assert "already running" in got["problem"]
