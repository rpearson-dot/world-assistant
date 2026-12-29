# Big events and parking (`bigevents`)

Matches, concerts and race days at the big venues near you and your own teams' games (from the calendars clubs and venues publish), TfL's special-event road warnings, and car parks near a place with how to pay.

No key. Venues and car parks from OpenStreetMap (© OpenStreetMap contributors, ODbL) through the Overpass API: venues around home weekly, car parks kept a week per spot. Fixtures from the calendar addresses added on the page, read every 6 hours. TfL's special events when the TfL roads module is on.

| | |
|---|---|
| Role | Source: fetches from outside |
| Reads | OpenStreetMap (Overpass): big venues around home and car parks near a point; the club, league and venue fixture calendars you add; TfL roads: special-event warnings |
| Uses when there | [tflroads](../tflroads/) |
| Endpoints | `/v1/bigevents`, `/bigevents` |
| Scheduled jobs | `bigevents_sync` |
| Assistant tools | `big_events`, `parking_near` |
| Plugs into | `assistant.tools`, `here.parts` |

## Files

- `__init__.py`: Big events and parking: the big venues around home (OpenStreetMap), fixtures from the calendars clubs and venues publish, TfL's special-event road warnings,...
- `api.py`: Big events and parking.
- `herepart.py`: What Big events and parking adds to Here (the extension point "here.parts").
- `ics.py`: Fixture calendars (iCalendar, RFC 5545) as clubs, leagues and venues publish them: each event's UID, title, start and end, place and link. Recurring rules...
- `osm.py`: OpenStreetMap through the Overpass API (https://overpass-api.de; data © OpenStreetMap contributors, ODbL): the big venues around home (stadiums, arenas,...
- `page.py`: The Big events page (/bigevents): the fixture calendars read, what they hold, and the big venues around home. The page holds no data and never builds HTML...
- `tools.py`: The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
