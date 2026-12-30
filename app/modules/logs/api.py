"""The Logs API (/v1/logs): the raw diagnostic feeds, read straight from their tables. This module is core and never
switched off, so the logs stay readable even when the feature they belong to has been turned off — which is often
exactly when you need them, having turned a module off over a fault. Reading only, except where the logs are sent
(a syslog server, app/logship.py)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import text

from app.auth import require_token
from app.db import rows_if_present
from app.modules.ocpp import syslog
from app.people import everyone

router = APIRouter(prefix="/v1/logs", tags=["logs"], dependencies=[Depends(require_token)])


# --- one list ------------------------------------------------------------------------------------------------------------
# Every log as one kind of line: (id, at, level, module, text, detail, repeats). `rank` breaks ties between sources, so paging
# neither skips nor repeats a line. The protocol-level feeds (frames, DNS lookups) are thousands a day: only
# "raw" shows them. The charger's tables are indexed by charger, so they are read a charger at a time.


@dataclass(frozen=True)
class Feed:
    rank: int
    module: str  # "" = the line says
    sql: str  # with {when} (time and page), {find} and {n}
    text: str  # what "find" looks in


_FEEDS = (
    Feed(0, "", "SELECT id, at, CASE WHEN level IN ('ERROR', 'CRITICAL') THEN 'error' WHEN level = 'WARNING' THEN 'warning' ELSE 'info' END AS level, module, message AS text, "
         "exc AS detail, repeats, process, NULL AS who FROM app_log WHERE {when} {find} {level} {module} ORDER BY at DESC, id DESC LIMIT :n",
         "message"),
    Feed(1, "changes", "SELECT id, at, CASE WHEN status IN (401, 403) THEN 'warning' ELSE 'info' END AS level, 'changes' AS module, method || ' ' || path || ' (' || status || ')' "
         "AS text, NULL AS detail, 1 AS repeats, client AS process, person_id::text AS who FROM audit_log WHERE {when} {find} {level} ORDER BY at DESC, id DESC LIMIT :n",
         "method || ' ' || path || ' ' || client"),
    Feed(2, "ocpp", "SELECT x.* FROM ocpp_charger c CROSS JOIN LATERAL (SELECT id, at, CASE WHEN severity <= 3 THEN 'error' WHEN severity = 4 THEN 'warning' ELSE 'info' END AS level, "
         "'ocpp' AS module, message AS text, CASE WHEN raw <> message THEN raw END AS detail, 1 AS repeats, NULL AS process, NULL AS who FROM ocpp_log "
         "WHERE charger = c.id AND {when} {find} {level} ORDER BY at DESC, id DESC LIMIT :n) x ORDER BY x.at DESC, x.id DESC LIMIT :n", "message"),
    Feed(3, "ocpp", "SELECT x.* FROM ocpp_charger c CROSS JOIN LATERAL (SELECT id, at, CASE WHEN kind = 4 THEN 'warning' ELSE 'info' END AS level, 'ocpp' AS module, "
         "(CASE WHEN direction = 'in' THEN 'from' ELSE 'to' END) || ' the charger: ' || coalesce(action, CASE kind WHEN 3 THEN 'result' WHEN 4 THEN 'error' ELSE 'call' END) AS text, "
         "raw AS detail, 1 AS repeats, NULL AS process, NULL AS who FROM ocpp_message WHERE charger = c.id AND {when} {find} {level} "
         "ORDER BY at DESC, id DESC LIMIT :n) x ORDER BY x.at DESC, x.id DESC LIMIT :n", "raw"),
    Feed(4, "network", "SELECT x.id, x.at, 'info' AS level, 'network' AS module, concat_ws(' ', x.kind, x.action, coalesce(d.alias, d.name, x.ip, x.mac), "
         "CASE WHEN x.dest IS NOT NULL THEN '→ ' || x.dest || coalesce(':' || x.port, '') END, x.proto) AS text, NULL AS detail, 1 AS repeats, NULL AS process, NULL AS who "
         "FROM (SELECT * FROM net_event WHERE {when} {find} ORDER BY at DESC, id DESC LIMIT :n) x LEFT JOIN net_device d ON d.mac = x.mac ORDER BY x.at DESC, x.id DESC",
         "concat_ws(' ', kind, action, ip, mac, dest, proto)"),
    Feed(5, "", "SELECT id, at, CASE WHEN ok THEN 'info' ELSE 'warning' END AS level, module, what || CASE WHEN why <> '' THEN ' (' || why || ')' ELSE '' END AS text, "
         "detail, 1 AS repeats, who AS process, NULL AS who FROM action_log WHERE {when} {find} {level} {module} ORDER BY at DESC, id DESC LIMIT :n",
         "what || ' ' || why"),
)  # fmt: skip
_WHERE_LEVEL = {  # the same rules as `level` above, as a filter the database can use
    0: {"error": "level IN ('ERROR', 'CRITICAL')", "warning": "level IN ('WARNING', 'ERROR', 'CRITICAL')"},
    1: {"error": "false", "warning": "status IN (401, 403)"},
    2: {"error": "severity <= 3", "warning": "severity <= 4"},
    3: {"error": "false", "warning": "kind = 4", "info": "kind = 4"},
    4: {"error": "false", "warning": "false", "info": "false"},
    5: {"error": "false", "warning": "NOT ok"},
}
NAMES = {"changes": "Changes made", "ocpp": "Car charger", "network": "Network"}


def _name(module: str) -> str:
    from app.modules import registry

    m = registry.get(module)
    return NAMES.get(module) or (m.name if m else module)


def _cursor(raw: str) -> tuple[datetime, int, int]:
    try:
        at, rank, i = raw.split("|")
        when = datetime.fromisoformat(at)
        if when.tzinfo is None:
            raise ValueError("no zone")
        return when, int(rank), int(i)
    except ValueError as exc:
        raise HTTPException(422, "before: use the `next` of the page you have") from exc


@router.get("")
async def all_logs(
    request: Request,
    level: str = Query("warning", pattern="^(error|warning|info|raw)$", description="error; warning (and worse); info: everything that happened; raw: with protocol frames and network events"),
    module: str | None = Query(None, max_length=60, description="only this module; `changes` for changes made through the API"),
    q: str | None = Query(None, max_length=80, description="only lines with these words"),
    hours: int = Query(72, ge=1, le=720),
    limit: int = Query(200, ge=1, le=500),
    before: str | None = Query(None, max_length=80, description="the `next` of the page before"),
) -> dict[str, Any]:
    """Every log in one list, newest first: what modules report, changes made and tokens refused, the charger's own lines and
    messages, and network events. Readable for a module that is switched off, which is often when it is needed."""
    at = _cursor(before) if before else None
    args: dict[str, Any] = {"h": hours, "n": limit}
    if module:
        args["m"] = module
    if q and q.strip():
        args["q"] = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    rows: list[tuple[int, Any]] = []
    async with request.app.state.engine.connect() as conn:
        for f in _FEEDS:
            keep = _WHERE_LEVEL[f.rank].get(level)
            if keep == "false" or (module and f.module not in ("", module)):
                continue
            when, a = "at > now() - make_interval(hours => :h)", dict(args)
            if at:
                a.update(cat=at[0], cid=at[2])
                when += (" AND at <= :cat" if f.rank > at[1] else " AND (at < :cat OR (at = :cat AND id < :cid))" if f.rank == at[1] else " AND at < :cat")  # fmt: skip
            sql = f.sql.format(when=when, find=f"AND ({f.text}) ILIKE :q" if "q" in args else "", level=f"AND {keep}" if keep else "", module="AND module = :m" if module else "")
            used = {k: v for k, v in a.items() if f":{k}" in sql}
            rows += [(f.rank, r) for r in await rows_if_present(conn, sql, used)]
    rows.sort(key=lambda x: (x[0], -x[1].id))
    rows.sort(key=lambda x: x[1].at, reverse=True)  # a stable sort: lines of the same moment keep the order above
    page = rows[:limit]
    who = {p.id: p.name for p in await everyone(request.app.state.engine)} if any(r.who for _, r in page) else {}
    lines = [{"at": r.at, "level": r.level, "module": r.module, "name": _name(r.module), "detail": r.detail, "repeats": r.repeats,
              "text": f"{who.get(r.who) or r.process}: {r.text}" if rank == 1 else r.text} for rank, r in page]  # fmt: skip
    last = page[-1] if len(rows) >= limit and page else None
    return {"lines": lines, "next": f"{last[1].at.isoformat()}|{last[0]}|{last[1].id}" if last else None}


@router.get("/from")
async def logs_from(request: Request, hours: int = Query(72, ge=1, le=720)) -> dict[str, Any]:
    """Where lines came from lately, with how many warnings and errors: the list to filter by. Most trouble first."""
    async with request.app.state.engine.connect() as conn:
        got = {r.module: r for r in await rows_if_present(conn,
            "SELECT module, count(*) FILTER (WHERE level = 'WARNING') AS warnings, count(*) FILTER (WHERE level IN ('ERROR', 'CRITICAL')) AS errors "
            "FROM app_log WHERE at > now() - make_interval(hours => :h) GROUP BY module", {"h": hours})}  # fmt: skip
    out = [{"id": m, "name": _name(m), "errors": got[m].errors if m in got else 0, "warnings": got[m].warnings if m in got else 0} for m in {*got, *NAMES}]
    return {"from": sorted(out, key=lambda x: (-int(x["errors"]), -int(x["warnings"]), str(x["name"]).lower()))}


# --- each feed on its own ---------------------------------------------------------------------------------------------------


@router.get("/chargers")
async def chargers(request: Request) -> dict[str, Any]:
    """Every charger that has ever connected, newest first — for the picker on the charger and OCPP log pages."""
    async with request.app.state.engine.connect() as conn:
        rows = (
            (
                await conn.execute(
                    text(
                        "SELECT id, last_seen, connected FROM ocpp_charger ORDER BY last_seen DESC NULLS LAST"
                    )
                )
            )
            .mappings()
            .all()
        )
    return {
        "chargers": [
            {"id": r["id"], "last_seen": r["last_seen"], "connected": r["connected"]} for r in rows
        ]
    }


@router.get("/charger/{cid}")
async def charger(
    request: Request,
    cid: str,
    limit: int = Query(200, ge=1, le=1000),
    before: int | None = Query(None, description="only lines older than this id (for paging)"),
    severity: int | None = Query(
        None, ge=0, le=7, description="only this urgent or more (0 worst, 7 debug)"
    ),
) -> dict[str, Any]:
    """The charger's own syslog (ocpp_log), newest first. Paged by `before` (the oldest id you already have)."""
    q = "SELECT id, at, facility, severity, message, raw, from_ip FROM ocpp_log WHERE charger = :c"
    args: dict[str, Any] = {"c": cid, "n": limit}
    if before is not None:
        q += " AND id < :b"
        args["b"] = before
    if severity is not None:
        q += " AND severity IS NOT NULL AND severity <= :s"
        args["s"] = severity
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(q + " ORDER BY id DESC LIMIT :n"), args)).all()
    return {"charger": cid, "lines": [{"id": r[0], "at": r[1], "facility": r[2], "severity": r[3],
                                       "severity_word": syslog.severity_word(r[3]), "message": r[4], "raw": r[5],
                                       "from": r[6]} for r in rows]}  # fmt: skip


@router.get("/ocpp/{cid}")
async def ocpp(
    request: Request,
    cid: str,
    limit: int = Query(200, ge=1, le=2000),
    before: int | None = Query(None, description="only frames older than this id (for paging)"),
    action: str | None = None,
) -> dict[str, Any]:
    """The OCPP protocol frames either way (ocpp_message), newest first, exactly as they went."""
    q = "SELECT id, at, direction, kind, unique_id, action, raw FROM ocpp_message WHERE charger = :c"
    args: dict[str, Any] = {"c": cid, "n": limit}
    if before is not None:
        q += " AND id < :b"
        args["b"] = before
    if action:
        q += " AND action = :a"
        args["a"] = action
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(q + " ORDER BY id DESC LIMIT :n"), args)).all()
    return {"charger": cid, "messages": [{"id": r[0], "at": r[1], "direction": r[2], "kind": r[3], "unique_id": r[4],
                                          "action": r[5], "raw": r[6]} for r in rows]}  # fmt: skip


@router.get("/network")
async def network(
    request: Request,
    kind: str | None = None,
    action: str | None = None,
    hours: int = Query(6, ge=1, le=168),
    limit: int = Query(300, ge=1, le=2000),
    before: int | None = Query(None, description="only events older than this id (for paging)"),
) -> dict[str, Any]:
    """The network event stream (net_event) — DNS, firewall, clients joining and leaving, DHCP — newest first."""
    q = (
        "SELECT e.id, e.at, e.source, e.kind, e.action, e.mac, e.ip, e.dest, e.port, e.proto, e.detail, "
        "coalesce(d.alias, d.name) AS device FROM net_event e LEFT JOIN net_device d ON d.mac = e.mac "
        "WHERE e.at > now() - make_interval(hours => :h)"
    )
    args: dict[str, Any] = {"h": hours, "n": limit}
    if kind:
        q += " AND e.kind = :k"
        args["k"] = kind
    if action:
        q += " AND e.action = :a"
        args["a"] = action
    if before is not None:
        q += " AND e.id < :b"
        args["b"] = before
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(q + " ORDER BY e.id DESC LIMIT :n"), args)).mappings().all()
    return {"events": [dict(r) for r in rows]}


_LEVELS = {
    "error": ("ERROR", "CRITICAL"),
    "warning": ("WARNING", "ERROR", "CRITICAL"),
    "all": ("INFO", "WARNING", "ERROR", "CRITICAL"),
}


@router.get("/app")
async def app_log(
    request: Request,
    level: str = Query("warning", pattern="^(error|warning|all)$", description="error, warning (and worse) or all"),
    module: str | None = Query(None, max_length=60),
    process: str | None = Query(None, pattern="^(api|worker|listeners)$"),
    hours: int = Query(72, ge=1, le=720),
    limit: int = Query(200, ge=1, le=1000),
    before: int | None = Query(None, description="only lines older than this id (for paging)"),
) -> dict[str, Any]:
    """The World Assistant log (app_log), newest first: warnings and errors from every module and the API, and when the
    api and worker started and stopped. `all` adds the process events."""
    q = "SELECT id, at, level, process, module, logger, message, exc, repeats FROM app_log WHERE level = ANY(:lv) AND at > now() - make_interval(hours => :h)"
    args: dict[str, Any] = {"lv": list(_LEVELS[level]), "h": hours, "n": limit}
    if module:
        q += " AND module = :m"
        args["m"] = module
    if process:
        q += " AND process = :p"
        args["p"] = process
    if before is not None:
        q += " AND id < :b"
        args["b"] = before
    async with request.app.state.engine.connect() as conn:
        rows = (await conn.execute(text(q + " ORDER BY id DESC LIMIT :n"), args)).mappings().all()
    return {"lines": [dict(r) for r in rows]}


@router.get("/app/modules")
async def app_log_modules(request: Request, hours: int = Query(24, ge=1, le=720)) -> dict[str, Any]:
    """How many warnings and errors each module has logged lately (for the filter on the Problems page)."""
    async with request.app.state.engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    "SELECT module, count(*) FILTER (WHERE level = 'WARNING') AS warnings, "
                    "count(*) FILTER (WHERE level IN ('ERROR', 'CRITICAL')) AS errors, max(at) AS last "
                    "FROM app_log WHERE level IN ('WARNING', 'ERROR', 'CRITICAL') AND at > now() - make_interval(hours => :h) "
                    "GROUP BY module ORDER BY errors DESC, warnings DESC"
                ),
                {"h": hours},
            )
        ).mappings().all()  # fmt: skip
    return {"modules": [dict(r) for r in rows]}


# --- sending the logs to a syslog server (app/logship.py) -------------------------------------------------------------


class ForwardingIn(BaseModel):
    mode: str = Field("off", description="off, bundled (the wa-logs container) or external")
    host: str = Field("", max_length=253)
    port: int = 514
    protocol: str = Field("udp", description="udp, tcp or tls (external only; bundled is always TCP inside the stack)")
    level: str = Field("INFO", description="the lowest level sent: DEBUG, INFO, WARNING or ERROR")
    ca_file: str = Field("", max_length=300, description="tls: a CA certificate file inside the container, if needed")
    containers: bool = Field(False, description="also the database, Redis and the front door (applied by the updater)")


@router.get("/forwarding")
async def get_forwarding(request: Request) -> dict[str, Any]:
    """Where the logs are sent, and how sending is going in this process (lines sent, dropped and failed)."""
    from app import logship

    return {"settings": await logship.load(request.app.state.engine), "stats": dict(logship.stats),
            "bundled": {"host": logship.BUNDLED_HOST, "port": logship.BUNDLED_PORT}}  # fmt: skip


@router.put("/forwarding")
async def put_forwarding(body: ForwardingIn, request: Request) -> dict[str, Any]:
    """Save where the logs go. Every World Assistant process follows within a minute."""
    from app import logship

    try:
        return {"settings": await logship.save(request.app.state.engine, body.model_dump())}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/forwarding/test")
async def test_forwarding(body: ForwardingIn) -> dict[str, Any]:
    """Send one test line with these settings (saved or not) and say whether it went."""
    import asyncio

    from app import logship

    try:
        logship.clean(body.model_dump())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return await asyncio.to_thread(logship.send_test, body.model_dump())
