import json

import pytest

from app import worker


class _Conn:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def execute(self, *a, **k):
        class R:
            def first(self):
                return (json.dumps({"ccod": {"rows": 5}}),)

        return R()


class _Engine:
    def connect(self):
        return _Conn()


class _Redis:
    def __init__(self):
        self.calls = []

    async def enqueue_job(self, *a, **k):
        self.calls.append((a, k))
        return object()


@pytest.mark.asyncio
async def test_resume_gets_the_long_timeout():
    r = _Redis()
    assert await worker.resume_loads({"engine": _Engine(), "redis": r})
    assert r.calls[0][1]["_job_timeout"] >= 14400
