from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from app.modules.nr.sources.rail.rdm import RailError, RdmClient, parse_notices, parse_services

NOW = datetime(2026, 10, 20, 6, 50, tzinfo=UTC)  # 07:50 UK time (BST)

DATA = {
    "locationName": "Stoneleigh", "crs": "SNL",
    "trainServices": [
        {"std": "07:58", "etd": "On time", "platform": "1", "operator": "South Western Railway",
         "destination": [{"locationName": "London Waterloo", "crs": "WAT"}], "isCancelled": False},
        {"std": "08:05", "etd": "08:11", "platform": None, "operator": "South Western Railway",
         "destination": [{"locationName": "London Waterloo"}], "delayReason": "A fault with the signalling"},
        {"std": "08:12", "etd": "Cancelled", "isCancelled": True, "cancelReason": "A broken down train",
         "destination": [{"locationName": "London Waterloo"}]},
        {"std": "08:20", "etd": "Delayed", "destination": [{"locationName": "Epsom"}, {"locationName": "Leatherhead"}]},
        "junk",
    ],
}  # fmt: skip


def test_parse_services_statuses_and_times() -> None:
    deps = parse_services(DATA, NOW)
    assert len(deps) == 4
    a, b, c, d = deps
    assert a.status == "OnTime" and a.platform == "1" and a.destination == "London Waterloo"
    assert a.scheduled == datetime(2026, 10, 20, 6, 58, tzinfo=UTC) and a.delay_minutes == 0
    assert (
        b.status == "Delayed" and b.delay_minutes == 6 and b.cause == "A fault with the signalling"
    )
    assert b.platform is None
    assert c.status == "Cancelled" and c.cause == "A broken down train"
    assert (
        d.status == "Delayed"
        and d.destination == "Epsom and Leatherhead"
        and d.expected == d.scheduled
    )


def test_times_wrap_past_midnight() -> None:
    late = datetime(2026, 10, 20, 22, 50, tzinfo=UTC)  # 23:50 UK
    deps = parse_services({"trainServices": [{"std": "00:10", "etd": "On time"}]}, late)
    assert deps[0].scheduled == datetime(2026, 10, 20, 23, 10, tzinfo=UTC)  # 00:10 BST the next day


async def test_client_retries_then_gives_up() -> None:
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(503)

    async def nosleep(_: float) -> None: ...

    async with RdmClient(
        "https://x.example", transport=httpx.MockTransport(handler), sleep=nosleep
    ) as c:
        with pytest.raises(RailError):
            await c.departures("SNL")
    assert calls == 3


def test_search_response_shape_is_tolerated() -> None:
    assert isinstance(parse_services({}, NOW), list)
    assert parse_services({"trainServices": None}, NOW) == []
    _: Any = None


async def test_rdm_client_header_path_and_params() -> None:
    from app.modules.nr.sources.rail.rdm import DEFAULT_BASE

    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json={"locationName": "Stoneleigh", "trainServices": []})

    async with RdmClient(DEFAULT_BASE, "KEY123", transport=httpx.MockTransport(handler)) as c:
        await c.departures("snl", 5, "wat")
        await c.departures("SNL")
        with pytest.raises(RailError):
            await c.departures("S;N")
        with pytest.raises(RailError):
            await c.search_stations("stoneleigh")  # no search on the marketplace
        assert (await c.search_stations("snl"))[0]["crsCode"] == "SNL"
    first = seen[0]
    assert (
        first.url.path
        == "/1010-live-departure-board-dep1_2/LDBWS/api/20220120/GetDepBoardWithDetails/SNL"
    )
    assert (
        first.headers["x-apikey"] == "KEY123"
        and "accessToken" not in str(first.url)
        and "KEY123" not in str(first.url)
    )
    assert first.url.params["numRows"] == "5" and first.url.params["filterCrs"] == "WAT"
    assert first.url.params["filterType"] == "to"
    assert "filterCrs" not in seen[1].url.params


def test_pascal_case_responses_parse_the_same() -> None:
    data = {"LocationName": "Stoneleigh", "TrainServices": [
        {"Std": "07:58", "Etd": "08:03", "Platform": "1", "Operator": "South Western Railway",
         "Destination": [{"LocationName": "London Waterloo"}], "DelayReason": "Signal failure"}]}  # fmt: skip
    (d,) = parse_services(data, NOW)
    assert d.destination == "London Waterloo" and d.status == "Delayed" and d.delay_minutes == 5
    assert d.cause == "Signal failure" and d.station == "Stoneleigh"


async def test_rows_are_capped_and_error_reason_is_reported() -> None:
    from app.modules.nr.sources.rail.rdm import DEFAULT_BASE

    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(500, text="numRows must be between 1 and 10")

    async def nosleep(_: float) -> None: ...

    async with RdmClient(
        DEFAULT_BASE, "KEY", transport=httpx.MockTransport(handler), sleep=nosleep
    ) as c:
        with pytest.raises(RailError, match="HTTP 500: numRows must be between 1 and 10"):
            await c.departures("SNL", 20)
    assert seen[0].url.params["numRows"] == "10"


def test_notices_keep_text_link_and_lift_flag() -> None:
    data = {"nrccMessages": [
        {"Value": "No services today due to engineering work. <A href=\"https://nationalrail.co.uk/x\">More details</A>"},
        {"Value": "The lifts between platforms 1/2 and the rest of the station are out of order.&nbsp;"},
        {"Value": "<script>alert(1)</script>", "x": 1}, 7],
        "areServicesAvailable": False}  # fmt: skip
    r = parse_notices(data)
    a, b, c = r["notices"]
    assert a["text"].startswith("No services today due to engineering work.") and a["url"] == "https://nationalrail.co.uk/x"
    assert not a["lift"] and b["lift"] and b["url"] is None and "&nbsp;" not in b["text"]
    assert "<" not in c["text"]
    assert r["services_available"] is False
    assert parse_notices({}) == {"notices": [], "services_available": True}


def test_calling_points_ride_with_the_service() -> None:
    data = {"locationName": "Stoneleigh", "trainServices": [
        {"std": "07:58", "etd": "On time", "serviceID": "abc123", "destination": [{"locationName": "London Waterloo"}],
         "subsequentCallingPoints": [{"callingPoint": [
             {"locationName": "Worcester Park", "crs": "WCP", "st": "08:01", "et": "On time"},
             {"locationName": "Raynes Park", "crs": "RAY", "st": "08:06", "et": "08:09"},
             {"locationName": "Clapham Junction", "crs": "CLJ", "st": "08:20", "et": "Cancelled"},
             "junk", {"crs": "XXX"}]}]},
        {"std": "08:05", "etd": "On time", "destination": [{"locationName": "Epsom"}]},
    ]}  # fmt: skip
    a, b = parse_services(data, NOW)
    assert a.service == "abc123" and b.service is None and b.calling == ()
    assert [c["name"] for c in a.calling] == ["Worcester Park", "Raynes Park", "Clapham Junction"]
    assert [c["status"] for c in a.calling] == ["OnTime", "Delayed", "Cancelled"]
    assert a.calling[1]["expected"].startswith("2026-10-20T07:09") and "part" not in a.calling[0]
    assert a.as_dict(NOW)["calling"][0]["crs"] == "WCP"


def test_a_service_that_divides_marks_its_portions() -> None:
    data = {"trainServices": [{"std": "07:58", "etd": "On time", "destination": [{"locationName": "X"}],
        "subsequentCallingPoints": [{"callingPoint": [{"locationName": "A", "st": "08:00", "et": "On time"}]},
                                    {"callingPoint": {"locationName": "B", "st": "08:00", "et": "On time"}}]}]}  # fmt: skip
    (d,) = parse_services(data, NOW)
    assert [(c["name"], c["part"]) for c in d.calling] == [("A", 0), ("B", 1)]
