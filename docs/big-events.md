# Big events and parking

Matches, concerts and race days change the roads, trains and parking around a venue. This module tells Here, the
assistant and the Big events page (`/bigevents`) what is on at the big venues near you, your own teams' games, and where
to park.

## Where it comes from

- **Big venues** come from OpenStreetMap: stadiums and racecourses within 25 km of home, and arenas, exhibition centres
  and other venues for 5,000 people or more. They are checked weekly, and a stadium mapped twice (grounds and building)
  counts once.
- **Fixtures** come from the calendars clubs, leagues and venues publish to subscribe to: look for "Add to calendar",
  "Sync fixtures" or "Subscribe" on their fixtures page and copy its `webcal://` or `https://` address onto the Big
  events page. Each calendar is read once a day, early morning. A fixture is placed at a venue when the calendar's place names it
  (any of the venue's names in OpenStreetMap, including old ones). Tick **Your team** for a club you follow: its games
  are mentioned wherever they are, home or away. Other fixtures are mentioned when they are at a big venue near the
  place asked about.
- **TfL special events**: TfL's road warnings for matches, concerts and marathons around the place, when the TfL roads
  module is on.
- **Car parks** come from OpenStreetMap too, asked for when wanted and kept a week per spot: how far, spaces, free or
  paid, how to pay (RingGo, with its location code where mapped, card, contactless, app), longest stay, customers only,
  park and ride. Private car parks are left out.

No sports data service is used: the free ones list too little (one league fixture, or only a team's home games), and
the calendars come straight from the clubs.

## What it says

Here's **Big events nearby** (3 days, 20 km) lists each one with its venue, size and distance, and for a big venue near
you "expect busy roads and trains from about" three hours before the start. A followed team's away game says "(away)".
**Parking** lists the five nearest car parks within 600 m.

The assistant has `big_events` (any number of days and distance, home by default) and `parking_near`.

## API

- `GET /v1/bigevents/near?lat=&lon=&days=3&km=20`
- `GET /v1/bigevents/parking?lat=&lon=&radius_m=600`
- `GET /v1/bigevents/venues`, `POST /v1/bigevents/venues/refresh`
- `GET`/`PUT /v1/bigevents/feeds` (`[{name, url, follow}]`), `POST /v1/bigevents/refresh`
- `GET /v1/bigevents/fixtures?days=14`

Venue and car park data © OpenStreetMap contributors, available under the Open Database Licence.
