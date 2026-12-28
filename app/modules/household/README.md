# Home and life (`household`)

The household's recurring jobs in one place: daily, weekly, monthly and yearly, from vacuuming and the bed linen to the tax return and a car's MOT, each assigned to someone, reminded on their own phone, and ticked off with who did it.

People are the ones on the People page (add children or others there, without a login). Reminders go through Notifications (Household jobs), each to the assigned person's own topic.

| | |
|---|---|
| Role | Processor: works from other data |
| Reads | the dates other modules know (a car's MOT and tax); who is acting (app.people) |
| Gives | notifications: household jobs due, to each person's own topic |
| Uses when there | [vehiclechecks](../vehiclechecks/), [shopping](../shopping/), [inbox](../inbox/), [buslog](../buslog/) |
| Endpoints | `/v1/household`, `/household` |
| Scheduled jobs | `household_remind` |
| Assistant tools | `household_due`, `household_done`, `household_add` |
| Plugs into | `assistant.tools` |

## Files

- `api.py`: Home and life: the household's recurring jobs, who does them, and who did them.
- `page.py`: The Home and life page: the household's jobs by when they are due, ticked off by whoever does them.
- `rules.py`: When a household job is next due. Pure: no database, no clock of its own.
- `starters.py`: The starter library: common household jobs, one tap each on the page, all editable afterwards.
- `tools.py`: The assistant's tools for this module, served with the rest over MCP (/mcp) and to Siri (/v1/ask).

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
