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


def test_silent_for_says_when_the_car_last_reported():
    from datetime import UTC, datetime

    from app.modules.ovms import commands

    now = datetime(2026, 11, 29, 17, 55, tzinfo=UTC)
    assert (
        commands.silent_for(datetime(2026, 11, 29, 16, 48, tzinfo=UTC), now)
        == "It last reported at 16:48 (67 minutes ago)"
    )
    assert (
        commands.silent_for(datetime(2026, 11, 29, 9, 0, tzinfo=UTC), now)
        == "It last reported at 09:00 (8 hours ago)"
    )
    assert commands.silent_for(datetime(2026, 11, 27, 9, 0, tzinfo=UTC), now).startswith(
        "It last reported at 27 Nov 09:00"
    )
    assert commands.silent_for(None, now) == "It has never reported"
