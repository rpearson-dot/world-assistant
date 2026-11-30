# Social chatter (`buzz`)

A self-contained, read-only module. It reads public Bluesky posts that name an area, counts them, and says whether talk of an incident is unusually high right now and roughly how people sound. It is shadow-first: nothing acts on a flag. It appears on Here as "Social chatter", as the assistant tool `area_chatter`, and at `/v1/buzz/*`.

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
