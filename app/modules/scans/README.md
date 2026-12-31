# Scanned post (`scans`)

World Assistant on your printer's own panel (Scan, then Computer (WSD)): post you scan is read like an email, with events, things to do and where to file it suggested on the Scans tab. Pages scanned close together are one letter, and can be turned, reordered, split or joined.

Needs docker-compose.scanner.yml (setup offers it: the printer's address, and this server's) and a printer that scans to Computer (WSD). Give the printer a fixed address on your router (docs/records.md).

| | |
|---|---|
| Role | Source: fetches from outside |
| Reads | the printer: the pages scanned to World Assistant on its panel (WS-Scan) |
| Gives | letters for the shared inbox to read: events, things to do and filing suggested on the Scans tab; notifications: post scanned, and post waiting more than a week to be filed |
| Needs | [inbox](../inbox/) |
| Uses when there | [archive](../archive/) |
| Endpoints | `/v1/scans`, `/scans` |
| Scheduled jobs | `scans_take` |
| Assistant tools | `scanner_status` |
| Plugs into | `home.today`, `assistant.tools` |

## Files

- `api.py`: Scanned post (the Scans page; module "scans"): the scan listener's state, the documents scanned at the printer and what was found in each, and changing a...
- `letters.py`: Scanned post: the pages the scan listener saves (app/modules/scans/listener.py) become letters in the shared inbox.
- `listener.py`: The scan listener (docker-compose.scanner.yml): makes World Assistant a destination on the printer's own panel, under Scan > Computer (WSD), with no Epson...
- `tools.py`: Scanned post's assistant tool, served with the rest over MCP (/mcp) and to Siri (/v1/ask): is World Assistant on the printer's panel, and are any pages...

_Written by `scripts/module-readmes.py` from the module's declaration (app/modules/builtin.py) and its files; run it after changing either._
