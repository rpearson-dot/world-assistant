# Schools (`schools`)

Every school and college in the UK from each nation's own list: England's register (Get Information about Schools: phase, ages, type, trust, size, religious character, last Ofsted inspection) with each school's latest results and pupils from Explore Education Statistics; Wales', Scotland's and Northern Ireland's governments' lists.

No key. Open Government Licence v3.0. Each nation's list is fetched weekly; an English school's results are asked for when it is first looked at and kept 30 days (no other nation publishes them openly). No headteacher's or anyone else's name is kept.

| | |
|---|---|
| Role | Source: fetches from outside |
| Reads | Get Information about Schools (the Department for Education's register); Explore Education Statistics (school results and pupils) |
| Gives | schools near a place, and one school's results and pupils, on Here, Tell me about and the assistant |
| Endpoints | `/v1/schools` |
| Scheduled jobs | `schools_sync` |
| Assistant tools | `schools_near`, `school` |
| Plugs into | `assistant.tools`, `here.parts`, `subject.sections` |

## Files

- `api.py`: Schools across the UK: England from Get Information about Schools (GIAS), with each school's results and pupils from Explore Education Statistics (EES);...
- `ees.py`: Explore Education Statistics (EES), the Department for Education's statistics API: a school's results and pupils, by its URN (no key, Open Government...
- `gias.py`: Get Information about Schools (GIAS), the Department for Education's register of every school and college in England: its daily "all establishment data"...
- `herepart.py`: What the schools module adds to Here (the extension point "here.parts"): the schools around the point.
- `nations.py`: Schools in Wales, Scotland and Northern Ireland, each from its own government's open list (Open Government Licence v3.0), read into the same shape as...
- `store.py`: The SQL for the schools module: the register from GIAS, and a small cache of what Explore Education Statistics said.
- `sync.py`: Loading the UK's schools: England from GIAS, Wales, Scotland and Northern Ireland from their own lists, each in its own transaction so one nation failing...
- `tools.py`: The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).
- `xlsx.py`: Reading a spreadsheet (.xlsx) with the standard library alone: every sheet's cells as text, row by row.

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
