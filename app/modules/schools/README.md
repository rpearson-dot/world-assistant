# Schools (`schools`)

Every school and college in the UK from each nation's own list: England's register (Get Information about Schools: phase, ages, type, trust, size, religious character, last Ofsted inspection) with each school's latest results and pupils from Explore Education Statistics (all pupils and disadvantaged pupils) and its pupil premium; Wales', Scotland's and Northern Ireland's governments' lists (Wales with its Pupil Development Grant); and, when asked, which exam boards a school says on its own website that it uses, and its term dates.

No key. Open Government Licence v3.0. Each nation's list is fetched weekly; an English school's results are asked for when it is first looked at and kept 30 days (no other nation publishes them openly). No headteacher's or anyone else's name is kept.

| | |
|---|---|
| Role | Source: fetches from outside |
| Reads | Get Information about Schools (the Department for Education's register); Explore Education Statistics (school results and pupils) |
| Gives | schools near a place, and one school's results and pupils, on Here, Tell me about and the assistant |
| Uses when there | [codepoint](../codepoint/), [inbox](../inbox/) |
| Endpoints | `/v1/schools` |
| Scheduled jobs | `schools_sync` |
| Assistant tools | `schools_near`, `school`, `school_exam_boards`, `school_calendar` |
| Plugs into | `assistant.tools`, `here.parts`, `subject.sections` |

## Files

- `api.py`: Schools across the UK: England from Get Information about Schools (GIAS), with each school's results and pupils from Explore Education Statistics (EES);...
- `boards.py`: Which exam boards a school uses, read from its own website: no official source says (the Department for Education's data names qualifications, not awarding...
- `calendar.py`: A school's term dates, holidays, INSET days and exam dates, read from its own website: no official source publishes them.
- `ees.py`: Explore Education Statistics (EES), the Department for Education's statistics API: a school's results and pupils, by its URN (no key, Open Government...
- `funding.py`: What each school receives for its disadvantaged pupils, from the published allocations (Open Government Licence v3.0):
- `gias.py`: Get Information about Schools (GIAS), the Department for Education's register of every school and college in England: its daily "all establishment data"...
- `herepart.py`: What the schools module adds to Here (the extension point "here.parts"): the schools around the point.
- `nations.py`: Schools in Wales, Scotland and Northern Ireland, each from its own government's open list (Open Government Licence v3.0), read into the same shape as...
- `pages.py`: A school's web pages and documents as plain lines, for the readers of exam boards (boards.py) and term dates (calendar.py).
- `site.py`: Reading one school's website when a person asks about that school: its home page, then the few pages and documents linked from it that are about what was asked.
- `store.py`: The SQL for the schools module: the register from GIAS, and a small cache of what Explore Education Statistics said.
- `sync.py`: Loading the UK's schools: England from GIAS, Wales, Scotland and Northern Ireland from their own lists, each in its own transaction so one nation failing...
- `tools.py`: The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
