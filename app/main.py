"""World Assistant API gateway."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from redis.asyncio import Redis
from sqlalchemy import text

from app.config import get_settings
from app.db import make_engine
from app.freshness import Freshness
from app.logging import configure_logging
from app.modules import registry
from app.modules.gate import ModuleGate
from app.version import VERSION

log = logging.getLogger("wa.api")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging(settings.log_level)

    app.state.engine = make_engine(settings.database_url, long_lived=True)
    app.state.redis = Redis.from_url(settings.redis_dsn, decode_responses=True)
    from app import applog, jobs

    applog.install("api")
    jobs.PROCESS = "api"
    app.state.applog = asyncio.create_task(applog.run(app.state.engine))
    from app import loopwatch

    app.state.loopwatch = loopwatch.start()  # logs when this process's event loop is held up (app/loopwatch.py)
    from app import logship

    app.state.logship = logship.start(app.state.engine, "wa-api")  # to a syslog server, if chosen (app/logship.py)
    await jobs.mark_interrupted(app.state.engine)
    applog.event("api started")
    try:
        from app.people import system

        await system.ensure_updater(app.state.engine)
    except Exception:
        log.warning("could not make the updater's own token", exc_info=True)

    if not settings.nh_primary_key:
        log.warning("nh_subscription_key is empty; National Highways calls will fail")

    from app import look

    await look.load(app.state.engine)
    from app.modules import selection

    if await selection.first_start(app.state.engine):
        log.info(
            "new install: starting from the essentials; the setup wizard asks what to add"
        )
    from app import house

    await house.adopt_home_assistant(app.state.engine)
    for _, start in registry.provided("startup"):
        try:
            await start(app)
        except Exception:
            log.exception("a module's startup failed")
    from app import watchdog

    await watchdog.WATCH.start(app)
    from app import listeners

    # the car, charger-bridge and command listeners run in wa-listeners; this only steps in if that is not running
    app.state.listen_fallback = asyncio.create_task(listeners.fallback(app), name="listen-fallback")
    log.info("world-assistant api started (env=%s)", settings.env)
    yield

    app.state.listen_fallback.cancel()
    await asyncio.gather(app.state.listen_fallback, return_exceptions=True)
    await watchdog.WATCH.stop()
    applog.event("api stopping")
    app.state.applog.cancel()
    from app import loopwatch

    await loopwatch.stop(getattr(app.state, "loopwatch", None))
    from app import logship

    await logship.stop(getattr(app.state, "logship", None))
    await asyncio.gather(app.state.applog, return_exceptions=True)
    for _, close in registry.provided("shutdown"):
        await close()
    await app.state.redis.aclose()
    await app.state.engine.dispose()


app = FastAPI(title="World Assistant", version=VERSION, lifespan=lifespan)
# Files shipped with the app (Leaflet), so the pages load no third-party script. Read-only and
# unauthenticated: it holds nothing private, and StaticFiles refuses paths outside the directory.
app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
from app.people.routes import router as people_router

app.include_router(people_router)  # the household's people (core, app/people)
from app.people.breakglass import admin_router as breakglass_admin
from app.people.breakglass import public_router as breakglass_public

app.include_router(breakglass_admin)  # make or remove the break-glass account
app.include_router(breakglass_public)  # use it: clear someone's sign-in methods, from the home network only
from app.access_api import router as access_router
from app.devices_api import router as devices_router
from app.house import router as house_router

app.include_router(access_router)
app.include_router(house_router)
app.include_router(devices_router)  # what each device is and can do (core, app/devices)
for _module_id, _path in registry.router_paths():
    app.include_router(registry.import_string(_path))
app.add_middleware(
    ModuleGate
)  # a switched-off module's routes answer 404 (see app/modules/gate.py)


def _api_logger(scope: Any) -> str:
    """`wa.<module>.api` from the path (/v1/enrich/... is enrich), so a fault is filed under the module it came from."""
    parts = str(scope.get("path", "")).strip("/").split("/")
    seg = parts[1] if parts[0] == "v1" and len(parts) > 1 else parts[0] or "core"
    return f"wa.{''.join(c for c in seg if c.isalnum() or c in '-_') or 'core'}.api"


def _say(scope: Any, code: int) -> None:
    """A server fault, or an outside service or device that did not answer, goes in the log with its path."""
    if code == 500 or code >= 505:
        logging.getLogger(_api_logger(scope)).error("%s %s answered %s", scope.get("method"), scope.get("path"), code)
    elif code in (502, 503, 504):
        logging.getLogger(_api_logger(scope)).warning(
            "%s %s answered %s (an outside service or device did not answer)", scope.get("method"), scope.get("path"), code
        )


SLOW_REQUEST_S = 1.5  # a request that takes this long to start answering is written to the log


class ErrorCount:
    """Counts the server faults this process has answered, for an update's trial of a new version (scripts/rollout.sh
    reads /healthz/errors before and after). Counts a 500 and any uncaught exception — a fault in this version — but
    not a deliberate 502/503/504, which means a device or outside service did not answer (a dropped write to an air
    conditioner, say, or a slow upstream). Those happen whichever version runs and must not fail a deploy, as
    app/smoke.py already treats them."""

    n = 0

    def __init__(self, inner: Any) -> None:
        self.inner = inner

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            return await self.inner(scope, receive, send)

        began = time.monotonic()

        async def counted(message: Any) -> None:
            if message["type"] == "http.response.start":
                code = message["status"]
                if code == 500 or code >= 505:
                    ErrorCount.n += 1
                _say(scope, code)
                took = time.monotonic() - began
                streaming = any(k == b"content-type" and v.startswith(b"text/event-stream") for k, v in message.get("headers", []))
                if took >= SLOW_REQUEST_S and not streaming:  # so a slow page shows up on Logs with its time
                    logging.getLogger(_api_logger(scope)).warning(
                        "slow request: %s %s took %.1fs (answered %s)", scope.get("method"), scope.get("path"), took, code)
            await send(message)

        try:
            await self.inner(scope, receive, counted)
        except Exception:
            ErrorCount.n += 1
            logging.getLogger(_api_logger(scope)).exception("%s %s failed", scope.get("method"), scope.get("path"))
            raise


from app.view import Viewer

app.add_middleware(Viewer)  # whose menu a page is served with (app/view.py)
app.add_middleware(ErrorCount)

from app.clients import Audit

app.add_middleware(Audit)  # who changed what (app/clients.py)
from app.loopwatch import Requests as _LoopRequests

app.add_middleware(Freshness)  # how old the outside data in a reply is (X-Data-As-Of), and ?fresh=1 (app/freshness.py)
app.add_middleware(_LoopRequests)  # outermost: each request is noted while it runs, for the stall log


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    """Liveness: the process is up. Does not touch dependencies."""
    return {"status": "ok"}


@app.get("/healthz/errors")
async def healthz_errors() -> dict[str, Any]:
    """How many server errors this process has answered since it started, and its version (for updates)."""
    return {"errors": ErrorCount.n, "version": VERSION}


@app.get("/readyz")
async def readyz(request: Request) -> JSONResponse:
    """Readiness: Postgres and Redis are reachable."""
    checks: dict[str, str] = {}

    try:
        async with request.app.state.engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        checks["postgres"] = "ok"
    except Exception as exc:  # noqa: BLE001 - any failure means "not ready"
        log.warning("readiness: the database check failed: %s", exc)
        checks["postgres"] = f"error: {type(exc).__name__}"

    try:
        await request.app.state.redis.ping()
        checks["redis"] = "ok"
    except Exception as exc:  # noqa: BLE001 - any failure means "not ready"
        log.warning("readiness: the redis check failed: %s", exc)
        checks["redis"] = f"error: {type(exc).__name__}"

    ready = all(v == "ok" for v in checks.values())
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "ready" if ready else "degraded", "checks": checks},
    )
