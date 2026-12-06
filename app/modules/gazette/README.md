# The Gazette (`gazette`)

Notices from the UK's official public record: planning, road traffic orders, environment, water and energy around your places, and companies' insolvency and register notices (never notices about private individuals).

No key. Open Government Licence v3.0, which does not cover personal data, so notices about people (bankruptcies, deceased estates, partnerships) are never read in. Following The Gazette's fair use policy, the nightly search runs between 21:00 and 07:00 and asks at most once every 10 seconds.

| | |
|---|---|
| Role | Source: fetches from outside |
| Reads | The Gazette: company and place notices (Open Government Licence; never notices about people) |
| Uses when there | [enrich](../enrich/), [codepoint](../codepoint/) |
| Endpoints | `/v1/gazette` |
| Scheduled jobs | `gazette_sync` |
| Assistant tools | `gazette_notices` |
| Plugs into | `assistant.tools`, `here.parts`, `subject.sections` |

## Files

- `api.py`: The Gazette module: company and place notices from the official public record.
- `client.py`: The Gazette's notice search feed (https://www.thegazette.co.uk/all-notices/notice/data.json): the official public record's notices, Open Government Licence...
- `herepart.py`: What the gazette module adds to Here (the extension point "here.parts"): the notices around the point.
- `store.py`: What is kept of The Gazette: company and place notices, and when each search was last asked (so a question asked again within a week is answered from here,...
- `tools.py`: The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
