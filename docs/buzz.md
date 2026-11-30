# Social chatter (`buzz`)

A self-contained module. It reads public Bluesky posts that name an area, counts them, and says whether talk of an incident is unusually high right now and roughly how people sound. It is shadow-first: a flag is logged, and only an area you switch alerts on for (or a trip you are watching) can send a notification. It appears on Here as "Social chatter", as the assistant tool `area_chatter`, and at `/v1/buzz/*`.

## Set up
1. Make a Bluesky account (or use yours), then Settings > Privacy and security > App passwords > Add, and copy the password it shows. Use an app password, never your main one; it can be revoked on its own.
2. Settings page: `bluesky_handle` (for example `you.bsky.social`) and `bluesky_app_password`. Use the key test to check them.

Without a login the module tries Bluesky's public host, which has refused search at times, and says so.

## What it does
- **Area:** the council area (Boundary-Line district, else county) the point is in, with words like "District" and "Borough" removed. `?area=NAME` overrides it. The areas of your saved places are watched from the first run; any area asked about on Here or by the assistant is watched for a week.
- **Poll:** every 15 minutes, one search per watched area (the name in quotes, the last three hours, newest first, one page of up to 100). Posts that do not contain the name as a whole word are dropped.
- **Counts per 15 minutes:** posts naming the area, posts about an incident (police, fire, ambulance, road closed, crash, flooding... see `tone.py`), and posts that read glad or unhappy (incident posts are not counted as unhappy for being about one).
- **Unusual:** at least 3 incident posts in the last hour (6 while it has under a day of history), at least three times the usual hour, and more than chance would give (usual plus three standard deviations). The usual hour is learned from the previous seven days of its own counts.
- **Mood:** the share of glad and unhappy posts over a day, given only when there are at least 10 posts.

## History, baseline and confidence (0.85)
- **History:** the first time an area is watched the module reads back up to 28 days, a few pages per poll (`buzz_backfill_pages`, default 8), walking backwards with `until`. When enough is read it sends one ntfy message, "Watching X: history read", and from then on judges against the **same hour of the week** (needs two or more weeks of that slot; otherwise the overall usual, and it says which).
- **Accounts, not posts:** counts are unique accounts, so one person posting ten times is one. Unusual means enough different accounts, not enough posts.
- **Repeated wording:** within the hour, posts that are near-copies (same content words or word triples, lightly reworded) and catchphrases many accounts share are grouped. A group is labelled by behaviour only, the same for every party or cause: *repeated wording* (many accounts, similar words), *coordinated posting* (also close in time) or *possible automation* (also young or empty-looking accounts). Account age and profile signs are read in memory, never stored. These are leads, not verdicts; a lot of people sharing a slogan or quoting a headline looks the same.
- **Confidence:** every flag has low, medium or high with its reasons (accounts, how long the baseline is, ambiguous place names, repeated wording, news and official agreement). A social spike with no news or official signal is capped at medium and called unconfirmed. News is checked on GDELT and the Guardian (counts and headlines only); official signals (bus disruptions, roads, floods, power) are added when read on Here, by the assistant or by `/check`. The background job has no request, so it alerts on social and news only.

## Checking a place, trips and alerts
- `GET /v1/buzz/check?q=London Bridge` (assistant: `area_chatter` with `where`): is something going on there now.
- `POST /v1/buzz/trip {"q":"London Bridge","minutes":120}` or the assistant `watch_trip`: watch until you get there; the area is polled every cycle and alerts even if its own alerts are off. `GET /trips`, `DELETE /trip/{key}`.
- `PUT /v1/buzz/area/{key} {"notify":true}` or `chatter_alerts`: alerts for an area, off by default. An alert needs confidence of medium or better, is sent at most twice a day per area, says "unverified" and never claims an incident. Notify kind `chatter`, with per-device quiet hours as other kinds.
- **Shadow log:** every flag, sent or not, is in `GET /v1/buzz/alerts` ("would have notified", with why not). Review it before switching any area on.

## Judging how good it is
`GET /v1/buzz/flags?days=7` lists each flag: area, time, the incident words, posts in the hour against the usual, and links to a few posts so you can open them and see whether something was happening. Compare them with what you know (the road-disruption, flood and power-cut parts on Here). Flags are kept 14 days. Things to look for: area names that are also surnames or other places, jokes and film talk, news stories shared hours after the event, and quiet places where three posts are a "spike".

## What is kept
Counts per area and 15 minutes, and, for a flag only, the incident words and up to five links (account id and post id, no name or handle) for 14 days. Post text and authors are read in memory and never stored. No individual is profiled, and the module does not follow, search for or list accounts.

## Limits
- Bluesky is a small share of UK local talk, so quiet areas will rarely show anything and a big event can pass unseen.
- A word list cannot read sarcasm, local slang or jokes. The mood is a rough guide.
- Posts have no location; the area is matched by name only.
- Bluesky's search API has changed before; the module reports a refusal on Here and in the job result rather than failing silently.
- X, Reddit, Facebook and others are not used (cost, terms, or no public search).
