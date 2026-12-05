from __future__ import annotations

from zoneinfo import ZoneInfo

from app.modules.bus.sources.bus.config import TrackerConfig
from app.modules.bus.sources.bus.poller import build_snapshot

TZ = ZoneInfo("Europe/London")
CFG = TrackerConfig.model_validate({
    "line": "213",
    "stops": [{"key": "a", "sid": "AAAA0001", "label": "Stop A"}, {"key": "b", "sid": "AAAA0002", "label": "Stop B"}],
    "target": {"board": "a", "alight": "b"},
})  # fmt: skip


def test_snapshot_with_no_buses_yet() -> None:
    snap = build_snapshot(CFG, [], ["07:30"], [], {"trips": {}}, TZ)
    assert snap["last_bus"]["state"] == "none" and "No bus" in snap["summary"]["state"]
