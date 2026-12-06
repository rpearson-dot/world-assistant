# The Gazette (`gazette`)

Notices from The Gazette, the UK's official public record (`thegazette.co.uk`): planning, road traffic orders,
environmental permits, water and energy notices around your places, and companies' insolvency and register notices.
No key. Switch it on in Settings → Modules (Places).

## What is read, and what never is

The Gazette's data is Crown copyright under the Open Government Licence v3.0, which **does not cover personal data**.
So only these notice categories are read in:

| Kind | Categories |
|---|---|
| Place | 15 Transport (road traffic orders), 16 Planning, 18 Environment, 19 Water, 21 Energy |
| Company | 24 Corporate insolvency (winding-up petitions and orders, liquidation, administration, dividends), 26 Companies (struck off, restored, disclaimers), 28 Societies |

Never read in: personal insolvency (25: bankruptcies and the like), partnerships (27, which name the partners),
deceased estates and other personal notices (29), and Trustee Act notices (2604). The name of whoever submitted a
notice, which the feed carries, is never kept. Each notice keeps its category, title, date, a short excerpt, its map
point and a link to the notice on The Gazette.

## How it is asked

Only The Gazette's search feed is used (`/all-notices/notice/data.json`): its robots.txt disallows the per-notice data
files to automated tools. Its fair use policy asks automated tools to crawl only between 21:00 and 07:00, to send at
most 5 requests every 10 seconds (robots.txt sets a 10-second crawl delay), to identify themselves and to respect a
429 with Retry-After. So:

- **One request every 10 seconds**, across every World Assistant process (a shared slot in Redis), and nothing at all
  until a Retry-After has passed.
- **The nightly search** (`gazette_sync`, 02:23, and only between 21:00 and 07:00) asks once around each saved place's
  postcode (a mile, since the last search) and once for each of up to 40 companies World Assistant already knows
  (those linked to your places and venues, least recently asked first), by Companies House number. A notice that only
  mentions the number in passing is dropped: it must print the number or carry the company's name.
- **When you ask** (Here, Tell me about, the assistant), the answer comes from what is kept, with at most one search of
  The Gazette if that postcode or company has not been asked about for a week.
- Notices are kept for 400 days.

User-Agent: `WorldAssistant/<version> (self-hosted home assistant; <project address>)`.

## Where it shows

- **Here**: a part, "The Gazette", with the notices within a mile in the last 90 days, place notices and company
  notices as two sections.
- **Tell me about**: a company (by its Companies House number, including an organisation on Wikidata that records
  one) gets "Notices in The Gazette", each notice under it; a place gets the notices around it. This uses the module
  SDK's `subject.sections` point (SDK 13).
- **The assistant**: `gazette_notices` (a company's, or those around a place).

## API

| | |
|---|---|
| `GET /v1/gazette/near?lat=&lon=&postcode=` | notices around a point: `{text, blank, sections, notices}` |
| `GET /v1/gazette/company/{number}?name=` | a company's notices in the last two years |
