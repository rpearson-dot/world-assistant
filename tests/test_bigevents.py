"""Big events and parking: venues and car parks read from OpenStreetMap answers, fixture calendars, matching a fixture
to its venue, and what is said about a point. Made-up places and clubs throughout."""

from __future__ import annotations

import importlib
import os
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
import sqlalchemy as sa
from sqlalchemy import text

from app.modules.bigevents import api as A
from app.modules.bigevents import ics, osm

URL = os.environ.get("WA_TEST_DATABASE_URL")
LON = ZoneInfo("Europe/London")
HOME = (51.40, -0.30)

ELEMENTS = [
    {"type": "way", "id": 1, "center": {"lat": 51.456, "lon": -0.341},
     "tags": {"leisure": "stadium", "name": "Example Stadium", "old_name": "Riverside Ground", "capacity": "82,000", "sport": "rugby_union"}},
    {"type": "way", "id": 2, "center": {"lat": 51.4561, "lon": -0.3411}, "tags": {"building": "stadium", "name": "Example Stadium"}},
    {"type": "way", "id": 3, "center": {"lat": 51.45, "lon": -0.34}, "tags": {"leisure": "stadium", "name": "Example Stoop"}},
    {"type": "way", "id": 4, "center": {"lat": 51.40, "lon": -0.27}, "tags": {"leisure": "sports_centre", "name": "Leisure Centre", "capacity": "300"}},
    {"type": "way", "id": 5, "center": {"lat": 51.33, "lon": -0.26}, "tags": {"leisure": "track", "sport": "horse_racing", "name": "Downs Racecourse"}},
    {"type": "node", "id": 6, "lat": 51.41, "lon": -0.29, "tags": {"leisure": "stadium"}},  # no name: left out
]  # fmt: skip


def test_big_venues_from_openstreetmap() -> None:
    vs = osm.venues(ELEMENTS)
    by = {v["name"]: v for v in vs}
    assert set(by) == {"Example Stadium", "Example Stoop", "Downs Racecourse"}  # the building is the same stadium; small centre out
    assert by["Example Stadium"]["capacity"] == 82000 and "Riverside Ground" in by["Example Stadium"]["names"]
    assert by["Downs Racecourse"]["kind"] == "racecourse" and by["Example Stoop"]["capacity"] is None


def test_a_fixture_is_placed_at_the_venue_its_calendar_names() -> None:
    vs = osm.venues(ELEMENTS)
    stoop = next(v["id"] for v in vs if v["name"] == "Example Stoop")
    stadium = next(v["id"] for v in vs if v["name"] == "Example Stadium")
    assert A.match_venue("The Example Stoop, Twickenham", vs) == stoop
    assert A.match_venue("Example Stadium, Middlesex", vs) == stadium
    assert A.match_venue("Riverside Ground", vs) == stadium  # its old name
    assert A.match_venue("Somewhere Else Park", vs) is None and A.match_venue(None, vs) is None


def test_car_parks_say_how_to_pay() -> None:
    els = [
        {"type": "way", "id": 10, "center": {"lat": 51.4001, "lon": -0.3001},
         "tags": {"amenity": "parking", "name": "Station Car Park", "fee": "yes", "capacity": "120", "payment:ringgo": "yes",
                  "ringgo:location": "Location 12345", "payment:contactless": "yes", "maxstay": "4 hours"}},
        {"type": "node", "id": 11, "lat": 51.4050, "lon": -0.3000, "tags": {"amenity": "parking", "fee": "no", "parking": "multi-storey"}},
        {"type": "way", "id": 12, "center": {"lat": 51.4002, "lon": -0.3002}, "tags": {"amenity": "parking", "access": "private"}},
        {"type": "way", "id": 13, "center": {"lat": 51.4003, "lon": -0.3003}, "tags": {"amenity": "parking", "access": "customers", "name": "Shop"}},
    ]  # fmt: skip
    cps = osm.car_parks(els, HOME)
    assert [c["name"] for c in cps] == ["Station Car Park", "Shop", None]  # private left out; nearest first
    first = cps[0]
    assert "RingGo" in first["pay_by"] and "contactless" in first["pay_by"] and first["ringgo_code"] == "12345"
    line = A.parking_line(first)
    assert line.startswith("Station Car Park, ") and "120 spaces" in line and "location 12345" in line and "max 4 hours" in line
    assert "customers only" in A.parking_line(cps[1])
    assert A.parking_line(cps[2]).startswith("Multi-storey car park") and "free" in A.parking_line(cps[2])


ICS = (
    "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"
    "BEGIN:VEVENT\r\nUID:m1@example.test\r\nSUMMARY:Example Club v Other Club\r\nDTSTART;TZID=Europe/London:{d1}T150000\r\n"
    "DTEND;TZID=Europe/London:{d1}T170000\r\nLOCATION:Example Stadium\\, Middle\r\n sex\r\nURL:https://club.example.test/m1\r\nEND:VEVENT\r\n"
    "BEGIN:VEVENT\r\nUID:m2@example.test\r\nSUMMARY:Third Club v Example Club\r\nDTSTART:{d2}T190000Z\r\nLOCATION:Far Away Park\r\nEND:VEVENT\r\n"
    "BEGIN:VEVENT\r\nUID:m3@example.test\r\nSUMMARY:Called off\r\nSTATUS:CANCELLED\r\nDTSTART:{d2}T190000Z\r\nEND:VEVENT\r\n"
    "BEGIN:VEVENT\r\nUID:m4@example.test\r\nSUMMARY:Open day\r\nDTSTART;VALUE=DATE:{d3}\r\nEND:VEVENT\r\n"
    "END:VCALENDAR\r\n"
)


def _ics(start: datetime) -> bytes:
    f = "%Y%m%d"
    return ICS.format(d1=start.strftime(f), d2=(start + timedelta(days=1)).strftime(f), d3=(start + timedelta(days=2)).strftime(f)).encode()


def test_calendars_are_read() -> None:
    day = datetime(2027, 1, 9, tzinfo=LON)
    got = {e["uid"]: e for e in ics.events(_ics(day), LON)}
    assert set(got) == {"m1@example.test", "m2@example.test", "m4@example.test"}  # the cancelled one is left out
    m1 = got["m1@example.test"]
    assert m1["location"] == "Example Stadium, Middlesex" and m1["start"].astimezone(UTC).hour == 15 and not m1["all_day"]
    assert got["m2@example.test"]["end"] - got["m2@example.test"]["start"] == timedelta(hours=2)  # no end: two hours
    assert got["m4@example.test"]["all_day"]


def test_only_public_https_calendars() -> None:
    assert ics.feed_url("webcal://club.example.test/fixtures.ics") == "https://club.example.test/fixtures.ics"
    for bad in ("http://club.example.test/x.ics", "https://192.168.1.2/x.ics", "https://nas.local/x.ics", "https://localhost/x.ics", "ftp://x.example/a"):
        with pytest.raises(ValueError):
            ics.feed_url(bad)


@pytest.fixture
def db() -> Iterator[str]:
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    if not URL:
        pytest.skip("WA_TEST_DATABASE_URL not set")
    mig = importlib.import_module("migrations.versions.0115_bigevents")
    sync = sa.create_engine(URL)

    def drop(c: sa.Connection) -> None:
        for t in ("fixture", "big_venue", "app_setting", "place"):
            c.execute(text(f"DROP TABLE IF EXISTS {t} CASCADE"))

    with sync.begin() as c:
        drop(c)
        c.execute(text("CREATE TABLE app_setting (key text primary key, value jsonb not null, updated_at timestamptz not null default now())"))
        c.execute(text("CREATE TABLE place (id text primary key, name text, kind text, lat double precision, lon double precision)"))
        c.execute(text("INSERT INTO place VALUES ('home', 'Home', 'home', :a, :b)"), {"a": HOME[0], "b": HOME[1]})
        with Operations.context(MigrationContext.configure(c)):
            mig.upgrade()
    yield URL
    with sync.begin() as c:
        drop(c)
    sync.dispose()


async def test_venues_fixtures_and_what_is_said_about_a_point(db: str) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import NullPool

    engine = create_async_engine(db, poolclass=NullPool)
    soon = datetime.now(LON).replace(hour=12, minute=0, second=0, microsecond=0) + timedelta(days=1)

    def handle(req: httpx.Request) -> httpx.Response:
        if req.url.host == "overpass-api.de":
            assert b"stadium" in req.content
            return httpx.Response(200, json={"elements": ELEMENTS})
        if req.url.path == "/moved.ics":
            return httpx.Response(302, headers={"location": "https://club.example.test/fixtures.ics"})
        if req.url.path == "/fixtures.ics":
            return httpx.Response(200, content=_ics(soon))
        return httpx.Response(404)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    assert (await A.refresh_venues(engine, client))["venues"] == 3
    async with engine.begin() as c:
        await A._put_setting(c, A.FEEDS_KEY, [{"name": "Example Club", "url": "https://club.example.test/moved.ics", "follow": True},
                                              {"name": "Broken", "url": "https://club.example.test/missing.ics", "follow": False}])  # fmt: skip
    # when the venues were last looked for is kept as text: read once more as JSON it crashed this page and the daily job, and
    # one server error is enough to refuse an update (0.158.0 to 0.170.0)
    from types import SimpleNamespace

    page = await A.get_venues(SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(engine=engine))))  # type: ignore[arg-type]
    assert len(page["venues"]) == 3 and page["checked_at"].startswith("20")
    assert "venues" not in await A.sync(engine)  # looked for a moment ago: not again
    got = await A.read_feeds(engine, force=True, client=client)
    assert got["read"] == 1 and got["fixtures"] == 3 and "Broken" in got["failed"]
    assert (await A.read_feeds(engine, client=client))["read"] == 0  # read today already: not again

    d = await A.near_point(engine, HOME[0], HOME[1], days=3, km=20)
    home_game = next(e for e in d["events"] if e["title"] == "Example Club v Other Club")
    assert home_game["venue"] == "Example Stadium" and home_game["near"] and home_game["busy_from"] == "12:00"
    away = next(e for e in d["events"] if e["title"] == "Third Club v Example Club")
    assert away["yours"] and not away["near"] and away["venue"] is None
    assert "expect busy roads and trains from about 12:00" in d["text"] and "(away)" in d["text"]

    async with engine.begin() as c:  # not followed: an away game is not mentioned, a game at a big venue still is
        await A._put_setting(c, A.FEEDS_KEY, [{"name": "Example Club", "url": "https://club.example.test/moved.ics", "follow": False}])
    d = await A.near_point(engine, HOME[0], HOME[1], days=3, km=20, special=[{"location": "Example Road", "comment": "Closed for a match"}])
    assert [e["title"] for e in d["events"]] == ["Example Club v Other Club"] and "TfL: Example Road (Closed for a match)" in d["text"]
    far = await A.near_point(engine, 53.0, -2.0, days=3, km=20)
    assert far["blank"] and far["text"].startswith("No big events")
    await client.aclose()
    await engine.dispose()
