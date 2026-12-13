"""Get Information about Schools (GIAS), the Department for Education's register of every school and college in
England: its daily "all establishment data" file (about 50,000 rows, Open Government Licence v3.0).

The file is fetched weekly, read row by row (it is Windows-1252, not UTF-8) and loaded in one transaction: copied into
a temporary table, positions turned from British National Grid into latitude and longitude by PostGIS, and merged.
Schools the file no longer lists are removed only when the file is plainly whole.

Kept: what a parent or neighbour would want to know about a school (type, phase, ages, size, religious character,
admissions, trust, address, website, last Ofsted inspection). Not kept: the headteacher's name or any other person.
"""

from __future__ import annotations

import asyncio
import csv
import io
import tempfile
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import text

from app.version import VERSION

URL = "https://ea-edubase-api-prod.azurewebsites.net/edubase/downloads/public/edubasealldata{day}.csv"
UA = f"WorldAssistant/{VERSION} (self-hosted home assistant; https://github.com/rpearson-dot/world-assistant)"
MIN_ROWS = 30_000  # fewer than this is not the whole register: add what came, remove nothing
REFRESH_DAYS = 7
YIELD_EVERY = 5000
ATTRIBUTION = "Get Information about Schools, Department for Education (Open Government Licence v3.0)"

COLS = ("urn", "name", "kind", "type_group", "status", "phase", "low_age", "high_age", "gender", "religion",
        "admissions", "sixth_form", "nursery", "capacity", "pupils", "fsm_pct", "trust", "trust_code", "la", "la_code",
        "address", "town", "postcode", "website", "phone", "ofsted", "ofsted_date", "ukprn", "opened", "closed",
        "urban_rural", "constituency", "ward", "easting", "northing")  # fmt: skip


class GiasError(Exception):
    pass


def _s(v: Any, n: int = 200) -> str | None:
    s = " ".join(str(v or "").split())
    return s[:n] if s and s.lower() not in ("not applicable", "does not apply", "not recorded", "unknown") else None


def _i(v: Any) -> int | None:
    try:
        return int(float(str(v).strip()))
    except (TypeError, ValueError):
        return None


def _f(v: Any) -> float | None:
    try:
        return round(float(str(v).strip()), 1)
    except (TypeError, ValueError):
        return None


def _d(v: Any) -> date | None:
    """GIAS writes dates as dd-mm-yyyy (sometimes dd/mm/yyyy)."""
    s = str(v or "").strip().replace("/", "-")
    try:
        return datetime.strptime(s, "%d-%m-%Y").replace(tzinfo=UTC).date()
    except ValueError:
        return None


def _web(v: Any) -> str | None:
    s = _s(v, 200)
    if not s or " " in s or "." not in s:
        return None
    return s if s.lower().startswith(("http://", "https://")) else "https://" + s.lstrip("/")


def row(d: dict[str, Any]) -> dict[str, Any] | None:
    """One line of the file as a school, or None when it is not one (no URN). Pure."""
    urn = _i(d.get("URN"))
    if not urn:
        return None
    g = d.get
    addr = ", ".join(x for x in (_s(g("Street")), _s(g("Locality")), _s(g("Address3"))) if x) or None
    return {
        "urn": urn, "name": _s(g("EstablishmentName"), 160) or str(urn),
        "kind": _s(g("TypeOfEstablishment (name)"), 80), "type_group": _s(g("EstablishmentTypeGroup (name)"), 60),
        "status": _s(g("EstablishmentStatus (name)"), 60), "phase": _s(g("PhaseOfEducation (name)"), 40),
        "low_age": _i(g("StatutoryLowAge")), "high_age": _i(g("StatutoryHighAge")), "gender": _s(g("Gender (name)"), 20),
        "religion": _s(g("ReligiousCharacter (name)"), 80), "admissions": _s(g("AdmissionsPolicy (name)"), 40),
        "sixth_form": _s(g("OfficialSixthForm (name)"), 40), "nursery": _s(g("NurseryProvision (name)"), 40),
        "capacity": _i(g("SchoolCapacity")), "pupils": _i(g("NumberOfPupils")), "fsm_pct": _f(g("PercentageFSM")),
        "trust": _s(g("Trusts (name)"), 160), "trust_code": _s(g("Trusts (code)"), 20),
        "la": _s(g("LA (name)"), 80), "la_code": _s(g("LA (code)"), 10), "address": addr, "town": _s(g("Town"), 80),
        "postcode": _s(g("Postcode"), 10), "website": _web(g("SchoolWebsite")), "phone": _s(g("TelephoneNum"), 30),
        "ofsted": _s(g("OfstedRating (name)"), 40), "ofsted_date": _d(g("OfstedLastInsp")), "ukprn": _s(g("UKPRN"), 12),
        "opened": _d(g("OpenDate")), "closed": _d(g("CloseDate")), "urban_rural": _s(g("UrbanRural (name)"), 80),
        "constituency": _s(g("ParliamentaryConstituency (name)"), 80), "ward": _s(g("AdministrativeWard (name)"), 80),
        "easting": _i(g("Easting")), "northing": _i(g("Northing")),
    }  # fmt: skip


def read_rows(path: Path) -> Iterator[dict[str, Any]]:
    with path.open("r", encoding="cp1252", errors="replace", newline="") as f:
        for d in csv.DictReader(f):
            if (r := row(d)) is not None:
                yield r


def read_text(body: str) -> list[dict[str, Any]]:
    """The same from text (tests)."""
    return [r for d in csv.DictReader(io.StringIO(body)) if (r := row(d)) is not None]


STAGE = text("CREATE TEMP TABLE school_stage (LIKE school INCLUDING DEFAULTS) ON COMMIT DROP")
_COLS, _SET = ", ".join(COLS), ", ".join(f"{c} = EXCLUDED.{c}" for c in COLS if c != "urn")  # fixed names, not input
_POINT = "ST_Transform(ST_SetSRID(ST_MakePoint(easting, northing), 27700), 4326)"
MERGE = text(f"INSERT INTO school ({_COLS}, lat, lon, seen) SELECT {_COLS}, CASE WHEN easting > 0 THEN ST_Y({_POINT}) END, CASE WHEN easting > 0 THEN ST_X({_POINT}) END, :seen FROM school_stage ON CONFLICT (urn) DO UPDATE SET {_SET}, lat = EXCLUDED.lat, lon = EXCLUDED.lon, seen = EXCLUDED.seen")  # nosec B608


async def load(engine: Any, rows: Any, started: datetime | None = None) -> dict[str, int]:
    """Every school in the file, in one transaction."""
    started = started or datetime.now(UTC)
    seen: set[int] = set()
    async with engine.begin() as conn:
        await conn.execute(STAGE)
        raw = await conn.get_raw_connection()
        async with raw.driver_connection.cursor() as cur, cur.copy(f"COPY school_stage ({', '.join(COLS)}) FROM STDIN") as cp:
            for r in rows:
                if r["urn"] in seen:
                    continue
                seen.add(r["urn"])
                await cp.write_row(tuple(r[c] for c in COLS))
                if len(seen) % YIELD_EVERY == 0:
                    await asyncio.sleep(0)
        await conn.execute(MERGE, {"seen": started})
        removed = 0
        if len(seen) >= MIN_ROWS:
            removed = (await conn.execute(text("DELETE FROM school WHERE seen < :s"), {"s": started})).rowcount
    return {"schools": len(seen), "removed": removed, "whole": len(seen) >= MIN_ROWS}


async def download(dest: Path, today: date | None = None, client: httpx.AsyncClient | None = None) -> tuple[str, int]:
    """The newest daily file: today's, or the day before, up to a week back (it is made early each morning)."""
    today = today or datetime.now(UTC).date()
    own = client is None
    client = client or httpx.AsyncClient(timeout=httpx.Timeout(600.0, connect=30.0), follow_redirects=True, headers={"User-Agent": UA})
    try:
        for back in range(8):
            url = URL.format(day=(today - timedelta(days=back)).strftime("%Y%m%d"))
            size = 0
            async with client.stream("GET", url) as r:
                if r.status_code == 404:
                    continue
                if r.status_code >= 400:
                    raise GiasError(f"Get Information about Schools answered HTTP {r.status_code}")
                with dest.open("wb") as out:
                    async for chunk in r.aiter_bytes(1 << 20):
                        out.write(chunk)
                        size += len(chunk)
            return url, size
    except httpx.HTTPError as exc:
        raise GiasError(f"Get Information about Schools could not be reached ({type(exc).__name__})") from exc
    finally:
        if own:
            await client.aclose()
    raise GiasError("no Get Information about Schools file was found for the last week")


async def due(engine: Any) -> bool:
    async with engine.connect() as conn:
        newest = (await conn.execute(text("SELECT max(seen) FROM school"))).scalar()
    return newest is None or (datetime.now(UTC) - newest).days >= REFRESH_DAYS


async def sync(engine: Any) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="gias-") as tmp:
        path = Path(tmp) / "gias.csv"
        url, size = await download(path)
        result = await load(engine, read_rows(path))
    if not result["whole"]:
        result["note"] = f"only {result['schools']} schools in the file: added what came, removed nothing"
    return {"file": url.rsplit("/", 1)[-1], "megabytes": round(size / 1e6, 1), **result}
