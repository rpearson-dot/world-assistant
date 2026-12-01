"""Tariff comparison: today's day pattern from a tariff's rates (fixed, banded, daily-changing), cheap windows and
their spread, the battery moving use into them, ranking with paired exports, and (with a database) working it out
from meter readings and Octopus's products API."""

from __future__ import annotations

import asyncio
import importlib
import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
import sqlalchemy as sa
from sqlalchemy import text

from app.modules.tariffs import catalogue, price

LON = ZoneInfo("Europe/London")
URL = os.environ.get("WA_TEST_DATABASE_URL")
NOW = datetime(2026, 11, 14, 9, 0, tzinfo=UTC)
GO = [
    {"from": "00:30", "to": "05:30", "pence": 8.5},
    {"from": "00:00", "to": "00:00", "pence": 28.0},
]
COSY = [{"from": "04:00", "to": "07:00", "pence": 13.0}, {"from": "13:00", "to": "16:00", "pence": 13.0},
        {"from": "22:00", "to": "00:00", "pence": 13.0}, {"from": "16:00", "to": "19:00", "pence": 40.0},
        {"from": "00:00", "to": "00:00", "pence": 27.0}]  # fmt: skip


def _day_rows(
    pat: list[float], day0: datetime, days: int, jitter: bool = False
) -> list[dict[str, Any]]:
    out = []
    for d in range(days):
        for i in range(48):
            a = day0 + timedelta(days=d, minutes=30 * i)
            out.append(
                {
                    "valid_from": a,
                    "valid_to": a + timedelta(minutes=30),
                    "pence_inc_vat": pat[i] + ((d % 5) if jitter else 0),
                }
            )
    return out


def test_patterns_are_todays_rates() -> None:
    flat, averaged = price.pattern(
        [{"valid_from": NOW - timedelta(days=400), "valid_to": None, "pence_inc_vat": 24.5}],
        LON,
        NOW,
    )
    assert flat == [24.5] * 48 and averaged is False
    old_then_new = [{"valid_from": NOW - timedelta(days=60), "valid_to": NOW - timedelta(days=2), "pence_inc_vat": 30.0},
                    {"valid_from": NOW - timedelta(days=2), "valid_to": None, "pence_inc_vat": 22.0}]  # fmt: skip
    assert price.pattern(old_then_new, LON, NOW)[0] == [22.0] * 48  # today's, not the past's
    go = price.bands(GO)
    start = datetime(2026, 10, 26, tzinfo=UTC)  # after the clocks went back: UTC is London time
    banded, averaged = price.pattern(
        _day_rows(go, start, 19), LON, NOW
    )  # published to midnight only: yesterday's fills in
    assert banded == go and averaged is False
    agile, averaged = price.pattern(_day_rows(go, start, 19, jitter=True), LON, NOW)
    assert (
        averaged is True and agile is not None and 8.5 < agile[2] < 8.5 + 4
    )  # 01:00, averaged over the days
    assert price.pattern([], LON, NOW) == (None, False)


def test_cheap_windows_and_their_spread() -> None:
    w = price.windows(price.bands(COSY))
    assert (w["count"], w["hours"], w["longest_gap_hours"]) == (3, 8.0, 6.0)
    assert w["windows"] == ["04:00 to 07:00", "13:00 to 16:00", "22:00 to 00:00"]
    g = price.windows(price.bands(GO))
    assert (g["count"], g["hours"], g["longest_gap_hours"]) == (1, 5.0, 19.0)
    assert price.windows([24.0] * 48)["count"] == 0


def _use(days: int, per_half_hour: float = 0.5) -> list[dict[str, Any]]:
    start = datetime(2026, 11, 1, tzinfo=UTC)
    return [
        {"start": start + timedelta(minutes=30 * i), "kwh": per_half_hour} for i in range(48 * days)
    ]


def test_the_battery_moves_use_into_every_cheap_window() -> None:
    use, cosy, go = _use(7), price.bands(COSY), price.bands(GO)
    as_used = price.cost(use, cosy, LON)
    moved = price.shifted(use, cosy, LON, capacity_kwh=32, charge_kw=5)
    assert moved["pence"] < as_used["pence"]
    assert moved["kwh"] > as_used["kwh"]  # what is lost going in and out of the battery
    small = price.shifted(use, go, LON, capacity_kwh=5, charge_kw=5)
    big = price.shifted(use, go, LON, capacity_kwh=32, charge_kw=5)
    assert big["pence"] < small["pence"]  # one window a day: the battery has to bridge 19 hours
    flat = [24.0] * 48
    assert price.shifted(use, flat, LON, 32, 5) == price.cost(
        use, flat, LON
    )  # nothing to move into


def test_conditions_and_pairs() -> None:
    assert catalogue.conditions("FLUX-IMPORT-23-02-14")[1] == "flux"
    assert catalogue.conditions("INTELLI-FLUX-EXPORT-23-07-14")[1] == "intelligent-flux"
    assert catalogue.conditions("OUTGOING-VAR-24-10-26")[0] == [
        "needs your solar's MCS certificate (or equivalent)"
    ]
    assert catalogue.conditions("GO-VAR-22-10-14")[0] == ["needs an electric car"]
    assert catalogue.conditions("VAR-22-11-01") == ([], None)
    assert catalogue.region_of("E-1R-COSY-22-12-08-H") == "H" and catalogue.region_of(None) is None


def test_zero_tariff_is_treated_as_missing_data() -> None:
    # Octopus sometimes returns 0p for every half-hour: missing data, not a free tariff.
    assert price.looks_unpriced([0.0] * 48) is True
    assert (
        price.looks_unpriced([0.0, 0.0, 0.004, 0.0]) is True
    )  # rounding noise still counts as zero
    assert price.looks_unpriced([]) is True
    assert price.looks_unpriced(None) is True
    assert price.looks_unpriced([25.0] * 48) is False
    assert price.looks_unpriced([0.0] * 47 + [12.0]) is False  # a real rate somewhere in the day
    assert (
        price.looks_unpriced([-3.0] * 48) is False
    )  # Agile plunge pricing is a real (negative) rate


def test_compare_ranks_and_pairs_exports() -> None:
    use, out = (
        _use(10),
        [
            {"start": datetime(2026, 11, 1, 12, tzinfo=UTC) + timedelta(days=d), "kwh": 4.0}
            for d in range(10)
        ],
    )
    tariffs = [
        {
            "code": "E-1R-VAR-H",
            "name": "Flexible",
            "direction": "import",
            "pattern": [25.0] * 48,
            "standing_p": 50,
        },
        {
            "code": "E-1R-COSY-H",
            "name": "Cosy",
            "direction": "import",
            "pattern": price.bands(COSY),
            "standing_p": 50,
        },
        {
            "code": "E-1R-FLUX-IMPORT-H",
            "name": "Flux",
            "direction": "import",
            "pattern": price.bands(COSY),
            "standing_p": 40,
            "pairs_with": "flux",
        },
        {
            "code": "E-1R-OUTGOING-H",
            "name": "Outgoing",
            "direction": "export",
            "pattern": [15.0] * 48,
        },
        {
            "code": "E-1R-FLUX-EXPORT-H",
            "name": "Flux export",
            "direction": "export",
            "pattern": [3.0] * 48,
            "pairs_with": "flux",
        },
    ]
    r = price.compare(
        use, out, tariffs, LON, current="E-1R-VAR-H", battery={"capacity_kwh": 32, "charge_kw": 5}
    )
    assert r["days"] == 10 and r["full_year"] is False
    assert [x["name"] for x in r["export"]] == ["Outgoing", "Flux export"]
    flex = next(x for x in r["import"] if x["name"] == "Flexible")
    assert flex["current"] and flex["standing_pounds"] == 5.0 and flex["windows"]["count"] == 0
    s = r["suggestion"]
    assert (
        s["import_name"] == "Cosy" and s["export_name"] == "Outgoing"
    )  # Flux is cheaper to buy but its export is poor
    assert s["saving_pounds"] > 0 and s["already_best"] is False
    parts = s["parts"]  # where the saving comes from; the parts add up to it
    assert sum(parts.values()) == s["saving_pounds"]
    assert parts["standing_charge"] == 0 and parts["export"] == 0 and parts["battery_model"] > 0
    assert s["without_battery"]["saving_pounds"] == s["saving_pounds"] - parts["battery_model"]


@pytest.fixture
def db() -> Iterator[str]:
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    sync = sa.create_engine(URL)  # type: ignore[arg-type]
    names = "energy_usage, energy_rate, job_run, app_setting"
    with sync.begin() as conn:
        conn.execute(text(f"DROP TABLE IF EXISTS {names}"))
        conn.execute(
            text(
                "CREATE TABLE app_setting (key text primary key, value jsonb, updated_at timestamptz)"
            )
        )
        conn.execute(
            text(
                "CREATE TABLE energy_rate (tariff_code text, valid_from timestamptz, valid_to timestamptz, "
                "pence_inc_vat float8, pence_exc_vat float8, fetched_at timestamptz default now())"
            )
        )
        mig = importlib.import_module("migrations.versions.0054_energy_usage")
        mig.op = Operations(MigrationContext.configure(conn))  # type: ignore[attr-defined]
        mig.upgrade()
        conn.execute(
            text(
                "INSERT INTO energy_rate (tariff_code, valid_from, valid_to, pence_inc_vat) VALUES "
                "('E-1R-VAR-22-11-01-H', now() - interval '3 days', NULL, 25)"
            )
        )
        start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
            days=20
        )
        conn.execute(text("INSERT INTO energy_usage (direction, interval_start, kwh, mpan) VALUES (:d, :s, :k, '1')"),
                     [{"d": "import", "s": start + timedelta(minutes=30 * i), "k": 0.4} for i in range(48 * 14)]
                     + [{"d": "export", "s": start + timedelta(minutes=30 * i), "k": 0.2} for i in range(48 * 14)])  # fmt: skip
    yield URL  # type: ignore[misc]
    with sync.begin() as conn:
        conn.execute(text(f"DROP TABLE IF EXISTS {names}"))
    sync.dispose()


def _octopus(request: httpx.Request) -> httpx.Response:
    p = request.url.path
    if p == "/v1/products/":
        return httpx.Response(
            200,
            json={
                "next": None,
                "results": [
                    {
                        "code": "VAR-22-11-01",
                        "display_name": "Flexible Octopus",
                        "direction": "IMPORT",
                    },
                    {
                        "code": "GO-VAR-22-10-14",
                        "display_name": "Octopus Go",
                        "direction": "IMPORT",
                    },
                    {
                        "code": "OUTGOING-VAR-24-10-26",
                        "display_name": "Outgoing Octopus",
                        "direction": "EXPORT",
                    },
                    {"code": "BUSINESS-1", "display_name": "Business", "is_business": True},
                    {"code": "PREPAY-1", "display_name": "Prepay", "is_prepay": True},
                ],
            },
        )
    if p.startswith("/v1/products/") and p.count("/") == 4:
        code = p.split("/")[3]
        tariff = {
            "code": f"E-1R-{code}-H",
            "standing_charge_inc_vat": 50.0,
            "exit_fees_type": "NONE",
        }
        return httpx.Response(
            200,
            json={
                "code": code,
                "single_register_electricity_tariffs": {"_H": {"direct_debit_monthly": tariff}},
            },
        )
    if p.endswith("/standard-unit-rates/"):
        code = p.split("/")[3]
        now = datetime.now(UTC)
        if code == "GO-VAR-22-10-14":
            day0 = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=31)
            rows = [{"valid_from": r["valid_from"].isoformat(), "valid_to": r["valid_to"].isoformat(), "value_inc_vat": r["pence_inc_vat"]}
                    for r in _day_rows(price.bands(GO), day0, 32)]  # fmt: skip
        else:
            rows = [{"valid_from": (now - timedelta(days=90)).isoformat(), "valid_to": None,
                     "value_inc_vat": 15.0 if "OUTGOING" in code else 25.0}]  # fmt: skip
        return httpx.Response(200, json={"next": None, "results": rows})
    return httpx.Response(404)


@pytest.mark.skipif(not URL, reason="needs WA_TEST_DATABASE_URL")
def test_work_out_from_readings_and_octopus(db: str) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.modules.tariffs import api

    async def go() -> dict[str, Any]:
        engine = create_async_engine(db)
        try:
            async with httpx.AsyncClient(transport=httpx.MockTransport(_octopus)) as client:
                return await api.work_out(engine, client)
        finally:
            await engine.dispose()

    r = asyncio.run(go())
    assert r["region"] == "H" and r["current"] == "E-1R-VAR-22-11-01-H" and r["days"] == 14
    names = [x["name"] for x in r["import"]]
    assert set(names) == {"Flexible Octopus", "Octopus Go"} and "Business" not in names
    flex = next(x for x in r["import"] if x["current"])
    assert flex["year_pounds"] == round((0.4 * 48 * 25 + 50) * 365 / 100)
    assert r["export"][0]["name"] == "Outgoing Octopus" and r["battery"] == {
        "capacity_kwh": 32.0,
        "charge_kw": 5.0,
    }
    assert (
        r["suggestion"]["import_name"] == "Octopus Go"
    )  # with a 32 kWh battery, Go's 8.5p beats 25p all day


# ---- tariffs kept in Tariff Compare -------------------------------------------------------------------------------

TC_REC = {
    "id": 7, "supplier": "EDF", "name": "Fixed 12m", "fuel": "electricity", "kind": "fixed", "meter": "single",
    "payment": "direct_debit", "region": "H", "rates": [{"pence_per_kwh": 20.0, "bands": []}],
    "standing_charge_p_day": 40.0, "includes_vat": False, "exit_fee_gbp": 50, "eligibility": "", "notes": "",
    "source": {"kind": "screenshot", "read_at": "2026-11-20T10:00:00Z"},
}  # fmt: skip


def test_tariff_compare_record_becomes_a_priced_tariff() -> None:
    from datetime import date

    from app.modules.tariffs import tariffcompare as tc

    t, why = tc.convert(TC_REC, date(2026, 12, 1))
    assert why is None and t is not None
    assert t["code"] == "tc:7" and t["supplier"] == "EDF" and t["direction"] == "import" and t["exit_fee_p"] == 5000
    assert t["pattern"] == [21.0] * 48  # published without VAT: 5% added
    assert t["standing_p"] == pytest.approx(42.0)
    assert any("gathered 2026-11-20" in c for c in t["conditions"])


def test_tariff_compare_bands_follow_the_wall_clock() -> None:
    from datetime import date

    from app.modules.tariffs import tariffcompare as tc

    rec = {**TC_REC, "includes_vat": True, "meter": "multi", "kind": "time_of_use", "rates": [
        {"pence_per_kwh": 30.0}, {"label": "cheap", "pence_per_kwh": 10.0, "bands": [{"start": "23:30", "end": "05:30", "days": "all"}]}]}  # fmt: skip
    t, _ = tc.convert(rec, date(2026, 12, 1))
    assert t is not None
    assert t["pattern"][47] == 10.0 and t["pattern"][0] == 10.0 and t["pattern"][10] == 10.0 and t["pattern"][11] == 30.0


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"meter": "economy7", "rates": [{"pence_per_kwh": 1}, {"pence_per_kwh": 2, "bands": [{"start": "00:30", "end": "07:30"}]}]}, "Economy 7"),
        ({"payment": "standard_credit"}, "direct debit"),
        ({"valid_to": "2026-01-01"}, "no longer on sale"),
        ({"rates": [{"pence_per_kwh": 9, "bands": []}, {"pence_per_kwh": 5, "bands": [{"start": "00:00", "end": "07:00", "days": "weekends"}]}]}, "weekday and weekend"),
    ],
)  # fmt: skip
def test_tariff_compare_leaves_out_what_it_cannot_price(change: dict[str, Any], reason: str) -> None:
    from datetime import date

    from app.modules.tariffs import tariffcompare as tc

    t, why = tc.convert({**TC_REC, **change}, date(2026, 12, 1))
    assert t is None and why and reason in why


def test_tariff_compare_skips_gas_and_octopus_and_reads_through_the_api() -> None:
    from datetime import date

    from app.modules.tariffs import tariffcompare as tc

    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json={"schema_version": 1, "tariffs": [
            TC_REC, {**TC_REC, "id": 8, "fuel": "gas"}, {**TC_REC, "id": 9, "source": {"kind": "octopus_api"}},
            {**TC_REC, "id": 10, "payment": "prepayment"}, {"id": 11}]})  # fmt: skip

    async def go() -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await tc.fetch(c, "http://tc:8000", "tok", "H", date(2026, 12, 1))

    kept, skipped = asyncio.run(go())
    assert [t["code"] for t in kept] == ["tc:7"]
    assert [s["why"] for s in skipped] == ["not sold by direct debit"]  # gas and Octopus's are quietly not wanted
    assert seen[0].headers["authorization"] == "Bearer tok" and seen[0].url.params["region"] == "H"


def test_tariff_compare_down_or_newer_format_never_breaks_the_comparison() -> None:
    from datetime import date

    from app.modules.tariffs import tariffcompare as tc

    async def run(handler: Any) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
            return await tc.fetch(c, "http://tc:8000", "tok", "H", date(2026, 12, 1))

    kept, skipped = asyncio.run(run(lambda r: httpx.Response(401)))
    assert kept == [] and "could not be read" in skipped[0]["why"]
    kept, skipped = asyncio.run(run(lambda r: httpx.Response(200, json={"schema_version": 9, "tariffs": [TC_REC]})))
    assert kept == [] and "newer format" in skipped[0]["why"]
