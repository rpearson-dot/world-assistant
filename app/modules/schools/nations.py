"""Schools in Wales, Scotland and Northern Ireland, each from its own government's open list (Open Government Licence
v3.0), read into the same shape as England's register so one table, one search and one Here part cover the UK.

- **Wales:** the Welsh Government's DataMapWales layers of maintained schools and pupil referral units (WFS, with
  positions): code, name, sector, governance, Welsh-medium category, type, religious character, address, pupils.
- **Scotland:** the Scottish Government's "School contact details" spreadsheet (SEED code, name, authority, address,
  departments, denomination, roll), found on its publication page. Positions come from the postcode (Code-Point Open).
- **Northern Ireland:** the Department of Education's school-level enrolment spreadsheets (DE reference, name,
  management type, address, postcode, enrolment), found on the newest year's publication page. Positions come from the
  postcode (postcodes.io, as Code-Point Open covers Great Britain only).

Spreadsheet columns are found by their names, not their positions, as they move from year to year. A list that cannot be
read leaves that nation's schools as they were and says why; the others still load.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urljoin

import httpx

from app.modules.schools import xlsx as X
from app.version import VERSION

UA = f"WorldAssistant/{VERSION} (self-hosted home assistant; https://github.com/rpearson-dot/world-assistant)"
WALES_WFS = "https://datamap.gov.wales/geoserver/ows"
WALES_LAYERS = ("geonode:maintained_schools_wg", "geonode:pupil_referal_units_wg")
SCOTLAND_PAGE = "https://www.gov.scot/publications/school-contact-details/"
NI_BASE = "https://www.education-ni.gov.uk/publications/"
ATTRIBUTION = {
    "wal": "Welsh Government, DataMapWales (Open Government Licence v3.0)",
    "sco": "Scottish Government, School contact details (Open Government Licence v3.0)",
    "ni": "Department of Education (Northern Ireland), school level data (Open Government Licence v3.0)",
}


class NationError(Exception):
    pass


def _s(v: Any, n: int = 200) -> str | None:
    s = " ".join(str(v if v is not None else "").split())
    return s[:n] if s and s.lower() not in ("n/a", "na", "-", "none", "not applicable") else None


def _i(v: Any) -> int | None:
    try:
        return int(float(str(v).replace(",", "").strip()))
    except (TypeError, ValueError):
        return None


def _pct(v: Any) -> float | None:
    """A percentage as published: 23.4 or "23.4%"."""
    try:
        x = float(str(v).replace("%", "").strip())
    except (TypeError, ValueError):
        return None
    return round(x, 1) if 0 <= x <= 100 else None


def _f(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def blank(nation: str, ref: str, name: str) -> dict[str, Any]:
    """Every column a school row has, empty."""
    from app.modules.schools.sync import COLS

    d: dict[str, Any] = dict.fromkeys(COLS)
    d.update(id=f"{nation}-{ref}", nation=nation, ref=ref, name=name)
    return d


def _phase(words: str) -> str | None:
    w = words.lower()
    if "special" in w:
        return "Special"
    if "nursery" in w and "primary" not in w:
        return "Nursery"
    if ("primary" in w and "secondary" in w) or "all-through" in w or "all through" in w or "3-16" in w or "3-19" in w:
        return "All-through"
    if "middle" in w:
        return "Middle"
    if "post" in w or "secondary" in w or "grammar" in w:
        return "Secondary"
    if "primary" in w:
        return "Primary"
    if "referral" in w:
        return "Pupil referral unit"
    return None


# --- Wales ---------------------------------------------------------------------------------------------------------


def wales_rows(geo: dict[str, Any]) -> list[dict[str, Any]]:
    """A DataMapWales layer's GeoJSON as school rows. Positions in WGS84 when given as such, else British National Grid."""
    out = []
    for f in geo.get("features") or []:
        p = f.get("properties") or {}
        code = _s(p.get("school_code") or p.get("school_number"), 20)
        name = _s(p.get("school_name"), 160)
        if not code or not name:
            continue
        r = blank("wal", code, name)
        addr = [x for x in (_s(p.get(k)) for k in ("address_1", "address_2", "address_3")) if x]
        sector = _s(p.get("sector")) or _s(p.get("school_type")) or ("Pupil referral unit" if "referral" in str(f.get("id") or "").lower() else "")
        r.update(kind=_s(p.get("school_type"), 80) or _s(p.get("governance"), 80), type_group=_s(p.get("governance"), 60),
                 status="Open", phase=_phase(str(sector or "")) or _s(sector, 40), religion=_s(p.get("religious_character"), 80),
                 language=_s(p.get("welsh_medium"), 80), pupils=_i(p.get("pupils")), la=_s(p.get("local_authority"), 80),
                 la_code=_s(p.get("la_code"), 10), address=", ".join(addr) or None, town=_s(p.get("address_4"), 80),
                 postcode=_s(p.get("postcode"), 10), phone=_s(p.get("phone_number"), 30))  # fmt: skip
        coords = (f.get("geometry") or {}).get("coordinates") or []
        if isinstance(coords, list) and len(coords) >= 2 and isinstance(coords[0], (int, float)):
            x, y = float(coords[0]), float(coords[1])
            if -9 < x < 3 and 49 < y < 61:
                r.update(lon=x, lat=y)
            elif 0 < x < 700_000 and 0 < y < 1_300_000:
                r.update(easting=int(x), northing=int(y))
        out.append(r)
    return out


async def wales(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for layer in WALES_LAYERS:
        params = {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typeNames": layer,
                  "outputFormat": "application/json", "srsName": "EPSG:4326"}  # fmt: skip
        r = await client.get(WALES_WFS, params=params)
        if r.status_code >= 400:
            if out:  # the pupil referral units are a bonus
                continue
            raise NationError(f"DataMapWales answered HTTP {r.status_code}")
        try:
            out += wales_rows(r.json())
        except ValueError as exc:
            raise NationError("DataMapWales sent something that was not GeoJSON") from exc
    return out


# --- Scotland ------------------------------------------------------------------------------------------------------


def links(html: str, base: str, ext: str = ".xlsx") -> list[str]:
    """The spreadsheet links on a publication page, in page order."""
    out = []
    for m in re.finditer(r'href="([^"]+)"', html):
        u = urljoin(base, m.group(1).replace("&amp;", "&"))
        if ext in u.lower().split("?")[0] and u.startswith("https://") and u not in out:
            out.append(u)
    return out


def scotland_rows(book: dict[str, list[list[str]]]) -> list[dict[str, Any]]:
    out, seen = [], set()
    for name, rows in book.items():
        if "closed" in name.lower():
            continue
        for d in X.table(rows, ("seed", "name")):
            seed = re.sub(r"\D", "", X.pick(d, "seedcode", "seed"))
            nm = _s(X.pick(d, "schoolname", "name"), 160)
            if not seed or not nm or seed in seen:
                continue
            seen.add(seed)
            depts = " ".join(k for k in ("primary", "secondary", "special") if X.pick(d, f"{k}department", k).lower() in ("yes", "y", "1", "true"))
            centre = X.pick(d, "centretype", "schooltype", "type")
            r = blank("sco", seed, nm)
            addr = [x for x in (_s(X.pick(d, f"address{i}", f"addressline{i}")) for i in (1, 2, 3)) if x]
            r.update(kind=_s(centre, 80), type_group=_s(centre, 60), status="Open", phase=_phase(depts or nm),
                     religion=_s(X.pick(d, "denomination", "religious"), 80), pupils=_i(X.pick(d, "pupilroll", "roll", "pupils")),
                     la=_s(X.pick(d, "laname", "localauthority", "authority"), 80), address=", ".join(addr) or None,
                     town=_s(X.pick(d, "town", "city"), 80), postcode=_s(X.pick(d, "postcode"), 10),
                     phone=_s(X.pick(d, "phone", "telephone"), 30), website=_s(X.pick(d, "website", "webaddress"), 200),
                     language=("Gaelic medium" if X.pick(d, "gaelic").lower() in ("yes", "y") else None))  # fmt: skip
            if r["website"] and not r["website"].startswith(("http://", "https://")):
                r["website"] = "https://" + r["website"]
            out.append(r)
    return out


async def scotland(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    page = await client.get(SCOTLAND_PAGE)
    if page.status_code >= 400:
        raise NationError(f"gov.scot answered HTTP {page.status_code}")
    found = links(page.text, SCOTLAND_PAGE)
    if not found:
        raise NationError("no spreadsheet on the School contact details page")
    f = await client.get(found[0])
    if f.status_code >= 400:
        raise NationError(f"gov.scot answered HTTP {f.status_code} for the spreadsheet")
    try:
        return scotland_rows(X.sheets(f.content))
    except (ValueError, KeyError) as exc:
        raise NationError(f"the School contact details spreadsheet could not be read ({exc})") from exc


# --- Northern Ireland -----------------------------------------------------------------------------------------------


def ni_rows(book: dict[str, list[list[str]]], phase_hint: str = "") -> list[dict[str, Any]]:
    out, seen = [], set()
    for rows in book.values():
        for d in X.table(rows, ("ref", "name")):
            ref = re.sub(r"[^0-9]", "", X.pick(d, "deref", "institutionreference", "reference", "ref"))
            nm = _s(X.pick(d, "schoolname", "institutionname", "name"), 160)
            if not ref or not nm or ref in seen:
                continue
            seen.add(ref)
            mgmt = X.pick(d, "managementtype", "management")
            kind = X.pick(d, "schooltype", "type")
            r = blank("ni", ref, nm)
            addr = [x for x in (_s(X.pick(d, f"address{i}", f"addressline{i}")) for i in (1, 2, 3)) if x]
            r.update(kind=_s(kind or mgmt, 80), type_group=_s(mgmt, 60), status="Open",
                     phase=_phase(f"{kind} {phase_hint}") or _s(phase_hint.title(), 40),
                     pupils=_i(X.pick(d, "totalenrolment", "totalpupils", "enrolment", "pupils")),
                     la=_s(X.pick(d, "educationauthorityregion", "region", "council", "district"), 80),
                     address=", ".join(addr) or None, town=_s(X.pick(d, "town"), 80), postcode=_s(X.pick(d, "postcode"), 10),
                     fsm_pct=_pct(X.pick(d, "fsme", "freeschoolmeal", "fsm")))  # fmt: skip
            out.append(r)
    return out


def ni_pages(today: datetime | None = None) -> list[str]:
    """The newest publication pages to try: this academic year's, then last year's (the name has varied)."""
    t = today or datetime.now(UTC)
    start = t.year if t.month >= 9 else t.year - 1
    out = []
    for y in (start, start - 1):
        out += [f"{NI_BASE}school-enrolment-school-level-data-{y}{y + 1}", f"{NI_BASE}school-enrolment-school-level-data-{y}{(y + 1) % 100:02d}"]
    return out


async def ni(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    found: list[str] = []
    for url in ni_pages():
        page = await client.get(url)
        if page.status_code < 400:
            found = [u for u in links(page.text, url) if not re.search(r"available.?places|pre.?school", u, re.IGNORECASE)]
            if found:
                break
    if not found:
        raise NationError("no school level data spreadsheets found on education-ni.gov.uk")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for u in found[:6]:
        f = await client.get(u)
        if f.status_code >= 400:
            continue
        hint = "post primary" if re.search(r"post.?primary", u, re.IGNORECASE) else next((w for w in ("primary", "special", "nursery") if w in u.lower()), "")
        try:
            rows = ni_rows(X.sheets(f.content), hint)
        except (ValueError, KeyError):
            continue
        for r in rows:
            if r["id"] not in seen:
                seen.add(r["id"])
                out.append(r)
    if not out:
        raise NationError("the Northern Ireland school level spreadsheets could not be read")
    return out


async def geocode_ni(client: httpx.AsyncClient, rows: list[dict[str, Any]]) -> int:
    """Positions for Northern Ireland postcodes from postcodes.io, 100 at a time."""
    want = sorted({r["postcode"].upper() for r in rows if r.get("postcode") and r.get("lat") is None})
    where: dict[str, tuple[float, float]] = {}
    for i in range(0, len(want), 100):
        try:
            res = await client.post("https://api.postcodes.io/postcodes", json={"postcodes": want[i:i + 100]})
            for item in (res.json() or {}).get("result") or []:
                got = item.get("result") or {}
                lat, lon = _f(got.get("latitude")), _f(got.get("longitude"))
                if lat is not None and lon is not None:
                    where[str(item.get("query") or "").upper()] = (lat, lon)
        except (httpx.HTTPError, ValueError):
            break
    n = 0
    for r in rows:
        if (p := (r.get("postcode") or "").upper()) in where:
            r["lat"], r["lon"] = where[p]
            n += 1
    return n


READERS = {"wal": wales, "sco": scotland, "ni": ni}
MIN_ROWS = {"eng": 30_000, "wal": 1_000, "sco": 2_000, "ni": 800}


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=30.0), follow_redirects=True, headers={"User-Agent": UA})
