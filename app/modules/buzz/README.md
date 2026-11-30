# Social chatter (`buzz`)

Whether Bluesky is unusually busy with talk of an incident in an area (police, fire, road closed...), and roughly how people sound about it: a rough, unverified flag on Here, kept as counts only.

Needs a Bluesky account and an app password (Settings > Privacy and security > App passwords). Only counts are kept: no post text and no author. A flag is a hint to look, never a report.

| | |
|---|---|
| Role | Source: fetches from outside |
| Reads | Bluesky (public post search); GDELT and the Guardian (news coverage counts); Here (transport, roads, flood and power) |
| Gives | notifications: an area has read its history; an alert for areas and trips you switch on |
| Keys | `bluesky_handle`, `bluesky_app_password` |
| Uses when there | [boundary](../boundary/), [here](../here/) |
| Endpoints | `/v1/buzz` |
| Scheduled jobs | `buzz_poll` |
| Assistant tools | `area_chatter`, `watch_trip`, `chatter_alerts` |
| Plugs into | `assistant.tools`, `key.test`, `here.parts` |

## Files

- `buzz.py`: Buzz: what Bluesky is saying about an area, as a rough count. Read-only: it reads public posts and keeps counts.
- `herepart.py`: What buzz adds to Here: one part, "Social chatter", shown when an area has unusual incident talk or enough posts to read.
- `jobs.py`: The worker job: every 15 minutes, read each watched area on Bluesky and keep the counts.
- `keytest.py`: Does the Bluesky login work? Signs in once and reads one post: nothing is changed and nothing is returned.
- `service.py`: Reading an area: poll Bluesky for its name, count and keep what is found, and say what it adds up to.
- `similar.py`: Do many posts say the same thing? Pure functions: near-duplicate clusters, shared catchphrases, and what they add up to.
- `sources/bluesky/client.py`: Bluesky post search.
- `sources/bluesky/normalise.py`: Bluesky search results, reduced to what is used: when, what it says (to be read and dropped) and a link to it.
- `sources/news/client.py`: News coverage counts for an area: GDELT (no key, about one request every 5 seconds) and, when a key is set, the Guardian. Errors never carry a key or a URL...
- `sources/news/normalise.py`: News coverage of an area, reduced to when it was published and whether the headline is about an incident. Headlines are read to be counted and are not kept.
- `spike.py`: Is there more incident talk about an area than usual? Pure functions over counts kept in 15-minute slots.
- `store.py`: The SQL for the buzz module: counts per area and 15-minute slot, and the flags. Everything takes an open connection.
- `tone.py`: Reading a post: is it about an incident, and is it glad or unhappy?
- `tools.py`: The assistant's tool for this module: "is something happening in Epsom?".
- `trust.py`: How far to trust an unusual-chatter flag, from what is known about it. Pure: it turns facts into app.confidence reasons.

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
