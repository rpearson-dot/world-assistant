"""What each school receives for its disadvantaged pupils, from the published allocations (Open Government Licence v3.0):

- **England, pupil premium:** the Department for Education's school-level allocations for the financial year (April to
  March), a spreadsheet on GOV.UK found through its content API. Published allocations are the deprivation (FSM6)
  element only: the service and looked-after child elements are not published per school.
- **Wales, Pupil Development Grant:** the Welsh Government's allocations by school for the academic year, a spreadsheet
  on its publication page.

Columns are found by their names. Allocations change a few times a year, so they are read monthly.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import text

from app.modules.schools import nations as N
from app.modules.schools import store as S
from app.modules.schools import xlsx as X

GOVUK = "https://www.gov.uk/api/content/government/publications/pupil-premium-allocations-and-conditions-of-grant-{y}-to-{z}"
WALES = "https://www.gov.wales/pupil-development-grant-allocations-{y}-{z}"
REFRESH_S = 30 * 86400
KINDS = {"eng": "Pupil premium (deprivation element)", "wal": "Pupil Development Grant"}


class FundingError(Exception):
    pass


def _money(v: Any) -> float | None:
    s = re.sub(r"[£,\s]", "", str(v or ""))
    try:
        x = float(s)
    except ValueError:
        return None
    return round(x, 2) if x >= 0 else None


def allocations(book: dict[str, list[list[str]]], key: str) -> list[dict[str, Any]]:
    """Rows of {key, amount, pupils} from a spreadsheet whose header row names the key (urn, or the school number)."""
    out: list[dict[str, Any]] = []
    for rows in book.values():
        tab = X.table(rows, (key,))
        if not tab:
            continue
        heads = list(tab[0])
        amount = next((h for h in heads if "total" in h and ("allocation" in h or "funding" in h or "grant" in h)), None) \
            or next((h for h in heads if "allocation" in h and "pupil" not in h.replace("pupilpremium", "")), None) \
            or next((h for h in heads if "total" in h), None)  # fmt: skip
        pupils = next((h for h in heads if ("fsm6" in h or "eligible" in h or "numberofpupils" in h) and h != amount), None)
        for d in tab:
            ref = re.sub(r"\D", "", X.pick(d, key))
            la = re.sub(r"\D", "", X.pick(d, "lacode", "localauthoritycode", "la"))
            if len(ref) == 4 and len(la) == 3:  # Wales: LA number and school number in two columns
                ref = la + ref
            amt = _money(d.get(amount)) if amount else None
            if ref and amt is not None:
                out.append({"ref": ref, "amount": amt, "pupils": N._i(d.get(pupils)) if pupils else None})
        if out:
            break
    return out


def _years(today: datetime, starts: int) -> list[tuple[int, int]]:
    y = today.year if today.month >= starts else today.year - 1
    return [(y, y + 1), (y - 1, y)]


async def england(client: httpx.AsyncClient, today: datetime | None = None) -> tuple[str, list[dict[str, Any]]]:
    for y, z in _years(today or datetime.now(UTC), 4):
        r = await client.get(GOVUK.format(y=y, z=z))
        if r.status_code != 200:
            continue
        atts = (r.json().get("details") or {}).get("attachments") or []
        for a in atts:
            url = str(a.get("url") or "")
            if url.lower().endswith(".xlsx") and "allocation" in str(a.get("title") or "").lower():
                f = await client.get(url)
                if f.status_code == 200:
                    rows = allocations(X.sheets(f.content), "urn")
                    if rows:
                        return f"{y} to {z}", rows
    raise FundingError("no pupil premium allocations spreadsheet found on GOV.UK for this or last financial year")


async def wales(client: httpx.AsyncClient, today: datetime | None = None) -> tuple[str, list[dict[str, Any]]]:
    for y, z in _years(today or datetime.now(UTC), 9):
        page = await client.get(WALES.format(y=y, z=z))
        if page.status_code != 200:
            continue
        for u in N.links(page.text, str(page.url)):
            f = await client.get(u)
            if f.status_code == 200:
                rows = allocations(X.sheets(f.content), "schoolnumber") or allocations(X.sheets(f.content), "schoolcode")
                if rows:
                    return f"{y} to {z}", rows
    raise FundingError("no Pupil Development Grant allocations spreadsheet found on gov.wales for this or last year")


async def apply(engine: Any, nation: str, year: str, rows: list[dict[str, Any]]) -> int:
    """Each school's allocation onto its row; schools not listed are cleared for that nation."""
    kind = KINDS[nation]
    col = "urn::text" if nation == "eng" else "ref"
    async with engine.begin() as conn:
        await conn.execute(text("UPDATE school SET funding_kind = NULL, funding_amount = NULL, funding_pupils = NULL, funding_year = NULL WHERE nation = :n"), {"n": nation})
        n = 0
        for i in range(0, len(rows), 1000):
            chunk = rows[i:i + 1000]
            res = await conn.execute(text(
                f"UPDATE school s SET funding_kind = :k, funding_year = :y, funding_amount = v.amount, funding_pupils = v.pupils "  # nosec B608 - col is one of two fixed names
                f"FROM (SELECT * FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS x(ref text, amount numeric, pupils int)) v "
                f"WHERE s.nation = :n AND s.{col} = v.ref"),
                {"k": kind, "y": year, "n": nation, "rows": json.dumps(chunk)})  # fmt: skip
            n += res.rowcount or 0
    return n


async def sync(engine: Any, client: httpx.AsyncClient | None = None, force: bool = False) -> dict[str, Any]:
    """Both nations' allocations, monthly; one failing leaves the other."""
    out: dict[str, Any] = {}
    own = client is None
    client = client or N.client()
    try:
        for nation, read in (("eng", england), ("wal", wales)):
            name = "Pupil premium (England)" if nation == "eng" else "Pupil Development Grant (Wales)"
            async with engine.connect() as conn:
                fresh = await S.cache_get(conn, f"funding:{nation}", REFRESH_S)
            if fresh and not force:
                out[name] = "up to date"
                continue
            try:
                year, rows = await read(client)
                n = await apply(engine, nation, year, rows)
                async with engine.begin() as conn:
                    await S.cache_put(conn, f"funding:{nation}", {"year": year, "schools": n})
                out[name] = {"year": year, "listed": len(rows), "matched": n}
            except (FundingError, httpx.HTTPError, ValueError, KeyError) as exc:
                out[name] = {"problem": str(exc)[:300]}
    finally:
        if own:
            await client.aclose()
    return out
