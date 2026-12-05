"""Shared test set-up: in-memory caches start empty in every test, so one test's answer never leaks into the next."""

from __future__ import annotations

from collections.abc import Iterator

import pytest


@pytest.fixture(autouse=True)
def _empty_caches() -> Iterator[None]:
    from app import status
    from app.modules.conditions import conditions
    from app.modules.octopus import store as octopus_store

    def clear() -> None:
        octopus_store.forget()
        status._jobs.clear()
        conditions._routes.clear()
        conditions._answers.clear()
        conditions._seen["version"] = None

    clear()
    yield
    clear()
