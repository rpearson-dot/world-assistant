# Archive (`archive`)

Letters and emails you file, kept in Paperless-ngx (searchable, on your tailnet) with who sent them, who they are for and a review date by UK guidance; the Archive tab lists what is due for review: keep, keep longer, hold or destroy.

Needs docker-compose.paperless.yml (setup offers it: its own Tailscale device and where the documents live). Sign in to Paperless as admin with paperless_admin_password from the secrets folder (docs/records.md).

| | |
|---|---|
| Role | Output: gets things to you |
| Reads | the letters and emails accepted for filing |
| Gives | documents in Paperless-ngx with their sender, kind, date, people and review date; notifications: records due for review (admins, monthly) |
| **Controls** | Paperless-ngx: documents filed, and deleted when you destroy a record |
| Needs | [inbox](../inbox/) |
| Uses when there | [scans](../scans/) |
| Endpoints | `/v1/records`, `/archive` |
| Scheduled jobs | `archive_file` |
| Assistant tools | `records_search`, `records_due` |
| Plugs into | `assistant.tools`, `apps` |

## Files

- `api.py`: The archive (the Archive tab of Home and life; module "archive"): what was filed in Paperless-ngx, records due for review, and the setting their review...
- `paperless.py`: The archive: Paperless-ngx (docker-compose.paperless.yml), reached on the stack's internal network.
- `records.py`: Records: what the household keeps from its post and email, filed in the archive (Paperless-ngx) and reviewed when its time is up.
- `tools.py`: The archive's assistant tools, served with the rest over MCP (/mcp) and to Siri (/v1/ask): find a filed document, and what is due for review. Only when the...

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
