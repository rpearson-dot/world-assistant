# Social chatter (`buzz`)

Whether Bluesky is unusually busy with talk of an incident in an area (police, fire, road closed...), and roughly how people sound about it: a rough, unverified flag on Here, kept as counts only.

Needs a Bluesky account and an app password (Settings > Privacy and security > App passwords). Only counts are kept: no post text and no author. A flag is a hint to look, never a report.

| | |
|---|---|
| Role | Source: fetches from outside |
| Reads | Bluesky (public post search) |
| Keys | `bluesky_handle`, `bluesky_app_password` |
| Uses when there | [boundary](../boundary/) |
| Endpoints | `/v1/buzz` |
| Scheduled jobs | `buzz_poll` |
| Assistant tools | `area_chatter` |
| Plugs into | `assistant.tools`, `key.test`, `here.parts` |

## Files

- `buzz.py`: Buzz: what Bluesky is saying about an area, as a rough count. Read-only: it reads public posts and keeps counts.
- `herepart.py`: What buzz adds to Here: one part, "Social chatter", shown when an area has unusual incident talk or enough posts to read.
- `jobs.py`: The worker job: every 15 minutes, read each watched area on Bluesky and keep the counts.
- `keytest.py`: Does the Bluesky login work? Signs in once and reads one post: nothing is changed and nothing is returned.
- `service.py`: Reading an area: poll Bluesky for its name, count and keep what is found, and say what it adds up to.
- `sources/bluesky/client.py`: Bluesky post search.
- `sources/bluesky/normalise.py`: Bluesky search results, reduced to what is used: when, what it says (to be read and dropped) and a link to it.
- `spike.py`: Is there more incident talk about an area than usual? Pure functions over counts kept in 15-minute slots.
- `store.py`: The SQL for the buzz module: counts per area and 15-minute slot, and the flags. Everything takes an open connection.
- `tone.py`: Reading a post: is it about an incident, and is it glad or unhappy?
- `tools.py`: The assistant's tool for this module: "is something happening in Epsom?".

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
