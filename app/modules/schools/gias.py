"""Get Information about Schools (GIAS), the Department for Education's register of every school and college in
England: its daily "all establishment data" file (about 50,000 rows, Open Government Licence v3.0).

The file is fetched weekly and read row by row (it is Windows-1252, not UTF-8); app/modules/schools/sync.py loads it
with the other nations' lists.

Kept: what a parent or neighbour would want to know about a school (type, phase, ages, size, religious character,
admissions, trust, address, website, last Ofsted inspection). Not kept: the headteacher's name or any other person.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from app.version import VERSION

URL = "https://ea-edubase-api-prod.azurewebsites.net/edubase/downloads/public/edubasealldata{day}.csv"
UA = f"WorldAssistant/{VERSION} (self-hosted home assistant; https://github.com/rpearson-dot/world-assistant)"
ATTRIBUTION = "Get Information about Schools, Department for Education (Open Government Licence v3.0)"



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
        "id": str(urn), "nation": "eng", "ref": str(urn), "language": None, "lat": None, "lon": None,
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
