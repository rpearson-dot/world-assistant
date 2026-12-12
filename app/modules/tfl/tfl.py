"""Transport for London departures API: saved boards, live departures, line status."""

from __future__ import annotations

import asyncio
import logging
import re
import time
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Self

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import text

from app.auth import require_token
from app.config import get_settings
from app.modules.nr.sources.rail import make_rail_client
from app.modules.nr.sources.rail.rdm import RailError, RdmClient, parse_notices, parse_services
from app.modules.tfl.sources.tfl.client import TflClient, TflError
from app.modules.tfl.sources.tfl.normalise import (
    parse_arrivals,
    parse_departures,
    parse_vehicle_stops,
    select,
    summarise_status,
)
from app.pagestyle import themed
from app.places import check_slug
from app.ratelimit import SlidingWindowLimiter
from app.ttlcache import BoundedDict

log = logging.getLogger("wa.tfl")
router = APIRouter(prefix="/v1/tfl", tags=["tfl"], dependencies=[Depends(require_token)])
page_router = APIRouter()

CACHE_SECONDS = 30.0
_cache: dict[str, tuple[float, Any]] = BoundedDict(256)  # keyed by place or route: capped so a long run cannot grow it for ever
_ID = re.compile(r"^[A-Za-z0-9,-]{1,120}$")


class BoardIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    source: Literal["tfl", "nationalrail"] = Field(
        "tfl",
        description="tfl: London (TfL data). nationalrail: anywhere in Great Britain (Darwin)",
    )
    station: str = Field(
        description="tfl: StopPoint id, e.g. 910GWORCSPK. nationalrail: three-letter CRS code, e.g. SNL. "
        "Find either with /v1/tfl/stations"
    )
    lines: list[str] = Field(
        default_factory=list, max_length=10, description="tfl only, optional: narrow to these line ids, e.g. south-western-railway. Left empty, the station's live predictions are used"
    )
    include: list[str] = Field(
        default_factory=list, description="destination must contain one of these"
    )
    exclude: list[str] = Field(default_factory=list, description="destination must contain none")
    max_rows: int = Field(6, ge=1, le=20)

    @model_validator(mode="after")
    def _check_source(self) -> Self:
        if self.source == "nationalrail" and not re.fullmatch(r"[A-Za-z]{3}", self.station):
            raise ValueError("a National Rail station is a three-letter code, e.g. SNL")
        return self


def _client(request: Request) -> TflClient:
    settings = get_settings()
    key = settings.tfl_app_key
    limiter = SlidingWindowLimiter(request.app.state.redis, "tfl", 250 if key else 30)
    return TflClient(key, limiter=limiter)


STALE_SECONDS = 900.0  # if the provider fails, keep serving what we last got for up to this long
_locks: dict[str, asyncio.Lock] = {}


async def _cached_aged(key: str, ttl: float, fetch: Any) -> tuple[Any, float]:
    """(value, age in seconds). Concurrent callers share one upstream request. When the
    provider errors, a recent earlier answer is returned instead of an error."""
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < ttl:
        return hit[1], time.monotonic() - hit[0]
    async with _locks.setdefault(key, asyncio.Lock()):
        hit = _cache.get(key)
        if hit and time.monotonic() - hit[0] < ttl:
            return hit[1], time.monotonic() - hit[0]
        try:
            value = await fetch()
        except (TflError, RailError):
            if hit and time.monotonic() - hit[0] < STALE_SECONDS:
                log.warning("upstream failed for %s; serving data %ds old", key.split(":")[0],
                            time.monotonic() - hit[0])  # fmt: skip
                return hit[1], time.monotonic() - hit[0]
            raise
        _cache[key] = (time.monotonic(), value)
        return value, 0.0


async def _cached(key: str, ttl: float, fetch: Any) -> Any:
    return (await _cached_aged(key, ttl, fetch))[0]


def _rows(result: Any) -> list[dict[str, Any]]:
    return [dict(r._mapping) for r in result]


@router.get("/stations")
async def find_stations(
    request: Request,
    q: str = Query(min_length=2, max_length=60),
    modes: str = Query("national-rail,tube,overground,dlr,elizabeth-line,bus"),
    source: Literal["tfl", "nationalrail", "any"] = Query("tfl"),
) -> list[dict[str, Any]]:
    """Find a station or stop by name. `source` tfl gives TfL stop ids, nationalrail gives three-letter station
    codes, any searches both and says which source each result belongs to (a station on both is listed once, as
    National Rail). Every result has "source" so a board can be saved without choosing it by hand."""
    if source == "any":
        rail = await _find_rail(request, q, quiet=True)
        try:
            async with _client(request) as c:
                stops = await c.search_stops(q, _TFL_SEARCH_MODES + ",bus")
        except TflError:
            stops = []  # National Rail may still answer
        tfl_hits = [{"id": m.get("id"), "name": m.get("name"), "modes": m.get("modes"), "source": "tfl"}
                    for m in stops if m.get("id")]  # fmt: skip
        if not rail and not tfl_hits:
            raise HTTPException(404, f"no station matches {q!r}")
        return [*rail, *tfl_hits]
    if source == "nationalrail":
        return await _find_rail(request, q)
    try:
        async with _client(request) as c:
            matches = await c.search_stops(q, modes)
    except TflError as exc:
        raise HTTPException(502, str(exc)) from exc
    return [{"id": m.get("id"), "name": m.get("name"), "modes": m.get("modes"), "source": "tfl"} for m in matches]


async def _find_rail(request: Request, q: str, quiet: bool = False) -> list[dict[str, Any]]:
    if re.fullmatch(r"[A-Za-z]{3}", q.strip()):  # a code typed in: no lookup needed
        code = q.strip().upper()
        return [{"id": code, "name": code, "modes": ["national-rail"], "source": "nationalrail"}]
    found = await rail_stations_named(request, q, await default_ref(request))
    if not found and not quiet:
        raise HTTPException(
            404, f"no National Rail station matches {q!r}. Try another spelling, or type the three-letter code"
        )
    return [{"id": f["crs"], "name": f"{f['name']} ({f['crs']})", "modes": ["national-rail"], "source": "nationalrail"}
            for f in found[:15]]


@router.get("/lines/status")
async def lines_status(
    request: Request, lines: str = Query("tube", pattern=_ID.pattern)
) -> list[dict[str, Any]]:
    ids = lines.split(",")
    try:
        async with _client(request) as c:
            data = await _cached(f"status:{lines}", CACHE_SECONDS, lambda: c.line_status(ids))
    except TflError as exc:
        raise HTTPException(502, str(exc)) from exc
    return summarise_status(data)


@router.get("/boards")
async def list_boards(request: Request) -> list[dict[str, Any]]:
    async with request.app.state.engine.connect() as conn:
        return _rows(
            await conn.execute(
                text(
                    "SELECT id, name, source, station, lines, include, exclude, max_rows FROM tfl_board ORDER BY name"
                )
            )
        )


@router.put("/boards/{board_id}")
async def put_board(board_id: str, body: BoardIn, request: Request) -> dict[str, Any]:
    check_slug(board_id)
    for value in [body.station, *body.lines]:
        if not _ID.match(value):
            raise HTTPException(422, f"unexpected characters in {value!r}")
    async with request.app.state.engine.begin() as conn:
        await conn.execute(
            text(
                """
                INSERT INTO tfl_board (id, name, source, station, lines, include, exclude, max_rows)
                VALUES (:id, :name, :source, :station, :lines, :include, :exclude, :max_rows)
                ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, source = EXCLUDED.source, station = EXCLUDED.station,
                  lines = EXCLUDED.lines, include = EXCLUDED.include, exclude = EXCLUDED.exclude,
                  max_rows = EXCLUDED.max_rows
                """
            ),
            {"id": board_id, **body.model_dump()},
        )
    return {"id": board_id, **body.model_dump()}


@router.delete("/boards/{board_id}", status_code=204)
async def delete_board(board_id: str, request: Request) -> None:
    async with request.app.state.engine.begin() as conn:
        result = await conn.execute(text("DELETE FROM tfl_board WHERE id = :id"), {"id": board_id})
    if not result.rowcount:
        raise HTTPException(404, "no such board")


def _rail_client(request: Request) -> RdmClient:
    settings = get_settings()
    limiter = SlidingWindowLimiter(request.app.state.redis, "nr", 60)
    return make_rail_client(settings, limiter)


def _adhoc_nr_board(crs: str, name: str) -> dict[str, Any]:
    """A throwaway National Rail board for a station the person named but has not saved."""
    return {"name": name, "source": "nationalrail", "station": crs.upper(),
            "lines": [], "include": [], "exclude": [], "max_rows": 10}  # fmt: skip


def _adhoc_tfl_board(stop: str, name: str) -> dict[str, Any]:
    """A throwaway TfL board read from live arrival predictions (Tube/DLR/Overground/Elizabeth line)."""
    return {"name": name, "source": "tfl", "station": stop, "method": "arrivals",
            "lines": [], "include": [], "exclude": [], "max_rows": 10}  # fmt: skip


# Which TfL mode a stop is, for a candidate label the person can tell apart.
_TFL_MODE_LABEL = {"tube": "Tube", "dlr": "DLR", "overground": "Overground",
                   "elizabeth-line": "Elizabeth line", "tram": "Tram"}  # fmt: skip
_TFL_SEARCH_MODES = "tube,dlr,overground,elizabeth-line,tram"
# Words that force a London (TfL) reading of a name that is also a National Rail station, e.g. "Waterloo underground".
_TFL_HINT = re.compile(
    r"\b(underground|tube|overground|dlr|elizabeth line|elizabeth)\b", re.IGNORECASE
)


def _tfl_type(modes: Any) -> str:
    ms = modes if isinstance(modes, list) else []
    for m in ("tube", "elizabeth-line", "overground", "dlr", "tram"):
        if m in ms:
            return _TFL_MODE_LABEL[m]
    return "London"


async def default_ref(request: Request) -> tuple[float, float] | None:
    """Where to measure "nearest" from when nothing was given: the default saved place, if there is one."""
    from app.assistant_base import default_ref as saved_place_point

    return await saved_place_point(request)


async def rail_stations_named(
    request: Request, query: str, ref: tuple[float, float] | None = None
) -> list[dict[str, Any]]:
    """National Rail stations (anywhere in Great Britain) whose name matches, best first, nearest to `ref` first among
    equals: [{"crs", "name", "km", "tier"}]. Looked up in the stored station list; empty until it has loaded."""
    from app.modules import registry

    find = registry.provider("rail.stations")  # the naptan module, when it is on
    if find is None:
        return []
    try:
        return await find(request.app.state.engine, query, ref)
    except Exception:
        log.warning("rail station lookup failed", exc_info=True)
        return []


async def rail_stations_near(request: Request, lat: float, lon: float, limit: int = 4) -> list[dict[str, Any]]:
    """The National Rail stations nearest a point, nearest first: [{"crs", "name", "km"}]. Empty until the station
    list has loaded, or when nothing is near."""
    from app.modules import registry

    near = registry.provider("rail.stations_near")  # the naptan module, when it is on
    if near is None:
        return []
    try:
        return await near(request.app.state.engine, lat, lon, limit)
    except Exception:
        log.warning("nearest rail station lookup failed", exc_info=True)
        return []


NR_NEEDS_CODE = (
    "National Rail can only be read by its three-letter station code here, not by name "
    "(for example SNL for Stoneleigh). Give the code, or save the station as a board."
)


async def rail_names_in_naptan(request: Request, query: str) -> list[str]:
    """Names of railway stations in the stored NaPTAN register that contain the words asked for. NaPTAN has no
    National Rail station codes, so this can confirm a station exists but cannot read its departures."""
    like = "%" + re.sub(r"[%_\\]", "", query).strip().replace(" ", "%") + "%"
    if len(like) < 5:
        return []
    try:
        async with request.app.state.engine.connect() as conn:
            rows = (await conn.execute(
                text("SELECT DISTINCT name FROM naptan_stop WHERE stop_type = 'RLY' AND name ILIKE :q "
                     "ORDER BY name LIMIT 5"), {"q": like})).all()  # fmt: skip
    except Exception:
        log.warning("rail names lookup failed", exc_info=True)
        return []
    return [r[0].removesuffix(" Rail Station").removesuffix(" Station") for r in rows]


async def resolve_board(
    request: Request, token: str, ref: tuple[float, float] | None = None
) -> dict[str, Any]:
    """Turn what the person said into a board to read. In order: a saved board (by id or name), a three-letter CRS
    code (e.g. SNL), then a station name resolved live across National Rail (anywhere in GB) and TfL (Tube, DLR,
    Overground, Elizabeth line). A name that matches more than one station comes back as {"candidates": [...]} so the
    caller can ask which. Nothing here reads a stored station list — the lookups are live."""
    token = token.strip()
    if not token:
        raise HTTPException(422, "say which board or station")
    async with request.app.state.engine.connect() as conn:
        row = (
            await conn.execute(
                text(
                    "SELECT id, name, source, station, lines, include, exclude, max_rows FROM tfl_board "
                    "WHERE lower(id) = lower(:t) OR lower(name) = lower(:t) "
                    "ORDER BY (lower(id) = lower(:t)) DESC LIMIT 1"
                ),
                {"t": token},
            )
        ).mappings().first()  # fmt: skip
    if row:
        return dict(row)
    if re.fullmatch(r"[A-Za-z]{3}", token):  # a CRS code
        return _adhoc_nr_board(token, token.upper())

    tfl_only = bool(_TFL_HINT.search(token))
    query = _TFL_HINT.sub("", token).strip() or token
    candidates: list[dict[str, Any]] = []
    winner: dict[str, Any] | None = None

    if not tfl_only:  # National Rail (nationwide), nearest first when a name is shared
        from app.nearest import best_group, clear_winner

        group = best_group(
            await rail_stations_named(request, query, ref or await default_ref(request))
        )
        winner = clear_winner(group)
        if winner:
            group = [winner]
        candidates += [{"source": "nr", "station": f["crs"], "name": f["name"], "type": "National Rail", "km": f.get("km"), "where": f.get("where")}
                       for f in group[:6]]  # fmt: skip

    try:  # TfL (Tube/DLR/Overground/Elizabeth line/Tram)
        async with _client(request) as c:
            stops = await c.search_stops(query, _TFL_SEARCH_MODES)
        candidates += [{"source": "tfl", "station": s["id"], "name": s.get("name") or query,
                        "type": _tfl_type(s.get("modes"))}
                       for s in stops if s.get("id")]  # fmt: skip
    except TflError:
        pass  # TfL search is optional; National Rail may still answer

    if not candidates:
        named = [] if tfl_only else await rail_names_in_naptan(request, query)
        if named:
            raise HTTPException(
                404, f"{', '.join(named)}: a National Rail station. {NR_NEEDS_CODE}"
            )
        raise HTTPException(404, f"no saved board or station matches {token!r}")
    if winner and not any(h["source"] == "tfl" and _same_name(h["name"], query) for h in candidates):
        return _adhoc_nr_board(
            winner["crs"], winner["name"]
        )  # the clearly nearest station of that name, and not also a Tube one
    exact = [h for h in candidates if _same_name(h["name"], query)]  # "London Waterloo" is "Waterloo"
    if len(candidates) == 1 or len(exact) == 1:
        return _board_from_hit(candidates[0] if len(candidates) == 1 else exact[0])
    return {"candidates": [{"id": h["station"], "name": h["name"], "type": h["type"], "source": h["source"],
                           "km": h.get("km"), "where": h.get("where")} for h in candidates[:6]]}  # fmt: skip


def _same_name(a: str, b: str) -> bool:
    return a.lower().removeprefix("london ") == b.lower().removeprefix("london ")


def _board_from_hit(hit: dict[str, Any]) -> dict[str, Any]:
    if hit["source"] == "nr":
        return _adhoc_nr_board(hit["station"], hit["name"])
    return _adhoc_tfl_board(hit["station"], hit["name"])


async def _calls_at(request: Request, include: list[str]) -> str | None:
    """When a National Rail board is narrowed to one place, its three-letter code, so National Rail itself picks the
    trains that call there (a busy station's next ten departures may hold none). A code is used as typed; a name is
    looked up and used only when it matches one station exactly."""
    terms = [t.strip() for t in include if t.strip()]
    if len(terms) != 1:
        return None
    if re.fullmatch(r"[A-Za-z]{3}", terms[0]):
        return terms[0].upper()
    found = await rail_stations_named(request, terms[0], await default_ref(request))
    same = [f for f in found if _same_name(f["name"], terms[0])]
    return same[0]["crs"] if len({f["crs"] for f in same}) == 1 else None


async def board_departures(request: Request, board: dict[str, Any]) -> dict[str, Any]:
    settings = get_settings()
    now = datetime.now(UTC)
    notes: dict[str, Any] = {"notices": [], "services_available": True}
    try:
        if board.get("source") == "nationalrail":
            to = await _calls_at(request, board["include"])
            async with _rail_client(request) as rc:
                data, age = await _cached_aged(
                    f"nr:{board['station']}:{to or ''}",
                    CACHE_SECONDS,
                    lambda: rc.departures(board["station"], 10, to),
                )
            parsed = parse_services(data, now - timedelta(seconds=age), settings.tfl_naive_tz)
            notes = parse_notices(data)
        elif (
            board.get("method") == "arrivals" or not board["lines"]
        ):  # Tube/DLR/Overground/Elizabeth: live predictions, not a timetable
            async with _client(request) as c:
                records, age = await _cached_aged(
                    f"arr:{board['station']}",
                    CACHE_SECONDS,
                    lambda: c.stop_arrivals(board["station"]),
                )
            parsed = parse_arrivals(records, settings.tfl_naive_tz)
        else:
            async with _client(request) as c:
                records, age = await _cached_aged(
                    f"dep:{board['station']}:{','.join(board['lines'])}", CACHE_SECONDS,
                    lambda: c.arrival_departures(board["station"], board["lines"]),
                )  # fmt: skip
            parsed = parse_departures(records, settings.tfl_naive_tz)
    except (TflError, RailError) as exc:
        raise HTTPException(502, str(exc)) from exc
    deps = select(
        parsed, include=board["include"], exclude=board["exclude"], now=now, limit=board["max_rows"]
    )
    return {"board": board["name"], "source": board.get("source", "tfl"), "station": board["station"],
            "as_of": now.isoformat(), "data_age_seconds": round(age), "stale": age > 2 * CACHE_SECONDS,
            "departures": [d.as_dict(now) for d in deps], **notes}  # fmt: skip


@router.get("/direct")
async def direct_check(
    request: Request,
    frm: str = Query(alias="from", pattern=r"^[A-Za-z]{3}$"),
    to: str = Query(pattern=r"^[A-Za-z]{3}$"),
) -> dict[str, Any]:
    """Is there a through train between two National Rail stations (three-letter codes) in the next couple of hours?
    A "no" is not proof of an impossible journey (it may be a quiet hour, or need a change), so it is a hint only."""
    try:
        async with _rail_client(request) as rc:
            data = await _cached(f"direct:{frm.upper()}:{to.upper()}", 300.0,
                                 lambda: rc.departures(frm, 1, to))  # fmt: skip
    except RailError as exc:
        raise HTTPException(502, str(exc)) from exc
    now = datetime.now(UTC)
    deps = parse_services(data, now, get_settings().tfl_naive_tz)
    return {"from": frm.upper(), "to": to.upper(), "direct": bool(deps),
            "next": deps[0].when.isoformat() if deps and deps[0].when else None}  # fmt: skip


@router.get("/vehicles/{vehicle}/stops")
async def vehicle_stops(
    vehicle: str, request: Request, station: str | None = Query(None, pattern=_ID.pattern)
) -> dict[str, Any]:
    """The stops a TfL vehicle (a bus, mostly) has still to make, with predicted times. Give `station` (the stop the
    board is for) and the list starts there. For National Rail the stops come with the board itself."""
    if not _ID.match(vehicle):
        raise HTTPException(422, "unexpected characters in the vehicle id")
    try:
        async with _client(request) as c:
            records = await _cached(f"veh:{vehicle}", CACHE_SECONDS, lambda: c.vehicle_arrivals(vehicle))
    except TflError as exc:
        raise HTTPException(502, str(exc)) from exc
    now = datetime.now(UTC)
    stops = parse_vehicle_stops(records, station, get_settings().tfl_naive_tz)
    for st in stops:
        st["minutes"] = round((datetime.fromisoformat(st["expected"]) - now).total_seconds() / 60)
    return {"vehicle": vehicle, "as_of": now.isoformat(), "stops": stops}


@router.get("/boards/{board_id}/departures")
async def departures(board_id: str, request: Request) -> dict[str, Any]:
    async with request.app.state.engine.connect() as conn:
        row = (
            (
                await conn.execute(
                    text(
                        "SELECT name, source, station, lines, include, exclude, max_rows FROM tfl_board WHERE id = :id"
                    ),
                    {"id": board_id},
                )
            )
            .mappings()
            .first()
        )
    if row is None:
        raise HTTPException(404, f"no board {board_id!r}")
    return await board_departures(request, dict(row))


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>World Assistant trains</title>
<style>
/*BASE_CSS*/
  .closure { margin: 6px 0 8px; padding: 8px 10px; border-radius: 10px; font-size: 14px; }
  .closure.lift { background: var(--bad-bg); color: var(--bad); }
  .closure.other { background: var(--chip); color: var(--dim); }
  tr.svc { cursor: pointer; }
  tr.svc td:first-child::before { content: '\\25B8\\00a0'; color: var(--dim); }
  tr.svc.open td:first-child::before { content: '\\25BE\\00a0'; }
  tr.stops td { padding: 2px 8px 8px 22px; font-size: 14px; }
  tr.stops .stop { display: flex; gap: 10px; }
  tr.stops .stop b { min-width: 3.2em; font-weight: 600; }
  tr.stops .here { font-weight: 600; }
</style></head><body><main>
<!--NAV-->
<h1>Trains</h1>
<div class="bar"><input id="t" type="password" placeholder="API token" autocomplete="current-password">
<button id="go" class="primary" type="button">Load</button></div>
<p id="msg" class="err"></p>
<div class="card" id="lifts" hidden><h2>Lifts and step-free access</h2><div id="liftsum"></div></div>
<div id="boards"></div>
<div class="card"><h2>Show by platform</h2>
  <p class="dim">Display only, saved in this browser. For example 1=To London, 2=From London.</p>
  <div class="row"><input id="split" placeholder="1=To London, 2=From London" style="flex:1 1 260px">
  <button id="splitsave" type="button">Apply</button></div></div>
<div class="card" data-setup><h2>Add a board</h2>
  <div class="row"><label>Station<input id="q" placeholder="e.g. Stoneleigh, Worcester Park, or a code such as SNL"></label>
    <button id="find" type="button" style="align-self:end">Find</button>
    <label>Pick<select id="hits"></select></label></div>
  <div class="row"><label>Name<input id="bname" placeholder="e.g. To Waterloo"></label>
    <label>TfL line ids (optional)<input id="blines" placeholder="leave empty unless you need to narrow it"></label>
    <label>Only destinations or stops containing<input id="binc" placeholder="comma separated"></label>
    <label>Find<span class="row"><input id="qinc" placeholder="place" size="12"><button id="findinc" type="button">Find</button></span><select id="hinc"></select></label>
    <label>Never destinations or stops containing<input id="bexc"></label>
    <label>Find<span class="row"><input id="qexc" placeholder="place" size="12"><button id="findexc" type="button">Find</button></span><select id="hexc"></select></label>
    <button id="add" class="primary" type="button" style="align-self:end">Add board</button></div>
</div>
<script>const $ = id => document.getElementById(id), tok = $('t'), msg = $('msg');
try { tok.value = sessionStorage.getItem('wa_token') || ''; } catch (e) {}
const slug = s => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40);
function platformSplit() {
  try { return JSON.parse(localStorage.getItem('wa_platform_split') || '{}'); } catch (e) { return {}; }
}
const csv = v => v.split(',').map(x => x.trim()).filter(Boolean);
async function api(method, path, body) {
  const r = await fetch(path, { method, headers: { Authorization: 'Bearer ' + tok.value, 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined });
  if (!r.ok) { let d = r.status; try { d = (await r.json()).detail; } catch (e) {} throw new Error(typeof d === 'string' ? d : JSON.stringify(d)); }
  return r.status === 204 ? null : r.json();
}
const openSvc = new Set();  // services the person has expanded; kept across the 30-second refresh
function stopLines(td, stops, here) {
  td.replaceChildren();
  if (!stops.length) { td.className = 'dim'; td.textContent = 'No later stops are known for this service yet.'; return; }
  td.className = '';
  for (const s of stops) {
    const d = document.createElement('div'); d.className = 'stop' + (here && s.id === here ? ' here' : '');
    const t = document.createElement('b'); t.textContent = hhmm(s.expected || s.scheduled);
    const n = document.createElement('span'); n.textContent = s.name + (s.part ? ' (other portion)' : '');
    d.append(t, n);
    const note = s.status === 'Cancelled' ? 'Cancelled' : s.status === 'Delayed' ? 'Late' : '';
    if (note) { const m = document.createElement('span'); m.className = 'late'; m.textContent = note; d.appendChild(m); }
    td.appendChild(d);
  }
}
async function showStops(b, x, td) {
  if (b.source === 'nationalrail') { stopLines(td, x.calling || []); return; }
  if (!x.service) { td.className = 'dim'; td.textContent = 'This service does not report its later stops.'; return; }
  td.className = 'dim'; td.textContent = 'Loading...';
  try { const r = await api('GET', '/v1/tfl/vehicles/' + encodeURIComponent(x.service) + '/stops?station=' + encodeURIComponent(b.station)); stopLines(td, r.stops, b.station); }
  catch (e) { td.className = 'err'; td.textContent = e.message; }
}
function expandable(b, x, tr) {
  const key = b.id + ':' + (x.service || (x.scheduled || x.expected) + (x.destination || ''));
  if (b.source === 'nationalrail' ? !(x.calling || []).length : !x.service) return;
  tr.className = 'svc'; let box = null;
  const toggle = open => {
    if (open && !box) { box = tr.parentNode.insertRow(tr.sectionRowIndex + 1); box.className = 'stops'; const td = box.insertCell(); td.colSpan = 5; showStops(b, x, td); tr.classList.add('open'); openSvc.add(key); }
    else if (!open && box) { box.remove(); box = null; tr.classList.remove('open'); openSvc.delete(key); }
  };
  tr.onclick = () => toggle(!box);
  if (openSvc.has(key)) toggle(true);
}
const hhmm = iso => iso ? new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' }) : '';
function cell(tr, text, cls) { const td = tr.insertCell(); td.textContent = text; if (cls) td.className = cls; }
// Lifts out of service and other closures at a board's station (and others in the same building), from TfL.
let liftState = { lifts: [], other: 0, checked: 0, loaded: true, updated: null, nr: [], nrQuiet: [], off: false };
function closureLine(card, a) {
  const p = document.createElement('p'); const lift = a.kind === 'lift' || a.kind === 'step_free';
  p.className = 'closure ' + (lift ? 'lift' : 'other');
  p.textContent = (lift ? 'Lift / step-free: ' : 'Closed: ') + a.description + (a.until ? ' (until ' + new Date(a.until).toLocaleDateString('en-GB') + ')' : '');
  card.insertBefore(p, card.children[1] || null);
}
async function closuresFor(b, card) {
  if (!WA.has('tflstations')) { liftState.off = true; drawLifts(); return; }  // the TfL stations module is off: say nothing
  try {
    const r = await api('GET', '/v1/stations/alerts?station=' + encodeURIComponent(b.station));
    liftState.updated = r.updated; liftState.loaded = r.stations_loaded > 0;
    if (liftState.loaded && !(r.covered || []).length) { liftState.nr.push(b.name); drawLifts(); return; }  // not a TfL station
    liftState.checked++;
    for (const a of r.alerts.filter(a => a.kind !== 'lift' && a.kind !== 'step_free').slice(0, 3)) closureLine(card, a);
    for (const a of r.alerts.filter(a => a.kind === 'lift' || a.kind === 'step_free')) { closureLine(card, a); liftState.lifts.push([b.name, a]); }
    liftState.other += r.alerts.length;
  } catch (e) { liftState.off = true; }  // the TfL stations module is off: say nothing
  drawLifts();
}
function noticeLines(b, card, notices) {
  for (const n of notices) {
    const p = document.createElement('p'); p.className = 'closure ' + (n.lift ? 'lift' : 'other'); p.textContent = n.text + ' ';
    if (n.url) { const a = document.createElement('a'); a.href = n.url; a.target = '_blank'; a.rel = 'noopener'; a.textContent = 'More details'; p.appendChild(a); }
    card.insertBefore(p, card.children[1] || null);
    if (n.lift) liftState.lifts.push([b.name, { description: n.text }]);
  }
  if (b.source === 'nationalrail') { liftState.nr = liftState.nr.filter(x => x !== b.name); if (!notices.some(n => n.lift)) liftState.nrQuiet.push(b.name); }
  drawLifts();
}
function drawLifts() {
  const box = $('lifts'), sum = $('liftsum'); sum.replaceChildren();
  if (liftState.off && !liftState.checked) { box.hidden = true; return; }
  const add = (text, cls) => { const p = document.createElement('p'); p.textContent = text; if (cls) p.className = cls; sum.appendChild(p); };
  if (!liftState.loaded) add("TfL's station data has not been loaded yet; it loads overnight, or run python -m app.modules.tflstations.sources.tflstations.sync.", 'dim');
  else if (liftState.lifts.length) for (const [board, a] of liftState.lifts) add(board + ': ' + a.description, 'closure lift');
  else if (liftState.checked) add('All lifts working at your TfL stations' + (liftState.updated ? ' (checked ' + hhmm(liftState.updated) + ')' : '') + '.', 'dim');
  if (liftState.nrQuiet.length) add('National Rail reports no lift outages at ' + liftState.nrQuiet.join(', ') + '. It only reports the ones it knows about.', 'dim');
  if (liftState.nr.length) add('Not covered (' + liftState.nr.join(', ') + "): TfL's lift data covers Underground, Overground, DLR, Elizabeth line and tram stations, not National Rail-only ones.", 'dim');
  box.hidden = !(liftState.checked || liftState.nr.length || liftState.nrQuiet.length || liftState.lifts.length);
}
async function load() {
  msg.textContent = '';
  liftState = { lifts: [], other: 0, checked: 0, loaded: true, updated: null, nr: [], nrQuiet: [], off: false };
  try { sessionStorage.setItem('wa_token', tok.value); } catch (e) {}
  try {
    const boards = await api('GET', '/v1/tfl/boards'), root = $('boards'); root.replaceChildren();
    if (!boards.length && window.waSetup) waSetup(true);
    for (const b of boards) {
      const card = document.createElement('div'); card.className = 'card'; root.appendChild(card);
      const h = document.createElement('h2'); h.textContent = b.name; card.appendChild(h);
      const del = document.createElement('button'); del.textContent = 'Remove'; del.className = 'link push'; del.onclick = async () => { await api('DELETE', '/v1/tfl/boards/' + b.id); load(); };
      h.appendChild(del);
      if (b.source !== 'nationalrail') closuresFor(b, card); else liftState.nr.push(b.name);
      const tbl = document.createElement('table'); card.appendChild(tbl);
      try {
        const d = await api('GET', '/v1/tfl/boards/' + b.id + '/departures');
        if (d.stale) { const n = document.createElement('p'); n.className = 'dim'; n.textContent = 'Showing the last good reading from ' + d.data_age_seconds + ' seconds ago; the provider is not answering.'; card.appendChild(n); }
        const split = platformSplit();
        const known = d.departures.some(x => split[x.platform]);
        const groups = known ? [...Object.keys(split).sort().map(p => ({ title: split[p] + ' (platform ' + p + ')', rows: d.departures.filter(x => x.platform === p) })),
          { title: 'Other or not yet known', rows: d.departures.filter(x => !split[x.platform]) }].filter(g => g.rows.length)
          : [{ title: null, rows: d.departures }];
        for (const g of groups) {
          if (g.title) { const h3 = document.createElement('h3'); h3.textContent = g.title; card.appendChild(h3); }
          const t2 = g.title ? document.createElement('table') : tbl; if (g.title) card.appendChild(t2);
          for (const x of g.rows) {
            const tr = t2.insertRow(); const late = x.status && x.status !== 'OnTime';
            cell(tr, hhmm(x.expected || x.scheduled)); cell(tr, x.destination || ''); cell(tr, g.title ? '' : (x.platform ? 'Plat ' + x.platform : ''));
            cell(tr, x.status || (x.delay_minutes > 0 ? 'Late' : ''), late ? 'late' : '');
            cell(tr, x.minutes == null ? '' : x.minutes + ' min', 'dim');
            expandable(b, x, tr);
          }
        }
        noticeLines(b, card, d.notices || []);
        if (!d.departures.length) { const p = document.createElement('p'); p.className = 'dim';
          p.textContent = (d.notices || []).length ? 'No departures are listed. See the notice above.' : d.services_available === false ? 'National Rail lists no services here at the moment.' : 'No departures found.'; card.appendChild(p); }
      } catch (e) { const p = document.createElement('p'); p.className = 'err'; p.textContent = e.message; card.appendChild(p); }
    }
    if (!boards.length) root.textContent = 'No boards yet. Add one below.';
  } catch (e) { msg.textContent = e.message; }
}
try { const cur = platformSplit(); $('split').value = Object.entries(cur).map(([k, v]) => k + '=' + v).join(', '); } catch (e) {}
$('splitsave').onclick = () => {
  const m = Object.fromEntries(csv($('split').value).map(x => x.split('=').map(y => y.trim())).filter(p => p.length === 2 && p[0] && p[1]));
  try { localStorage.setItem('wa_platform_split', JSON.stringify(m)); } catch (e) {}
  load();
};
$('go').onclick = load;
$('find').onclick = async () => {
  try { const r = await api('GET', '/v1/tfl/stations?source=any&q=' + encodeURIComponent($('q').value));
    $('hits').replaceChildren(...r.map(m => Object.assign(new Option(m.name + ' (' + (m.modes || []).join(', ') + ') ' + m.id, m.id), { title: m.source }))); }
  catch (e) { msg.textContent = e.message; }
};
// A place for the Only / Never boxes: search by name, pick one, and it is added (its name, so the board reads plainly).
// For a National Rail board the journey is checked too, so an impossible one (Waterloo to Aberdeen) is flagged.
function placeFinder(btn, q, hits, box) {
  $(btn).onclick = async () => {
    try { const r = await api('GET', '/v1/tfl/stations?source=any&q=' + encodeURIComponent($(q).value));
      $(hits).replaceChildren(new Option('Pick a place...', ''), ...r.map(m => Object.assign(new Option(m.name.replace(/ \\([A-Z]{3}\\)$/, ''), m.name.replace(/ \\([A-Z]{3}\\)$/, '')), { title: m.source + ':' + m.id }))); }
    catch (e) { msg.textContent = e.message; }
  };
  $(hits).onchange = async () => {
    const o = $(hits).selectedOptions[0]; if (!o || !o.value) return;
    const cur = csv($(box).value); if (!cur.includes(o.value)) cur.push(o.value); $(box).value = cur.join(', ');
    msg.textContent = '';
    const from = $('hits').selectedOptions[0], [src, id] = (o.title || ':').split(':');
    if (box === 'binc' && from && from.title === 'nationalrail' && src === 'nationalrail' && id !== $('hits').value) {
      try { const c = await api('GET', '/v1/tfl/direct?from=' + encodeURIComponent($('hits').value) + '&to=' + encodeURIComponent(id));
        msg.textContent = c.direct ? '' : 'No through train from ' + from.textContent.replace(/ \\(.*$/, '') + ' to ' + o.value + ' in the next two hours. It may need a change, or be a quiet hour; check the places are right.'; }
      catch (e) { /* the check is a hint only */ }
    }
  };
}
placeFinder('findinc', 'qinc', 'hinc', 'binc'); placeFinder('findexc', 'qexc', 'hexc', 'bexc');
$('add').onclick = async () => {
  try {
    const sel = $('hits').selectedOptions[0];
    if (!sel) { msg.textContent = 'Press Find, then pick a station.'; return; }
    await api('PUT', '/v1/tfl/boards/' + slug($('bname').value), { name: $('bname').value, source: sel.title || 'tfl', station: $('hits').value,
    lines: csv($('blines').value), include: csv($('binc').value), exclude: csv($('bexc').value) }); load(); }
  catch (e) { msg.textContent = e.message; }
};
if (tok.value) load();
setInterval(() => { if (tok.value && !document.hidden) load(); }, 30000);
</script></main></body></html>"""


@page_router.get("/trains", response_class=HTMLResponse, include_in_schema=False)
async def trains_page(request: Request) -> str:
    return themed(PAGE, "trains", request)
