"""Reading a stored setting: JSON text, a dict, and a text value the driver has already decoded (the car's topic prefix)."""

import pytest

from app.modules.ovms import store


class Conn:
    def __init__(self, v):
        self.v = v

    async def execute(self, *_a, **_k):
        return self

    def scalar(self):
        return self.v


@pytest.mark.asyncio
@pytest.mark.parametrize("raw, want", [
    ('"ovms/rob/HV66BZD/"', "ovms/rob/HV66BZD/"),  # JSON text of a string
    ("ovms/rob/HV66BZD/", "ovms/rob/HV66BZD/"),  # the driver already decoded it: this used to raise JSONDecodeError
    ('{"enabled": true}', {"enabled": True}),
    ({"enabled": True}, {"enabled": True}),
    (None, None),
])  # fmt: skip
async def test_get_reads_every_shape(raw, want):
    assert await store._get(Conn(raw), "k") == want
