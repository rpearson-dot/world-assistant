"""The listeners: World Assistant's long-lived connections, in a process of their own (the `wa-listeners` service).

The car (OVMS over MQTT), the charger's MQTT bridge (ocpp2mqtt), and the Home Assistant command topics for the air
conditioners and the Nest each hold a connection open and act on what arrives. They used to run inside the API, on
the same event loop as every web request, so a slow page could hold up a charger message. Here they have a loop to
themselves.

A module offers a listener at the `listen` point (async (app) -> None, starting its work in the background) and stops
it at `unlisten`. Each listener takes a Redis lease, so only one copy listens however many processes run it.

The API keeps a fallback: if no listeners process has said it is alive for FALLBACK_S seconds (an older compose file
without this service, or the service stopped), the API starts the listeners itself and stops them again once this
process is back (app/main.py). The leases keep the two from both listening.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
import tempfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

log = logging.getLogger("wa.listeners")

ALIVE = "wa:listeners:alive"  # set by the listeners process while it runs
ALIVE_S = 30  # how long a "still here" lasts
HEALTH_FILE = Path(tempfile.gettempdir()) / "wa-listeners-alive"  # touched while running; the health check reads its age
FALLBACK_S = 90  # the API takes over after this long without one


async def start_all(app: Any) -> list[str]:
    """Start every module's listener. Returns the modules started."""
    from app.modules import registry

    started = []
    for module_id, start in registry.provided("listen"):
        try:
            await start(app)
            started.append(module_id)
        except Exception:
            log.exception("%s: its listener did not start", module_id)
    return started


async def stop_all() -> None:
    from app.modules import registry

    for module_id, stop in registry.provided("unlisten"):
        try:
            await stop()
        except Exception:
            log.exception("%s: its listener did not stop cleanly", module_id)


async def alive(redis: Any) -> bool:
    """Whether a listeners process has said it is running, lately."""
    try:
        return bool(await redis.get(ALIVE))
    except Exception:  # noqa: BLE001 - no Redis: treat as absent, the API's own copy then listens
        return False


async def fallback(app: Any) -> None:
    """For the API: listen here while no listeners process is running, and stop once one is."""
    here = False
    missing_since: float | None = None
    loop = asyncio.get_running_loop()
    try:
        while True:
            await asyncio.sleep(ALIVE_S / 2)
            if await alive(app.state.redis):
                missing_since = None
                if here:
                    log.info("the listeners service is running again: the api stops listening")
                    await stop_all()
                    here = False
                continue
            missing_since = missing_since if missing_since is not None else loop.time()
            if not here and loop.time() - missing_since >= FALLBACK_S:
                log.warning("no listeners service for %d s: the api listens itself (start wa-listeners: docker compose up -d)", FALLBACK_S)
                await start_all(app)
                here = True
    finally:
        if here:
            await stop_all()


async def main() -> None:
    from redis.asyncio import Redis

    from app import applog, jobs, logship, loopwatch
    from app.config import get_settings
    from app.db import make_engine
    from app.logging import configure_logging

    settings = get_settings()
    configure_logging(settings.log_level)
    applog.install("listeners")
    jobs.PROCESS = "listeners"
    engine = make_engine(settings.database_url, long_lived=False, pool_size=4, max_overflow=4)
    redis = Redis.from_url(settings.redis_dsn, decode_responses=True)
    app = SimpleNamespace(state=SimpleNamespace(engine=engine, redis=redis))
    tasks = [asyncio.create_task(applog.run(engine)), loopwatch.start(), logship.start(engine, "wa-listeners")]
    stopping = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError):
            asyncio.get_running_loop().add_signal_handler(sig, stopping.set)
    started = await start_all(app)
    log.info("listeners started: %s", ", ".join(started) or "none")
    applog.event(f"listeners started: {', '.join(started) or 'none'}")
    try:
        while not stopping.is_set():
            with contextlib.suppress(Exception):
                await redis.set(ALIVE, "1", ex=ALIVE_S)
                HEALTH_FILE.touch()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stopping.wait(), ALIVE_S / 3)
    finally:
        await stop_all()
        with contextlib.suppress(Exception):
            await redis.delete(ALIVE)
        await loopwatch.stop(tasks[1])
        await logship.stop(tasks[2])
        tasks[0].cancel()
        await asyncio.gather(tasks[0], return_exceptions=True)
        await redis.aclose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
